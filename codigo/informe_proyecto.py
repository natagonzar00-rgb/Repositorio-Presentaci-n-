"""
Informe en Word de TODO el proyecto de predicción de Atención: datos y limpieza, modelos de llamadas, AHT y TMO, rellamada a 24 h y 72 h,
cruce con Insights-YGMM, estadística de las comparaciones, conclusiones y pendientes.

Lee los resultados que dejan los otros scripts (no vuelve a entrenar nada ni consulta BigQuery):
  resultados/rellamada/rellamada_resultados.xlsx    (python rellamada.py)
  resultados/rellamada/rellamada_insights.xlsx      (python rellamada.py --insights)
  resultados/modelos_atencion/modelos_atencion.xlsx (python modelos_atencion.py)
  informe/datos.pkl y resultados/tendencia/         (python informe_word.py y tendencia.py)
y reutiliza el estilo del informe exploratorio (informe_word.py).

Uso (desde C:\\Prediccion):   python informe_proyecto.py
Salida: informe/Informe_proyecto_prediccion_atencion.docx
"""
import pickle
import time
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from docx.enum.text import WD_ALIGN_PARAGRAPH  # noqa: E402
from docx.oxml import OxmlElement  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402
from docx.shared import Pt  # noqa: E402

import informe_word as iw  # noqa: E402
from informe_graficas import es  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]  # carpeta del proyecto (el código vive en codigo/)
SALIDA = RAIZ / "informe" / "Informe_proyecto_prediccion_atencion.docx"
GRAF = RAIZ / "informe" / "graficas_proyecto"
R_REL = RAIZ / "resultados" / "rellamada" / "rellamada_resultados.xlsx"
R_INS = RAIZ / "resultados" / "rellamada" / "rellamada_insights.xlsx"
R_ATN = RAIZ / "resultados" / "modelos_atencion" / "modelos_atencion.xlsx"
R_NS = RAIZ / "resultados" / "nosolucion" / "nosolucion_resultados.xlsx"

AZUL, NARANJA, AQUA, GRIS, LILA = "#2a78d6", "#eb6834", "#1baf7a", "#8a8f98", "#7a5fc4"
COLOR = {"Media estacional (4 semanas)": GRIS, "Media últimas 4 semanas (referencia)": GRIS, "Regresión lineal (Ridge)": AZUL,
         "Regresión logística": AZUL, "Gradient boosting": NARANJA, "XGBoost": AQUA, "Red neuronal (MLP)": LILA}
MEDIA = "Media últimas 4 semanas (referencia)"
MEDIA_ATN = "Media estacional (4 semanas)"


# ---------------------------------------------------------------- formato
def f(x, dec=2, signo=False):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "—"
    s = es(abs(x), dec) if x < 0 and signo else es(x, dec)
    if signo:
        return ("−" if x < 0 else "+") + es(abs(x), dec)
    return s


def pv(p):
    if p is None or (isinstance(p, float) and np.isnan(p)):
        return "—"
    return "< 0,01" if p < 0.01 else es(p, 2)


def ic(x, lo, hi, dec=3):
    return f"{f(x, dec)} [{f(lo, dec)}; {f(hi, dec)}]"


def dic(x, lo, hi, dec=3):
    return f"{f(x, dec, True)} [{f(lo, dec, True)}; {f(hi, dec, True)}]"


def veredicto(v):
    return {"Sí": "Mejor", "Peor": "Peor", "No": "Sin diferencia"}.get(str(v), "")


def leer(ruta, hoja):
    return pd.read_excel(ruta, sheet_name=hoja)


def sin_ceros(s):
    return s


# ---------------------------------------------------------------- gráficas
def estilo():
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.alpha": .25,
                         "axes.axisbelow": True})


def g_auc_ic(n1s):
    fig, ejes = plt.subplots(1, 2, figsize=(11, 4.0), sharey=True)
    for ax, obj in zip(ejes, ("24h", "72h")):
        s = n1s[(n1s["Objetivo"] == obj) & (n1s["Comparado con"] == MEDIA)].reset_index(drop=True)
        for k, r in s.iterrows():
            ax.errorbar(r["AUC"], k, xerr=[[r["AUC"] - r["AUC IC95 inf"]], [r["AUC IC95 sup"] - r["AUC"]]], fmt="o", ms=7,
                        color=COLOR[r["Modelo"]], capsize=4, lw=2)
            ax.text(r["AUC IC95 sup"] + 0.004, k, f(r["AUC"], 3), va="center", fontsize=9)
        ax.set_yticks(range(len(s)))
        ax.set_yticklabels([m.replace(" (referencia)", "") for m in s["Modelo"]])
        ax.invert_yaxis()
        ax.set_xlim(0.50, 0.72)
        ax.set_title(f"RELL {obj}: AUC con intervalo de confianza del 95 %", fontsize=10)
        ax.set_xlabel("AUC (más es mejor; 0,5 = azar)")
    fig.tight_layout()
    p = GRAF / "auc_ic.png"
    fig.savefig(p, dpi=150)
    plt.close(fig)
    return p


def g_forest(df, col_d, col_lo, col_hi, etiquetas, titulos, ruta, xlabel, ancho=11, alto=3.8, signo_bueno="menos"):
    fig, ejes = plt.subplots(1, len(titulos), figsize=(ancho, alto), sharey=True)
    ejes = np.atleast_1d(ejes)
    for ax, (clave, titulo) in zip(ejes, titulos.items()):
        s = df[df["_grupo"] == clave].reset_index(drop=True)
        for k, r in s.iterrows():
            ax.errorbar(r[col_d], k, xerr=[[r[col_d] - r[col_lo]], [r[col_hi] - r[col_d]]], fmt="o", ms=7, color=COLOR.get(r["Modelo"], AZUL),
                        capsize=4, lw=2)
        ax.axvline(0, color="#555", lw=1)
        ax.set_yticks(range(len(s)))
        ax.set_yticklabels([etiquetas.get(m, m) for m in s["Modelo"]])
        ax.invert_yaxis()
        ax.set_title(titulo, fontsize=10)
        ax.set_xlabel(xlabel)
    fig.tight_layout()
    fig.savefig(ruta, dpi=150)
    plt.close(fig)
    return ruta


def g_atencion_forest(est_at):
    s = est_at[est_at["Comparado con"] == MEDIA_ATN].dropna(subset=["Δ error vs ref (pp)"]).copy()
    s["_grupo"] = s["Indicador"]
    et = {"Regresión lineal (Ridge)": "Lineal (Ridge / Poisson)"}
    return g_forest(s, "Δ error vs ref (pp)", "Δ IC95 inf", "Δ IC95 sup", et, {"Llamadas": "Llamadas", "AHT": "AHT", "TMO": "TMO"},
                    GRAF / "atencion_forest.png", "Δ error (puntos)")


def g_insights_forest(insE):
    s = insE[insE["Comparación"].str.startswith("Pasos")].dropna(subset=["Δ AUC vs ref"]).copy()
    s["_grupo"] = s["Objetivo"]
    s["Modelo"] = s["Modelo"].str.extract(r"(Paso \d)")[0].map({"Paso 1": "+ motivos", "Paso 2": "+ si se resolvió", "Paso 3": "+ sentimiento y resto"})
    return g_forest(s, "Δ AUC vs ref", "Δ AUC IC95 inf", "Δ AUC IC95 sup", {}, {"24h": "RELL 24 h", "72h": "RELL 72 h"},
                    GRAF / "insights_forest.png", "Δ AUC frente al Paso 0 (IC 95 %)", ancho=10.5, alto=3.2)


def g_lift(lift, calib):
    fig, ejes = plt.subplots(1, 2, figsize=(11, 4.2))
    tramos = ["5 % de mayor riesgo", "10 % de mayor riesgo", "20 % de mayor riesgo", "50 % de mayor riesgo", "10 % de menor riesgo"]
    ancho = 0.38
    for k, (obj, col) in enumerate((("24h", AZUL), ("72h", NARANJA))):
        s = lift[lift["Objetivo"] == obj].set_index("Tramo").reindex(tramos)
        x = np.arange(len(tramos)) + (k - 0.5) * ancho
        b = ejes[0].bar(x, s["Tasa de rellamada %"], ancho, color=col, label=f"RELL {obj}")
        for xi, v in zip(x, s["Tasa de rellamada %"]):
            ejes[0].text(xi, v + 0.8, f"{v:.0f}", ha="center", fontsize=8)
    ejes[0].set_xticks(range(len(tramos)))
    ejes[0].set_xticklabels([t.replace(" de ", "\nde ") for t in tramos], fontsize=8)
    ejes[0].set_ylabel("% que rellama")
    ejes[0].set_title("Tasa de rellamada según el riesgo que da el modelo", fontsize=10)
    ejes[0].legend(frameon=False)
    ejes[1].plot([0, 60], [0, 60], color="#bbb", lw=1)
    for obj, col in (("24h", AZUL), ("72h", NARANJA)):
        s = calib[calib["Objetivo"] == obj]
        ejes[1].plot(s["Predicha %"], s["Real %"], marker="o", ms=4, color=col, lw=1.8, label=f"RELL {obj}")
    ejes[1].set_xlabel("Probabilidad predicha (%)")
    ejes[1].set_ylabel("Tasa real (%)")
    ejes[1].set_title("Calibración por deciles (con Insights)", fontsize=10)
    ejes[1].legend(frameon=False)
    fig.tight_layout()
    p = GRAF / "lift_calibracion.png"
    fig.savefig(p, dpi=150)
    plt.close(fig)
    return p


# ---------------------------------------------------------------- páginas
class InformeP(iw.Informe):
    """Como el informe exploratorio, pero el salto de página va en el propio título: así no sale una página en blanco si la anterior está llena."""

    def h1(self, texto, salto=True):
        p = super().h1(texto, salto=False)
        if salto:
            p.paragraph_format.page_break_before = True
        return p


def portada(w, d):
    doc = w.doc
    for _ in range(5):
        doc.add_paragraph()
    p = doc.add_paragraph()
    r = p.add_run("INFORME DEL PROYECTO")
    r.font.size = Pt(11)
    r.bold = True
    r.font.color.rgb = iw.NARANJA
    p = doc.add_paragraph()
    r = p.add_run("Predicción de llamadas, AHT, TMO, rellamada y no solución en Atención")
    r.font.size = Pt(28)
    r.bold = True
    r.font.color.rgb = iw.TINTA
    p.paragraph_format.space_after = Pt(4)
    p = doc.add_paragraph()
    r = p.add_run("Yoigo · MásMóvil · 8 colas de Atención")
    r.font.size = Pt(15)
    r.font.color.rgb = iw.TINTA2
    pb = OxmlElement("w:pBdr")
    b = OxmlElement("w:bottom")
    b.set(qn("w:val"), "single")
    b.set(qn("w:sz"), "18")
    b.set(qn("w:space"), "8")
    b.set(qn("w:color"), "EB6834")
    pb.append(b)
    p._p.get_or_add_pPr().append(pb)
    p.paragraph_format.space_after = Pt(18)
    dia = d["diario"]["dia"]
    for linea in (f"Datos: del {iw.fecha(dia.min())} al {iw.fecha(dia.max())} · fuente mm-datamart-kd.ATC.genesys_cloud_agent_kpi",
                  "Incluye: datos y limpieza, modelos de llamadas, AHT y TMO, rellamada a 24 h y 72 h, no solución, cruce con Insights-YGMM, "
                  "estadística de las comparaciones, conclusiones y pendientes",
                  f"Generado el {time.strftime('%d/%m/%Y')}"):
        q = doc.add_paragraph()
        r = q.add_run(linea)
        r.font.size = Pt(12)
        r.font.color.rgb = iw.TINTA2
        q.paragraph_format.space_after = Pt(4)


def contenido(w):
    w.h1("Contenido")
    for n, t in enumerate(["Resumen ejecutivo", "Qué se hizo, paso a paso", "Datos, alcance y limpieza", "Método de modelado y de comparación",
                           "Llamadas, AHT y TMO", "Rellamada a 24 h y 72 h", "Rellamada con motivo y resolución (Insights-YGMM)", "No solución (encuesta)",
                           "Conclusiones y recomendaciones", "Límites y pendientes", "Anexos"], start=1):
        par = w.doc.add_paragraph()
        iw.texto_con_negrita(par, f"**{n}.**  {t}", 11.5)
        par.paragraph_format.space_after = Pt(5)
    w.p("")
    w.callout("Cómo leer las cifras", [
        "**Intervalos de confianza:** entre corchetes, del 95 %, calculados con bootstrap por bloques (se remuestrean días u orígenes enteros).",
        "**\"Mejor\", \"Peor\" o \"Sin diferencia\":** el intervalo de la diferencia con la referencia no contiene el 0 y el p corregido por Holm es menor que 0,05.",
        "**AUC:** probabilidad de que una llamada con rellamada reciba más riesgo que una sin ella. 0,5 es el azar y 1 es perfecto.",
        "**Error por intervalo:** suma de |proyectado − real| dividida por la suma de lo real, en tramos de 15 minutos.",
    ])


def resumen(w, d, a):
    res_at, n1s, n2s, insE, lift = a["res_at"], a["n1s"], a["n2s"], a["insE"], a["lift"]
    g1 = n1s[(n1s["Comparado con"] == MEDIA)].set_index(["Objetivo", "Modelo"])
    gi = insE[insE["Comparación"].str.startswith("Modelos")].set_index(["Objetivo", "Modelo"])
    lin = res_at[res_at["Modelo"] == "Regresión lineal (Ridge)"].set_index("Indicador")
    w.h1("1. Resumen ejecutivo")
    w.p("El proyecto proyecta el volumen de llamadas, el AHT y el TMO de las 8 colas de Atención de Yoigo y MásMóvil por intervalos de 15 "
        "minutos, y predice la rellamada a 24 h y a 72 h, tanto por llamada (probabilidad) como en total (cuántos clientes volverán). "
        "Cada indicador se modeló con cinco enfoques, siempre en orden temporal y frente a una referencia sencilla, y las diferencias se "
        "contrastaron con intervalos de confianza y pruebas pareadas.")
    w.callout("Lo más importante", [
        f"**Llamadas, AHT y TMO:** la regresión lineal que ya usa la proyección (Ridge; Poisson para llamadas) es la mejor o está empatada con la "
        f"mejor. Su error por intervalo es del {f(lin.loc['Llamadas', 'Error intervalo %'], 1)} % en llamadas, {f(lin.loc['AHT', 'Error intervalo %'], 1)} % en "
        f"AHT y {f(lin.loc['TMO', 'Error intervalo %'], 1)} % en TMO. XGBoost y la red neuronal no mejoran; en AHT y TMO son significativamente peores que la lineal.",
        f"**Rellamada por llamada:** el gradient boosting alcanza un AUC de {ic(g1.loc[('24h', 'Gradient boosting'), 'AUC'], g1.loc[('24h', 'Gradient boosting'), 'AUC IC95 inf'], g1.loc[('24h', 'Gradient boosting'), 'AUC IC95 sup'])} "
        f"a 24 h y {f(g1.loc[('72h', 'Gradient boosting'), 'AUC'], 3)} a 72 h, frente a {f(g1.loc[('24h', MEDIA), 'AUC'], 3)} de la referencia. Todos los modelos la superan de forma "
        "significativa y el gradient boosting es el mejor, aunque por poco sobre XGBoost.",
        f"**Con motivo y resolución (Insights-YGMM):** el AUC sube a {f(gi.loc[('24h', 'Gradient boosting (con Insights)'), 'AUC'], 3)} (24 h) y "
        f"{f(gi.loc[('72h', 'Gradient boosting (con Insights)'), 'AUC'], 3)} (72 h). Es la mayor mejora de todo el trabajo y confirma que lo que faltaba "
        "era saber de qué trataba la llamada y si se resolvió.",
        f"**Utilidad práctica:** el 10 % de llamadas con más riesgo rellama un {f(lift[(lift['Objetivo'] == '24h') & lift['Tramo'].str.startswith('10 % de mayor')]['Tasa de rellamada %'].iloc[0], 0)} % a 24 h "
        f"(la media es {f(100 * 0.105, 1)} %), y el 10 % de menos riesgo solo un {f(lift[(lift['Objetivo'] == '24h') & lift['Tramo'].str.startswith('10 % de menor')]['Tasa de rellamada %'].iloc[0], 0)} %.",
        "**Cuántos volverán por semana:** el error del total semanal es de un 2 % a un 3 % con cualquier modelo, pero ninguno supera de forma "
        "significativa a la media de las últimas 4 semanas; por cola y día, los árboles son peores que ella.",
        f"**No solución (encuesta, `answer_2`):** con los datos de la llamada, su historial y el agente el AUC es de "
        f"{f(a['ns_e1'][(a['ns_e1']['Comparación'].str.startswith('Modelos frente a la media')) & (a['ns_e1']['Modelo'] == 'Gradient boosting')]['AUC'].iloc[0], 3)} (moderado); con la "
        f"resolución y el sentimiento de Insights-YGMM sube a "
        f"{f(a['ns_ei'][(a['ns_ei']['Comparación'].str.startswith('Modelos frente a la media')) & (a['ns_ei']['Modelo'] == 'Gradient boosting')]['AUC'].iloc[0], 3)}, "
        "pero eso mide el acuerdo entre dos medidas del mismo hecho. La tasa por cola y día se proyecta con el modelo de menor error (regresión logística).",
        "**Gradient boosting frente a XGBoost:** con intervalos de confianza, el gradient boosting es mejor en 24 h (diferencia pequeña pero significativa) "
        "y no hay diferencia en 72 h.",
    ])
    w.h2("Resultados por indicador")
    filas = []
    for ind in ("Llamadas", "AHT", "TMO"):
        s = res_at[res_at["Indicador"] == ind].sort_values("Error intervalo %").iloc[0]
        filas.append([ind, "Error por intervalo", f"{f(s['Error intervalo %'], 1)} %", s["Modelo"].replace(" (Ridge)", "").replace(" (4 semanas)", ""),
                      "Ninguno supera claramente a la media" if ind == "Llamadas" else "Mejor que la media y que XGBoost y la red"])
    for obj in ("24h", "72h"):
        filas.append([f"Rellamada {obj} por llamada", "AUC", f(g1.loc[(obj, "Gradient boosting"), "AUC"], 3), "Gradient boosting",
                      f"Mejor que la media (Δ {f(g1.loc[(obj, 'Gradient boosting'), 'Δ AUC vs ref'], 3, True)})"])
    for obj in ("24h", "72h"):
        filas.append([f"Rellamada {obj} con Insights", "AUC", f(gi.loc[(obj, 'Gradient boosting (con Insights)'), 'AUC'], 3), "Gradient boosting / XGBoost",
                      "Mejor que sin Insights (+0,06)"])
    for obj in ("24h", "72h"):
        s = n2s[(n2s["Objetivo"] == obj) & n2s["Nivel"].str.startswith("Total") & (n2s["Comparado con"] == MEDIA) & (n2s["Modelo"] == "Gradient boosting")].iloc[0]
        filas.append([f"Volverán por semana {obj}", "Error semanal", f"{f(s['Error %'], 1)} %", "Gradient boosting (menor error)", "Ventaja sobre la media no significativa"])
    n1 = a["ns_e1"][a["ns_e1"]["Comparación"].str.startswith("Modelos frente a la media")].set_index("Modelo")
    ni = a["ns_ei"][a["ns_ei"]["Comparación"].str.startswith("Modelos frente a la media")].set_index("Modelo")
    filas.append(["No solución por llamada", "AUC", f(n1.loc["Gradient boosting", "AUC"], 3), "Gradient boosting / XGBoost",
                  f"Mejor que la media (Δ {f(n1.loc['Gradient boosting', 'Δ AUC vs ref'], 3, True)})"])
    filas.append(["No solución con Insights", "AUC", f(ni.loc["Gradient boosting", "AUC"], 3), "Cualquiera de los cuatro", "Acuerdo entre dos medidas, no pronóstico"])
    s2 = a["ns_e2"][a["ns_e2"]["Nivel"].str.startswith("Total") & (a["ns_e2"]["Comparado con"] == MEDIA) & (a["ns_e2"]["Modelo"] == "Regresión logística")].iloc[0]
    filas.append(["Tasa de no solución semanal", "Error semanal", f"{f(s2['Error %'], 1)} %", "Regresión logística (menor error)", "Ventaja sobre la media no significativa; los árboles son peores"])
    w.tabla(["Indicador", "Medida", "Valor", "Modelo elegido", "Frente a la referencia"], filas, [4.6, 2.6, 1.9, 3.6, 4.3],
            ["l", "l", "r", "l", "l"], tam=8, titulo="Resumen de resultados por indicador.")


def etapas(w):
    w.h1("2. Qué se hizo, paso a paso")
    w.tabla(["#", "Etapa", "Qué se hizo", "Resultado"], [
        ["1", "Análisis exploratorio", "Estructura, nulos, composición, tiempos, patrones por día y hora, encuestas y calidad de la tabla origen",
         "Informe de 28 páginas y `eda.py`"],
        ["2", "Duplicados y atípicos", "Detección de filas repetidas por tramo y de tiempos extremos", "379 duplicados exactos; los atípicos no afectan al universo"],
        ["3", "Limpieza", "`limpieza.py`: duplicados exactos en las 140 columnas, nulos de AHT, TMO y rellamada, huecos del volumen",
         "Reglas aplicadas en la consulta de la proyección"],
        ["4", "Tendencia y cambio de hora", "Descomposición STL, cambio de nivel, efecto semanal y festivos, conversión UTC a hora de España",
         "Cambio de nivel el 12/03; conversión horaria correcta"],
        ["5", "Proyección de Atención", "Llamadas, AHT y TMO por intervalo de 15 min con Ridge, Poisson y gradient boosting", "Excel de proyección a 14 días"],
        ["6", "Rellamada 24 h y 72 h", "`rellamada.py`: cinco modelos, por llamada y por total semanal, con historial del cliente y del agente",
         "AUC de 0,67 y error semanal del 2 al 3 %"],
        ["7", "Cruce con Insights-YGMM", "Motivo, resolución y sentimiento por `conversation_id` (desde el 05/08)", "AUC de 0,73"],
        ["8", "No solución (encuesta)", "`nosolucion.py`: `answer_2 = 2` sobre las respuestas, por llamada, por cola y día, y con Insights-YGMM", "AUC de 0,65 (0,91 con Insights); tasa semanal con error del 4 %"],
        ["9", "XGBoost y red neuronal en Atención", "`modelos_atencion.py`: mismas variables y backtest en 3 orígenes",
         "Ninguno mejora a la regresión lineal"],
        ["10", "Estadística de las comparaciones", "`estadistica.py`: intervalos por bootstrap de bloques y pruebas pareadas con Holm",
         "Qué diferencias son reales y cuáles ruido"],
        ["11", "Documentación", "`LEEME.md`, `requirements.txt`, este informe", "Proyecto reproducible"],
    ], [0.8, 3.6, 7.4, 5.2], ["c", "l", "l", "l"], tam=8, titulo="Etapas del trabajo.")


def datos(w, d, g):
    w.h1("3. Datos, alcance y limpieza")
    w.h2("3.1 Universo y fuentes")
    w.tabla(["Elemento", "Detalle"], [
        ["Tabla principal", "`mm-datamart-kd.ATC.genesys_cloud_agent_kpi` (BigQuery, DSN ODBC `BQCOL`): un tramo de agente por fila, "
         f"{es(d['filas'])} filas y {len(d['esquema'])} columnas desde el 01/01/2026"],
        ["Universo de la proyección", "Entrantes atendidas de las 8 colas de Atención (ATENFIDE) de Yoigo y MásMóvil: unas 4.500 llamadas al día"],
        ["Motivo y resolución", "`mo-vendor-management-reporting.JZZBOGOTA.Insights-YGMM`, cruzada por `conversation_id` + `_` + `agent_step_order`; "
         "solo tiene datos desde el 05/08/2026"],
        ["Rellamada a 24 h", "`redial_attended_service_24h_kpi` (nulo en una llamada atendida = 0)"],
        ["Rellamada a 72 h", "`redial_customer_operations_72h_kpi_eval` (nulo = no evaluada, se excluye; el 12 % de las llamadas)"],
        ["AHT y TMO", "AHT = espera + conversación + postllamada (sin timbre); TMO = timbre + espera + conversación + postllamada (definición del 30/11/2026)"],
        ["Hora", "Intervalos de 15 minutos en hora de España (conversión desde UTC verificada en los dos cambios de hora)"],
    ], [4.2, 12.8], ["l", "l"], tam=8.5, titulo="Fuentes y definiciones.")
    w.h2("3.2 Reglas de limpieza")
    w.tabla(["Regla", "Cómo se aplica", "Efecto"], [
        ["Duplicados", "Solo se eliminan las filas idénticas en las 140 columnas; si cambia alguna, ya no son lo mismo",
         "379 filas menos; el 28/06 pasa de 2.670 a 2.517 llamadas y el 04/07 de 4.498 a 4.272"],
        ["Duplicados que difieren", "Se conservan los pares que solo difieren en las columnas de rellamada (decisión explícita)", "3.205 pares"],
        ["Nulos de AHT y TMO", "Suma de sus componentes; si no hay ninguno, promedio de los días anteriores de la misma cola",
         "Hoy no se dispara: no hay tramos sin tiempos"],
        ["Rellamada nula", "En una llamada atendida, 0 (24 h); en 72 h, se excluye por ser \"no evaluada\"", "Evita contar como 0 lo no medido"],
        ["Huecos del volumen", "Si ese día e intervalo hay evidencia de llamadas (abandonadas), promedio de 4 semanas; si no, 0",
         "12 huecos imputados (unas 46 llamadas) y 121 a 0, 8 de ellos en horario núcleo"],
        ["Días a medio cargar", "Se descartan del final los días por debajo del 85 % de lo habitual", "El 04/11 queda fuera"],
        ["Madurez de la rellamada", "Se descartan los últimos 1 día (24 h) o 3 días (72 h)", "Evita aprender una caída falsa"],
    ], [3.4, 8.4, 5.2], ["l", "l", "l"], tam=8, titulo="Reglas de limpieza y su efecto.")
    w.h2("3.3 Lo que enseñó el análisis exploratorio")
    t = d["tendencia"]
    mensual = t["mensual"]
    w.lista([
        f"**Tendencia:** las llamadas bajan de unas {es(mensual['llamadas'].iloc[0])} al día en enero a unas {es(mensual['llamadas'].min())} en verano y se "
        f"recuperan a unas {es(mensual['llamadas'].loc['2026-10'])} en octubre. El cambio de nivel más probable es el {t['cambio_llamadas']['fecha']:%d/%m/%Y} "
        f"({es(t['cambio_llamadas']['antes'])} a {es(t['cambio_llamadas']['despues'])} al día, {f(t['cambio_llamadas']['cambio_pct'], 1, True)} %).",
        f"**AHT:** estable en unos 685 s hasta septiembre y {es(mensual['aht'].loc['2026-10'], 1)} s en octubre.",
        "**Semana:** de lunes a viernes las llamadas están entre 1,18 y 1,29 veces el día medio; el sábado 0,50 y el domingo 0,30. Los festivos entre "
        "semana bajan las llamadas entre un 61 % y un 82 %.",
        "**Dispersión:** la varianza de las llamadas por intervalo es 2,21 veces su media (más que Poisson), lo que no afecta a la predicción "
        "puntual pero sí a bandas teóricas; por eso las bandas del proyecto son empíricas.",
    ])
    tend = RAIZ / "resultados" / "tendencia" / "tendencia.png"  # la hace tendencia.py; hay una copia idéntica en graficas_academico
    w.figura(tend if tend.exists() else RAIZ / "informe" / "graficas_academico" / "g17_tendencia.png","Tendencia de llamadas y AHT por día (descomposición STL).", ancho=12.5)


def metodo(w):
    w.h1("4. Método de modelado y de comparación", salto=False)
    w.h2("4.1 Modelos y por qué")
    w.tabla(["Modelo", "Qué es", "Por qué se incluye"], [
        ["Media de las últimas 4 semanas", "El mismo día de la semana (e intervalo o cola) de las 4 semanas anteriores", "Referencia: si un modelo no la supera, no merece su complejidad"],
        ["Regresión lineal / logística", "Ridge (AHT, TMO), Poisson (llamadas) y logística (rellamada)", "Interpretable y rápida; es lo que ya usa la proyección"],
        ["Gradient boosting", "Muchos árboles pequeños, cada uno corrige el error del anterior (`HistGradientBoosting`)",
         "Capta relaciones no lineales; no supone ninguna distribución"],
        ["XGBoost", "Otra implementación de gradient boosting con más regularización", "Comprobar si su ajuste fino aporta algo"],
        ["Red neuronal (MLP)", "Perceptrón multicapa de scikit-learn, promedio de 3 semillas",
         "La prueba más barata de si hay algo que los árboles no captan; torch no instala en Python 3.15"],
    ], [3.6, 6.8, 6.6], ["l", "l", "l"], tam=8, titulo="Modelos comparados.")
    w.h2("4.2 Validación")
    w.lista([
        "**Orden temporal:** se entrena con lo anterior y se prueba en las 4 últimas semanas completas; en llamadas, AHT y TMO, en tres orígenes consecutivos.",
        "**Sin fuga de información:** el historial del cliente (llamadas previas en 24 h, 7, 30 y 90 días, su tasa de rellamada ya madura) y la tasa del "
        "agente (días 60 a 3 antes) se calculan solo con lo ocurrido antes de cada llamada.",
        "**Madurez:** se descartan los días en que la rellamada aún no ha podido producirse.",
        "**Mismos datos, variables y ponderación** (recencia con media vida de 56 días) para todos los modelos, para que la comparación sea justa.",
    ])
    w.h2("4.3 Estadística de las comparaciones")
    w.p("Las llamadas de un mismo día no son independientes, así que remuestrear fila a fila daría intervalos demasiado estrechos. Se usa un "
        "**bootstrap por bloques**: se remuestrean días (o orígenes) enteros con reposición y se recalcula la métrica; el intervalo es el percentil 2,5 y "
        "97,5 de las réplicas. La comparación es **pareada**: en cada réplica todos los modelos se calculan sobre las mismas filas y se mira la diferencia con "
        "la referencia, así el ruido común se cancela. Se añaden la prueba de Wilcoxon sobre las diferencias por bloque y la corrección de Holm entre modelos.")


def atencion(w, a):
    res, est = a["res_at"], a["est_at"]
    w.h1("5. Llamadas, AHT y TMO")
    w.p("La proyección actual compara regresión lineal (Ridge; Poisson en llamadas), gradient boosting y la media estacional. Aquí se añadieron "
        "XGBoost y una red neuronal con las mismas variables (día de la semana, intervalo, festivo, tendencia y día del mes), los mismos datos y las mismas "
        "medidas, en tres orígenes de 4 semanas cada uno.")
    orden = [MEDIA_ATN, "Regresión lineal (Ridge)", "Gradient boosting", "XGBoost", "Red neuronal (MLP)"]
    filas = []
    for m in orden:
        fila = [m.replace(" (4 semanas)", "").replace(" (Ridge)", " (Ridge / Poisson)") if m != MEDIA_ATN else "Media estacional (4 semanas)"]
        for ind in ("Llamadas", "AHT", "TMO"):
            r = res[(res["Indicador"] == ind) & (res["Modelo"] == m)].iloc[0]
            fila.append(f"{f(r['Error intervalo %'], 2)} %")
        filas.append(fila)
    w.tabla(["Modelo", "Llamadas", "AHT", "TMO"], filas, [6.5, 3.5, 3.5, 3.5], ["l", "r", "r", "r"], titulo="Error por intervalo (media de los 3 orígenes; menos es mejor).")
    w.figura(RAIZ / "resultados" / "modelos_atencion" / "modelos_atencion.png", "Error por intervalo de cada modelo en llamadas, AHT y TMO.", ancho=16.2)
    w.h2("5.1 ¿Las diferencias son reales?")
    filas = []
    for ind in ("Llamadas", "AHT", "TMO"):
        for m in orden[1:]:
            r = est[(est["Indicador"] == ind) & (est["Modelo"] == m) & (est["Comparado con"] == MEDIA_ATN)].iloc[0]
            r2 = est[(est["Indicador"] == ind) & (est["Modelo"] == m) & (est["Comparado con"] == "Regresión lineal (Ridge)")]
            vs_lin = "—" if m == "Regresión lineal (Ridge)" else f"{dic(r2.iloc[0]['Δ error vs ref (pp)'], r2.iloc[0]['Δ IC95 inf'], r2.iloc[0]['Δ IC95 sup'], 2)} · {veredicto(r2.iloc[0]['Mejor que la referencia']).replace('Mejor', 'Mejor').replace('Peor', 'Peor que la lineal')}"
            filas.append([ind, m.replace(" (Ridge)", " (Ridge / Poisson)"), f"{f(r['Error %'], 1)} % [{f(r['Error IC95 inf'], 1)}; {f(r['Error IC95 sup'], 1)}]",
                          dic(r["Δ error vs ref (pp)"], r["Δ IC95 inf"], r["Δ IC95 sup"], 2), pv(r["p Holm"]), veredicto(r["Mejor que la referencia"]), vs_lin])
    w.tabla(["Indicador", "Modelo", "Error % [IC 95 %]", "Δ frente a la media (pp)", "p Holm", "Frente a la media", "Frente a la lineal"], filas,
            [1.6, 3.0, 2.9, 3.0, 1.2, 1.9, 3.4], ["l", "l", "r", "r", "r", "l", "l"], tam=7.5,
            titulo="Estadística pareada. Error agrupado de los 84 días de prueba; Δ negativo = mejor que la media estacional.")
    w.figura(GRAF / "atencion_forest.png", "Cambio del error frente a la media estacional con su intervalo de confianza. A la izquierda del 0, mejor.", ancho=16.2)
    w.callout("Lectura", [
        "**AHT y TMO:** la regresión lineal es significativamente mejor que la media (−1,0 puntos) y también que XGBoost y la red neuronal. El gradient "
        "boosting queda cerca, sin diferencia demostrable con ella.",
        "**Llamadas:** ningún modelo supera de forma significativa a la media estacional (la lineal baja 1,2 puntos, p de Holm 0,07). El error de unos "
        "15 % a 16 % por intervalo está cerca del ruido propio de contar unas 60 llamadas por intervalo.",
        "**Decisión:** la proyección ya usa el mejor enfoque; no hace falta sustituirlo por XGBoost ni por una red neuronal.",
    ])


def rellamada(w, a):
    n1, n1s, n2, n2s, imp1 = a["n1"], a["n1s"], a["n2"], a["n2s"], a["imp1"]
    w.h1("6. Rellamada a 24 h y 72 h")
    w.p("Se predice a dos niveles con los mismos cinco modelos: **por llamada** (probabilidad de que esa llamada tenga rellamada) y **en total** "
        "(cuántos clientes volverán a llamar cada semana, por cola y día). Los datos son una muestra reproducible de 1 de cada 4 conversaciones "
        "(unas 532.000 llamadas desde julio de 2025 para calcular el historial); se entrena desde el 31/01/2026 y se prueba en las 4 últimas semanas completas.")
    w.h2("6.1 Por llamada")
    g1 = n1s[n1s["Comparado con"] == MEDIA]
    filas = []
    for m in [MEDIA, "Regresión logística", "Gradient boosting", "XGBoost", "Red neuronal (MLP)"]:
        fila = [m.replace(" (referencia)", "")]
        for obj in ("24h", "72h"):
            r = g1[(g1["Objetivo"] == obj) & (g1["Modelo"] == m)].iloc[0]
            fila.append(ic(r["AUC"], r["AUC IC95 inf"], r["AUC IC95 sup"]))
            fila.append("—" if m == MEDIA else f"{dic(r['Δ AUC vs ref'], r['Δ AUC IC95 inf'], r['Δ AUC IC95 sup'])} · {veredicto(r['Mejora AUC significativa'])}")
        filas.append(fila)
    w.tabla(["Modelo", "AUC 24 h [IC 95 %]", "Δ frente a la media", "AUC 72 h [IC 95 %]", "Δ frente a la media"], filas, [3.0, 3.3, 4.0, 3.3, 3.4],
            ["l", "r", "r", "r", "r"], tam=7.5, titulo="AUC por llamada y diferencia con la referencia (4 últimas semanas).")
    w.figura(GRAF / "auc_ic.png", "AUC de cada modelo con su intervalo de confianza del 95 %.", ancho=16.2)
    gb = n1s[n1s["Comparado con"] == "Gradient boosting"]
    filas = []
    for m in ["Regresión logística", "XGBoost", "Red neuronal (MLP)"]:
        fila = [m]
        for obj in ("24h", "72h"):
            r = gb[(gb["Objetivo"] == obj) & (gb["Modelo"] == m)].iloc[0]
            fila.append(dic(r["Δ AUC vs ref"], r["Δ AUC IC95 inf"], r["Δ AUC IC95 sup"], 4))
            fila.append(pv(r["p AUC Holm"]))
            fila.append(veredicto(r["Mejora AUC significativa"]).replace("Mejor", "Mejor que el GB").replace("Peor", "Peor que el GB"))
        filas.append(fila)
    w.tabla(["Modelo", "Δ AUC 24 h", "p", "Veredicto", "Δ AUC 72 h", "p", "Veredicto"], filas, [2.8, 3.4, 1.0, 2.2, 3.4, 1.0, 2.9],
            ["l", "r", "r", "l", "r", "r", "l"], tam=7.5, titulo="Frente al gradient boosting (Δ negativo = el otro es peor).")
    w.p("**Resultado:** todos los modelos superan a la media (+0,11 a +0,14 de AUC). El gradient boosting es significativamente mejor que la "
        "regresión logística y que la red neuronal, y que XGBoost en 24 h (+0,004); en 72 h no se distingue de XGBoost.")
    w.h2("6.2 Qué variables aportan")
    pasos = n1[n1["Modelo"].str.startswith("GB Paso")]
    filas = []
    for etiq in ["Paso 0", "Paso 1", "Paso 2", "Paso 3", "Paso 4"]:
        fila = [None]
        for obj in ("24h", "72h"):
            r = pasos[(pasos["Objetivo"] == obj) & pasos["Modelo"].str.contains(etiq)].iloc[0]
            if fila[0] is None:
                fila[0] = r["Modelo"].replace("GB ", "")
            fila += [f(r["AUC"], 3), f(r["Log-loss"], 4)]
        filas.append(fila)
    w.tabla(["Variables añadidas, de forma acumulada", "AUC 24 h", "Log-loss 24 h", "AUC 72 h", "Log-loss 72 h"], filas, [7.8, 2.0, 2.4, 2.0, 2.8],
            ["l", "r", "r", "r", "r"], tam=7.5, titulo="Aporte de cada grupo de variables (gradient boosting).")
    w.lista([
        "**El salto grande es el historial corto del cliente** (llamadas en 24 h, 7 y 30 días y horas desde la anterior): de 0,61 a 0,67 de AUC.",
        "**Los abandonos y las llamadas salientes previas** suman unas 0,004; el historial de 90 días casi nada.",
        "**El agente y su agencia no aportan nada medible.** Entrenar también con 2025 tampoco mejora.",
    ])
    w.figura(RAIZ / "resultados" / "rellamada" / "nivel1_importancia.png", "Variables que más pesan en el gradient boosting (caída del AUC al barajarlas).", ancho=15.5)
    w.h2("6.3 Cuántos clientes volverán por semana")
    w.p("Aquí se predice la tasa de rellamada por cola y día en las próximas 4 semanas y se multiplica por las llamadas. Para medir solo el error de "
        "la tasa, la prueba usa las llamadas reales. El backtest usa 8 orígenes semanales.")
    for obj in ("24h", "72h"):
        filas = []
        for m in [MEDIA, "Regresión logística", "Gradient boosting", "XGBoost", "Red neuronal (MLP)"]:
            fila = [m.replace(" (referencia)", "")]
            for nivel in ("Total semanal (origen x semana)", "Cola x día"):
                r = n2s[(n2s["Objetivo"] == obj) & (n2s["Nivel"] == nivel) & (n2s["Comparado con"] == MEDIA) & (n2s["Modelo"] == m)].iloc[0]
                fila.append(f"{f(r['Error %'], 1)} % [{f(r['Error IC95 inf'], 1)}; {f(r['Error IC95 sup'], 1)}]")
                fila.append("—" if m == MEDIA else f"{f(r['Δ error vs ref (pp)'], 1, True)} · {veredicto(r['Mejor que la referencia'])}")
            filas.append(fila)
        w.tabla(["Modelo", "Total semanal: error [IC 95 %]", "Δ pp · frente a la media", "Cola x día: error [IC 95 %]", "Δ pp · frente a la media"], filas,
                [3.0, 3.7, 3.5, 3.7, 3.1], ["l", "r", "r", "r", "r"], tam=7.5, titulo=f"Error de la rellamada {obj} (menos es mejor).")
    w.figura(RAIZ / "resultados" / "rellamada" / "nivel2_error.png", "Error semanal del total de rellamadas por modelo.", ancho=15.5)
    w.callout("Lectura", [
        "El error del total semanal es de un 2 % a un 3 % con la media y con el gradient boosting. Una parte es ruido inevitable: con unas 3.000 rellamadas "
        "de 24 h por semana, el azar mueve el total en torno a un 1,7 %.",
        "**Ningún modelo supera de forma significativa a la media de 4 semanas** en el total semanal, y por cola y día los árboles son significativamente peores.",
        "**Decisión acordada: se usa el modelo con menos error en el total semanal**, hoy el gradient boosting (2,8 % a 24 h y 2,3 % a 72 h). Conviene saber que su ventaja sobre "
        "la media de 4 semanas no es estadísticamente significativa y que por cola y día los árboles son peores. Solo hay 7 orígenes, así que los intervalos son anchos.",
    ])
    w.h2("6.4 Proyección a 4 semanas")
    proy = a["proy"]
    filas = []
    for obj in ("24h", "72h"):
        s = proy[proy["Objetivo"] == obj].copy()
        s["sem"] = ((pd.to_datetime(s["dia"]) - pd.to_datetime(s["dia"]).min()).dt.days // 7) + 1
        for k, g in s.groupby("sem"):
            filas.append([f"RELL {obj}", f"Semana {k}", f"{pd.to_datetime(g['dia']).min():%d/%m} a {pd.to_datetime(g['dia']).max():%d/%m}",
                          es(g["Llamadas"].sum()), f"{f(100 * (g['Rellamadas_esperadas'].sum() / g['Llamadas'].sum()), 1)} %", es(g["Rellamadas_esperadas"].sum())])
    w.tabla(["Objetivo", "Semana", "Fechas", "Llamadas", "Tasa", "Rellamadas esperadas"], filas, [2.2, 2.2, 3.2, 2.9, 2.0, 4.5],
            ["l", "l", "l", "r", "r", "r"], tam=8, titulo="Rellamadas esperadas en las próximas 4 semanas (llamadas de la proyección los primeros 14 días y media de 4 semanas después).")
    w.figura(RAIZ / "resultados" / "rellamada" / "nivel2_proyeccion.png", "Rellamadas esperadas por día, con el modelo que elige hoy el script (gradient boosting).", ancho=15.5)


def insights(w, a):
    ins, insE, lift, sol = a["ins"], a["insE"], a["lift"], a["sol"]
    w.h1("7. Rellamada con motivo y resolución (Insights-YGMM)")
    w.p("La tabla de llamadas describe la llamada (duración, cola, transferencia), pero no de qué trataba ni si se resolvió. Se cruzó por `conversation_id` con "
        "Insights-YGMM, que clasifica cada llamada (motivos 1, 2 y 3, si se resolvió, sentimiento, intento de venta y baja). Cubre el 94,8 % de las llamadas y "
        "solo existe desde el 05/08/2026, así que se entrena con unos 2 meses y se prueba en las mismas 4 últimas semanas.")
    s = insE[insE["Comparación"].str.startswith("Pasos")]
    filas = []
    for etiq in ["Paso 0", "Paso 1", "Paso 2", "Paso 3"]:
        fila = [None]
        for obj in ("24h", "72h"):
            r = s[(s["Objetivo"] == obj) & s["Modelo"].str.contains(etiq)].iloc[0]
            if fila[0] is None:
                fila[0] = r["Modelo"].replace("GB ", "")
            fila.append(ic(r["AUC"], r["AUC IC95 inf"], r["AUC IC95 sup"]))
            fila.append("—" if etiq == "Paso 0" else dic(r["Δ AUC vs ref"], r["Δ AUC IC95 inf"], r["Δ AUC IC95 sup"]))
        filas.append(fila)
    w.tabla(["Variables (acumulado)", "AUC 24 h [IC 95 %]", "Δ vs Paso 0", "AUC 72 h [IC 95 %]", "Δ vs Paso 0"], filas, [5.8, 3.1, 2.8, 3.1, 2.2],
            ["l", "r", "r", "r", "r"], tam=7.5, titulo="Aporte de Insights (gradient boosting; todas las diferencias son significativas).")
    w.figura(GRAF / "insights_forest.png", "Mejora del AUC al añadir cada grupo de variables de Insights.", ancho=15.0)
    m = insE[insE["Comparación"].str.startswith("Modelos")]
    filas = []
    for nombre in ["Regresión logística", "Gradient boosting", "XGBoost", "Red neuronal (MLP)"]:
        fila = [nombre]
        for obj in ("24h", "72h"):
            r = m[(m["Objetivo"] == obj) & (m["Modelo"] == nombre + " (con Insights)")].iloc[0]
            fila.append(ic(r["AUC"], r["AUC IC95 inf"], r["AUC IC95 sup"]))
            fila.append("—" if nombre == "Gradient boosting" else f"{dic(r['Δ AUC vs ref'], r['Δ AUC IC95 inf'], r['Δ AUC IC95 sup'], 4)} · {veredicto(r['Mejora AUC significativa'])}")
        filas.append(fila)
    w.tabla(["Modelo con todo Insights", "AUC 24 h [IC 95 %]", "Δ frente al GB", "AUC 72 h [IC 95 %]", "Δ frente al GB"], filas, [3.8, 3.2, 3.9, 3.2, 2.9],
            ["l", "r", "r", "r", "r"], tam=7.5, titulo="Los cuatro modelos con todas las variables (Δ frente al gradient boosting).")
    w.p("Con Insights, XGBoost pasa a ser ligeramente mejor que el gradient boosting (+0,003, apenas significativo); la regresión logística y la red siguen peores. "
        "Las variables que más pesan son el **Motivo 3**, el **estado de resolución** y la cola.")
    w.h2("7.1 Utilidad práctica")
    filas = [[r["Objetivo"].replace("h", " h"), r["Tramo"], es(r["Llamadas"]), f"{f(r['Tasa de rellamada %'], 1)} %", f"{f(r['Veces la media'], 1)}",
              f"{f(r['Rellamadas capturadas %'], 0)} %"] for _, r in lift.iterrows()]
    w.tabla(["RELL", "Tramo según el riesgo del modelo", "Llamadas", "% que rellama", "Veces la media", "Rellamadas capturadas"], filas, [1.6, 5.0, 2.4, 2.6, 2.4, 3.0],
            ["l", "l", "r", "r", "r", "r"], tam=8, titulo="Qué rellama en cada tramo de riesgo (4 últimas semanas, gradient boosting con Insights).")
    w.figura(GRAF / "lift_calibracion.png", "Tasa de rellamada por tramo de riesgo y calibración de las probabilidades.", ancho=16.0)
    s0 = sol[(sol["Objetivo"] == "24h")].set_index("Soluciono")
    s7 = sol[(sol["Objetivo"] == "72h")].set_index("Soluciono")
    w.callout("Cómo leerlo", [
        f"**Ordena bien los extremos:** una llamada del tramo más alto tiene unas 15 veces más probabilidad de rellamar que una del más bajo (24 h). Las probabilidades "
        "están bien calibradas: cuando el modelo dice 31 %, ocurre un 30 %.",
        "**No acierta una llamada concreta:** aun en el 5 % de mayor riesgo, el 64 % de las llamadas (24 h) no rellama. Sirve para priorizar y estimar, no para "
        "afirmar que \"esta llamada rellamará\".",
        f"**Si no se resolvió, la rellamada casi se duplica:** con `Soluciono` = 0 rellama un {f(s0.loc[0, 'Tasa de rellamada %'], 1)} % a 24 h frente a un "
        f"{f(s0.loc[1, 'Tasa de rellamada %'], 1)} % si se resolvió ({f(s7.loc[0, 'Tasa de rellamada %'], 1)} % frente a {f(s7.loc[1, 'Tasa de rellamada %'], 1)} % a 72 h).",
        "**Son variables de después de la llamada:** sirven para puntuar el riesgo cuando la llamada ya se ha clasificado, no para proyectar volúmenes futuros. "
        "Hay que confirmar cuánto tarda cada llamada en estar en Insights-YGMM.",
    ])


def no_solucion(w, a):
    e1, i1, l1, l2, sol, e2, pr, mes = a["ns_e1"], a["ns_ei"], a["ns_lift"], a["ns_lifti"], a["ns_sol"], a["ns_e2"], a["ns_proy"], a["ns_mes"]
    w.h1("8. No solución (encuesta, answer_2)")
    w.p("**Definición.** `answer_2` es la pregunta 2 de la encuesta: 1 = solucionó, 2 = no solucionó. La no solución es "
        "`llamadas con answer_2 = 2 / (llamadas con answer_2 = 1 + llamadas con answer_2 = 2)`, en entrantes, como en el Excel de seguimiento. Solo cuentan "
        "las llamadas que contestan la encuesta (en el Excel, el primer término del denominador no filtra `INBOUND`; da igual, porque `answer_2` solo "
        "viene en entrantes: 0 respuestas en salientes). Se usan los mismos cinco modelos, la misma validación y la misma estadística que en la rellamada.")
    tot_ll, tot_r, tot_n = mes["llamadas"].sum(), mes["respuestas"].sum(), mes["no_solucion"].sum()
    w.callout("Los datos", [
        f"**{es(tot_r)} respuestas** de {es(tot_ll)} llamadas del universo ({f(100 * tot_r / tot_ll, 1)} % contesta la pregunta 2) y una no solución del "
        f"**{f(100 * tot_n / tot_r, 1)} %**. Es mucho más dato que en la rellamada a 72 h.",
        f"**Por mes** baja de {f(mes['No solución %'].iloc[1], 1)} % (febrero) a {f(mes['No solución %'].iloc[-2], 1)} % (octubre).",
        "**Cuidado con la lectura:** solo habla quien contesta la encuesta (cerca de un tercio de las llamadas); si quienes responden no se parecen a quienes no "
        "responden, la tasa y la predicción reflejan a los que responden.",
    ])
    w.figura(RAIZ / "resultados" / "nosolucion" / "ns_serie_proyeccion.png", "Tasa diaria de no solución de las respuestas, media de 7 días y proyección.", ancho=15.5)
    w.h2("8.1 Por llamada")
    g = e1[e1["Comparación"].str.startswith("Modelos frente a la media")]
    filas = []
    for m in [MEDIA, "Regresión logística", "Gradient boosting", "XGBoost", "Red neuronal (MLP)"]:
        r_ = g[g["Modelo"] == m].iloc[0]
        filas.append([m.replace(" (referencia)", ""), ic(r_["AUC"], r_["AUC IC95 inf"], r_["AUC IC95 sup"]),
                      "—" if m == MEDIA else f"{dic(r_['Δ AUC vs ref'], r_['Δ AUC IC95 inf'], r_['Δ AUC IC95 sup'])} · {veredicto(r_['Mejora AUC significativa'])}"])
    w.tabla(["Modelo", "AUC [IC 95 %]", "Δ frente a la media"], filas, [4.6, 5.2, 7.2], ["l", "r", "r"], tam=8,
            titulo="AUC por llamada (4 últimas semanas, solo respuestas a la encuesta).")
    gb = e1[e1["Comparación"].str.startswith("Modelos frente al gradient")]
    x = gb[gb["Modelo"] == "XGBoost"].iloc[0]
    lg = gb[gb["Modelo"] == "Regresión logística"].iloc[0]
    w.p(f"**Resultado:** el gradient boosting y XGBoost empatan (Δ {f(x['Δ AUC vs ref'], 4, True)}, p {pv(x['p AUC Holm'])}), la red neuronal tampoco se distingue y la regresión logística "
        f"es peor ({dic(lg['Δ AUC vs ref'], lg['Δ AUC IC95 inf'], lg['Δ AUC IC95 sup'])}). Un AUC de 0,65 es **moderado**: con los datos de la llamada y su historial, "
        "la no solución es más difícil de anticipar que la rellamada.")
    p_ = e1[e1["Comparación"].str.startswith("Pasos")]
    filas = []
    for _, r_ in p_.iterrows():
        filas.append([r_["Modelo"].replace("GB ", ""), f(r_["AUC"], 3), "—" if np.isnan(r_["Δ AUC vs ref"]) else dic(r_["Δ AUC vs ref"], r_["Δ AUC IC95 inf"], r_["Δ AUC IC95 sup"])])
    w.tabla(["Variables añadidas, de forma acumulada", "AUC", "Δ frente al Paso 0 [IC 95 %]"], filas, [8.6, 2.0, 6.4], ["l", "r", "r"], tam=8,
            titulo="Aporte de cada grupo de variables (gradient boosting).")
    w.lista([
        "**Lo que más pesa:** la duración de la conversación, cómo terminó la llamada y la **tasa pasada de no solución del agente**. A diferencia de la "
        "rellamada, aquí el agente sí aporta (+0,01 de AUC).",
        "**El historial del cliente** suma otras 0,02; entrenar con 2025 no mejora.",
        f"**Utilidad:** el 10 % de llamadas con más riesgo tiene una no solución del {f(l1[l1['Tramo'].str.startswith('10 % de mayor')]['% no solución'].iloc[0], 0)} % "
        f"(media {f(100 * 0.17, 0)} %), y el 10 % de menos riesgo, del {f(l1[l1['Tramo'].str.startswith('10 % de menor')]['% no solución'].iloc[0], 0)} %.",
    ])
    w.h2("8.2 Con motivo, resolución y sentimiento (Insights-YGMM)")
    s = e1.iloc[0:0]
    pi = i1[i1["Comparación"].str.startswith("Pasos")]
    filas = []
    for _, r_ in pi.iterrows():
        filas.append([r_["Modelo"].replace("GB ", ""), ic(r_["AUC"], r_["AUC IC95 inf"], r_["AUC IC95 sup"]),
                      "—" if np.isnan(r_["Δ AUC vs ref"]) else dic(r_["Δ AUC vs ref"], r_["Δ AUC IC95 inf"], r_["Δ AUC IC95 sup"])])
    w.tabla(["Variables (acumulado)", "AUC [IC 95 %]", "Δ vs Paso 0 [IC 95 %]"], filas, [7.6, 4.2, 5.2], ["l", "r", "r"], tam=8,
            titulo="Aporte de Insights a la no solución (gradient boosting; solo desde el 05/08/2026).")
    mi = i1[i1["Comparación"].str.startswith("Modelos frente a la media")].set_index("Modelo")
    w.p(f"Con Insights el AUC sube a **{f(mi.loc['Gradient boosting', 'AUC'], 3)}** y los cuatro modelos empatan entre sí (0,905 a 0,908). El grueso viene de la **resolución** "
        f"(`Soluciono`, estado) y del **sentimiento final**: con `Soluciono` = 0, el {f(sol[sol['soluciono'] == 0]['No solución (encuesta) %'].iloc[0], 0)} % de las respuestas "
        f"dice que no se solucionó, frente al {f(sol[sol['soluciono'] == 1]['No solución (encuesta) %'].iloc[0], 0)} % si `Soluciono` = 1.")
    w.callout("Interpretación prudente", [
        "**No es una predicción del futuro, es un acuerdo entre dos medidas del mismo hecho.** Insights clasifica la llamada (si se resolvió, el sentimiento) y la "
        "encuesta recoge lo que dice el cliente: las dos miden casi lo mismo, así que se parecen mucho. El AUC de 0,91 mide ese acuerdo.",
        "**Sirve para** estimar la no solución de las llamadas que no contestan la encuesta, con la resolución que ya da Insights, o para validar una medida con la otra.",
        f"**Utilidad con Insights:** el 10 % de mayor riesgo tiene una no solución del {f(l2[l2['Tramo'].str.startswith('10 % de mayor')]['% no solución'].iloc[0], 0)} % "
        f"y el 10 % de menor, del {f(l2[l2['Tramo'].str.startswith('10 % de menor')]['% no solución'].iloc[0], 0)} %.",
        "**Falta comprobar** que Insights no se alimenta de la propia encuesta; si lo hiciera, el 0,91 sería circular.",
    ])
    w.figura(RAIZ / "resultados" / "nosolucion" / "ns_auc_ic.png", "AUC con intervalo de confianza del 95 %, sin y con Insights-YGMM.", ancho=15.5)
    w.figura(RAIZ / "resultados" / "nosolucion" / "ns_lift_calibracion.png", "% de no solución según el riesgo del modelo y calibración de las probabilidades.", ancho=15.5)
    w.h2("8.3 Tasa de no solución por cola y día")
    w.p("Se predice la tasa de cada cola y día en las próximas 4 semanas, ponderada por las respuestas, con 8 orígenes semanales de backtest. "
        "Para medir solo el error de la tasa, la prueba usa las respuestas reales.")
    filas = []
    for m in [MEDIA, "Regresión logística", "Gradient boosting", "XGBoost", "Red neuronal (MLP)"]:
        fila = [m.replace(" (referencia)", "")]
        for nivel in ("Total semanal (origen x semana)", "Cola x día"):
            r_ = e2[(e2["Nivel"] == nivel) & (e2["Comparado con"] == MEDIA) & (e2["Modelo"] == m)].iloc[0]
            fila.append(f"{f(r_['Error %'], 1)} % [{f(r_['Error IC95 inf'], 1)}; {f(r_['Error IC95 sup'], 1)}]")
            fila.append("—" if m == MEDIA else f"{f(r_['Δ error vs ref (pp)'], 1, True)} · {veredicto(r_['Mejor que la referencia'])}")
        filas.append(fila)
    w.tabla(["Modelo", "Total semanal: error [IC 95 %]", "Δ pp · frente a la media", "Cola x día: error [IC 95 %]", "Δ pp · frente a la media"], filas,
            [3.0, 3.7, 3.5, 3.7, 3.1], ["l", "r", "r", "r", "r"], tam=7.5, titulo="Error de la no solución (menos es mejor).")
    w.figura(RAIZ / "resultados" / "nosolucion" / "ns_nivel2_error.png", "Error del total de no soluciones por modelo, con su intervalo de confianza.", ancho=15.0)
    pr = pr.copy()
    pr["sem"] = ((pd.to_datetime(pr["dia"]) - pd.to_datetime(pr["dia"]).min()).dt.days // 7) + 1
    filas = [[f"Semana {k}", f"{pd.to_datetime(g['dia']).min():%d/%m} a {pd.to_datetime(g['dia']).max():%d/%m}", es(g["Respuestas_esperadas"].sum()),
              f"{f(100 * g['No_solucion_esperadas'].sum() / g['Respuestas_esperadas'].sum(), 1)} %", es(g["No_solucion_esperadas"].sum())] for k, g in pr.groupby("sem")]
    w.tabla(["Semana", "Fechas", "Respuestas esperadas", "No solución", "No soluciones esperadas"], filas, [2.4, 3.6, 4.0, 3.0, 4.0], ["l", "l", "r", "r", "r"],
            tam=8, titulo=f"Proyección a 4 semanas con el modelo elegido ({pr['Modelo'].iloc[0].replace(' (referencia)', '')}).")
    w.callout("Lectura", [
        "El error del total semanal es de un 4 % a 5 % con la media de 4 semanas, la regresión logística y la red; con tan pocas semanas de prueba no se "
        "distinguen. El gradient boosting y XGBoost son **significativamente peores** (sobreestiman un 9 % y un 12 %).",
        "**Decisión acordada: se usa el modelo con menos error en el total semanal**, aquí la regresión logística (4,0 % frente a 4,3 % de la media). La diferencia no es "
        "estadísticamente significativa, así que habría resultado parecido con la media de 4 semanas.",
        "La proyección baja ligeramente (del 17,0 % al 16,7 %): la logística incorpora una pequeña tendencia; el nivel actual es el más bajo del año.",
    ])
    # ---- 8.4 otros enfoques
    xs, xr, xe, xv, xc = a["ns_x_serie"], a["ns_x_ag"], a["ns_x_age"], a["ns_x_var"], a["ns_x_cob"]
    w.h2("8.4 Dos enfoques pensados para este KPI")
    w.p("La no solución es una proporción de respuestas de encuesta. Se probaron dos enfoques adaptados a esa forma, con la misma estadística pareada.")
    w.h3("Serie temporal de la tasa (por cola y día)")
    w.p("Suavizado exponencial (el nivel pesa más lo reciente; la vida media se eligió con orígenes anteriores a los de prueba) y un nivel local de Kalman sobre la "
        "tasa semanal, ambos con un índice del día de la semana.")
    filas = []
    for m in xs["Modelo"].unique():
        fila = [m.replace(" (referencia)", "")]
        for nivel in ("Total semanal (origen x semana)", "Cola x día"):
            r_ = xs[(xs["Nivel"] == nivel) & (xs["Modelo"] == m)].iloc[0]
            fila.append(f"{f(r_['Error %'], 1)} % [{f(r_['Error IC95 inf'], 1)}; {f(r_['Error IC95 sup'], 1)}]")
            fila.append("—" if m == MEDIA else f"{f(r_['Δ error vs ref (pp)'], 1, True)} · {veredicto(r_['Mejor que la referencia'])}")
        filas.append(fila)
    w.tabla(["Modelo", "Total semanal: error [IC 95 %]", "Δ pp · frente a la media", "Cola x día: error [IC 95 %]", "Δ pp · frente a la media"], filas,
            [4.2, 3.5, 3.0, 3.5, 2.8], ["l", "r", "r", "r", "r"], tam=7.5, titulo="Serie temporal frente a la media de 4 semanas (menos error es mejor).")
    w.p("**Resultado:** ninguno mejora de forma significativa a la media de 4 semanas. Por cola y día quedan un punto por debajo, pero con intervalos que contienen el 0; en el "
        "total semanal son algo peores. La vida media elegida (7 días, la más corta) indica que el nivel reciente importa, pero no lo suficiente para ganar a la media. "
        "Algunas estimaciones del filtro de Kalman no convergieron del todo (con pocas semanas por cola).")
    w.h3("Tasa por agente (modelo jerárquico beta-binomial)")
    w.p("El indicador del Excel es por agente y cada uno tiene pocas respuestas. Se comparan tres estimaciones de la tasa de cada agente para los 28 días siguientes (5 ventanas "
        "de prueba sin solaparse): la tasa de su **cola** (sin efecto del agente), su tasa **cruda** y su tasa **suavizada**, un modelo jerárquico empírico en el que la tasa del agente "
        "se encoge hacia la de su cola según cuántas respuestas tiene.")
    v = xv[xv["Ventana (días)"] == 84]
    w.callout("Cuánto difieren de verdad los agentes", [
        f"Con ventana de 84 días hay {es(v['Agentes'].mean())} agentes y una mediana de {es(v['Respuestas por agente (mediana)'].mean())} respuestas por agente.",
        f"**Las diferencias reales entre agentes tienen una desviación de unos {f(v['Desviación de la tasa real entre agentes (pp)'].mean(), 1)} puntos** (sobre una media del 19 %); "
        f"el ruido de la tasa cruda con esas respuestas es de {f(v['Ruido de la tasa cruda con la mediana de respuestas (pp)'].mean(), 1)} puntos. Hay diferencias reales, "
        "pero la tasa cruda las mezcla con mucho azar.",
    ])
    r84 = xr[xr["Ventana (días)"] == 84].set_index("Modelo")
    e84 = xe[(xe["Ventana (días)"] == 84) & (xe["Comparado con"] == "Cola (sin efecto del agente)")].set_index("Modelo")
    filas = []
    for m in ["Cola (sin efecto del agente)", "Agente crudo", "Agente suavizado (beta-binomial)"]:
        fila = [m, f(r84.loc[m, "Log-verosimilitud negativa por respuesta"], 4), f(r84.loc[m, "RMSE ponderado (pp)"], 2),
                f(r84.loc[m, "Correlación de Spearman con lo observado (agentes con >= 30 respuestas)"], 2)]
        if m == "Cola (sin efecto del agente)":
            fila.append("—")
        else:
            y_ = e84.loc[m]
            fila.append(f"{dic(y_['Δ error vs ref (pp)'] / 100, y_['Δ IC95 inf'] / 100, y_['Δ IC95 sup'] / 100, 4)} · {veredicto(y_['Mejor que la referencia'])}")
        filas.append(fila)
    w.tabla(["Estimación de la tasa del agente", "Log-verosim. negativa por respuesta", "RMSE (pp)", "Correlación de Spearman", "Δ frente a la cola [IC 95 %]"], filas,
            [4.6, 3.0, 1.8, 2.4, 5.2], ["l", "r", "r", "r", "r"], tam=7.5, titulo="Predicción de la tasa de cada agente a 28 días (ventana de 84 días; menos es mejor salvo la correlación).")
    c84 = xc[xc["Ventana"] == 84].groupby("Nominal")[["Beta-binomial suavizado", "Binomial con la tasa cruda", "Binomial con la tasa de la cola"]].mean() * 100
    w.lista([
        "**La tasa suavizada es la mejor de las tres**, con una diferencia significativa frente a la cola, mientras que **la tasa cruda es peor que no tener efecto del agente**: con las "
        "respuestas que tiene cada uno, la tasa cruda es más ruido que señal.",
        "**Los agentes se distinguen de forma persistente:** la correlación entre lo predicho y lo observado después es de unas 0,5 (frente a 0 sin efecto del agente).",
        f"**Los intervalos de la tasa suavizada son fiables:** un intervalo del 80 % contiene el resultado del {f(c84.loc[0.8, 'Beta-binomial suavizado'], 0)} % de los agentes y el del 95 %, del "
        f"{f(c84.loc[0.95, 'Beta-binomial suavizado'], 0)} %; los intervalos binomiales con la tasa cruda solo llegan al {f(c84.loc[0.8, 'Binomial con la tasa cruda'], 0)} % y al "
        f"{f(c84.loc[0.95, 'Binomial con la tasa cruda'], 0)} %, es decir, son demasiado estrechos.",
    ])
    w.figura(RAIZ / "resultados" / "nosolucion" / "ns_extra_serie_agentes.png", "Izquierda: error del total semanal de la tasa. Derecha: cobertura de los intervalos por agente.", ancho=16.0)
    w.callout("Recomendación para el KPI por agente", [
        "Presentar la tasa **suavizada** (con su intervalo), no la cruda, y ordenar o señalar agentes solo cuando su intervalo quede claramente por encima o por debajo de la media de la cola.",
        "Con menos de unas 100 respuestas en la ventana, la tasa cruda de un agente casi no dice nada sobre su desempeño.",
    ])


def conclusiones(w):
    w.h1("9. Conclusiones y recomendaciones")
    w.h2("9.1 Conclusiones")
    w.lista([
        "**La proyección de llamadas, AHT y TMO ya usa el mejor enfoque.** La regresión lineal es la mejor o empata con la mejor frente a gradient boosting, XGBoost y red "
        "neuronal, que no mejoran de forma demostrable.",
        "**La rellamada por llamada es predecible de forma moderada** (AUC de 0,67 con los datos de la llamada y su historial) **y bastante mejor con el motivo y la "
        "resolución** (0,73). Distingue bien los extremos y sus probabilidades están calibradas.",
        "**Lo que limitaba el modelo era la información, no el algoritmo:** cinco modelos distintos dan casi el mismo resultado, y lo que mejoró fue añadir qué trataba la llamada y si se resolvió.",
        "**El total semanal de rellamadas se predice con un error del 2 % al 3 %**, cerca del ruido inevitable, y un modelo complejo no mejora de forma significativa a la media de 4 semanas.",
        "**La no solución es más difícil de anticipar que la rellamada con los datos de la llamada** (AUC de 0,65); aquí sí importa el agente (su tasa pasada de no "
        "solución). Con la resolución de Insights el AUC sube a 0,91, pero es el acuerdo entre dos medidas del mismo hecho, no un pronóstico.",
        "**La estadística cambia algunas lecturas:** hay diferencias pequeñas que sí son reales (gradient boosting frente a XGBoost en 24 h) y otras aparentes que no lo son "
        "(gradient boosting frente a la media en el total semanal).",
    ])
    w.h2("9.2 Recomendaciones")
    w.tabla(["#", "Recomendación", "Por qué"], [
        ["1", "Mantener Ridge / Poisson en la proyección de llamadas, AHT y TMO", "Es la mejor o empata con la mejor; no se justifica un modelo más complejo"],
        ["2", "No incorporar XGBoost ni la red neuronal", "No mejoran; en AHT y TMO son peores que la lineal"],
        ["3", "Rellamada por llamada: gradient boosting; con Insights, gradient boosting o XGBoost", "Mejor AUC; la diferencia entre ambos es mínima"],
        ["4", "Total semanal de rellamada: el modelo con menos error (hoy gradient boosting)", "Regla acordada; su ventaja sobre la media de 4 semanas no es significativa"],
        ["5", "Usar Insights solo para puntuar llamadas ya terminadas y reentrenar con más meses", "Son variables de después de la llamada; hoy hay solo 3 meses"],
        ["6", "Añadir variables de incidencias, averías o facturas del cliente", "Es la información que probablemente explica el resto de la rellamada"],
        ["7", "No solución: tasa por cola y día con el modelo de menor error (hoy regresión logística); por llamada, gradient boosting",
         "Regla acordada; la diferencia con la media no es significativa y los árboles empeoran"],
        ["9", "KPI de no solución por agente: tasa suavizada (beta-binomial) con intervalo, no la cruda",
         "La cruda es peor que no tener efecto del agente; la suavizada es la mejor y sus intervalos son fiables"],
        ["8", "Usar la resolución de Insights para estimar la no solución de las llamadas sin encuesta, tras comprobar que no se alimenta de la encuesta",
         "Es lo que más se acerca a la respuesta del cliente; sin esa comprobación sería circular"],
    ], [0.8, 8.0, 8.2], ["c", "l", "l"], tam=8, titulo="Recomendaciones.")


def limites(w):
    w.h1("10. Límites y pendientes")
    w.h2("10.1 Límites")
    w.lista([
        "Solo hay 10 meses de historia, un único periodo de prueba y una sola operación; Insights-YGMM guarda unos 3 meses.",
        "La mejora con Insights usa variables de después de la llamada.",
        "Las comparaciones del total semanal se basan en 7 orígenes: los intervalos son anchos y las conclusiones, prudentes.",
        "El error de llamadas por intervalo (unos 15 %) está cerca del ruido del conteo; no se espera mejorarlo mucho con otro algoritmo.",
        "La red neuronal y XGBoost se probaron sin ajuste fino de parámetros; una búsqueda de hiperparámetros podría acercarlos, aunque es improbable que superen a la lineal.",
        "Los datos son de clientes y de la empresa: antes de difundir el trabajo hay que confirmar el permiso y anonimizar nombres de tablas, colas y marcas.",
    ])
    w.h2("10.2 Pendientes")
    w.lista([
        "Definición de AHT y TMO: la entregará el equipo; mientras tanto se mantienen las columnas del proyecto.",
        "Confirmar con quien mantiene Insights-YGMM que sus campos de resolución y sentimiento no se calculan con la respuesta de la encuesta.",
        "Aplicar la tasa suavizada por agente (con intervalo) al indicador del Excel y decidir la ventana (84 días rinde algo mejor que 28 o 56).",
        "Subir la proyección a una tabla de BigQuery y programar la ejecución diaria; reautorizar el DSN `BQCOL` para la consulta de averías.",
    ])


def anexos(w):
    w.h1("11. Anexos")
    w.h2("Anexo A. Archivos del proyecto")
    w.tabla(["Archivo", "Para qué sirve"], [
        ["`main.py`", "Punto de entrada: proyección y análisis exploratorio"],
        ["`limpieza.py`", "Reglas de limpieza y consultas SQL limpias"],
        ["`eda.py`, `atipicos_duplicados.py`, `tendencia.py`", "Análisis exploratorio, duplicados y atípicos, tendencia y cambio de hora"],
        ["`rellamada.py`", "Rellamada 24 h y 72 h: cinco modelos, dos niveles y cruce con Insights (`--insights`)"],
        ["`modelos_atencion.py`", "XGBoost y red neuronal frente a los modelos de la proyección"],
        ["`nosolucion.py`", "No solución (`answer_2 = 2`): por llamada, por cola y día y con Insights-YGMM"],
        ["`estadistica.py`", "Intervalos de confianza por bootstrap de bloques y pruebas pareadas"],
        ["`informe_word.py`, `informe_proyecto.py`", "Informe exploratorio (28 páginas) y este informe"],
        ["`requirements.txt`, `LEEME.md`", "Dependencias y guía de uso"],
    ], [6.4, 10.6], ["l", "l"], tam=8.5, titulo="Archivos principales.")
    w.h2("Anexo B. Cómo reproducirlo")
    w.codigo("python -m pip install -r requirements.txt\n"
             "python codigo/main.py --bigquery            # proyección con datos nuevos\n"
             "python codigo/rellamada.py                  # rellamada: nivel 1, nivel 2 y estadística\n"
             "python codigo/rellamada.py --insights       # cruce con Insights-YGMM\n"
             "python codigo/modelos_atencion.py           # XGBoost y red neuronal en llamadas, AHT y TMO\n"
             "python codigo/nosolucion.py                 # no solución (answer_2 = 2)\n"
             "python codigo/informe_proyecto.py           # regenera este informe")
    w.h2("Anexo C. Glosario")
    w.tabla(["Término", "Definición"], [
        ["AUC", "Probabilidad de que una llamada con rellamada reciba más riesgo que una sin ella (0,5 = azar; 1 = perfecto)"],
        ["Log-loss / Brier", "Medidas del error de una probabilidad; menos es mejor"],
        ["Calibración", "Que cuando el modelo dice X %, ocurra aproximadamente un X %"],
        ["Error por intervalo", "Suma de |proyectado − real| dividida por la suma de lo real, ponderada por llamadas en AHT y TMO"],
        ["Backtest / origen", "Entrenar con lo anterior a una fecha (el origen) y medir el error en las semanas siguientes"],
        ["Bootstrap por bloques", "Remuestrear días enteros con reposición para estimar la incertidumbre cuando las filas de un día no son independientes"],
        ["Holm", "Corrección del p cuando se comparan varios modelos a la vez"],
        ["Rellamada a N horas", "Una llamada posterior del mismo cliente en el mismo ámbito dentro de N horas"],
    ], [4.2, 12.8], ["l", "l"], tam=8.5, titulo="Glosario.")


def main():
    GRAF.mkdir(parents=True, exist_ok=True)
    estilo()
    d = pickle.load(open(RAIZ / "informe" / "datos.pkl", "rb"))
    a = {"res_at": leer(R_ATN, "Resumen"), "est_at": leer(R_ATN, "Estadistica"),
         "n1": leer(R_REL, "Nivel1_por_llamada"), "n1s": leer(R_REL, "Nivel1_estadistica"),
         "n2": leer(R_REL, "Nivel2_cuantos_volveran"), "n2s": leer(R_REL, "Nivel2_estadistica"),
         "proy": leer(R_REL, "Proyeccion_28_dias"), "imp1": leer(R_REL, "Importancia_24h"),
         "ins": leer(R_INS, "Con_Insights"), "insE": leer(R_INS, "Estadistica"), "lift": leer(R_INS, "Lift"),
         "calib": leer(R_INS, "Calibracion"), "sol": leer(R_INS, "Soluciono"),
         "ns_e1": leer(R_NS, "Nivel1_estadistica"), "ns_ei": leer(R_NS, "Insights_estadistica"), "ns_lift": leer(R_NS, "Nivel1_lift"),
         "ns_lifti": leer(R_NS, "Insights_lift"), "ns_sol": leer(R_NS, "Insights_soluciono"), "ns_e2": leer(R_NS, "Nivel2_estadistica"),
         "ns_proy": leer(R_NS, "Proyeccion_28_dias"), "ns_mes": leer(R_NS, "Datos_por_mes"),
         "ns_x_serie": leer(RAIZ / "resultados" / "nosolucion" / "nosolucion_extra.xlsx", "Serie_estadistica"), "ns_x_ag": leer(RAIZ / "resultados" / "nosolucion" / "nosolucion_extra.xlsx", "Agentes_resumen"),
         "ns_x_age": leer(RAIZ / "resultados" / "nosolucion" / "nosolucion_extra.xlsx", "Agentes_estadistica"), "ns_x_var": leer(RAIZ / "resultados" / "nosolucion" / "nosolucion_extra.xlsx", "Agentes_variabilidad"),
         "ns_x_cob": leer(RAIZ / "resultados" / "nosolucion" / "nosolucion_extra.xlsx", "Agentes_cobertura")}
    g_auc_ic(a["n1s"])
    g_atencion_forest(a["est_at"])
    g_insights_forest(a["insE"])
    g_lift(a["lift"], a["calib"])
    w = InformeP()
    w.doc.sections[0].footer.paragraphs[0].runs[0].text = "Informe del proyecto de predicción de Atención · Página "
    portada(w, d)
    contenido(w)
    resumen(w, d, a)
    etapas(w)
    datos(w, d, None)
    metodo(w)
    atencion(w, a)
    rellamada(w, a)
    insights(w, a)
    no_solucion(w, a)
    conclusiones(w)
    limites(w)
    anexos(w)
    SALIDA.parent.mkdir(exist_ok=True)
    destino = SALIDA
    try:
        w.doc.save(destino)
    except PermissionError:  # el Word anterior está abierto: se guarda con otro nombre en vez de pisarlo
        destino = SALIDA.with_name(SALIDA.stem + "_con_no_solucion.docx")
        w.doc.save(destino)
        print(f"(el informe anterior está abierto en Word; se guardó con otro nombre)")
    print(f"Informe: {destino}")


if __name__ == "__main__":
    main()
