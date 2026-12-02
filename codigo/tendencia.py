"""
Tendencia, estacionalidad semanal y cambio de hora del universo de la proyección (entrantes atendidas de las 8 colas de Atención).

  TENDENCIA: descompone la serie diaria de llamadas y de AHT con STL (tendencia + efecto del día de la semana + resto, con ajuste
  robusto a atípicos). Mide el nivel mes a mes, la pendiente reciente, el cambio de nivel más probable, el efecto de los festivos
  y si las llamadas por intervalo se dispersan más de lo que supone un modelo de Poisson.
  CAMBIO DE HORA: `start_time` va en UTC y se pasa a hora de España. Si esa conversión es correcta, en los días de cambio de hora
  (29/03 y 25/10 de 2026) el perfil horario en UTC se desplaza una hora y el de España no.

Lee el CSV de reales de la proyección (ya sin duplicados exactos) y, para el cambio de hora, consulta BigQuery por el DSN BQCOL.

Uso (desde C:\\Prediccion):
  python tendencia.py            imprime los resultados y guarda las gráficas en resultados/tendencia/
"""
import re
import warnings
from pathlib import Path

import holidays
import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import matplotlib.ticker as mt
import numpy as np
import pandas as pd
from statsmodels.tsa.seasonal import STL

import limpieza

warnings.filterwarnings("ignore")

RAIZ = Path(__file__).resolve().parents[1]  # carpeta del proyecto (el código vive en codigo/)
CSV = RAIZ / "App_Data" / "proyecciones" / "reales_atencion_15min.csv"
TABLA = "`mm-datamart-kd.ATC.genesys_cloud_agent_kpi`"
DUPLICADOS = ["2026-06-28", "2026-07-04"]  # días cargados dos veces: se excluyen del ajuste (la limpieza solo quita los idénticos)
CAMBIOS_DE_HORA = {"marzo": "2026-03-29", "octubre": "2026-10-25"}  # último domingo de marzo y de octubre
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]

AZUL, NARANJA, ROJO, GRIS, TINTA2 = "#2a78d6", "#eb6834", "#e34948", "#898781", "#52514e"
AZUL_CLARO, REJA, EJE = "#9ec5f4", "#e1e0d9", "#c3c2b7"
ESTILO = {"font.family": ["Segoe UI", "DejaVu Sans"], "font.size": 9, "axes.edgecolor": EJE, "axes.spines.top": False,
          "axes.spines.right": False, "axes.labelcolor": TINTA2, "xtick.color": TINTA2, "ytick.color": TINTA2,
          "grid.color": REJA, "grid.linewidth": 0.7, "legend.frameon": False, "figure.facecolor": "white", "axes.facecolor": "white"}


def es(x, dec=0) -> str:
    return f"{float(x):,.{dec}f}".replace(",", "§").replace(".", ",").replace("§", ".")


# ---------------------------------------------------------------- serie diaria

def serie_diaria() -> tuple[pd.DataFrame, list]:
    """Llamadas y AHT por día. Marca como excluidos los días duplicados y los últimos días cargados a medias (< 85 % de lo habitual)."""
    df = pd.read_csv(CSV, encoding="utf-8")
    df["Fecha"] = pd.to_datetime(df["Fecha"])
    d = df.groupby("Fecha")[["Llamadas", "Suma_AHT"]].sum()
    d["AHT"] = d["Suma_AHT"] / d["Llamadas"]
    fest = holidays.Spain(years=range(d.index.min().year, d.index.max().year + 2))
    descartados = []
    while len(d) > 35:  # como el script de proyección: se quita del final lo que llega a medias
        ultimo = d.index[-1]
        previos = [d["Llamadas"].get(ultimo - pd.Timedelta(weeks=k)) for k in range(1, 5)]
        previos = [p for p in previos if p is not None]
        if ultimo.date() in fest or not previos or d["Llamadas"].iloc[-1] >= 0.85 * float(np.median(previos)):
            break
        descartados.append(ultimo)
        d = d.iloc[:-1]
    d = d.asfreq("D")
    d["excluido"] = d["Llamadas"].isna()
    d.loc[pd.to_datetime(DUPLICADOS), "excluido"] = True
    d["festivo"] = [x.date() in fest for x in d.index]
    return d, descartados


def descomponer(y: pd.Series, excluido: pd.Series, logaritmo: bool) -> pd.DataFrame:
    """STL robusto con periodo 7. Los días excluidos se interpolan para el ajuste y se marcan en el resultado."""
    s = y.where(~excluido).interpolate(limit_direction="both")
    base = np.log(s) if logaritmo else s
    # tendencia con ventana de ~2 meses: con la de por defecto (15 días) la «tendencia» sigue las oscilaciones de cada mes
    r = STL(base, period=7, seasonal=13, trend=61, robust=True).fit()
    out = pd.DataFrame({"valor": y, "tendencia": r.trend, "semanal": r.seasonal, "resto": r.resid, "excluido": excluido})
    if logaritmo:
        out["tendencia"], out["semanal"], out["resto"] = np.exp(out["tendencia"]), np.exp(out["semanal"]), np.exp(out["resto"])
    return out


def cambio_de_nivel(d: pd.DataFrame) -> dict:
    """Un solo cambio de nivel, el más probable (CUSUM sobre la serie sin efecto semanal). Es indicativo, no una prueba."""
    s = np.log(d["valor"].where(~d["excluido"]).interpolate(limit_direction="both")) - np.log(d["semanal"])
    n, mejor = len(s), (0, None)
    for k in range(30, n - 30):
        m1, m2 = s.iloc[:k].mean(), s.iloc[k:].mean()
        est = abs(m1 - m2) * np.sqrt(k * (n - k) / n)
        if est > mejor[0]:
            mejor = (est, k)
    k = mejor[1]
    a, b = float(np.exp(s.iloc[:k].mean())), float(np.exp(s.iloc[k:].mean()))
    return {"fecha": s.index[k], "antes": a, "despues": b, "cambio_pct": 100 * (b / a - 1)}


def sobredispersion(semanas: int = 12) -> dict:
    """Varianza / media de las llamadas por intervalo (mismo día de la semana e intervalo). Poisson = 1."""
    df = pd.read_csv(CSV, encoding="utf-8")
    df["Fecha"] = pd.to_datetime(df["Fecha"])
    pi = df.groupby(["Fecha", "Intervalo"], as_index=False)["Llamadas"].sum()
    d, _ = serie_diaria()
    validos = d.index[~d["excluido"] & ~d["festivo"]]
    pi = pi[pi["Fecha"].isin(validos)]
    hasta = pi["Fecha"].max()
    pi = pi[pi["Fecha"] > hasta - pd.Timedelta(weeks=semanas)]
    pi["dow"] = pi["Fecha"].dt.dayofweek
    g = pi.groupby(["dow", "Intervalo"])["Llamadas"].agg(["mean", "var", "count"]).dropna()
    g = g[(g["count"] >= 6) & (g["mean"] >= 10)]  # intervalos con volumen suficiente para hablar de varianza
    return {"indice": float(g["var"].sum() / g["mean"].sum()), "mediana": float((g["var"] / g["mean"]).median()), "grupos": len(g)}


def tendencia() -> dict:
    d, descartados = serie_diaria()
    ll = descomponer(d["Llamadas"], d["excluido"], logaritmo=True)
    ah = descomponer(d["AHT"], d["excluido"], logaritmo=False)
    # nivel por mes: media de la tendencia (sin efecto semanal)
    m = pd.DataFrame({"llamadas": ll["tendencia"], "aht": ah["tendencia"]}).groupby(ll.index.to_period("M")).mean()
    m["llamadas_cambio_pct"] = 100 * m["llamadas"].pct_change()
    m["aht_cambio_pct"] = 100 * m["aht"].pct_change()
    # efecto semanal (índice 1 = día medio)
    sem = ll["semanal"].groupby(ll.index.dayofweek).mean()
    sem = sem / sem.mean()  # 1 = el día medio de la semana
    sem_aht = ah["semanal"].groupby(ah.index.dayofweek).mean()
    # pendiente de los últimos 90 días, en % cada 30 días
    ult = ll["tendencia"].iloc[-90:]
    p_ll = float(np.polyfit(np.arange(len(ult)), np.log(ult.values), 1)[0] * 30 * 100)
    ult_a = ah["tendencia"].iloc[-90:]
    p_ah = float(np.polyfit(np.arange(len(ult_a)), ult_a.values, 1)[0] * 30 / ult_a.mean() * 100)
    # festivos: cociente entre lo real y lo que esperaba el modelo sin festivo
    f = ll[d["festivo"] & ~d["excluido"]]
    fest = pd.DataFrame({"dia": f.index, "efecto": f["resto"].values}).assign(nombre=[holidays.Spain(years=x.year).get(x.date()) for x in f.index])
    return {"llamadas": ll, "aht": ah, "mensual": m, "semanal": sem, "semanal_aht": sem_aht,
            "pendiente_llamadas_30d": p_ll, "pendiente_aht_30d": p_ah, "cambio_llamadas": cambio_de_nivel(ll),
            "cambio_aht": cambio_de_nivel(ah.assign(semanal=1.0)) if False else None,
            "festivos": fest, "descartados": descartados, "dispersion": sobredispersion()}


# ---------------------------------------------------------------- cambio de hora

def cambio_de_hora(con) -> dict:
    """Perfil horario (UTC y hora de España) de los días laborables de las dos semanas anteriores y posteriores a cada cambio de hora."""
    U = limpieza.filtro_universo()
    rangos = " OR ".join(f"(day BETWEEN DATE '{pd.Timestamp(f) - pd.Timedelta(days=15):%Y-%m-%d}' AND DATE '{pd.Timestamp(f) + pd.Timedelta(days=15):%Y-%m-%d}')"
                         for f in CAMBIOS_DE_HORA.values())
    sql = f"""
        SELECT day AS dia, EXTRACT(HOUR FROM start_time) AS hora_utc,
               EXTRACT(HOUR FROM DATETIME(start_time, 'Europe/Madrid')) AS hora_es, COUNT(*) AS n
        FROM {TABLA} WHERE {U} AND ({rangos}) GROUP BY 1, 2, 3"""
    cur = con.cursor()
    cur.execute(sql)
    df = pd.DataFrame([list(r) for r in cur.fetchall()], columns=[c[0] for c in cur.description])
    for c in ("hora_utc", "hora_es", "n"):
        df[c] = pd.to_numeric(df[c])
    df["dia"] = pd.to_datetime(df["dia"])
    fest = holidays.Spain(years=[2026])
    laborable = df["dia"].dt.dayofweek < 5
    df = df[laborable & ~df["dia"].dt.date.isin(fest)]

    def indicadores(perfil: pd.Series) -> dict:
        p = perfil.sort_index()
        acum = p.cumsum() / p.sum()
        return {"apertura": int(acum[acum >= 0.05].index[0]), "pico": int(p.idxmax()), "cierre": int(acum[acum >= 0.95].index[0])}

    res = {}
    for nombre, f in CAMBIOS_DE_HORA.items():
        f = pd.Timestamp(f)
        antes = df[(df["dia"] >= f - pd.Timedelta(days=14)) & (df["dia"] < f)]
        despues = df[(df["dia"] > f) & (df["dia"] <= f + pd.Timedelta(days=14))]
        r = {"fecha": f, "dias_antes": antes["dia"].nunique(), "dias_despues": despues["dia"].nunique()}
        for zona, col in (("utc", "hora_utc"), ("es", "hora_es")):
            pa, pd_ = antes.groupby(col)["n"].sum(), despues.groupby(col)["n"].sum()
            r[zona] = {"antes": 100 * pa / pa.sum(), "despues": 100 * pd_ / pd_.sum(),
                       "ind_antes": indicadores(pa), "ind_despues": indicadores(pd_)}
        res[nombre] = r
    return res


# ---------------------------------------------------------------- gráficas

def g_tendencia(t: dict, carpeta: Path, nombre: str = "tendencia.png") -> str:
    with plt.rc_context(ESTILO):
        fig, (a1, a2) = plt.subplots(2, 1, figsize=(7.0, 4.9), sharex=True)
        for ax, key, etiqueta in ((a1, "llamadas", "Llamadas por día"), (a2, "aht", "AHT (s)")):
            d = t[key]
            ax.plot(d.index, d["valor"].where(~d["excluido"]), color=AZUL_CLARO, lw=0.9, label="Diario")
            ax.plot(d.index, d["tendencia"], color=AZUL, lw=2.2, label="Tendencia")
            ax.yaxis.set_major_formatter(mt.FuncFormatter(lambda v, _: es(v)))
            ax.set_ylabel(etiqueta)
            ax.grid(axis="y")
            ax.set_axisbelow(True)
        c = t["cambio_llamadas"]
        a1.axvline(c["fecha"], color=NARANJA, lw=1.2, ls="--")
        a1.annotate(f"Cambio de nivel probable\n{c['fecha']:%d/%m}: de {es(c['antes'])} a {es(c['despues'])} al día ({es(c['cambio_pct'], 1)} %)",
                    xy=(c["fecha"], a1.get_ylim()[1]), xytext=(8, -10), textcoords="offset points", fontsize=8, color=NARANJA, va="top")
        a1.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2, fontsize=8)
        a2.xaxis.set_major_locator(mdates.MonthLocator())
        a2.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
        fig.tight_layout(h_pad=0.8)
        ruta = carpeta / nombre
        fig.savefig(ruta, dpi=200, bbox_inches="tight", pad_inches=0.08)
        plt.close(fig)
    return str(ruta)


def g_semanal(t: dict, carpeta: Path, nombre: str = "efecto_semanal.png") -> str:
    with plt.rc_context(ESTILO):
        fig, (a1, a2) = plt.subplots(1, 2, figsize=(7.0, 2.6))
        s = t["semanal"]
        a1.bar([DIAS[i][:3].capitalize() for i in s.index], s.values, color=[AZUL if i < 5 else NARANJA for i in s.index], width=0.65)
        for i, v in enumerate(s.values):
            a1.text(i, v + 0.02, es(v, 2), ha="center", fontsize=7.5, color=TINTA2)
        a1.axhline(1, color=GRIS, lw=0.8)
        a1.set_title("Llamadas: índice del día de la semana", fontsize=9, loc="left")
        a1.set_yticks([])
        a1.spines["left"].set_visible(False)
        f = t["festivos"].sort_values("efecto")
        a2.barh([f"{r.dia:%d/%m} {str(r.nombre)[:28]}" for r in f.itertuples()], 100 * (f["efecto"] - 1), color=NARANJA, height=0.6)
        a2.axvline(0, color=GRIS, lw=0.8)
        a2.set_title("Festivos: % frente a lo esperado", fontsize=9, loc="left")
        a2.tick_params(axis="y", labelsize=6.5)
        fig.tight_layout(w_pad=1.5)
        ruta = carpeta / nombre
        fig.savefig(ruta, dpi=200, bbox_inches="tight", pad_inches=0.08)
        plt.close(fig)
    return str(ruta)


def g_cambio_hora(h: dict, carpeta: Path, nombre: str = "cambio_de_hora.png") -> str:
    with plt.rc_context(ESTILO):
        fig, ejes = plt.subplots(2, 2, figsize=(7.0, 4.4), sharey=True)
        for fila, (nombre_c, r) in zip(ejes, h.items()):
            for ax, zona, titulo in ((fila[0], "utc", "Hora UTC (tal como viene)"), (fila[1], "es", "Hora de España (convertida)")):
                z = r[zona]
                ax.plot(z["antes"].index, z["antes"].values, color=AZUL, lw=1.8, marker="o", ms=3, label="2 semanas antes")
                ax.plot(z["despues"].index, z["despues"].values, color=NARANJA, lw=1.8, marker="o", ms=3, label="2 semanas después")
                ax.set_title(f"{nombre_c.capitalize()} ({r['fecha']:%d/%m}) · {titulo}", fontsize=8.5, loc="left")
                ax.set_xticks(range(0, 24, 2))
                ax.grid(axis="y")
                ax.set_axisbelow(True)
        for ax in ejes[:, 0]:
            ax.set_ylabel("% de las llamadas del día")
        for ax in ejes[1]:
            ax.set_xlabel("Hora")
        h_, l_ = ejes[0, 0].get_legend_handles_labels()
        fig.legend(h_, l_, loc="lower center", ncol=2, fontsize=8, bbox_to_anchor=(0.5, -0.03))
        fig.tight_layout(h_pad=1.0, w_pad=1.0, rect=(0, 0.04, 1, 1))
        ruta = carpeta / nombre
        fig.savefig(ruta, dpi=200, bbox_inches="tight", pad_inches=0.08)
        plt.close(fig)
    return str(ruta)


# ---------------------------------------------------------------- texto para pantalla

def resumen_texto(t: dict, h: dict | None) -> list[str]:
    L = []
    c, m = t["cambio_llamadas"], t["mensual"]
    L.append(f"Serie: {t['llamadas'].index.min():%d/%m/%Y} a {t['llamadas'].index.max():%d/%m/%Y}; {int(t['llamadas']['excluido'].sum())} días excluidos del ajuste "
             f"({', '.join(DUPLICADOS)} por duplicados" + (f"; {', '.join(f'{x:%d/%m}' for x in t['descartados'])} a medias" if t["descartados"] else "") + ").")
    L.append("\nNivel mensual (tendencia sin efecto semanal):")
    L.append(f"  {'Mes':<9}{'Llamadas/día':>14}{'Cambio':>9}{'AHT (s)':>10}{'Cambio':>9}")
    for p, r in m.iterrows():
        cl = "" if pd.isna(r["llamadas_cambio_pct"]) else f"{es(r['llamadas_cambio_pct'], 1)} %"
        ca = "" if pd.isna(r["aht_cambio_pct"]) else f"{es(r['aht_cambio_pct'], 1)} %"
        L.append(f"  {str(p):<9}{es(r['llamadas']):>14}{cl:>9}{es(r['aht'], 1):>10}{ca:>9}")
    L.append(f"\nPendiente de los últimos 90 días: llamadas {es(t['pendiente_llamadas_30d'], 1)} % cada 30 días; AHT {es(t['pendiente_aht_30d'], 1)} % cada 30 días.")
    L.append(f"Cambio de nivel más probable en las llamadas: {c['fecha']:%d/%m/%Y}, de {es(c['antes'])} a {es(c['despues'])} al día ({es(c['cambio_pct'], 1)} %). Es indicativo.")
    L.append("\nEfecto del día de la semana (llamadas, 1 = día medio): " + ", ".join(f"{DIAS[i][:3]} {es(v, 2)}" for i, v in t["semanal"].items()))
    f = t["festivos"]
    L.append(f"Festivos nacionales ({len(f)}): las llamadas quedan de media un {es(100 * (1 - f['efecto'].mean()), 1)} % por debajo de lo esperado.")
    dsp = t["dispersion"]
    L.append(f"Dispersión de las llamadas por intervalo: varianza/media = {es(dsp['indice'], 2)} (mediana {es(dsp['mediana'], 2)}; {dsp['grupos']} grupos). Poisson supone 1.")
    if h:
        L.append("\nCAMBIO DE HORA (días laborables, 2 semanas antes y después; hora de apertura / pico / cierre):")
        for nombre, r in h.items():
            ua, ud, ea, ed = r["utc"]["ind_antes"], r["utc"]["ind_despues"], r["es"]["ind_antes"], r["es"]["ind_despues"]
            L.append(f"  {nombre.capitalize()} ({r['fecha']:%d/%m}): UTC {ua['apertura']}/{ua['pico']}/{ua['cierre']} -> {ud['apertura']}/{ud['pico']}/{ud['cierre']};"
                     f" España {ea['apertura']}/{ea['pico']}/{ea['cierre']} -> {ed['apertura']}/{ed['pico']}/{ed['cierre']}")
    return L


def analizar(con=None, carpeta: Path | None = None) -> dict:
    carpeta = carpeta or RAIZ / "resultados" / "tendencia"
    carpeta.mkdir(exist_ok=True)
    t = tendencia()
    h = cambio_de_hora(con) if con is not None else None
    t["horas"] = h
    t["graficas"] = {"tendencia": g_tendencia(t, carpeta), "semanal": g_semanal(t, carpeta)}
    if h:
        t["graficas"]["cambio_hora"] = g_cambio_hora(h, carpeta)
    return t


if __name__ == "__main__":
    import eda
    con = eda.conectar()
    r = analizar(con)
    con.close()
    print("\n".join(resumen_texto(r, r["horas"])))
    print("\nGráficas:", ", ".join(Path(p).name for p in r["graficas"].values()))
