"""
Prueba cómo tratar los festivos en la proyección de llamadas, AHT y TMO. Los festivos entre semana de España hunden las llamadas (un 60 % a 80 %) y el
modelo actual, que solo tiene una marca "festivo" y un peso que olvida lo antiguo, no llega a captarlo (el 12/10 proyectó 2.538 llamadas y fueron 1.498).

Variantes (cada una con regresión lineal/Poisson y gradient boosting; la media estacional tiene las suyas):
  base          lo que hace hoy proyectar_atencion.py
  dom_marca     en un festivo, el día de la semana pasa a ser domingo (su perfil horario es el de un domingo) y se mantiene la marca de festivo
  dom_marca_pf  lo anterior + los festivos no pierden peso por antigüedad (son pocos y cada uno enseña mucho)
  dom_solo_pf   el festivo se trata exactamente como un domingo (sin marca) y sin perder peso
  media: base  /  dom  (en un festivo usa la media de los domingos; los festivos no entran en la media de los demás días)

Uso (desde C:\\Prediccion):   python codigo/probar_festivos.py     (guarda resultados/comparacion/festivos_errores.pkl)
Después:                      python codigo/analizar_festivos.py
"""
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import PoissonRegressor, Ridge

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "codigo"))
sys.path.insert(0, str(RAIZ / "Herramientas" / "proyecciones"))
import proyectar_atencion as pa  # noqa: E402
from evaluar_reglas_modelo import preparar_datos  # noqa: E402

CARPETA = RAIZ / "resultados" / "comparacion"
OBJ = ["Llamadas", "AHT", "TMO"]
VARIANTES = {"base": (False, True, False), "dom_marca": (True, True, False), "dom_marca_pf": (True, True, True), "dom_solo_pf": (True, False, True)}
# (domingo en festivos, mantener la marca de festivo, festivos sin perder peso)


class VarF(pa.Variables):
    def __init__(self, intervalos, origen, festivos_, domingo, marca):
        super().__init__(intervalos, origen, festivos_)
        self.domingo, self.marca = domingo, marca

    def _esf(self, fechas):
        return fechas.dt.date.map(lambda d: d in self.festivos).to_numpy()

    def _dow(self, fechas):
        dow = fechas.dt.dayofweek.to_numpy().copy()
        if self.domingo:
            dow[self._esf(fechas)] = 6
        return dow

    def lineal(self, fechas, intervalos):
        n = len(fechas)
        dow = self._dow(fechas)
        slot = intervalos.map({s: k for k, s in enumerate(self.intervalos)}).fillna(-1).astype(int).to_numpy()
        hora = intervalos.str[:2].map({h: k for k, h in enumerate(self.horas)}).fillna(-1).astype(int).to_numpy()
        fest = self._esf(fechas).astype(float) if self.marca else np.zeros(n)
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

    def arbol(self, fechas, intervalos):
        slot = intervalos.map({s: k for k, s in enumerate(self.intervalos)}).fillna(-1).astype(int).to_numpy()
        fest = self._esf(fechas).astype(float) if self.marca else np.zeros(len(fechas))
        return np.column_stack([self._dow(fechas), slot, fest, (fechas - self.origen).dt.days.to_numpy(), fechas.dt.day.to_numpy()])


def ajustar(nombre, objetivo, entreno, var, peso_festivo):
    hasta = entreno["Fecha"].max()
    w = pa.pesos_recencia(entreno["Fecha"], hasta)
    if peso_festivo:
        w = np.where(entreno["Fecha"].dt.date.map(lambda d: d in var.festivos).to_numpy(), 1.0, w)
    if objetivo != "Llamadas":
        w = w * entreno["Llamadas"].to_numpy()
    y = entreno[objetivo].to_numpy(dtype=float)
    if nombre == "lineal":
        X = var.lineal(entreno["Fecha"], entreno["Intervalo"])
        m = (PoissonRegressor(alpha=1e-3, max_iter=2000) if objetivo == "Llamadas" else Ridge(alpha=1.0)).fit(X, y, sample_weight=w)
        return lambda f, i: np.maximum(m.predict(var.lineal(f, i)), 0)
    X = var.arbol(entreno["Fecha"], entreno["Intervalo"])
    m = HistGradientBoostingRegressor(loss="poisson" if objetivo == "Llamadas" else "squared_error", max_iter=400, learning_rate=0.05, max_leaf_nodes=31,
                                      categorical_features=[0, 1], random_state=7).fit(X, y, sample_weight=w)
    return lambda f, i: np.maximum(m.predict(var.arbol(f, i)), 0)


def media(objetivo, entreno, fest, domingo):
    """Media estacional de las 4 últimas semanas. Con domingo=True, un festivo usa la media de los domingos y los festivos no cuentan en la de los demás días."""
    hasta = entreno["Fecha"].max()
    ult = entreno[entreno["Fecha"] > hasta - pd.Timedelta(days=28)].copy()
    esf = ult["Fecha"].dt.date.map(lambda d: d in fest).to_numpy()
    if domingo:
        ult = ult[~esf]
    ult["dow"] = ult["Fecha"].dt.dayofweek
    if objetivo == "Llamadas":
        tabla = ult.groupby(["dow", "Intervalo"])["Llamadas"].mean()
    else:
        g = ult.groupby(["dow", "Intervalo"])[["Suma_" + objetivo, "Llamadas"]].sum()
        tabla = (g["Suma_" + objetivo] / g["Llamadas"].where(g["Llamadas"] > 0)).dropna()  # sin llamadas: el respaldo (como proyectar_atencion.py)
    respaldo = ult["Llamadas"].mean() if objetivo == "Llamadas" else ult["Suma_" + objetivo].sum() / ult["Llamadas"].sum()

    def predecir(f, i):
        dow = f.dt.dayofweek.to_numpy().copy()
        if domingo:
            dow[f.dt.date.map(lambda d: d in fest).to_numpy()] = 6
        return np.array([tabla.get((a, b), 0.0 if objetivo == "Llamadas" else respaldo) for a, b in zip(dow, i)], dtype=float)
    return predecir


def por_dia(prueba, p, obj, modelo, variante, origen):
    r = prueba[obj].to_numpy(dtype=float)
    w = np.ones(len(prueba)) if obj == "Llamadas" else prueba["Llamadas"].to_numpy(dtype=float)
    t = pd.DataFrame({"Fecha": prueba["Fecha"].to_numpy(), "num": np.abs(p - r) * w, "den": r * w, "p": p * w, "r": r * w})
    g = t.groupby("Fecha")[["num", "den", "p", "r"]].sum().reset_index()
    g["origen"], g["obj"], g["modelo"], g["variante"] = origen, obj, modelo, variante
    return g


def main():
    t0 = time.time()
    completa, real, intervalos, fest, ultimo = preparar_datos()
    cache = CARPETA / "festivos_errores.pkl"
    hechos = pd.read_pickle(cache) if cache.exists() else pd.DataFrame()
    origenes = [pd.Timestamp("2026-03-01") + pd.Timedelta(weeks=k) for k in range(40)]
    origenes = [o for o in origenes if o + pd.Timedelta(days=14) <= ultimo]
    ya = set(hechos["origen"].unique()) if len(hechos) else set()
    for o in origenes:
        if o in ya:
            continue
        t = time.time()
        entreno = completa[completa["Fecha"] <= o]
        prueba = real[(real["Fecha"] > o) & (real["Fecha"] <= min(o + pd.Timedelta(days=14), ultimo))]
        filas = []
        for obj in OBJ:
            for vn, (dom, marca, pf) in VARIANTES.items():
                var = VarF(intervalos, completa["Fecha"].min(), fest, dom, marca)
                for modelo in ("lineal", "gradient boosting"):
                    p = ajustar(modelo, obj, entreno, var, pf)(prueba["Fecha"], prueba["Intervalo"])
                    filas.append(por_dia(prueba, p, obj, modelo, vn, o))
            for vn, dom in (("base", False), ("dom", True)):
                filas.append(por_dia(prueba, media(obj, entreno, fest, dom)(prueba["Fecha"], prueba["Intervalo"]), obj, "media estacional", vn, o))
        hechos = pd.concat([hechos, pd.concat(filas)], ignore_index=True)
        hechos.to_pickle(cache)
        print(f"  origen {o:%d/%m}: {time.time() - t:.0f} s (total {time.time() - t0:.0f} s)", flush=True)
    print("Listo.")


if __name__ == "__main__":
    main()
