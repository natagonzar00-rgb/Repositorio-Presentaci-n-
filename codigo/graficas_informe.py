"""
Gráficas del informe académico, todas con el mismo estilo y rehechas desde los resultados guardados (Excel y cachés): no entrena nada ni consulta BigQuery.

Qué se corrigió respecto a las gráficas que dejan los scripts de cada análisis:
  - Las barras de AUC empezaban en 0,52 (el eje recortado hace que la media parezca casi cero): ahora son puntos con su intervalo de confianza.
  - Calibración con los ejes de 0 a 1 cuando los datos llegan a 0,3: ahora los ejes se ajustan a los datos.
  - Nombres de variables internos (l_conversacion, horas_desde_prev…): ahora en español.
  - Fechas del eje que se pisaban, etiquetas cortadas (gráfica por agente) y rótulos tapados por las líneas.
  - Coma decimal y colores fijos por modelo en todas las figuras (gris = referencia, azul = lineal / logística, naranja = gradient boosting,
    verde = XGBoost, lila = red neuronal).

Uso (desde C:\\Prediccion):   python codigo/graficas_informe.py
Salida: informe/graficas_academico/*.png
"""
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Patch, Rectangle  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
SALIDA = RAIZ / "informe" / "graficas_academico"
R_REL = RAIZ / "resultados" / "rellamada" / "rellamada_resultados.xlsx"
R_INS = RAIZ / "resultados" / "rellamada" / "rellamada_insights.xlsx"
R_ATN = RAIZ / "resultados" / "modelos_atencion" / "modelos_atencion.xlsx"
R_NS = RAIZ / "resultados" / "nosolucion" / "nosolucion_resultados.xlsx"
R_NSX = RAIZ / "resultados" / "nosolucion" / "nosolucion_extra.xlsx"
TEND = RAIZ / "resultados" / "tendencia"

AZUL, NARANJA, AQUA, GRIS, LILA = "#2a78d6", "#eb6834", "#1baf7a", "#8a8f98", "#7a5fc4"
TINTA, TINTA2 = "#1c1d20", "#5b6068"
MEDIA, MEDIA_ATN = "Media últimas 4 semanas (referencia)", "Media estacional (4 semanas)"
COLOR = {MEDIA: GRIS, MEDIA_ATN: GRIS, "Regresión lineal (Ridge)": AZUL, "Regresión logística": AZUL, "Gradient boosting": NARANJA,
         "XGBoost": AQUA, "Red neuronal (MLP)": LILA}
CORTO = {MEDIA: "Media 4 semanas", MEDIA_ATN: "Media 4 semanas", "Regresión lineal (Ridge)": "Lineal (Ridge / Poisson)"}

VARIABLES = {
    "l_conversacion": "Duración de la conversación", "cola": "Cola", "disconnect_type": "Quién cuelga", "horas_desde_prev": "Horas desde la llamada anterior",
    "transfer_kpi": "Transferencia", "segment_ds": "Segmento del cliente", "dow": "Día de la semana", "prev_7d": "Llamadas previas (7 días)",
    "prev_30d": "Llamadas previas (30 días)", "prev_90d": "Llamadas previas (90 días)", "misma_cola_prev": "Misma cola que la anterior",
    "sal_7d": "Llamadas salientes (7 días)", "sal_30d": "Llamadas salientes (30 días)", "sal_1d": "Llamadas salientes (1 día)",
    "cli_tasa24": "Tasa de rellamada del cliente (24 h)", "cli_tasa72": "Tasa de rellamada del cliente (72 h)", "billing_type_ds": "Tipo de facturación",
    "hora": "Hora", "mes": "Mes", "festivo": "Festivo", "l_espera": "Tiempo de espera", "l_postllamada": "Tiempo de postllamada",
    "l_timbre": "Tiempo de timbre", "ag_tasa24": "Tasa de rellamada del agente (24 h)", "ag_tasa72": "Tasa de rellamada del agente (72 h)",
    "ag_tasa_ns": "Tasa de no solución del agente", "ag_n": "Llamadas del agente", "ab_7d": "Abandonos del cliente (7 días)",
}


# ---------------------------------------------------------------- utilidades
def es(x, dec=2):
    s = f"{x:,.{dec}f}"
    return s.replace(",", "#").replace(".", ",").replace("#", ".")


def formato(dec):
    return FuncFormatter(lambda v, _: es(v, dec))


def estilo():
    plt.rcParams.update({"font.family": ["Segoe UI", "DejaVu Sans"], "font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.edgecolor": "#b9b7ae", "axes.labelcolor": TINTA2, "xtick.color": TINTA2, "ytick.color": TINTA2,
                         "axes.grid": True, "grid.color": "#e6e4de", "grid.linewidth": .7, "axes.axisbelow": True, "axes.titlesize": 10.5,
                         "axes.titleweight": "bold", "axes.titlecolor": TINTA, "figure.dpi": 100, "savefig.dpi": 170})


def guardar(fig, nombre):
    SALIDA.mkdir(parents=True, exist_ok=True)
    ruta = SALIDA / nombre
    fig.savefig(ruta, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return ruta


def leer(ruta, hoja):
    return pd.read_excel(ruta, sheet_name=hoja)


def puntos_ic(ax, etiquetas, valores, lo, hi, colores, dec=2, sufijo="", margen=.012, cero=False):
    """Un punto por modelo con su intervalo de confianza. De arriba abajo, en el orden recibido."""
    for k, (v, a, b, c) in enumerate(zip(valores, lo, hi, colores)):
        ax.errorbar(v, k, xerr=[[v - a], [b - v]], fmt="o", ms=7, color=c, capsize=4, lw=2, zorder=3)
        ax.text(b, k, "  " + es(v, dec) + sufijo, va="center", fontsize=9, color=TINTA)
    ax.set_yticks(range(len(etiquetas)))
    ax.set_yticklabels(etiquetas)
    ax.invert_yaxis()
    ax.grid(axis="y", visible=False)
    ax.xaxis.set_major_formatter(formato(dec))
    if cero:
        ax.axvline(0, color="#555", lw=1, zorder=2)
    lim = ax.get_xlim()
    ax.set_xlim(lim[0], lim[1] + (lim[1] - lim[0]) * margen * 6)


def colores(modelos):
    return [COLOR.get(m, AZUL) for m in modelos]


def corto(m):
    return CORTO.get(m, m)


# ---------------------------------------------------------------- 1. datos y método
def g_volumen():
    """Llamadas atendidas por día de las 8 colas de Atención (la base de la proyección), sin el último día, que llega a medio cargar."""
    c = pd.read_csv(RAIZ / "App_Data" / "proyecciones" / "reales_atencion_15min.csv", usecols=["Fecha", "Llamadas"])
    d = c.groupby("Fecha")["Llamadas"].sum()
    d.index = pd.to_datetime(d.index)
    d = d.iloc[:-1] if d.iloc[-1] < .85 * d.tail(8).iloc[:-1].median() else d
    fig, ax = plt.subplots(figsize=(10.5, 3.5))
    ax.fill_between(d.index, d, color=AZUL, alpha=.15, lw=0)
    ax.plot(d.index, d, color=AZUL, lw=.9, alpha=.6, label="Llamadas por día")
    ax.plot(d.index, d.rolling(7, min_periods=4).mean(), color=NARANJA, lw=2.4, label="Media de 7 días")
    ax.yaxis.set_major_formatter(formato(0))
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    ax.set_ylabel("Llamadas atendidas por día")
    ax.legend(frameon=False, ncol=2, loc="upper center", bbox_to_anchor=(.5, 1.14))
    return guardar(fig, "g01_volumen.png")


def g_cronograma():
    """Diagrama de Gantt: lo hecho (03 a 06/11/2026) y lo propuesto."""
    import datetime as dt
    fases = [("Proyección de llamadas, AHT y TMO", "2026-11-03", "2026-11-03", True), ("Análisis exploratorio, duplicados y atípicos", "2026-11-04", "2026-11-05", True),
             ("Limpieza y tendencia", "2026-11-05", "2026-11-05", True), ("Rellamada 24 h y 72 h; cruce con Insights", "2026-11-05", "2026-11-05", True),
             ("XGBoost y red neuronal en llamadas, AHT y TMO", "2026-11-05", "2026-11-05", True), ("No solución y tasa por agente", "2026-11-06", "2026-11-06", True),
             ("Informes y reorganización del proyecto", "2026-11-05", "2026-11-06", True), ("Confirmar AHT / TMO y origen de Insights", "2026-11-09", "2026-11-13", False),
             ("Subir resultados a BigQuery y programar", "2026-11-16", "2026-11-27", False), ("Primera revisión mensual de los modelos", "2026-12-07", "2026-12-11", False),
             ("Presentación del proyecto", "2026-11-30", "2026-12-04", False)]
    fig, ax = plt.subplots(figsize=(10.5, 4.4))
    for k, (n, a, b, hecho) in enumerate(fases):
        a, b = dt.date.fromisoformat(a), dt.date.fromisoformat(b)
        ax.barh(k, (b - a).days + 1, left=mdates.date2num(a), color=AZUL if hecho else "#c9ccd2", height=.55, edgecolor=AZUL if not hecho else "none", lw=1)
    ax.set_yticks(range(len(fases)))
    ax.set_yticklabels([f[0] for f in fases])
    ax.invert_yaxis()
    ax.xaxis_date()
    ax.xaxis.set_major_locator(mdates.WeekdayLocator(byweekday=mdates.MO))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d/%m"))
    ax.grid(axis="y", visible=False)
    ax.set_xlim(mdates.date2num(dt.date(2026, 11, 2)), mdates.date2num(dt.date(2026, 12, 14)))
    ax.legend(handles=[Patch(color=AZUL, label="Hecho"), Patch(facecolor="#c9ccd2", edgecolor=AZUL, label="Propuesto")], frameon=False, loc="upper right")
    fig.tight_layout()
    return guardar(fig, "g19_cronograma.png")


def g_validacion():
    """Esquema de la validación en orden temporal: se entrena con el pasado y se prueba en las cuatro semanas siguientes al origen."""
    fig, ax = plt.subplots(figsize=(10.5, 3.3))
    ax.set_xlim(0, 44)
    ax.set_ylim(-.6, 4.6)
    ax.axis("off")
    ax.grid(False)
    origenes = [30, 32, 34, 36]
    for k, o in enumerate(origenes):
        y = 3.6 - k * .95
        ax.add_patch(Rectangle((0, y), o, .6, fc=AZUL, alpha=.85, lw=0))
        ax.add_patch(Rectangle((o, y), 4, .6, fc=NARANJA, lw=0))
        ax.text(o / 2, y + .3, "se entrena con todo lo anterior" if k == 0 else "", ha="center", va="center", color="white", fontsize=9)
        ax.text(o + 2, y + .3, "prueba" if k == 0 else "", ha="center", va="center", color="white", fontsize=8)
        ax.text(-.5, y + .3, f"Origen {k + 1}", ha="right", va="center", fontsize=9, color=TINTA2)
    ax.annotate("", xy=(43, -.35), xytext=(0, -.35), arrowprops=dict(arrowstyle="->", color=TINTA2))
    ax.text(21.5, -.62, "tiempo  (01/01/2026 → 04/11/2026)", ha="center", va="top", fontsize=9, color=TINTA2)
    ax.text(0, 4.45, "Cada fila repite la prueba con un origen más reciente: nunca se mira el futuro al entrenar.", fontsize=9.5, color=TINTA, va="bottom")
    return guardar(fig, "g02_validacion.png")


# ---------------------------------------------------------------- 2. llamadas, AHT y TMO
def g_atencion_error():
    e = leer(R_ATN, "Estadistica")
    inds = ["Llamadas", "AHT", "TMO"]
    fig, ejes = plt.subplots(1, 3, figsize=(12.5, 3.6), sharey=True)
    for ax, ind in zip(ejes, inds):
        s = e[(e["Indicador"] == ind) & (e["Comparado con"] == MEDIA_ATN)].copy()
        orden = [MEDIA_ATN, "Regresión lineal (Ridge)", "Gradient boosting", "XGBoost", "Red neuronal (MLP)"]
        s = s.set_index("Modelo").reindex(orden).reset_index()
        puntos_ic(ax, [corto(m) for m in s["Modelo"]], s["Error %"], s["Error IC95 inf"], s["Error IC95 sup"], colores(s["Modelo"]), 1, " %")
        ax.set_title(f"{ind}: error por intervalo de 15 min")
        ax.set_xlabel("Error % (IC 95 %; menos es mejor)")
    fig.tight_layout()
    return guardar(fig, "g03_atencion_error.png")


def g_atencion_delta():
    e = leer(R_ATN, "Estadistica")
    e = e[e["Comparado con"] == MEDIA_ATN].dropna(subset=["Δ error vs ref (pp)"])
    orden = ["Regresión lineal (Ridge)", "Gradient boosting", "XGBoost", "Red neuronal (MLP)"]
    fig, ejes = plt.subplots(1, 3, figsize=(12.5, 3.3), sharey=True)
    for ax, ind in zip(ejes, ["Llamadas", "AHT", "TMO"]):
        s = e[e["Indicador"] == ind].set_index("Modelo").reindex(orden).reset_index()
        puntos_ic(ax, [corto(m) for m in s["Modelo"]], s["Δ error vs ref (pp)"], s["Δ IC95 inf"], s["Δ IC95 sup"], colores(s["Modelo"]), 1, "", cero=True)
        ax.set_title(ind)
        ax.set_xlabel("Δ error frente a la media (puntos; negativo = mejor)")
    fig.tight_layout()
    return guardar(fig, "g04_atencion_delta.png")


# ---------------------------------------------------------------- 3. rellamada
def g_auc_rellamada():
    n = leer(R_REL, "Nivel1_estadistica")
    fig, ejes = plt.subplots(1, 2, figsize=(11.5, 3.8), sharey=True)
    for ax, obj in zip(ejes, ("24h", "72h")):
        s = n[(n["Objetivo"] == obj) & (n["Comparado con"] == MEDIA)].reset_index(drop=True)
        puntos_ic(ax, [corto(m) for m in s["Modelo"]], s["AUC"], s["AUC IC95 inf"], s["AUC IC95 sup"], colores(s["Modelo"]), 3)
        ax.axvline(.5, color="#555", lw=1, ls=":")
        ax.set_xlim(.49, .72)
        ax.set_title(f"RELL {obj}: AUC por llamada")
        ax.set_xlabel("AUC (IC 95 %; 0,5 = azar)")
    fig.tight_layout()
    return guardar(fig, "g05_auc_rellamada.png")


def g_importancia():
    fig, ejes = plt.subplots(1, 2, figsize=(11.5, 4.2))
    for ax, obj in zip(ejes, ("24h", "72h")):
        s = leer(R_REL, f"Importancia_{obj}").rename(columns={"Unnamed: 0": "v"}).sort_values("caida_AUC", ascending=False).head(10)
        nombres = [VARIABLES.get(v, v) for v in s["v"]]
        ax.barh(range(len(s)), s["caida_AUC"], color=NARANJA, height=.68)
        for k, v in enumerate(s["caida_AUC"]):
            ax.text(v, k, "  " + es(v, 3), va="center", fontsize=8.5)
        ax.set_yticks(range(len(s)))
        ax.set_yticklabels(nombres)
        ax.invert_yaxis()
        ax.grid(axis="y", visible=False)
        ax.xaxis.set_major_formatter(formato(3))
        ax.set_xlim(0, s["caida_AUC"].max() * 1.18)
        ax.set_title(f"RELL {obj}: qué pesa en el gradient boosting")
        ax.set_xlabel("Caída del AUC al barajar la variable")
    fig.tight_layout()
    return guardar(fig, "g06_importancia.png")


def g_error_rellamada(archivo, fuente, objetivos, titulo_obj, nombre):
    e = leer(fuente, "Nivel2_estadistica")
    e = e[e["Comparado con"] == MEDIA]
    niveles = list(dict.fromkeys(e["Nivel"]))
    fig, ejes = plt.subplots(len(objetivos), 2, figsize=(11.5, 3.5 * len(objetivos)), squeeze=False)
    for i, obj in enumerate(objetivos):
        for j, niv in enumerate(niveles):
            ax = ejes[i][j]
            s = e[(e["Objetivo"] == obj) & (e["Nivel"] == niv)].reset_index(drop=True)
            puntos_ic(ax, [corto(m) for m in s["Modelo"]], s["Error %"], s["Error IC95 inf"], s["Error IC95 sup"], colores(s["Modelo"]), 1, " %")
            ax.set_title(f"{titulo_obj(obj)} · {'total semanal' if j == 0 else 'por cola y día'}")
            ax.set_xlabel("Error % (IC 95 %; menos es mejor)")
    fig.tight_layout()
    return guardar(fig, nombre)


def g_proyeccion_rellamada():
    p = leer(R_REL, "Proyeccion_28_dias")
    p["dia"] = pd.to_datetime(p["dia"])
    fig, ejes = plt.subplots(1, 2, figsize=(11.5, 3.6))
    for ax, obj, col in zip(ejes, ("24h", "72h"), (AZUL, NARANJA)):
        s = p[p["Objetivo"] == obj]
        fin = s["dia"].dt.dayofweek >= 5
        ax.bar(s["dia"], s["Rellamadas_esperadas"], color=np.where(fin, "#c9ccd2", col), width=.8)
        ax.xaxis.set_major_locator(mdates.DayLocator(interval=7))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%d/%m"))
        ax.yaxis.set_major_formatter(formato(0))
        ax.set_title(f"Rellamadas esperadas por día · RELL {obj}")
        ax.set_ylabel("Rellamadas")
        ax.set_ylim(0, s["Rellamadas_esperadas"].max() * 1.2)
        ax.grid(axis="x", visible=False)
        ax.legend(handles=[Patch(color=col, label="Lunes a viernes"), Patch(color="#c9ccd2", label="Sábado y domingo")], frameon=False,
                  loc="upper right", ncol=2, fontsize=8.5)
    fig.tight_layout()
    return guardar(fig, "g08_proyeccion_rellamada.png")


# ---------------------------------------------------------------- 4. Insights
def g_insights_pasos():
    e = leer(R_INS, "Estadistica")
    s = e[e["Comparación"].str.startswith("Pasos")].dropna(subset=["Δ AUC vs ref"]).copy()
    s["Modelo"] = s["Modelo"].str.extract(r"(Paso \d)")[0].map({"Paso 1": "+ motivos", "Paso 2": "+ si se resolvió", "Paso 3": "+ sentimiento y resto"})
    fig, ejes = plt.subplots(1, 2, figsize=(11, 3.2), sharey=True)
    for ax, obj in zip(ejes, ("24h", "72h")):
        t = s[s["Objetivo"] == obj].reset_index(drop=True)
        puntos_ic(ax, t["Modelo"], t["Δ AUC vs ref"], t["Δ AUC IC95 inf"], t["Δ AUC IC95 sup"], [AZUL] * len(t), 3, "", cero=True)
        ax.set_title(f"RELL {obj}")
        ax.set_xlabel("Δ AUC frente a no usar Insights (IC 95 %)")
    fig.tight_layout()
    return guardar(fig, "g09_insights_pasos.png")


def _lift_calib(lift, calib, titulos, nombre, col_tasa, series, lim=None):
    """series: lista (etiqueta, color, tabla_lift, tabla_calibracion)."""
    tramos = ["5 % de mayor riesgo", "10 % de mayor riesgo", "20 % de mayor riesgo", "50 % de mayor riesgo", "10 % de menor riesgo"]
    fig, ejes = plt.subplots(1, 2, figsize=(11.5, 4.1))
    ancho = .8 / len(series)
    for k, (et, col, tl, tc) in enumerate(series):
        s = tl.set_index("Tramo").reindex(tramos)
        x = np.arange(len(tramos)) + (k - (len(series) - 1) / 2) * ancho
        ejes[0].bar(x, s[col_tasa], ancho, color=col, label=et)
        for xi, v in zip(x, s[col_tasa]):
            ejes[0].text(xi, v + .8, f"{v:.0f}", ha="center", fontsize=8)
    ejes[0].set_xticks(range(len(tramos)))
    ejes[0].set_xticklabels([t.replace(" de ", "\nde ") for t in tramos], fontsize=8)
    ejes[0].grid(axis="x", visible=False)
    ejes[0].set_ylabel("% que cumple el evento")
    ejes[0].set_title(titulos[0])
    ejes[0].legend(frameon=False)
    top = 0
    for et, col, tl, tc in series:
        ejes[1].plot(tc["Predicha %"], tc["Real %"], marker="o", ms=4.5, lw=1.8, color=col, label=et)
        top = max(top, tc["Predicha %"].max(), tc["Real %"].max())
    top = np.ceil(top / 10) * 10
    ejes[1].plot([0, top], [0, top], color="#b9b7ae", lw=1, ls="--", label="Calibración perfecta")
    ejes[1].set_xlim(0, top)
    ejes[1].set_ylim(0, top)
    ejes[1].set_xlabel("Probabilidad predicha (%)")
    ejes[1].set_ylabel("Tasa real (%)")
    ejes[1].set_title(titulos[1])
    ejes[1].legend(frameon=False, loc="upper left")
    fig.tight_layout()
    return guardar(fig, nombre)


def g_lift_rellamada():
    lift, calib = leer(R_INS, "Lift"), leer(R_INS, "Calibracion")
    series = [(f"RELL {o}", c, lift[lift["Objetivo"] == o], calib[calib["Objetivo"] == o]) for o, c in (("24h", AZUL), ("72h", NARANJA))]
    return _lift_calib(lift, calib, ("Tasa de rellamada según el riesgo (con Insights)", "Calibración por deciles (con Insights)"),
                       "g10_lift_rellamada.png", "Tasa de rellamada %", series)


# ---------------------------------------------------------------- 5. no solución
def g_ns_serie():
    d = pd.read_pickle(RAIZ / "resultados" / "nosolucion" / "diario_ns.pkl")
    d["day"] = pd.to_datetime(d["day"])
    g = d.groupby("day")[["respuestas", "no_solucion"]].sum()
    g = g[g["respuestas"] >= 150]  # los primeros días de enero tienen muy pocas respuestas y la tasa salta
    g["tasa"] = 100 * g["no_solucion"] / g["respuestas"]
    m7 = 100 * g["no_solucion"].rolling(7).sum() / g["respuestas"].rolling(7).sum()
    p = leer(R_NS, "Proyeccion_28_dias")
    p["dia"] = pd.to_datetime(p["dia"])
    fig, ax = plt.subplots(figsize=(11, 3.7))
    ax.plot(g.index, g["tasa"], color="#c3c6cc", lw=.9, label="Diaria")
    ax.plot(g.index, m7, color=AZUL, lw=2.4, label="Media de 7 días")
    p7 = p.set_index("dia")["tasa"] * 100
    ax.plot(p7.rolling(7, min_periods=1).mean(), color=NARANJA, lw=2.4, label="Proyección (media de 7 días)")
    ax.axvspan(p["dia"].min(), p["dia"].max(), color=NARANJA, alpha=.07, lw=0)
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    ax.yaxis.set_major_formatter(formato(0))
    ax.set_ylabel("% de no solución")
    ax.legend(frameon=False, ncol=3, loc="upper center", bbox_to_anchor=(.5, 1.14))
    return guardar(fig, "g11_ns_serie.png")


def g_ns_auc():
    fig, ejes = plt.subplots(1, 2, figsize=(11.5, 3.6), sharey=True)
    for ax, hoja, tit, lim in ((ejes[0], "Nivel1_estadistica", "Solo datos de la llamada, el cliente y el agente", (.49, .68)),
                               (ejes[1], "Insights_estadistica", "Con motivo, resolución y sentimiento (Insights-YGMM)", (.49, .96))):
        n = leer(R_NS, hoja)
        s = n[(n["Comparación"].str.startswith("Modelos")) & (n["Comparado con"] == MEDIA)].reset_index(drop=True)
        puntos_ic(ax, [corto(m) for m in s["Modelo"]], s["AUC"], s["AUC IC95 inf"], s["AUC IC95 sup"], colores(s["Modelo"]), 3)
        ax.axvline(.5, color="#555", lw=1, ls=":")
        ax.set_xlim(*lim)
        ax.set_title(tit)
        ax.set_xlabel("AUC (IC 95 %; 0,5 = azar)")
    fig.tight_layout()
    return guardar(fig, "g12_ns_auc.png")


def g_ns_lift():
    series = [("Sin Insights", AZUL, leer(R_NS, "Nivel1_lift").rename(columns={"% no solución": "t"}), leer(R_NS, "Nivel1_calibracion")),
              ("Con Insights", NARANJA, leer(R_NS, "Insights_lift").rename(columns={"% no solución": "t"}), leer(R_NS, "Insights_calibracion"))]
    return _lift_calib(None, None, ("% de no solución según el riesgo del modelo", "Calibración por deciles"), "g13_ns_lift.png", "t", series)


def g_ns_error():
    e = leer(R_NS, "Nivel2_estadistica")
    e = e[e["Comparado con"] == MEDIA]
    niveles = list(dict.fromkeys(e["Nivel"]))
    fig, ejes = plt.subplots(1, 2, figsize=(11.5, 3.5))
    for ax, niv, tit in zip(ejes, niveles, ("Total semanal", "Por cola y día")):
        s = e[e["Nivel"] == niv].reset_index(drop=True)
        puntos_ic(ax, [corto(m) for m in s["Modelo"]], s["Error %"], s["Error IC95 inf"], s["Error IC95 sup"], colores(s["Modelo"]), 1, " %")
        ax.set_title(f"Error de las no soluciones · {tit.lower()}")
        ax.set_xlabel("Error % (IC 95 %; menos es mejor)")
    fig.tight_layout()
    return guardar(fig, "g14_ns_error.png")


def g_ns_extra():
    s = leer(R_NSX, "Serie_estadistica")
    s = s[s["Nivel"].str.startswith("Total") & (s["Comparado con"] == MEDIA)].reset_index(drop=True)
    etiquetas = {"Suavizado exponencial": "Suavizado exponencial", "Nivel local (Kalman)": "Nivel local (Kalman)"}
    col = {m: COLOR.get(m, NARANJA if "exponencial" in m.lower() else AQUA) for m in s["Modelo"]}
    cob = leer(R_NSX, "Agentes_cobertura")
    cob = cob[cob["Ventana"] == 84]
    fig, ejes = plt.subplots(1, 2, figsize=(11.5, 3.9), gridspec_kw={"width_ratios": [1.15, 1]})
    puntos_ic(ejes[0], [corto(m).replace(" (referencia)", "") for m in s["Modelo"]], s["Error %"], s["Error IC95 inf"], s["Error IC95 sup"],
              [col[m] for m in s["Modelo"]], 1, " %")
    ejes[0].set_title("Tasa de no solución · error del total semanal")
    ejes[0].set_xlabel("Error % (IC 95 %; menos es mejor)")
    cols = [("Beta-binomial suavizado", NARANJA, "Suavizada (beta-binomial)"), ("Binomial con la tasa cruda", GRIS, "Tasa cruda del agente"),
            ("Binomial con la tasa de la cola", AZUL, "Tasa de la cola")]
    x = np.arange(2)
    ancho = .26
    for k, (c, color, et) in enumerate(cols):
        v = [100 * cob[cob["Nominal"] == n][c].mean() for n in (.8, .95)]
        b = ejes[1].bar(x + (k - 1) * ancho, v, ancho, color=color, label=et)
        for xi, vi in zip(x + (k - 1) * ancho, v):
            ejes[1].text(xi, vi - 7, f"{vi:.0f}", ha="center", fontsize=9, color="white", fontweight="bold")
    for xi, n in zip(x, (80, 95)):
        ejes[1].hlines(n, xi - .42, xi + .42, color=TINTA, ls="--", lw=1.2)
    ejes[1].plot([], [], color=TINTA, ls="--", lw=1.2, label="Cobertura nominal")
    ejes[1].set_xticks(x)
    ejes[1].set_xticklabels(["Intervalo del 80 %", "Intervalo del 95 %"])
    ejes[1].set_ylim(0, 112)
    ejes[1].grid(axis="x", visible=False)
    ejes[1].set_ylabel("% de agentes dentro del intervalo")
    ejes[1].set_title("Cobertura de los intervalos por agente (ventana de 84 días)")
    ejes[1].legend(frameon=False, loc="lower center", ncol=1, fontsize=8, bbox_to_anchor=(.5, -.5))
    fig.tight_layout()
    return guardar(fig, "g15_ns_extra.png")


def g_ns_agentes():
    e = leer(R_NSX, "Agentes_resumen")
    mod = [("Cola (sin efecto del agente)", AZUL, "Tasa de la cola"), ("Agente crudo", GRIS, "Tasa cruda del agente"),
           ("Agente suavizado (beta-binomial)", NARANJA, "Suavizada (beta-binomial)")]
    ventanas = sorted(e["Ventana (días)"].unique())
    col = "Log-verosimilitud negativa por respuesta"
    fig, ax = plt.subplots(figsize=(8.5, 3.7))
    ancho = .26
    x = np.arange(len(ventanas))
    base = e[e["Modelo"] == "Cola (sin efecto del agente)"].set_index("Ventana (días)")[col]
    for k, (m, c, et) in enumerate(mod):
        v = e[e["Modelo"] == m].set_index("Ventana (días)").reindex(ventanas)[col]
        d = (v - base.reindex(ventanas)) * 100
        ax.bar(x + (k - 1) * ancho, d, ancho, color=c, label=et)
        for xi, di in zip(x + (k - 1) * ancho, d):
            ax.text(xi, di + (.06 if di >= 0 else -.06), es(di, 2), ha="center", va="bottom" if di >= 0 else "top", fontsize=8)
    ax.axhline(0, color="#555", lw=1)
    ax.set_xticks(x)
    ax.set_xticklabels([f"{v} días" for v in ventanas])
    ax.grid(axis="x", visible=False)
    ax.set_xlabel("Ventana de historia del agente")
    ax.set_ylabel("Δ error frente a la cola (centésimas;\nnegativo = mejor)")
    ax.set_title("Predicción de la tasa de no solución por agente")
    ax.set_ylim(-.55, 1.75)
    ax.legend(frameon=False, loc="upper right", fontsize=8.5)
    fig.tight_layout()
    return guardar(fig, "g16_ns_agentes.png")


def main():
    estilo()
    hechas = [g_volumen(), g_validacion(), g_atencion_error(), g_atencion_delta(), g_auc_rellamada(), g_importancia(),
              g_error_rellamada("", R_REL, ("24h", "72h"), lambda o: f"RELL {o}", "g07_error_rellamada.png"),
              g_proyeccion_rellamada(), g_insights_pasos(), g_lift_rellamada(), g_ns_serie(), g_ns_auc(), g_ns_lift(),
              g_ns_error(), g_ns_extra(), g_ns_agentes(), g_cronograma()]
    # Las de tendencia las hace tendencia.py en resultados/tendencia/. Esa carpeta se borra tras pasarla al informe EDA: si no está,
    # se quedan las copias que ya hay aquí (para rehacerlas: python codigo/tendencia.py).
    for src, dst in (("tendencia.png", "g17_tendencia.png"), ("cambio_de_hora.png", "g18_cambio_de_hora.png"), ("efecto_semanal.png", "g20_efecto_semanal.png")):
        if (TEND / src).exists():
            (SALIDA / dst).write_bytes((TEND / src).read_bytes())
        elif not (SALIDA / dst).exists():
            print(f"Falta {dst}: ejecuta python codigo/tendencia.py")
    for h in hechas:
        print(h.name)


if __name__ == "__main__":
    main()
