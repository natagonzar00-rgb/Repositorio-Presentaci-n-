"""
Proyecciones de Atención (03/11/2026): AHT, TMO, llamadas y tipologías por intervalo de 15 minutos y por día.

Cesar: «proyectar el AHT y el TMO con los datos reales de la consulta de Atención (Transferencia)… en Python y luego subirlo a
una tabla en BigQuery; mientras tanto, déjalo en un Excel… regresión lineal o logística, o la que mejor sea… por intervalos de
15 minutos y el diario general… y cuáles son las tipologías por esos intervalos».

Qué hace:
  1. Trae los reales de BigQuery por el DSN BQCOL (reales_atencion_15min.sql: día, intervalo de 15 min y Motivo 2) y los guarda
     en un CSV. Con --sin-consulta usa el CSV de la última vez.
  2. Para AHT, TMO y llamadas prueba varios modelos con las últimas 4 semanas apartadas (backtest) y se queda con el que menos
     se equivoca en el intervalo:
       - regresión lineal (Ridge) sobre día de la semana, intervalo, día de la semana × hora, festivo y tendencia;
       - gradient boosting (árboles);
       - la media estacional de las últimas 4 semanas (el mismo día de la semana y el mismo intervalo), como referencia.
     En llamadas la lineal es de Poisson (cuenta). Todos pesan más lo reciente (media vida de 8 semanas).
     Los festivos se tratan como domingos (ver FESTIVOS_CFG) y el modelo de cada indicador está fijado en la regresión lineal (ver MODELO_FIJO);
     con --elegir-por-error se vuelve a elegir por el error de las 4 últimas semanas.
  3. Las tipologías: regresión logística multinomial P(Motivo 2 | día de la semana, intervalo, tendencia) sobre las 16 últimas
     semanas, frente a la proporción histórica del intervalo.
  4. Vuelve a entrenar con todo y proyecta los próximos 14 días. La banda es la del error del backtest (percentiles 10 y 90).
  5. Escribe el Excel que lee la web (App_Data/proyecciones/proyecciones_atencion.xlsx), con fechas como texto aaaa-mm-dd.

Uso:  python Herramientas/proyecciones/proyectar_atencion.py [--sin-consulta] [--dias 14] [--salida ruta.xlsx]
"""
import argparse
import datetime as dt
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import LogisticRegression, PoissonRegressor, Ridge

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "codigo"))
import limpieza  # noqa: E402  (limpieza.py, en codigo/: huecos del volumen)

SQL = Path(__file__).with_name("reales_atencion_15min.sql")
SQL_EVIDENCIA = Path(__file__).with_name("evidencia_llamadas_15min.sql")
CARPETA = RAIZ / "App_Data" / "proyecciones"
CSV_REALES = CARPETA / "reales_atencion_15min.csv"
CSV_EVIDENCIA = CARPETA / "evidencia_llamadas_15min.csv"
SALIDA = CARPETA / "proyecciones_atencion.xlsx"

SEMANAS_BACKTEST = 4
MEDIA_VIDA_DIAS = 56
SEMANAS_TIPOLOGIA = 16
TOP_TIPOLOGIAS = 12
MINIMO_LLAMADAS_INTERVALO = 20  # un intervalo entra en la proyección si en las últimas 8 semanas tuvo al menos esto en total


# ---------------------------------------------------------------- datos

def consultar() -> pd.DataFrame:
    import pyodbc
    sql = SQL.read_text(encoding="utf-8")
    for intento in range(1, 4):
        try:
            t = time.time()
            con = pyodbc.connect("DSN=BQCOL;", autocommit=True, timeout=300)
            df = pd.read_sql(sql, con)
            con.close()
            print(f"Reales: {len(df):,} filas en {time.time() - t:.0f} s (intento {intento}).")
            return df
        except Exception as ex:  # el primer intento contra BigQuery falla a menudo (CLAUDE.md §0.6)
            print(f"Intento {intento} fallido: {ex}")
            if intento == 3:
                raise
            time.sleep(2)


def cargar_evidencia(sin_consulta: bool):
    """La evidencia de llamadas por día e intervalo (evidencia_llamadas_15min.sql). Sin ella, los huecos del volumen valen 0."""
    if sin_consulta:
        if CSV_EVIDENCIA.exists():
            return pd.read_csv(CSV_EVIDENCIA, encoding="utf-8")
        print("Aviso: no hay evidencia_llamadas_15min.csv; los huecos del volumen valen 0. Ejecuta una vez sin --sin-consulta.")
        return None
    import pyodbc
    sql = SQL_EVIDENCIA.read_text(encoding="utf-8")
    for intento in range(1, 4):
        try:
            con = pyodbc.connect("DSN=BQCOL;", autocommit=True, timeout=300)
            df = pd.read_sql(sql, con)
            con.close()
            df.to_csv(CSV_EVIDENCIA, index=False, encoding="utf-8")
            print(f"Evidencia de llamadas: {len(df):,} filas.")
            return df
        except Exception as ex:
            print(f"Evidencia, intento {intento} fallido: {ex}")
            if intento == 3:
                print("Aviso: sin evidencia, los huecos del volumen valen 0.")
                return None
            time.sleep(2)


def festivos(anios) -> set:
    try:
        import holidays
        return {d for d in holidays.Spain(years=list(anios))}
    except ImportError:
        return set()


def preparar(df: pd.DataFrame):
    df["Fecha"] = pd.to_datetime(df["Fecha"]).dt.normalize()
    df["Motivo_2"] = df["Motivo_2"].fillna("(sin tipología)").astype(str)
    por_intervalo = (df.groupby(["Fecha", "Intervalo"], as_index=False)
                     .agg(Llamadas=("Llamadas", "sum"), Suma_AHT=("Suma_AHT", "sum"), Suma_TMO=("Suma_TMO", "sum")))
    por_intervalo["AHT"] = por_intervalo["Suma_AHT"] / por_intervalo["Llamadas"]
    por_intervalo["TMO"] = por_intervalo["Suma_TMO"] / por_intervalo["Llamadas"]
    return df, por_intervalo


# ---------------------------------------------------------------- variables

class Variables:
    """Convierte (fecha, intervalo) en las columnas de los modelos. Los intervalos y el origen de la tendencia se fijan al entrenar."""

    def __init__(self, intervalos, origen, festivos_, domingo=False, marca=True):
        self.intervalos = list(intervalos)
        self.horas = sorted({i[:2] for i in self.intervalos})
        self.origen = origen
        self.festivos = festivos_
        self.domingo = domingo  # en un festivo, el día de la semana pasa a ser domingo (su perfil horario es el de un domingo)
        self.marca = marca      # además, se mantiene la columna "es festivo" (el nivel del festivo no es exactamente el del domingo)

    def con(self, domingo: bool, marca: bool):
        """La misma configuración con otro tratamiento de los festivos."""
        return Variables(self.intervalos, self.origen, self.festivos, domingo, marca)

    def _esfestivo(self, fechas: pd.Series) -> np.ndarray:
        return fechas.dt.date.map(lambda d: d in self.festivos).to_numpy()

    def _dow(self, fechas: pd.Series) -> np.ndarray:
        dow = fechas.dt.dayofweek.to_numpy().copy()
        if self.domingo:
            dow[self._esfestivo(fechas)] = 6
        return dow

    def lineal(self, fechas: pd.Series, intervalos: pd.Series) -> np.ndarray:
        n = len(fechas)
        dow = self._dow(fechas)
        slot = intervalos.map({s: k for k, s in enumerate(self.intervalos)}).fillna(-1).astype(int).to_numpy()
        hora = intervalos.str[:2].map({h: k for k, h in enumerate(self.horas)}).fillna(-1).astype(int).to_numpy()
        fest = self._esfestivo(fechas).astype(float) if self.marca else np.zeros(n)
        t = ((fechas - self.origen).dt.days.to_numpy() / 30.0)
        X = np.zeros((n, 7 + len(self.intervalos) + 7 * len(self.horas) + 2))
        filas = np.arange(n)
        X[filas, dow] = 1
        ok = slot >= 0
        X[filas[ok], 7 + slot[ok]] = 1
        base = 7 + len(self.intervalos)
        okh = hora >= 0
        X[filas[okh], base + dow[okh] * len(self.horas) + hora[okh]] = 1
        X[:, -2] = fest
        X[:, -1] = t
        return X

    def arbol(self, fechas: pd.Series, intervalos: pd.Series) -> np.ndarray:
        slot = intervalos.map({s: k for k, s in enumerate(self.intervalos)}).fillna(-1).astype(int).to_numpy()
        return np.column_stack([
            self._dow(fechas),
            slot,
            self._esfestivo(fechas).astype(float) if self.marca else np.zeros(len(fechas)),
            (fechas - self.origen).dt.days.to_numpy(),
            fechas.dt.day.to_numpy(),
        ])


def semanas_previas(por_dia: pd.Series, dia: pd.Timestamp, festivos_: set, semanas: int = 4) -> list:
    """Llamadas del mismo día de la semana en las `semanas` anteriores, sin las que fueron festivo ni las que no están en los datos."""
    previas = []
    for k in range(1, semanas + 1):
        f = dia - pd.Timedelta(weeks=k)
        if f.date() not in festivos_ and f in por_dia.index:
            previas.append(float(por_dia[f]))
    return previas


def pesos_recencia(fechas: pd.Series, hasta: pd.Timestamp) -> np.ndarray:
    dias = (hasta - fechas).dt.days.to_numpy()
    return np.power(0.5, dias / MEDIA_VIDA_DIAS)


# ---------------------------------------------------------------- modelos de AHT, TMO y llamadas

# Tratamiento de los festivos por indicador. Los festivos entre semana de España hunden las llamadas (un 60 % a 80 %) y bajan el AHT; con solo una marca
# "festivo" y un peso que olvida lo antiguo, el 12/10/2026 se proyectaron 2.538 llamadas y fueron 1.498 (error del día del 45 % de media en 4 festivos).
# Con el festivo tratado como un domingo el error del día baja al 13 % en llamadas y al 5 % en AHT (codigo/probar_festivos.py y analizar_festivos.py,
# 35 orígenes semanales de marzo a octubre):
#   domingo: en un festivo el día de la semana pasa a ser domingo;  marca: se mantiene además la columna "es festivo";
#   peso: los festivos no pierden peso por antigüedad (son pocos y cada uno enseña mucho).
FESTIVOS_CFG = {
    "Llamadas": {"domingo": True, "marca": True, "peso": False},
    "AHT": {"domingo": True, "marca": False, "peso": True},
    "TMO": {"domingo": True, "marca": False, "peso": True},
}


def ajustar(nombre, objetivo, entreno: pd.DataFrame, var: Variables):
    """Devuelve una función predecir(fechas, intervalos) ya entrenada."""
    cfg = FESTIVOS_CFG[objetivo]
    var = var.con(cfg["domingo"], cfg["marca"])
    hasta = entreno["Fecha"].max()
    w = pesos_recencia(entreno["Fecha"], hasta)
    if cfg["peso"]:
        w = np.where(var._esfestivo(entreno["Fecha"]), 1.0, w)
    if objetivo != "Llamadas":
        w = w * entreno["Llamadas"].to_numpy()
    y = entreno[objetivo].to_numpy(dtype=float)

    if nombre == "lineal":
        X = var.lineal(entreno["Fecha"], entreno["Intervalo"])
        if objetivo == "Llamadas":
            m = PoissonRegressor(alpha=1e-3, max_iter=2000).fit(X, y, sample_weight=w)
        else:
            m = Ridge(alpha=1.0).fit(X, y, sample_weight=w)
        return lambda f, i: np.maximum(m.predict(var.lineal(f, i)), 0)

    if nombre == "gradient boosting":
        X = var.arbol(entreno["Fecha"], entreno["Intervalo"])
        perdida = "poisson" if objetivo == "Llamadas" else "squared_error"
        m = HistGradientBoostingRegressor(loss=perdida, max_iter=400, learning_rate=0.05, max_leaf_nodes=31,
                                          categorical_features=[0, 1], random_state=7).fit(X, y, sample_weight=w)
        return lambda f, i: np.maximum(m.predict(var.arbol(f, i)), 0)

    # media estacional: el mismo día de la semana e intervalo en las 4 últimas semanas
    ult = entreno[entreno["Fecha"] > hasta - pd.Timedelta(days=28)].copy()
    ult = ult[~var._esfestivo(ult["Fecha"])]  # un festivo no entra en la media de su día de la semana; el festivo usa la de los domingos
    ult["dow"] = ult["Fecha"].dt.dayofweek
    if objetivo == "Llamadas":
        tabla = ult.groupby(["dow", "Intervalo"])["Llamadas"].mean()
    else:
        suma = "Suma_" + objetivo
        g = ult.groupby(["dow", "Intervalo"])[[suma, "Llamadas"]].sum()
        # Un día de la semana e intervalo sin ninguna llamada en esas 4 semanas no tiene AHT (0 / 0): se quita de la tabla y se usa el respaldo
        # (el medio de las 4 semanas). Si no, salía NaN (pasó el 30/11/2026 con el intervalo de las 07:45 de los sábados).
        tabla = (g[suma] / g["Llamadas"].where(g["Llamadas"] > 0)).dropna()
    respaldo = (ult[objetivo].mean() if objetivo == "Llamadas" else ult["Suma_" + objetivo].sum() / ult["Llamadas"].sum())

    def predecir(f, i):
        claves = list(zip(var._dow(f), i))
        return np.array([tabla.get(k, 0.0 if objetivo == "Llamadas" else respaldo) for k in claves], dtype=float)
    return predecir


MODELOS = ["lineal", "gradient boosting", "media estacional"]
NOMBRE_MODELO = {
    "lineal": "Regresión lineal (Ridge)",
    "gradient boosting": "Gradient boosting",
    "media estacional": "Media estacional (4 semanas)",
}


def malla(fechas, intervalos) -> pd.DataFrame:
    return pd.DataFrame([(f, i) for f in fechas for i in intervalos], columns=["Fecha", "Intervalo"])


def backtest(pi: pd.DataFrame, var_de, corte: pd.Timestamp):
    """Entrena hasta el corte y mide en las semanas apartadas. Errores ponderados por llamadas reales."""
    entreno = pi[pi["Fecha"] <= corte]
    prueba = pi[pi["Fecha"] > corte].copy()
    var = var_de(entreno)
    filas, preds = [], {}
    for objetivo in ["Llamadas", "AHT", "TMO"]:
        for nombre in MODELOS:
            pred = ajustar(nombre, objetivo, entreno, var)(prueba["Fecha"], prueba["Intervalo"])
            preds[(objetivo, nombre)] = pred
            real = prueba[objetivo].to_numpy(dtype=float)
            peso = prueba["Llamadas"].to_numpy(dtype=float)
            if objetivo == "Llamadas":
                err_int = np.abs(pred - real).sum() / real.sum()
                d = prueba.assign(p=pred).groupby("Fecha")[["Llamadas", "p"]].sum()
                err_dia = (np.abs(d["p"] - d["Llamadas"]) / d["Llamadas"]).mean()
            else:
                err_int = (np.abs(pred - real) * peso).sum() / (real * peso).sum()
                d = prueba.assign(p=pred * peso, r=real * peso).groupby("Fecha")[["p", "r", "Llamadas"]].sum()
                err_dia = (np.abs(d["p"] - d["r"]) / d["r"]).mean()
            filas.append({"Indicador": objetivo, "Modelo": NOMBRE_MODELO[nombre],
                          "Error intervalo %": round(100 * err_int, 2), "Error diario %": round(100 * err_dia, 2)})
    return pd.DataFrame(filas), prueba, preds


# Modelo de cada indicador. Antes se elegía en cada ejecución el de menor error de las 4 últimas semanas, pero esa elección es inestable (en llamadas cambiaba
# de modelo 6 de cada 17 semanas y en octubre eligió la media estacional, la peor). Con 35 orígenes semanales de marzo a octubre y los festivos bien tratados,
# la regresión lineal (Poisson en llamadas, Ridge en AHT y TMO) es significativamente mejor que el gradient boosting y que la media estacional en los tres
# indicadores (llamadas −1,2 puntos, AHT y TMO −0,6 y −0,75; intervalos del 95 % sin el 0). Se fija. Con --elegir-por-error vuelve a elegir por el backtest.
MODELO_FIJO = {"Llamadas": "lineal", "AHT": "lineal", "TMO": "lineal"}


def elegir(metricas: pd.DataFrame, por_error: bool = False) -> dict:
    if not por_error:
        return dict(MODELO_FIJO)
    elegido = {}
    for objetivo, g in metricas.groupby("Indicador"):
        mejor = g.sort_values(["Error intervalo %", "Error diario %"]).iloc[0]["Modelo"]
        elegido[objetivo] = next(k for k, v in NOMBRE_MODELO.items() if v == mejor)
    # El TMO es el AHT más el timbre (un segundo de media): con modelos distintos salían cruzados (el 03/11, con la definición anterior,
    # uno salió 46 s por encima del otro). Va con el modelo que gane en el AHT.
    elegido["TMO"] = elegido["AHT"]
    return elegido


def bandas(prueba, preds, elegido):
    """Cociente real / proyectado del backtest: percentiles 10 y 90 por hora (intervalo) y por día."""
    b = {}
    for objetivo in ["Llamadas", "AHT", "TMO"]:
        p = np.maximum(preds[(objetivo, elegido[objetivo])], 1e-6)
        t = prueba.assign(p=p)
        t["hora"] = t["Intervalo"].str[:2]
        t = t[t["Llamadas"] >= 5]
        t["c"] = t[objetivo] / t["p"]
        por_hora = t.groupby("hora")["c"].quantile([0.1, 0.9]).unstack()
        if objetivo == "Llamadas":
            d = t.groupby("Fecha")[["Llamadas", "p"]].sum()
            cd = d["Llamadas"] / d["p"]
        else:
            t["pr"], t["rr"] = t["p"] * t["Llamadas"], t[objetivo] * t["Llamadas"]
            d = t.groupby("Fecha")[["pr", "rr"]].sum()
            cd = d["rr"] / d["pr"]
        b[objetivo] = (por_hora, (float(cd.quantile(0.1)), float(cd.quantile(0.9))))
    return b


# ---------------------------------------------------------------- tipologías

def tipologias(df: pd.DataFrame, corte_backtest: pd.Timestamp, hasta: pd.Timestamp, futuro: pd.DataFrame, festivos_):
    reciente = df[df["Fecha"] > hasta - pd.Timedelta(weeks=SEMANAS_TIPOLOGIA)].copy()
    # El Motivo 2 sale de Insights-YGMM, que solo guarda unos 3 meses: los días anteriores llegan enteros como «(sin tipología)»
    # (julio, 100 %). Se entrena solo con los días en que lo que no tiene tipología no pasa del 30 % (lo normal ronda el 6 %).
    sin = reciente.assign(s=reciente["Motivo_2"].eq("(sin tipología)") * reciente["Llamadas"]).groupby("Fecha")[["s", "Llamadas"]].sum()
    reciente = reciente[reciente["Fecha"].isin(sin.index[sin["s"] <= 0.30 * sin["Llamadas"]])]
    top = reciente.groupby("Motivo_2")["Llamadas"].sum().sort_values(ascending=False).head(TOP_TIPOLOGIAS).index.tolist()
    reciente["Clase"] = np.where(reciente["Motivo_2"].isin(top), reciente["Motivo_2"], "Otras")
    agr = reciente.groupby(["Fecha", "Intervalo", "Clase"], as_index=False)["Llamadas"].sum()
    clases = top + ["Otras"]
    intervalos = sorted(agr["Intervalo"].unique())
    var = Variables(intervalos, reciente["Fecha"].min(), festivos_)

    def x(f, i):
        return var.lineal(f, i)

    def entrenar(datos):
        w = datos["Llamadas"].to_numpy(dtype=float) * pesos_recencia(datos["Fecha"], datos["Fecha"].max())
        return LogisticRegression(max_iter=3000, C=0.5).fit(x(datos["Fecha"], datos["Intervalo"]), datos["Clase"], sample_weight=w)

    # backtest: log-loss frente a la proporción histórica por intervalo
    ent, pru = agr[agr["Fecha"] <= corte_backtest], agr[agr["Fecha"] > corte_backtest]
    m = entrenar(ent)
    proba = m.predict_proba(x(pru["Fecha"], pru["Intervalo"]))
    col = {c: k for k, c in enumerate(m.classes_)}
    p_modelo = np.clip(proba[np.arange(len(pru)), pru["Clase"].map(col).to_numpy()], 1e-9, 1)
    ultimas = ent[ent["Fecha"] > corte_backtest - pd.Timedelta(days=28)]
    hist = ultimas.groupby(["Intervalo", "Clase"])["Llamadas"].sum()
    hist = hist / hist.groupby(level=0).transform("sum")
    p_hist = np.clip(np.array([hist.get((i, c), 0.0) for i, c in zip(pru["Intervalo"], pru["Clase"])]), 1e-9, 1)
    w = pru["Llamadas"].to_numpy(dtype=float)
    ll_modelo = -(np.log(p_modelo) * w).sum() / w.sum()
    ll_hist = -(np.log(p_hist) * w).sum() / w.sum()
    # acierto de la tipología principal del intervalo
    real_top = pru.loc[pru.groupby(["Fecha", "Intervalo"])["Llamadas"].idxmax(), ["Fecha", "Intervalo", "Clase"]]
    pred_top = m.classes_[m.predict_proba(x(real_top["Fecha"], real_top["Intervalo"])).argmax(axis=1)]
    acierto = float((pred_top == real_top["Clase"].to_numpy()).mean())
    metricas = pd.DataFrame([
        {"Indicador": "Tipologías", "Modelo": "Regresión logística multinomial", "Log-loss": round(ll_modelo, 4),
         "Acierto tipología principal %": round(100 * acierto, 2)},
        {"Indicador": "Tipologías", "Modelo": "Proporción histórica del intervalo (4 semanas)", "Log-loss": round(ll_hist, 4),
         "Acierto tipología principal %": None},
    ])

    m = entrenar(agr)
    proba = m.predict_proba(x(futuro["Fecha"], futuro["Intervalo"]))
    largo = futuro[["Fecha", "Intervalo", "Llamadas"]].loc[futuro.index.repeat(len(m.classes_))].reset_index(drop=True)
    largo["Tipologia"] = np.tile(m.classes_, len(futuro))
    largo["Proporcion"] = proba.ravel()
    largo["Llamadas"] = largo["Llamadas"] * largo["Proporcion"]
    return largo, metricas, clases


# ---------------------------------------------------------------- principal

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sin-consulta", action="store_true")
    ap.add_argument("--dias", type=int, default=14)
    ap.add_argument("--ventana-dias", type=int, default=None,
                    help="entrena solo con los últimos N días (por defecto, todo el histórico). Con 90 días el error de AHT y TMO sube 0,2 puntos y el de llamadas no mejora de forma significativa")
    ap.add_argument("--elegir-por-error", action="store_true", help="elige el modelo de cada indicador por el error de las 4 últimas semanas (regla antigua)")
    ap.add_argument("--salida", default=str(SALIDA))
    a = ap.parse_args()

    CARPETA.mkdir(parents=True, exist_ok=True)
    if a.sin_consulta and CSV_REALES.exists():
        df = pd.read_csv(CSV_REALES, encoding="utf-8")
        print(f"Reales del CSV: {len(df):,} filas.")
    else:
        df = consultar()
        df.to_csv(CSV_REALES, index=False, encoding="utf-8")
    evidencia = cargar_evidencia(a.sin_consulta and CSV_REALES.exists())
    df, pi = preparar(df)
    fest = festivos(range(pi["Fecha"].min().year, pi["Fecha"].max().year + 2))

    # Los últimos días llegan a medio cargar (el 02/11 a las 06:55 traía hasta las 18:00 y un 25 % menos): se quitan del final los
    # que no llegan al 85 % de la mediana de su mismo día de la semana en las 4 semanas anteriores. Si no, el modelo aprende la caída.
    por_dia = pi.groupby("Fecha")["Llamadas"].sum()
    ultimo_dato = por_dia.index[-1]  # el último día que trae la consulta, antes de quitar los cargados a medias
    descartados = []
    while len(por_dia) > 35:
        ultimo = por_dia.index[-1]
        previos = semanas_previas(por_dia, ultimo, fest)
        if ultimo.date() in fest or not previos or por_dia.iloc[-1] >= 0.85 * float(np.median(previos)):
            break
        descartados.append(ultimo)
        por_dia = por_dia.iloc[:-1]
    if descartados:
        print("Días a medio cargar, fuera del modelo:", ", ".join(d.strftime("%d/%m") for d in descartados))
        pi = pi[~pi["Fecha"].isin(descartados)]
        df = df[~df["Fecha"].isin(descartados)]

    hasta = pi["Fecha"].max()
    # intervalos de la operación: los que tienen volumen en las últimas 8 semanas
    rec = pi[pi["Fecha"] > hasta - pd.Timedelta(weeks=8)]
    vol = rec.groupby("Intervalo")["Llamadas"].sum()
    intervalos = sorted(vol[vol >= MINIMO_LLAMADAS_INTERVALO].index)
    # malla completa (los intervalos sin llamadas cuentan como 0 para el volumen)
    dias = pd.date_range(pi["Fecha"].min(), hasta, freq="D")
    completa = malla(dias, intervalos).merge(pi, on=["Fecha", "Intervalo"], how="left")
    # Huecos (intervalos sin ninguna llamada atendida): si ese día e intervalo hay evidencia de llamadas en otros campos (abandonadas de
    # las mismas colas), se imputan con el promedio de las 4 semanas anteriores; si no hay, no hubo llamadas y valen 0 (limpieza.py).
    if evidencia is not None:
        completa, huecos = limpieza.imputar_huecos_llamadas(completa, evidencia)
        print(f"Huecos del volumen: {huecos['huecos']} intervalos sin llamadas atendidas; {huecos['con_evidencia']} con evidencia de "
              f"llamadas, imputados con el promedio de 4 semanas ({huecos['llamadas_imputadas']} llamadas); {huecos['a_cero']} a 0.")
        if huecos["a_cero_en_horario_nucleo"]:
            print("  A 0 en horario núcleo (10-19 h, lunes a viernes), sin evidencia en las mismas colas:",
                  ", ".join(f"{f} {i}" for f, i in huecos["a_cero_en_horario_nucleo"]))
    completa[["Llamadas", "Suma_AHT", "Suma_TMO"]] = completa[["Llamadas", "Suma_AHT", "Suma_TMO"]].fillna(0)
    con_llamadas = completa["Llamadas"] > 0
    completa.loc[con_llamadas, "AHT"] = completa["Suma_AHT"] / completa["Llamadas"]
    completa.loc[con_llamadas, "TMO"] = completa["Suma_TMO"] / completa["Llamadas"]
    completa[["AHT", "TMO"]] = completa[["AHT", "TMO"]].fillna(0)

    if a.ventana_dias:  # solo la historia reciente; la tendencia empieza al inicio de la ventana
        completa = completa[completa["Fecha"] > hasta - pd.Timedelta(days=a.ventana_dias)].reset_index(drop=True)
        print(f"Entrenando solo con los últimos {a.ventana_dias} días ({completa['Fecha'].min():%d/%m/%Y} a {hasta:%d/%m/%Y}).")

    def var_de(entreno):
        return Variables(intervalos, completa["Fecha"].min(), fest)

    corte = hasta - pd.Timedelta(weeks=SEMANAS_BACKTEST)
    metricas, prueba, preds = backtest(completa, var_de, corte)
    elegido = elegir(metricas, por_error=a.elegir_por_error)
    print(metricas.to_string(index=False))
    print("Elegidos:", {k: NOMBRE_MODELO[v] for k, v in elegido.items()})
    b = bandas(prueba, preds, elegido)

    # proyección con todo
    var = var_de(completa)
    hoy = pd.Timestamp(dt.date.today())
    inicio = max(hoy, hasta + pd.Timedelta(days=1))
    # Si los reales no llegan hasta ayer (p. ej. con --sin-consulta y un CSV de hace días), la proyección empieza hoy igualmente: los días entre el
    # último dato y hoy se quedan sin dato y sin proyección, y la tendencia se alarga sobre ese hueco. Se avisa en pantalla y en el Excel.
    # Un día de retraso es lo normal (a primera hora el día anterior llega a medio cargar), así que se avisa desde dos.
    dias_sin_datos = (hoy - ultimo_dato).days - 1
    aviso_datos = ""
    if dias_sin_datos >= 2:
        aviso_datos = (f"los datos reales llegan hasta el {ultimo_dato:%d/%m/%Y} y faltan {dias_sin_datos} días hasta ayer; la proyección "
                       f"empieza el {inicio:%d/%m/%Y} y esos días se quedan sin dato y sin proyección")
        print(f"\nAVISO: {aviso_datos}.\n  Para actualizar los reales: python codigo/main.py --bigquery\n")
    fut = malla(pd.date_range(inicio, periods=a.dias, freq="D"), intervalos)
    for objetivo in ["Llamadas", "AHT", "TMO"]:
        fut[objetivo] = ajustar(elegido[objetivo], objetivo, completa, var)(fut["Fecha"], fut["Intervalo"])
        por_hora, _ = b[objetivo]
        hora = fut["Intervalo"].str[:2]
        fut[objetivo + "_bajo"] = fut[objetivo] * hora.map(por_hora[0.1]).fillna(por_hora[0.1].median()).to_numpy()
        fut[objetivo + "_alto"] = fut[objetivo] * hora.map(por_hora[0.9]).fillna(por_hora[0.9].median()).to_numpy()

    # diario: AHT y TMO ponderados por las llamadas proyectadas
    fut["pa"], fut["pt"] = fut["AHT"] * fut["Llamadas"], fut["TMO"] * fut["Llamadas"]
    d = fut.groupby("Fecha").agg(Llamadas=("Llamadas", "sum"), pa=("pa", "sum"), pt=("pt", "sum")).reset_index()
    d["AHT"], d["TMO"] = d["pa"] / d["Llamadas"], d["pt"] / d["Llamadas"]
    for objetivo in ["Llamadas", "AHT", "TMO"]:
        lo, hi = b[objetivo][1]
        d[objetivo + "_bajo"], d[objetivo + "_alto"] = d[objetivo] * lo, d[objetivo] * hi
    d["Tipo"] = "Proyección"

    hist = pi[pi["Fecha"] > hasta - pd.Timedelta(days=90)].groupby("Fecha").agg(
        Llamadas=("Llamadas", "sum"), sa=("Suma_AHT", "sum"), st=("Suma_TMO", "sum")).reset_index()
    hist["AHT"], hist["TMO"], hist["Tipo"] = hist["sa"] / hist["Llamadas"], hist["st"] / hist["Llamadas"], "Real"
    diario = pd.concat([hist[["Fecha", "Tipo", "Llamadas", "AHT", "TMO"]],
                        d[["Fecha", "Tipo", "Llamadas", "AHT", "TMO", "Llamadas_bajo", "Llamadas_alto",
                           "AHT_bajo", "AHT_alto", "TMO_bajo", "TMO_alto"]]], ignore_index=True)

    # perfil real del día: las últimas 8 semanas por día de la semana e intervalo
    rec = rec.copy()
    rec["Dia_semana"] = rec["Fecha"].dt.dayofweek
    perfil = rec.groupby(["Dia_semana", "Intervalo"]).agg(
        Llamadas=("Llamadas", "sum"), sa=("Suma_AHT", "sum"), st=("Suma_TMO", "sum"), dias=("Fecha", "nunique")).reset_index()
    semanas = rec.groupby(rec["Fecha"].dt.dayofweek)["Fecha"].nunique()
    perfil["Llamadas_media"] = perfil["Llamadas"] / perfil["Dia_semana"].map(semanas)
    perfil["AHT"], perfil["TMO"] = perfil["sa"] / perfil["Llamadas"], perfil["st"] / perfil["Llamadas"]
    perfil = perfil[perfil["Intervalo"].isin(intervalos)]

    tip, met_tip, clases = tipologias(df, corte, hasta, fut[["Fecha", "Intervalo", "Llamadas"]], fest)
    principal = tip.loc[tip.groupby(["Fecha", "Intervalo"])["Proporcion"].idxmax(), ["Fecha", "Intervalo", "Tipologia", "Proporcion"]]
    fut = fut.merge(principal.rename(columns={"Tipologia": "Tipologia_principal", "Proporcion": "Proporcion_principal"}),
                    on=["Fecha", "Intervalo"], how="left")

    # ---------------- Excel
    def txt(s):
        return s.dt.strftime("%Y-%m-%d")

    resumen = pd.DataFrame([
        ("Generado", dt.datetime.now().strftime("%Y-%m-%d %H:%M")),
        ("Datos reales desde", txt(pd.Series([pi["Fecha"].min()]))[0]),
        ("Datos reales hasta", txt(pd.Series([hasta]))[0]),
        ("Proyección desde", txt(pd.Series([fut["Fecha"].min()]))[0]),
        ("Proyección hasta", txt(pd.Series([fut["Fecha"].max()]))[0]),
        ("Intervalos", f"{len(intervalos)} de 15 min, {intervalos[0]} a {intervalos[-1]} (hora de España)"),
        ("Backtest", f"últimas {SEMANAS_BACKTEST} semanas apartadas"),
        ("Días descartados", ", ".join(d.strftime("%Y-%m-%d") for d in descartados) + " (cargados a medias)" if descartados else "ninguno"),
        ("Datos desactualizados", aviso_datos if aviso_datos else "no"),
        ("Modelo llamadas", NOMBRE_MODELO[elegido["Llamadas"]]),
        ("Modelo AHT", NOMBRE_MODELO[elegido["AHT"]]),
        ("Modelo TMO", NOMBRE_MODELO[elegido["TMO"]]),
        ("Modelo tipologías", "Regresión logística multinomial"),
        ("AHT", "espera + conversación + postllamada (sin timbre), segundos"),
        ("TMO", "timbre + espera + conversación + postllamada, segundos"),
        ("Fuente", "mm-datamart-kd.ATC.genesys_cloud_agent_kpi (Motivo 2 de Insights-YGMM), entrantes atendidas de las 8 colas de Atención"),
    ], columns=["Clave", "Valor"])

    diario_x = diario.copy()
    diario_x["Fecha"] = txt(diario_x["Fecha"])
    fut_x = fut.drop(columns=["pa", "pt"]).copy()
    fut_x["Fecha"] = txt(fut_x["Fecha"])
    tip_x = tip.copy()
    tip_x["Fecha"] = txt(tip_x["Fecha"])
    perfil_x = perfil[["Dia_semana", "Intervalo", "Llamadas_media", "AHT", "TMO"]].copy()
    perfil_x["Dia_semana"] = perfil_x["Dia_semana"] + 1  # 1 = lunes
    modelos = pd.concat([metricas, met_tip], ignore_index=True)
    modelos["Elegido"] = [
        "sí" if (r["Indicador"] in elegido and r["Modelo"] == NOMBRE_MODELO[elegido[r["Indicador"]]])
        or r["Modelo"] == "Regresión logística multinomial" else "" for _, r in modelos.iterrows()]

    salida = Path(a.salida)
    temporal = salida.with_suffix(".tmp.xlsx")
    with pd.ExcelWriter(temporal, engine="openpyxl") as w:
        resumen.to_excel(w, sheet_name="Resumen", index=False)
        diario_x.round(2).to_excel(w, sheet_name="Diario", index=False)
        fut_x.round(4).to_excel(w, sheet_name="Intervalos", index=False)
        tip_x.round(4).to_excel(w, sheet_name="Tipologias", index=False)
        perfil_x.round(2).to_excel(w, sheet_name="Perfil", index=False)
        modelos.to_excel(w, sheet_name="Modelos", index=False)
    temporal.replace(salida)  # la web nunca lee un Excel a medias
    print(f"Excel: {salida}")
    print(d[["Fecha", "Llamadas", "AHT", "TMO"]].round(1).to_string(index=False))


if __name__ == "__main__":
    sys.exit(main())
