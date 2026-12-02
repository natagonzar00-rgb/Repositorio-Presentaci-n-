"""
Informe académico del proyecto, con la estructura: Antecedentes, Problema, Pregunta problema, Objetivos, Justificación, Hipótesis, Marco teórico,
Marco metodológico (con todo el procedimiento y los resultados), Cronograma y Fuentes.

Lee los resultados que dejan los otros scripts (no entrena nada ni consulta BigQuery) y las gráficas que rehace graficas_informe.py.

Uso (desde C:\\Prediccion):
    python codigo/graficas_informe.py       # gráficas (informe/graficas_academico/)
    python codigo/informe_academico.py      # informe/Informe_academico_prediccion_atencion.docx
"""
import pickle
import time
from pathlib import Path

import numpy as np
import pandas as pd
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt

import informe_word as iw
from graficas_informe import (AZUL, MEDIA, MEDIA_ATN, R_ATN, R_INS, R_NS, R_NSX, R_REL, SALIDA as GRAF, es, g_cronograma, leer, main as hacer_graficas)

RAIZ = Path(__file__).resolve().parents[1]
DESTINO = RAIZ / "informe" / "Informe_academico_prediccion_atencion.docx"
MODELOS = [MEDIA, "Regresión logística", "Gradient boosting", "XGBoost", "Red neuronal (MLP)"]


# ---------------------------------------------------------------- formato
def f(x, dec=2, signo=False):
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "—"
    if signo:
        return ("−" if x < 0 else "+") + es(abs(x), dec)
    return es(x, dec)


def ic(x, lo, hi, dec=3):
    return f"{f(x, dec)} [{f(lo, dec)}; {f(hi, dec)}]"


def dic(x, lo, hi, dec=3):
    return f"{f(x, dec, True)} [{f(lo, dec, True)}; {f(hi, dec, True)}]"


def pv(p):
    if p is None or (isinstance(p, float) and np.isnan(p)):
        return "—"
    return "< 0,01" if p < 0.01 else es(p, 2)


def veredicto(v):
    return {"Sí": "Mejor", "Peor": "Peor", "No": "Sin diferencia"}.get(str(v), "—")


def nombre(m):
    return {MEDIA: "Media 4 semanas", MEDIA_ATN: "Media estacional", "Regresión lineal (Ridge)": "Lineal (Ridge / Poisson)"}.get(m, m)


class Inf(iw.Informe):
    """El salto de página va en el propio título, así no sale una página en blanco si la anterior está llena."""

    def h1(self, texto, salto=True):
        p = super().h1(texto, salto=False)
        if salto:
            p.paragraph_format.page_break_before = True
        return p


# ---------------------------------------------------------------- portada y contenido
def portada(w, rango):
    doc = w.doc
    for _ in range(5):
        doc.add_paragraph()
    p = doc.add_paragraph()
    r = p.add_run("PROYECTO DE ANALÍTICA PREDICTIVA")
    r.font.size, r.bold, r.font.color.rgb = Pt(11), True, iw.NARANJA
    p = doc.add_paragraph()
    r = p.add_run("Predicción de llamadas, tiempos de atención, rellamada y no solución en el servicio de Atención")
    r.font.size, r.bold, r.font.color.rgb = Pt(26), True, iw.TINTA
    p.paragraph_format.space_after = Pt(4)
    p = doc.add_paragraph()
    r = p.add_run("Yoigo · MásMóvil · 8 colas de Atención")
    r.font.size, r.font.color.rgb = Pt(15), iw.TINTA2
    pb = OxmlElement("w:pBdr")
    b = OxmlElement("w:bottom")
    for k, v in (("val", "single"), ("sz", "18"), ("space", "8"), ("color", "EB6834")):
        b.set(qn(f"w:{k}"), v)
    pb.append(b)
    p._p.get_or_add_pPr().append(pb)
    p.paragraph_format.space_after = Pt(18)
    for linea in (f"Datos: {rango} · fuente mm-datamart-kd.ATC.genesys_cloud_agent_kpi",
                  "Estructura: antecedentes, problema, pregunta problema, objetivos, justificación, hipótesis, marco teórico, marco metodológico "
                  "(procedimiento y resultados), cronograma y fuentes",
                  f"Generado el {time.strftime('%d/%m/%Y')}"):
        q = doc.add_paragraph()
        r = q.add_run(linea)
        r.font.size, r.font.color.rgb = Pt(12), iw.TINTA2
        q.paragraph_format.space_after = Pt(4)


def contenido(w):
    w.h1("Contenido")
    for n, t in enumerate(["Antecedentes", "Problema", "Pregunta problema", "Objetivos", "Justificación", "Hipótesis", "Marco teórico",
                           "Marco metodológico", "Cronograma", "Fuentes"], start=1):
        par = w.doc.add_paragraph()
        iw.texto_con_negrita(par, f"**{n}.**  {t}", 11.5)
        par.paragraph_format.space_after = Pt(5)
    w.p("")
    w.callout("Cómo leer las cifras", [
        "**Intervalos de confianza:** entre corchetes, del 95 %, por bootstrap de bloques (se remuestrean días u orígenes enteros).",
        "**\"Mejor\", \"Peor\" o \"Sin diferencia\":** el intervalo de la diferencia con la referencia no contiene el 0 y el p corregido por Holm es menor que 0,05.",
        "**AUC:** probabilidad de que una llamada con el evento reciba más riesgo que una sin él. 0,5 es el azar y 1 es perfecto.",
        "**Error:** suma de |proyectado − real| dividida por la suma de lo real (WAPE). Menos es mejor.",
        "**RELL 24 h / 72 h:** la misma persona vuelve a llamar en las 24 o 72 horas siguientes. **No solución:** respuesta 2 de la pregunta answer_2 de la encuesta.",
    ])


# ---------------------------------------------------------------- 1 a 6
def antecedentes(w, d, tot):
    w.h1("1. Antecedentes")
    w.h2("1.1 Contexto")
    w.p("El servicio de Atención al cliente de Yoigo y MásMóvil se presta por teléfono a través de Genesys Cloud. Cada llamada atendida deja un registro "
        f"por tramo de agente en la tabla `mm-datamart-kd.ATC.genesys_cloud_agent_kpi` de BigQuery: {es(d['filas'], 0)} filas y {len(d['esquema'])} columnas "
        "entre el 01/01/2026 y el 04/11/2026, con tiempos (timbre, espera, conversación, postllamada), transferencias, abandonos, rellamadas y la respuesta "
        "a una encuesta de satisfacción. El proyecto trabaja con las **8 colas de Atención (ATENFIDE)** de las dos marcas, unas 4.500 llamadas atendidas al día.")
    w.figura(GRAF / "g01_volumen.png", "Llamadas atendidas por día en las 8 colas de Atención. El patrón semanal es muy marcado (fines de semana mucho más bajos).", ancho=16)
    w.p("En los centros de contacto el pronóstico del volumen y de la duración de las llamadas es la base de la planificación de turnos (Koole y Mandelbaum, 2002; "
        "Gans, Koole y Mandelbaum, 2003), y los indicadores de calidad (rellamada, resolución) se siguen junto a ellos. Una persona que vuelve a llamar por "
        "el mismo motivo es, a la vez, carga evitable y señal de que la primera llamada no resolvió.")
    w.h2("1.2 Trabajo previo")
    w.lista([
        "**Proyección de Atención (03/11/2026):** llamadas, AHT y TMO por intervalo de 15 minutos con regresión lineal (Ridge; Poisson en llamadas), gradient "
        "boosting y una media estacional, con un Excel de proyección que consume el portal de la empresa.",
        "**Análisis exploratorio:** estructura de la tabla, nulos, composición, patrones por día y hora, encuestas, duplicados y atípicos (informe de 28 páginas).",
        "**Hallazgos que condicionan el modelado:** un cambio de nivel en las llamadas el 12/03 (de 4.047 a 3.450 al día), 379 filas duplicadas exactas, "
        "fuerte estacionalidad semanal, festivos que bajan las llamadas entre un 61 % y un 82 %, y un cambio de hora que obliga a convertir UTC a hora de España.",
    ])
    w.figura(GRAF / "g17_tendencia.png", "Tendencia de llamadas y AHT por día (descomposición STL) y cambio de nivel probable.", ancho=12.5)
    w.h2("1.3 Lo que faltaba")
    w.lista([
        "Solo se proyectaban volúmenes y tiempos: **no había ningún modelo** de la rellamada a 24 h y 72 h ni de la no solución, que son los indicadores de calidad.",
        "Se usaba un conjunto corto de modelos sin comprobar si otros (XGBoost, redes neuronales) mejoraban, y **sin intervalos de confianza ni pruebas pareadas**: "
        "no se sabía si una diferencia de error era real o ruido.",
        "No se había cruzado la rellamada con el motivo y la resolución que registra Insights-YGMM, que podrían explicar buena parte de ella.",
    ])
    w.p(f"Para el trabajo se dispone de {es(tot['resp'], 0)} respuestas de la encuesta en las 8 colas, con un {es(tot['pns'], 1)} % de no solución.")


def problema(w):
    w.h1("2. Problema", salto=False)
    w.p("El servicio de Atención no puede anticipar con medida de su fiabilidad cuántas personas volverán a llamar, cuáles de las llamadas terminarán sin que "
        "el cliente perciba la solución, ni qué modelo de predicción conviene usar para cada indicador. Esto se traduce en tres dificultades concretas:")
    w.lista([
        "**Planificación:** sin una proyección de rellamadas, la carga que generan las llamadas no resueltas aparece como volumen \"imprevisto\".",
        "**Calidad:** no se sabe qué llamadas tienen más riesgo de repetirse ni de dejar al cliente sin solución, y por tanto no se puede actuar sobre ellas.",
        "**Decisión técnica:** la elección del modelo se hace sin evidencia estadística. Los modelos complejos (gradient boosting, XGBoost, redes neuronales) "
        "no siempre mejoran a una referencia sencilla y su coste de mantenimiento es mayor.",
    ])
    w.callout("Qué hace difícil el problema", [
        "Solo hay 10 meses de historia y un único cambio de nivel en marzo.",
        "La rellamada y la no solución dependen de factores que la tabla no recoge (incidencias, averías, facturas del cliente).",
        "La encuesta la contestan pocos clientes (alrededor del 3 % de las llamadas con encuesta pedida) y la muestra puede estar sesgada hacia quien tiene algo que decir.",
        "Las llamadas de un mismo día no son independientes: las pruebas estadísticas habituales darían una falsa seguridad.",
    ])


def pregunta(w):
    w.h1("3. Pregunta problema", salto=False)
    w.callout("Pregunta principal", [
        "¿Con qué precisión pueden predecirse la rellamada a 24 h y 72 h y la no solución, por llamada y como total semanal, y qué modelo de predicción es el "
        "que mejor ajusta frente a una referencia sencilla, de forma estadísticamente demostrable?"
    ], color="2A78D6")
    w.p("De ella derivan cinco preguntas específicas:")
    w.lista([
        "¿Los modelos que usan el historial del cliente y del agente distinguen mejor las llamadas que se repiten que la media de las últimas 4 semanas?",
        "¿Los modelos no lineales (gradient boosting, XGBoost, red neuronal) mejoran a la regresión lineal en llamadas, AHT y TMO?",
        "¿Qué aporta la información posterior a la llamada (motivo, resolución, sentimiento) a la predicción de la rellamada y de la no solución?",
        "¿Cuántas rellamadas y cuántas no soluciones habrá por semana, y con qué error?",
        "¿Se puede predecir la no solución de cada agente mejor que con su tasa observada?",
    ], numerada=True)


def objetivos(w):
    w.h1("4. Objetivos", salto=False)
    w.h2("4.1 Objetivo general")
    w.p("Construir y validar, con datos reales de Atención, modelos de predicción de la rellamada (24 h y 72 h) y de la no solución, y seleccionar para "
        "cada indicador el modelo de menor error de entre varios candidatos mediante una validación en orden temporal con inferencia estadística.")
    w.h2("4.2 Objetivos específicos")
    w.tabla(["#", "Objetivo", "Cómo se mide que se cumplió"], [
        ["1", "Limpiar y documentar la tabla origen (duplicados, nulos, huecos de volumen)", "Reglas en `limpieza.py` y su efecto contado"],
        ["2", "Predecir la rellamada a 24 h y 72 h por llamada y como total semanal", "AUC, log-loss, calibración; error semanal y por cola y día"],
        ["3", "Comparar cinco modelos: media de 4 semanas, regresión logística, gradient boosting, XGBoost y red neuronal",
         "Mismo conjunto de datos, variables y ventanas de prueba"],
        ["4", "Probar XGBoost y red neuronal también en llamadas, AHT y TMO", "Error por intervalo en 3 orígenes de 4 semanas"],
        ["5", "Cuantificar el efecto de motivo, resolución y sentimiento (Insights-YGMM)", "Cambio del AUC con su intervalo, paso a paso"],
        ["6", "Predecir la no solución (answer_2) por llamada, por cola y día y por agente", "AUC, error semanal, cobertura de intervalos"],
        ["7", "Dar intervalos de confianza y pruebas pareadas a todas las comparaciones", "Bootstrap de bloques, Wilcoxon por bloque y Holm"],
        ["8", "Dejar el trabajo reproducible", "`requirements.txt`, `LEEME.md` y scripts por etapa"],
    ], [0.8, 8.2, 8.0], ["c", "l", "l"], tam=8.5, titulo="Objetivos específicos.")


def justificacion(w):
    w.h1("5. Justificación", salto=False)
    w.h2("5.1 Operativa")
    w.p("Cada rellamada evitable es una llamada que el servicio atiende dos veces. Saber cuántas habrá por semana permite incluirlas en la planificación de "
        "turnos, y saber cuáles tienen más riesgo permite actuar sobre ellas (por ejemplo, en el seguimiento o la formación del agente). El 10 % de llamadas de mayor "
        "riesgo según el modelo con Insights vuelve a llamar en 24 h el 30 % de las veces frente al 10,5 % medio (véase 8.10): es una prioridad accionable.")
    w.h2("5.2 Metodológica")
    w.p("Elegir un modelo por el valor del error de una sola prueba lleva con frecuencia a elegir por azar. Este trabajo compara los modelos con **bootstrap por bloques, "
        "pruebas pareadas y corrección de Holm**, y demuestra que en varios casos la referencia sencilla no es peor que un modelo complejo. Esa conclusión, "
        "que evita mantener modelos innecesarios, solo puede sostenerse con la evidencia estadística que aquí se aporta.")
    w.h2("5.3 Académica")
    w.p("El proyecto reúne en un caso real los elementos de un trabajo de analítica predictiva: definición operativa de los indicadores, limpieza justificada, validación "
        "sin fuga de información, comparación de familias de modelos (lineales, árboles, redes neuronales y modelos jerárquicos) e inferencia sobre las diferencias. Es "
        "reproducible de principio a fin y deja constancia de lo que no funcionó, que es parte del resultado.")
    w.h2("5.4 Alcance")
    w.lista([
        "**Incluye:** 8 colas de Atención de Yoigo y MásMóvil desde el 01/01/2026; rellamada 24 h y 72 h, no solución, llamadas, AHT y TMO.",
        "**No incluye:** otras áreas de la empresa, causas externas a la tabla (averías, facturas) ni la puesta en producción de las predicciones.",
    ])


def hipotesis(w):
    w.h1("6. Hipótesis", salto=False)
    w.p("Cada hipótesis se contrasta con el resultado de la validación temporal. Una diferencia se considera real cuando el intervalo de confianza de la "
        "diferencia con la referencia no contiene el 0 y el p de Holm es menor que 0,05. El veredicto está en el apartado 8.12.")
    w.tabla(["", "Hipótesis", "Cómo se contrasta"], [
        ["H1", "Los modelos con historial del cliente y del agente distinguen mejor la rellamada y la no solución por llamada que la media de las últimas 4 semanas",
         "AUC con IC 95 % frente a la referencia"],
        ["H2", "Los modelos no lineales (gradient boosting, XGBoost, red neuronal) reducen el error de llamadas, AHT y TMO respecto a la regresión lineal",
         "Error por intervalo, diferencia pareada con IC"],
        ["H3", "El gradient boosting estima el total semanal de rellamadas con menos error que la media de las 4 últimas semanas",
         "Error semanal, 7 orígenes, diferencia pareada"],
        ["H4", "La información posterior a la llamada (motivo, resolución, sentimiento) mejora de forma apreciable la predicción", "Δ AUC con y sin Insights, por pasos"],
        ["H5", "La tasa de no solución por agente suavizada con un modelo jerárquico beta-binomial predice mejor que la tasa cruda del agente",
         "Log-verosimilitud y cobertura de los intervalos"],
        ["H6", "El suavizado exponencial y el nivel local de Kalman mejoran a la media de 4 semanas en la tasa semanal de no solución", "Error semanal, diferencia pareada"],
    ], [1.0, 11.0, 5.0], ["c", "l", "l"], tam=8.5, titulo="Hipótesis del trabajo.")


# ---------------------------------------------------------------- 7. marco teórico
def marco_teorico(w):
    w.h1("7. Marco teórico")
    w.h2("7.1 Los indicadores")
    w.tabla(["Indicador", "Definición operativa en este trabajo", "Para qué sirve"], [
        ["Llamadas", "Entrantes atendidas por intervalo de 15 minutos", "Dimensionar turnos"],
        ["AHT", "Espera + conversación + postllamada, sin el timbre (por llamada, en segundos)", "Carga de trabajo por llamada"],
        ["TMO", "Timbre + espera + conversación + postllamada", "Carga de trabajo con el timbre"],
        ["Rellamada 24 h", "`redial_attended_service_24h_kpi`: la persona vuelve a llamar al mismo servicio en 24 h", "Calidad y carga evitable"],
        ["Rellamada 72 h", "`redial_customer_operations_72h_kpi_eval`: lo mismo en 72 h; nulo = no evaluada", "Calidad a medio plazo"],
        ["No solución", "answer_2 = 2 entre las respuestas 1 y 2 de la encuesta (solo entrantes y solo quien responde)", "Percepción de resolución"],
    ], [2.8, 9.5, 4.7], ["l", "l", "l"], tam=8.5, titulo="Definiciones. AHT y TMO se mantienen como en el proyecto hasta que el equipo confirme su definición.")
    w.p("La **rellamada** se estudia en la literatura de centros de contacto como el reverso de la resolución en el primer contacto: si el problema no se resolvió, "
        "el cliente vuelve (Gans et al., 2003). La **no solución**, en cambio, es una percepción declarada en la encuesta y no un hecho observado, de modo "
        "que puede diferir de la rellamada.")
    w.h2("7.2 Pronóstico de series temporales")
    w.p("Las llamadas por intervalo tienen estacionalidad diaria y semanal, festivos y un nivel que cambia con el tiempo. Los enfoques habituales son la media "
        "estacional, los modelos de regresión con variables de calendario y los de espacio de estados (Hyndman y Athanasopoulos, 2021; Durbin y Koopman, 2012). La "
        "descomposición STL (Cleveland et al., 1990) separa tendencia, efecto semanal y resto. En el recuento de llamadas, Brown et al. (2005) muestran que la "
        "varianza supera a la de Poisson, algo que aquí se confirma (2,21 veces la media).")
    w.p("**Suavizado exponencial y nivel local de Kalman.** El primero pondera más lo reciente; el segundo (Kalman, 1960) estima un nivel que cambia lentamente y se "
        "actualiza con cada observación. Ambos se probaron para la tasa de no solución.")
    w.h2("7.3 Modelos de predicción")
    w.tabla(["Modelo", "Idea", "Referencias"], [
        ["Media de las últimas 4 semanas", "El mismo día de la semana de las 4 semanas anteriores. Es la referencia: si un modelo no la supera, no merece su complejidad", "Hyndman y Athanasopoulos (2021)"],
        ["Regresión lineal / Ridge / Poisson / logística", "Combinación lineal de variables; Ridge penaliza coeficientes grandes; Poisson modela conteos; la logística modela la probabilidad de un evento",
         "Hoerl y Kennard (1970); Hosmer et al. (2013)"],
        ["Gradient boosting", "Suma de muchos árboles pequeños, cada uno corrige el error de los anteriores", "Friedman (2001)"],
        ["XGBoost", "Gradient boosting con regularización y aproximaciones para ir más rápido", "Chen y Guestrin (2016)"],
        ["Red neuronal (perceptrón multicapa)", "Capas de unidades no lineales entrenadas por retropropagación", "Rumelhart et al. (1986)"],
        ["Beta-binomial jerárquico", "Tasa de cada agente \"encogida\" hacia la de su cola según los datos que tenga (empirical Bayes)", "Efron y Morris (1975); Gelman et al. (2013)"],
    ], [4.2, 8.2, 4.6], ["l", "l", "l"], tam=8, titulo="Modelos y su fundamento.")
    w.p("En datos tabulares de tamaño medio, los árboles con boosting suelen igualar o superar a las redes neuronales (Grinsztajn et al., 2022). Por eso se incluyó "
        "una red neuronal solo como prueba de si hay estructura que los árboles no captan, no como candidato preferente.")
    w.h2("7.4 Medidas de evaluación")
    w.lista([
        "**AUC** (Hanley y McNeil, 1982): capacidad de ordenar; no depende del umbral.",
        "**Log-loss y Brier** (Brier, 1950): penalizan probabilidades mal calibradas.",
        "**Calibración** (Niculescu-Mizil y Caruana, 2005): si el 20 % de probabilidad predicha se cumple el 20 % de las veces.",
        "**WAPE** (Hyndman y Koehler, 2006): suma de errores absolutos dividida por la suma de lo real; es estable cuando hay valores bajos.",
        "**Lift:** cuántas veces más frecuente es el evento en el 5 %, 10 %, 20 % y 50 % de llamadas de mayor riesgo que en el total.",
    ])
    w.h2("7.5 Validación e inferencia")
    w.p("La validación debe respetar el tiempo: se entrena con el pasado y se prueba en el futuro (Tashman, 2000). Para medir la incertidumbre cuando las observaciones de "
        "un mismo día están relacionadas se usa el **bootstrap por bloques** (Künsch, 1989; Efron y Tibshirani, 1993), que remuestrea días enteros. La comparación entre "
        "modelos es **pareada** (todos se evalúan sobre las mismas filas), se complementa con la prueba de rangos con signo de Wilcoxon (1945) y, al comparar varios "
        "modelos a la vez, con la corrección de Holm (1979) para no dar por buenas diferencias que son azar.")


# ---------------------------------------------------------------- 8. marco metodológico
def metodologico(w, a, d):
    w.h1("8. Marco metodológico")
    w.p("Este capítulo recoge el procedimiento completo, paso a paso, y los resultados de cada etapa con sus gráficas.")
    w.h2("8.1 Tipo y diseño")
    w.p("Investigación **cuantitativa, aplicada y predictiva**, con datos observacionales retrospectivos. El diseño es un **backtest en orden temporal**: se entrena con "
        "lo anterior a una fecha (el origen) y se mide el error en las semanas siguientes. No hay grupo de control ni intervención.")
    w.h2("8.2 Fuentes y población")
    w.tabla(["Elemento", "Detalle"], [
        ["Tabla principal", "`mm-datamart-kd.ATC.genesys_cloud_agent_kpi` (BigQuery, por el DSN ODBC `BQCOL`): un tramo de agente por fila"],
        ["Población", "Entrantes atendidas de las 8 colas ATENFIDE de Yoigo y MásMóvil desde el 01/01/2026 (unas 4.500 al día)"],
        ["Motivo, resolución y sentimiento", "`mo-vendor-management-reporting.JZZBOGOTA.Insights-YGMM`, cruzada por `conversation_id` + `_` + `agent_step_order`; solo desde el 05/08/2026"],
        ["Encuesta", "Respuestas answer_1 y answer_2 de la propia tabla; no solución = answer_2 = 2 entre las respuestas 1 y 2"],
        ["Hora", "Intervalos de 15 minutos en hora de España (conversión de UTC verificada en los dos cambios de hora)"],
    ], [4.2, 12.8], ["l", "l"], tam=8.5, titulo="Fuentes y población.")
    w.figura(GRAF / "g18_cambio_de_hora.png", "Perfil horario antes y después de los cambios de hora, en UTC y convertido a hora de España: tras la conversión los dos perfiles coinciden.", ancho=13.5)
    w.h2("8.3 Limpieza de los datos")
    w.tabla(["Regla", "Cómo se aplica", "Efecto"], [
        ["Duplicados", "Solo se eliminan las filas idénticas en las 140 columnas; si cambia alguna, ya no son lo mismo", "379 filas menos; el 28/06 pasa de 2.670 a 2.517 llamadas"],
        ["Duplicados que difieren", "Se conservan todos (decisión explícita: indican algo distinto, por ejemplo la rellamada)", "3.205 pares conservados"],
        ["Nulos de AHT y TMO", "Suma de sus componentes; si no hay ninguno, promedio de los días anteriores de la misma cola", "Hoy no se dispara"],
        ["Rellamada nula", "En una llamada atendida, 0 (24 h); en 72 h se excluye por ser \"no evaluada\"", "Evita contar como 0 lo no medido"],
        ["Huecos del volumen", "Con evidencia de llamadas ese día e intervalo (abandonadas), promedio de 4 semanas; si no, 0", "12 imputados y 121 a 0"],
        ["Días a medio cargar", "Se descarta el último día si está por debajo del 85 % de lo habitual en su día de la semana", "El 04/11 queda fuera"],
        ["Madurez de la rellamada", "Se descartan los últimos 1 día (24 h) o 3 días (72 h)", "Evita aprender una caída falsa"],
    ], [3.4, 9.0, 4.6], ["l", "l", "l"], tam=8, titulo="Reglas de limpieza y su efecto.")
    w.figura(GRAF / "g20_efecto_semanal.png", "Efecto del día de la semana sobre el volumen de llamadas.", ancho=11)
    w.h2("8.4 Variables")
    w.tabla(["Grupo", "Variables", "Se usa en"], [
        ["Calendario", "Hora, cuarto de hora, día de la semana, mes, festivo, día del mes, tendencia", "Todos los indicadores"],
        ["De la llamada", "Cola, tiempos (en logaritmo), transferencia, tipo de desconexión, segmento y tipo de facturación", "Rellamada y no solución"],
        ["Historial del cliente", "Llamadas previas a 1, 7, 30 y 90 días, horas desde la anterior, tasa de rellamada ya madura, misma cola que la anterior", "Rellamada y no solución"],
        ["Eventos del cliente", "Abandonos y llamadas salientes a 1, 7 y 30 días", "Rellamada y no solución"],
        ["Agente", "Llamadas del agente y su tasa pasada de rellamada o no solución (días 60 a 3 antes de la llamada)", "Rellamada y no solución"],
        ["Insights-YGMM (posterior a la llamada)", "Motivos 1, 2 y 3, si se resolvió, estado de resolución, sentimiento inicial y final", "Solo en el cruce 8.10"],
    ], [3.6, 9.6, 3.8], ["l", "l", "l"], tam=8, titulo="Variables por grupo.")
    w.p("Todas las variables del historial se calculan **solo con lo ocurrido antes de cada llamada** (ventanas que solo miran las filas anteriores del mismo cliente o agente), para no filtrar el futuro.")
    w.h2("8.5 Modelos y regla de elección")
    w.p("Se prueban cinco modelos con los mismos datos, las mismas variables y las mismas ventanas: **media de las últimas 4 semanas** (referencia), **regresión lineal o "
        "logística** (Ridge, Poisson o logística según el indicador), **gradient boosting** (`HistGradientBoosting`), **XGBoost** y **red neuronal MLP** (promedio de 3 semillas). "
        "En el nivel por llamada se añadió un experimento por pasos para ver cuánto aporta cada grupo de variables.")
    w.callout("Regla de elección del modelo (decisión del equipo)", [
        "Se elige el modelo de **menor error** en el backtest del total semanal. Cuando la diferencia con la referencia no es estadísticamente significativa, se informa, porque "
        "con pocas semanas de prueba el \"mejor\" puede cambiar con otros datos.",
    ])
    w.h2("8.6 Validación")
    w.figura(GRAF / "g02_validacion.png", "Esquema de la validación en orden temporal con orígenes consecutivos.", ancho=15.5)
    w.lista([
        "**Por llamada (nivel 1):** se entrena con lo anterior y se prueba en las 4 últimas semanas completas.",
        "**Por cola y día / total semanal (nivel 2):** tasa por cola y día con expansión binomial y pesos, **8 orígenes semanales**; características directas para cada horizonte.",
        "**Llamadas, AHT y TMO:** 3 orígenes de 4 semanas (−12, −8 y −4 semanas).",
        "**Ponderación:** recencia con media vida de 56 días, igual para todos los modelos.",
    ])
    w.h2("8.7 Estadística de las comparaciones")
    w.p("Cada comparación con la referencia se hace con **bootstrap por bloques** (2.000 réplicas para los errores y 500 para el AUC): se remuestrean días u orígenes enteros, se "
        "recalcula la métrica para todos los modelos sobre las mismas filas y se mira la diferencia. Se informa el intervalo del 95 %, el p bootstrap, el p de Wilcoxon "
        "por bloque y el p corregido por Holm. \"Mejor\" o \"Peor\" requiere un intervalo que no incluya el 0 y un p de Holm menor que 0,05.")
    resultados_atencion(w, a)
    resultados_rellamada(w, a)
    resultados_insights(w, a)
    resultados_ns(w, a)
    contraste(w, a)
    procedimiento(w)
    limites(w)


def resultados_atencion(w, a):
    res, est = a["res_at"], a["est_at"]
    w.h2("8.8 Resultados: llamadas, AHT y TMO")
    w.p("XGBoost y la red neuronal se añadieron a la proyección existente (media estacional, Ridge/Poisson y gradient boosting).")
    filas = []
    for m in [MEDIA_ATN, "Regresión lineal (Ridge)", "Gradient boosting", "XGBoost", "Red neuronal (MLP)"]:
        fila = [nombre(m)]
        for ind in ("Llamadas", "AHT", "TMO"):
            r = res[(res["Indicador"] == ind) & (res["Modelo"] == m)].iloc[0]
            fila.append(f"{f(r['Error intervalo %'], 2)} %")
        filas.append(fila)
    w.tabla(["Modelo", "Llamadas", "AHT", "TMO"], filas, [6.5, 3.5, 3.5, 3.5], ["l", "r", "r", "r"], titulo="Error por intervalo (media de 3 orígenes; menos es mejor).")
    w.figura(GRAF / "g03_atencion_error.png", "Error por intervalo de 15 minutos de cada modelo, con su intervalo de confianza del 95 %.", ancho=16.5)
    filas = []
    for ind in ("Llamadas", "AHT", "TMO"):
        for m in ["Regresión lineal (Ridge)", "Gradient boosting", "XGBoost", "Red neuronal (MLP)"]:
            r = est[(est["Indicador"] == ind) & (est["Modelo"] == m) & (est["Comparado con"] == MEDIA_ATN)].iloc[0]
            filas.append([ind, nombre(m), f"{f(r['Error %'], 1)} % [{f(r['Error IC95 inf'], 1)}; {f(r['Error IC95 sup'], 1)}]",
                          dic(r["Δ error vs ref (pp)"], r["Δ IC95 inf"], r["Δ IC95 sup"], 2), pv(r["p Holm"]), veredicto(r["Mejor que la referencia"])])
    w.tabla(["Indicador", "Modelo", "Error % [IC 95 %]", "Δ frente a la media (pp)", "p Holm", "Veredicto"], filas, [1.8, 3.6, 3.8, 4.0, 1.5, 2.3],
            ["l", "l", "r", "r", "r", "l"], tam=7.5, titulo="Estadística pareada frente a la media estacional (Δ negativo = mejor).")
    w.figura(GRAF / "g04_atencion_delta.png", "Cambio del error frente a la media estacional con su intervalo. A la izquierda del 0, mejor que la media.", ancho=16.5)
    w.callout("Lectura", [
        "**AHT y TMO:** la regresión lineal es significativamente mejor que la media (alrededor de 1 punto) y que XGBoost y la red neuronal.",
        "**Llamadas:** ningún modelo supera de forma significativa a la media estacional; el error de 15 % a 16 % por intervalo está cerca del ruido propio de contar unas 60 llamadas.",
        "**Decisión:** la regresión lineal (Ridge; Poisson en llamadas) es la mejor o empata con la mejor. No hace falta cambiarla por XGBoost ni por una red neuronal.",
    ])


def resultados_rellamada(w, a):
    n1s, n2 = a["n1s"], a["n2"]
    w.h2("8.9 Resultados: rellamada a 24 h y 72 h")
    w.p("**Por llamada.** Se predice la probabilidad de que cada llamada atendida tenga rellamada, con el historial del cliente y del agente y datos de la propia llamada.")
    filas = []
    for m in MODELOS:
        fila = [nombre(m)]
        for obj in ("24h", "72h"):
            r = n1s[(n1s["Objetivo"] == obj) & (n1s["Modelo"] == m) & (n1s["Comparado con"] == MEDIA)].iloc[0]
            fila.append(ic(r["AUC"], r["AUC IC95 inf"], r["AUC IC95 sup"]))
            fila.append("—" if m == MEDIA else ("Mejor" if str(r["Mejora AUC significativa"]) == "Sí" else "Sin diferencia"))
        filas.append(fila)
    w.tabla(["Modelo", "AUC 24 h [IC 95 %]", "Frente a la media", "AUC 72 h [IC 95 %]", "Frente a la media"], filas, [3.8, 4.4, 2.2, 4.4, 2.2],
            ["l", "r", "l", "r", "l"], tam=8, titulo="AUC por llamada en las 4 últimas semanas.")
    w.figura(GRAF / "g05_auc_rellamada.png", "AUC por llamada con intervalo de confianza. La línea de puntos es el azar (0,5).", ancho=16)
    w.p("Todos los modelos superan a la referencia. El gradient boosting es el mejor en 24 h (0,679) y está empatado con XGBoost en 72 h. Con los datos disponibles el AUC "
        "se queda en 0,66 a 0,68, es decir, **moderado**: más variables del mismo tipo no lo subirían, y la información que probablemente falta (incidencias, averías, facturas) no está en la tabla.")
    w.figura(GRAF / "g06_importancia.png", "Variables que más pesan en el gradient boosting (caída del AUC al barajar cada una).", ancho=16)
    w.p("**Total semanal y por cola y día.** El segundo nivel responde a cuántas rellamadas habrá. Se predice la tasa de rellamada de cada cola y día y se multiplica por las llamadas esperadas.")
    filas = []
    for obj in ("24h", "72h"):
        for m in MODELOS:
            r = n2[(n2["Objetivo"] == obj) & (n2["Modelo"] == m)].iloc[0]
            filas.append([obj.replace("h", " h"), nombre(m), f"{f(r['WAPE semana (total) %'], 2)} %", f"{f(r['WAPE cola-día %'], 2)} %", f(r["Sesgo %"], 1, True) + " %"])
    w.tabla(["Rell.", "Modelo", "Error semanal (total)", "Error por cola y día", "Sesgo"], filas, [1.6, 4.6, 3.8, 3.8, 2.6], ["l", "l", "r", "r", "r"], tam=8,
            titulo="Error de la rellamada. 22 semanas evaluadas en 8 orígenes (menos es mejor).")
    w.figura(GRAF / "g07_error_rellamada.png", "Error del total semanal (izquierda) y por cola y día (derecha), con intervalo de confianza.", ancho=16)
    w.callout("Lectura", [
        "En el **total semanal** el error es del 2,3 % al 3 % con la media, el gradient boosting o la red en 72 h: **ninguno mejora a la media de forma significativa** "
        "(el gradient boosting baja 0,15 puntos en 24 h, intervalo [−0,83; +0,52]).",
        "Por **cola y día**, los árboles son significativamente peores que la media (12,2 % frente a 9,9 % en 24 h).",
        "El modelo de menor error en el total semanal es el **gradient boosting** (2,79 % en 24 h y 2,28 % en 72 h); es el que usa la proyección, sabiendo que no se distingue de la media.",
    ])
    w.figura(GRAF / "g08_proyeccion_rellamada.png", "Proyección de rellamadas por día para las 4 semanas siguientes (gradient boosting).", ancho=16)


def resultados_insights(w, a):
    ins, insE = a["ins"], a["insE"]
    w.h2("8.10 Resultados: cruce con Insights-YGMM")
    w.p("Insights-YGMM aporta el motivo (1, 2 y 3), si se resolvió, el estado de resolución y el sentimiento. Solo guarda unos 3 meses (desde el 05/08/2026), así que este experimento usa menos historia. "
        "Son variables que se conocen **después de la llamada**: sirven para puntuar el riesgo una vez terminada, no para proyectar volúmenes futuros.")
    filas = []
    for m in MODELOS:
        fila = [nombre(m)]
        for obj in ("24h", "72h"):
            r = a["insE"][(a["insE"]["Objetivo"] == obj) & (a["insE"]["Comparación"].str.startswith("Modelos")) & (a["insE"]["Modelo"] == m)]
            fila.append(ic(r.iloc[0]["AUC"], r.iloc[0]["AUC IC95 inf"], r.iloc[0]["AUC IC95 sup"]) if len(r) else "—")
        filas.append(fila)
    w.tabla(["Modelo", "AUC 24 h [IC 95 %]", "AUC 72 h [IC 95 %]"], filas, [5.0, 6.0, 6.0], ["l", "r", "r"], tam=8, titulo="AUC por llamada con Insights.")
    w.figura(GRAF / "g09_insights_pasos.png", "Mejora del AUC al añadir cada grupo de variables de Insights.", ancho=15)
    w.figura(GRAF / "g10_lift_rellamada.png", "Izquierda: tasa de rellamada según el riesgo que da el modelo. Derecha: calibración por deciles.", ancho=16)
    w.callout("Lectura", [
        "El AUC sube a **0,73** en 24 h y **0,72** en 72 h (+0,06, intervalo estrecho): hay señal en el motivo y la resolución, pero el techo sigue siendo moderado.",
        "El 5 % de llamadas de mayor riesgo vuelve a llamar en 24 h el 36 % de las veces; el 10 % de menor riesgo, solo el 2 %. Las probabilidades están bien calibradas.",
        "Las llamadas que Insights marca como no resueltas rellaman en 24 h el 18,0 % de las veces frente al 8,9 % de las resueltas (33,1 % frente a 19,7 % en 72 h).",
    ])


def resultados_ns(w, a):
    w.h2("8.11 Resultados: no solución")
    w.p("**Definición.** No solución = answer_2 = 2 / (answer_2 = 2 + answer_2 = 1), en llamadas entrantes y solo entre quienes responden la encuesta. La tasa media es del "
        f"{es(a['tot']['pns'], 1)} % ({es(a['tot']['ns'], 0)} de {es(a['tot']['resp'], 0)} respuestas) y varía poco entre colas (16 % a 23 %).")
    w.figura(GRAF / "g11_ns_serie.png", "Tasa diaria de no solución, media de 7 días y proyección con el modelo elegido (regresión logística). Se omiten los primeros días de enero por tener muy pocas respuestas.", ancho=16)
    w.p("**Por llamada.** El AUC de los modelos con historial del cliente y del agente es moderado; con motivo, resolución y sentimiento de Insights sube a 0,91.")
    e1, ei = a["ns_e1"], a["ns_ei"]
    filas = []
    for m in MODELOS:
        r = e1[(e1["Comparación"].str.startswith("Modelos")) & (e1["Modelo"] == m)].iloc[0]
        r2 = ei[(ei["Comparación"].str.startswith("Modelos")) & (ei["Modelo"] == m)].iloc[0]
        filas.append([nombre(m), ic(r["AUC"], r["AUC IC95 inf"], r["AUC IC95 sup"]), ic(r2["AUC"], r2["AUC IC95 inf"], r2["AUC IC95 sup"])])
    w.tabla(["Modelo", "AUC sin Insights [IC 95 %]", "AUC con Insights [IC 95 %]"], filas, [4.8, 6.1, 6.1], ["l", "r", "r"], tam=8, titulo="AUC de la no solución por llamada.")
    w.figura(GRAF / "g12_ns_auc.png", "AUC con intervalo de confianza, sin y con Insights.", ancho=16)
    w.figura(GRAF / "g13_ns_lift.png", "Izquierda: % de no solución según el riesgo del modelo. Derecha: calibración.", ancho=16)
    w.callout("Cuidado con el 0,91", [
        "Con Insights el AUC se dispara porque la **resolución** y el **sentimiento** de Insights y la respuesta de la encuesta miden casi lo mismo: es acuerdo entre dos medidas del "
        "mismo hecho, no un pronóstico. Las llamadas que Insights marca como no resueltas son no solución el 66 % de las veces frente al 12 % de las resueltas.",
        "**Pendiente:** confirmar que Insights no se alimenta de la encuesta; si fuera así, el resultado sería circular.",
    ], color="EB6834")
    w.p("**Por cola y día y total semanal.**")
    n2 = a["ns_n2"]
    filas = [[nombre(r["Modelo"]), f"{f(r['WAPE semana (total) %'], 2)} %", f"{f(r['WAPE cola-día %'], 2)} %", f(r["Sesgo %"], 1, True) + " %"] for _, r in n2.iterrows()]
    w.tabla(["Modelo", "Error semanal (total)", "Error por cola y día", "Sesgo"], filas, [5.2, 4.2, 4.2, 3.4], ["l", "r", "r", "r"], tam=8,
            titulo="Error de la tasa de no solución (menos es mejor).")
    w.figura(GRAF / "g14_ns_error.png", "Error del total semanal y por cola y día, con intervalo de confianza.", ancho=16)
    w.p("La regresión logística tiene el menor error (4,0 % semanal frente al 4,3 % de la media), pero la diferencia **no es significativa**; gradient boosting y XGBoost son significativamente peores "
        "(sesgo del +9 % y +12 %). Se elige la logística por la regla de menor error, sabiendo que con estos datos equivale a la media.")
    w.p("**Series temporales y por agente.** Se probaron el suavizado exponencial y el nivel local de Kalman sobre la tasa semanal, y la tasa de no solución de cada agente con un modelo jerárquico beta-binomial "
        "(5 objetivos de 28 días sin solaparse, ventanas de 28, 56 y 84 días).")
    w.figura(GRAF / "g15_ns_extra.png", "Izquierda: error semanal de la tasa con series temporales. Derecha: cobertura de los intervalos por agente frente a la nominal.", ancho=16)
    w.figura(GRAF / "g16_ns_agentes.png", "Error de la predicción de la tasa por agente frente a usar la tasa de su cola (negativo = mejor).", ancho=11.5)
    w.callout("Lectura", [
        "Ni el suavizado exponencial (5,3 %) ni el filtro de Kalman (5,5 %) mejoran a la media de 4 semanas (4,3 %).",
        "**Por agente**, la tasa cruda es **peor** que usar la de la cola (hay más ruido que señal), y la tasa suavizada con beta-binomial es la mejor: "
        "mejora significativa con la ventana de 84 días y cobertura de intervalos cercana a la nominal (78 % y 93 % frente al 80 % y 95 %, mientras la cruda llega a 69 % y 84 %).",
        "Las diferencias reales entre agentes existen (desviación de unos 4 puntos), pero con las respuestas disponibles solo se estiman bien si se suavizan.",
    ])


def contraste(w, a):
    w.h2("8.12 Contraste de hipótesis y conclusiones")
    w.tabla(["", "Hipótesis", "Resultado", "Evidencia"], [
        ["H1", "Historial del cliente y agente mejor que la media (por llamada)", "**Se acepta**",
         "Todos los modelos superan a la media: AUC 0,66 a 0,68 frente a 0,54 en rellamada; 0,62 a 0,65 frente a 0,52 en no solución (IC sin solape)"],
        ["H2", "Los modelos no lineales mejoran a la lineal en llamadas, AHT y TMO", "**Se rechaza**",
         "La lineal es la mejor o está empatada; XGBoost y la red son significativamente peores en AHT y TMO"],
        ["H3", "Gradient boosting mejor que la media en el total semanal de rellamadas", "**No concluyente**",
         "2,79 % frente a 2,95 % (24 h), diferencia no significativa; por cola y día es peor"],
        ["H4", "Insights mejora de forma apreciable", "**Se acepta**",
         "+0,06 de AUC en rellamada; en no solución 0,65 a 0,91 con la salvedad de la posible circularidad"],
        ["H5", "Beta-binomial mejor que la tasa cruda por agente", "**Se acepta**",
         "Menor log-verosimilitud, significativa, y cobertura de intervalos cercana a la nominal"],
        ["H6", "Series temporales mejoran a la media en no solución", "**Se rechaza**", "Suavizado 5,3 % y Kalman 5,5 % frente a 4,3 % de la media"],
    ], [1.0, 5.6, 2.8, 7.6], ["c", "l", "l", "l"], tam=8, titulo="Contraste de hipótesis.")
    w.callout("Conclusiones", [
        "**La información limita más que el algoritmo.** Cinco modelos distintos empatan en rellamada y en no solución: lo que falta son datos (incidencias, averías, facturas), no un modelo mejor.",
        "**La referencia sencilla es difícil de batir.** En el total semanal y en llamadas, AHT y TMO, la media o la regresión lineal igualan o superan a los modelos complejos.",
        "**Insights aporta señal** a la rellamada (+0,06 de AUC), pero se conoce después de la llamada.",
        "**Por agente, suavizar es imprescindible:** la tasa cruda es peor que la de la cola.",
        "**La estadística evitó conclusiones falsas:** varias diferencias de décimas que parecían a favor de un modelo no resistieron el intervalo de confianza.",
    ])
    w.p("**Recomendación para elegir modelo:** mantener la regla de menor error, pero informar siempre si la diferencia con la referencia es significativa, medir en el nivel en que se usa "
        "la cifra (total semanal o cola y día) y reevaluar cada mes con datos nuevos antes de cambiar de modelo.")


def procedimiento(w):
    w.h2("8.13 Procedimiento reproducible")
    w.tabla(["Paso", "Script (carpeta codigo/)", "Qué produce"], [
        ["1", "`main.py`", "Proyección de llamadas, AHT y TMO y Excel que lee el portal"],
        ["2", "`eda.py`, `atipicos_duplicados.py`", "Análisis exploratorio, duplicados y atípicos (resultados/eda y atipicos)"],
        ["3", "`limpieza.py`", "Reglas de limpieza y consultas limpias"],
        ["4", "`tendencia.py`", "Tendencia, STL, efecto semanal y cambio de hora (resultados/tendencia)"],
        ["5", "`rellamada.py`", "Rellamada 24 h y 72 h (resultados/rellamada)"],
        ["6", "`rellamada.py --insights`", "Cruce con Insights-YGMM"],
        ["7", "`modelos_atencion.py`", "XGBoost y red neuronal en llamadas, AHT y TMO"],
        ["8", "`nosolucion.py` y `nosolucion_extra.py`", "No solución por llamada, cola y día, series y agentes"],
        ["9", "`estadistica.py`", "Intervalos y pruebas pareadas (lo usan los scripts anteriores)"],
        ["10", "`graficas_informe.py` e `informe_academico.py`", "Gráficas y este informe"],
    ], [1.2, 6.0, 9.8], ["c", "l", "l"], tam=8.5, titulo="Orden de ejecución. Los datos en caché permiten rehacerlo sin consultar BigQuery.")
    w.p("Librerías con versiones fijas en `requirements.txt` (Python 3.15: numpy, pandas, scipy, scikit-learn, xgboost, statsmodels, matplotlib, python-docx, pypyodbc). "
        "Las claves de acceso a BigQuery no se incluyen: solo la guía de configuración del DSN en `conexiones/`.")


def limites(w):
    w.h2("8.14 Límites")
    w.lista([
        "Solo hay 10 meses de historia y un único periodo de prueba; Insights-YGMM guarda unos 3 meses.",
        "Las comparaciones del total semanal se basan en pocas semanas (7 a 22): los intervalos son anchos y es fácil no detectar diferencias reales.",
        "La no solución viene de una encuesta que contesta una minoría; puede haber sesgo de respuesta.",
        "La mejora con Insights usa variables posteriores a la llamada y, en no solución, puede ser circular.",
        "La definición de AHT y TMO (qué columnas suman) está pendiente de confirmar por el equipo.",
        "Los datos son de clientes y de la empresa: antes de presentar fuera hay que confirmar el permiso y anonimizar nombres de colas, tablas y marcas.",
    ])


# ---------------------------------------------------------------- 9 y 10
def cronograma(w):
    w.h1("9. Cronograma")
    w.p("Las fases marcadas como hechas se corresponden con los resultados y archivos del proyecto (03 a 06/11/2026); las siguientes son una **propuesta** que se ajustará al avance real.")
    w.figura(GRAF / "g19_cronograma.png", "Cronograma del proyecto: fases realizadas y propuestas.", ancho=16)
    w.tabla(["Fase", "Actividades", "Fechas", "Estado"], [
        ["1", "Proyección de llamadas, AHT y TMO; Excel y portal", "03/11/2026", "Hecho"],
        ["2", "Análisis exploratorio, duplicados y atípicos", "04 a 05/11/2026", "Hecho"],
        ["3", "Limpieza (`limpieza.py`) y tendencia", "05/11/2026", "Hecho"],
        ["4", "Rellamada 24 h y 72 h y cruce con Insights-YGMM", "05/11/2026", "Hecho"],
        ["5", "XGBoost y red neuronal en llamadas, AHT y TMO", "05/11/2026", "Hecho"],
        ["6", "No solución: por llamada, cola y día, series y agentes", "06/11/2026", "Hecho"],
        ["7", "Intervalos, pruebas pareadas, `requirements.txt` y `LEEME.md`", "05 a 06/11/2026", "Hecho"],
        ["8", "Informes y reorganización del proyecto", "05 a 06/11/2026", "Hecho"],
        ["9", "Confirmar definición de AHT / TMO y origen de Insights", "09 a 13/11/2026", "Propuesto"],
        ["10", "Subir las proyecciones a BigQuery y programarlas; reautorizar el DSN", "16 a 27/11/2026", "Propuesto"],
        ["11", "Presentación del proyecto", "30/11 a 04/12/2026", "Propuesto"],
        ["12", "Primera revisión mensual de los modelos con datos nuevos", "07 a 11/12/2026", "Propuesto"],
    ], [1.2, 9.0, 3.8, 3.0], ["c", "l", "l", "l"], tam=8.5, titulo="Fases del proyecto.")


FUENTES = [
    "Brier, G. W. (1950). Verification of forecasts expressed in terms of probability. Monthly Weather Review, 78(1), 1–3.",
    "Brown, L., Gans, N., Mandelbaum, A., Sakov, A., Shen, H., Zeltyn, S., & Zhao, L. (2005). Statistical analysis of a telephone call center: A queueing-science perspective. Journal of the American Statistical Association, 100(469), 36–50.",
    "Chen, T., & Guestrin, C. (2016). XGBoost: A scalable tree boosting system. Proceedings of the 22nd ACM SIGKDD International Conference on Knowledge Discovery and Data Mining, 785–794.",
    "Cleveland, R. B., Cleveland, W. S., McRae, J. E., & Terpenning, I. (1990). STL: A seasonal-trend decomposition procedure based on loess. Journal of Official Statistics, 6(1), 3–73.",
    "Durbin, J., & Koopman, S. J. (2012). Time series analysis by state space methods (2.ª ed.). Oxford University Press.",
    "Efron, B., & Morris, C. (1975). Data analysis using Stein's estimator and its generalizations. Journal of the American Statistical Association, 70(350), 311–319.",
    "Efron, B., & Tibshirani, R. J. (1993). An introduction to the bootstrap. Chapman & Hall.",
    "Friedman, J. H. (2001). Greedy function approximation: A gradient boosting machine. The Annals of Statistics, 29(5), 1189–1232.",
    "Gans, N., Koole, G., & Mandelbaum, A. (2003). Telephone call centers: Tutorial, review, and research prospects. Manufacturing & Service Operations Management, 5(2), 79–141.",
    "Gelman, A., Carlin, J. B., Stern, H. S., Dunson, D. B., Vehtari, A., & Rubin, D. B. (2013). Bayesian data analysis (3.ª ed.). CRC Press.",
    "Grinsztajn, L., Oyallon, E., & Varoquaux, G. (2022). Why do tree-based models still outperform deep learning on typical tabular data? Advances in Neural Information Processing Systems 35 (Datasets and Benchmarks Track).",
    "Hanley, J. A., & McNeil, B. J. (1982). The meaning and use of the area under a receiver operating characteristic (ROC) curve. Radiology, 143(1), 29–36.",
    "Hoerl, A. E., & Kennard, R. W. (1970). Ridge regression: Biased estimation for nonorthogonal problems. Technometrics, 12(1), 55–67.",
    "Holm, S. (1979). A simple sequentially rejective multiple test procedure. Scandinavian Journal of Statistics, 6(2), 65–70.",
    "Hosmer, D. W., Lemeshow, S., & Sturdivant, R. X. (2013). Applied logistic regression (3.ª ed.). Wiley.",
    "Hyndman, R. J., & Athanasopoulos, G. (2021). Forecasting: Principles and practice (3.ª ed.). OTexts. https://otexts.com/fpp3/",
    "Hyndman, R. J., & Koehler, A. B. (2006). Another look at measures of forecast accuracy. International Journal of Forecasting, 22(4), 679–688.",
    "Kalman, R. E. (1960). A new approach to linear filtering and prediction problems. Journal of Basic Engineering, 82(1), 35–45.",
    "Koole, G., & Mandelbaum, A. (2002). Queueing models of call centers: An introduction. Annals of Operations Research, 113, 41–59.",
    "Künsch, H. R. (1989). The jackknife and the bootstrap for general stationary observations. The Annals of Statistics, 17(3), 1217–1241.",
    "Niculescu-Mizil, A., & Caruana, R. (2005). Predicting good probabilities with supervised learning. Proceedings of the 22nd International Conference on Machine Learning, 625–632.",
    "Pedregosa, F., et al. (2011). Scikit-learn: Machine learning in Python. Journal of Machine Learning Research, 12, 2825–2830.",
    "Rumelhart, D. E., Hinton, G. E., & Williams, R. J. (1986). Learning representations by back-propagating errors. Nature, 323, 533–536.",
    "Seabold, S., & Perktold, J. (2010). Statsmodels: Econometric and statistical modeling with Python. Proceedings of the 9th Python in Science Conference.",
    "Tashman, L. J. (2000). Out-of-sample tests of forecasting accuracy: An analysis and review. International Journal of Forecasting, 16(4), 437–450.",
    "Wilcoxon, F. (1945). Individual comparisons by ranking methods. Biometrics Bulletin, 1(6), 80–83.",
]
INTERNAS = [
    "mm-datamart-kd.ATC.genesys_cloud_agent_kpi (BigQuery). Tabla de KPI por tramo de agente de Genesys Cloud, 01/01/2026 a 04/11/2026.",
    "mo-vendor-management-reporting.JZZBOGOTA.Insights-YGMM (BigQuery). Motivo, resolución y sentimiento por conversación, desde el 05/08/2026.",
    "Informe del análisis exploratorio de la tabla genesys_cloud_agent_kpi (informe/Informe_EDA_genesys_cloud_agent_kpi.docx), 05/11/2026.",
    "Resultados del proyecto: resultados/rellamada, resultados/nosolucion, resultados/modelos_atencion y resultados/tendencia (Excel, gráficas y textos).",
    "Código del proyecto: carpeta codigo/ y LEEME.md.",
]


def fuentes(w):
    w.h1("10. Fuentes")
    w.h2("10.1 Bibliografía")
    for t in FUENTES:
        par = w.doc.add_paragraph()
        iw.texto_con_negrita(par, t, 9.5)
        par.paragraph_format.left_indent = Pt(18)
        par.paragraph_format.first_line_indent = Pt(-18)
        par.paragraph_format.space_after = Pt(4)
    w.h2("10.2 Fuentes de datos y documentos internos")
    for t in INTERNAS:
        par = w.doc.add_paragraph()
        iw.texto_con_negrita(par, t, 9.5)
        par.paragraph_format.left_indent = Pt(18)
        par.paragraph_format.first_line_indent = Pt(-18)
        par.paragraph_format.space_after = Pt(4)
    w.callout("Antes de entregar", [
        "Las referencias bibliográficas se citaron de memoria con sus datos habituales (autores, año, revista y páginas): **conviene contrastarlas una a una** con la fuente antes de la entrega.",
    ], color="EB6834")


# ---------------------------------------------------------------- main
def main():
    hacer_graficas()
    d = pickle.load(open(RAIZ / "informe" / "datos.pkl", "rb"))
    mes = leer(R_NS, "Datos_por_mes")
    tot = {"resp": int(mes["respuestas"].sum()), "ns": int(mes["no_solucion"].sum())}
    tot["pns"] = 100 * tot["ns"] / tot["resp"]
    a = {"res_at": leer(R_ATN, "Resumen"), "est_at": leer(R_ATN, "Estadistica"), "n1s": leer(R_REL, "Nivel1_estadistica"),
         "n2": leer(R_REL, "Nivel2_cuantos_volveran"), "ins": leer(R_INS, "Con_Insights"), "insE": leer(R_INS, "Estadistica"),
         "ns_e1": leer(R_NS, "Nivel1_estadistica"), "ns_ei": leer(R_NS, "Insights_estadistica"), "ns_n2": leer(R_NS, "Nivel2_tasa_cola_dia"), "tot": tot}
    dia = d["diario"]["dia"]
    rango = f"del {iw.fecha(dia.min())} al {iw.fecha(dia.max())}"
    w = Inf()
    w.doc.sections[0].footer.paragraphs[0].runs[0].text = "Predicción de llamadas, rellamada y no solución en Atención · Página "
    portada(w, rango)
    contenido(w)
    antecedentes(w, d, tot)
    problema(w)
    pregunta(w)
    objetivos(w)
    justificacion(w)
    hipotesis(w)
    marco_teorico(w)
    metodologico(w, a, d)
    cronograma(w)
    fuentes(w)
    DESTINO.parent.mkdir(exist_ok=True)
    try:
        w.doc.save(DESTINO)
        destino = DESTINO
    except PermissionError:
        destino = DESTINO.with_name(DESTINO.stem + "_nuevo.docx")
        w.doc.save(destino)
        print("(el informe está abierto en Word; se guardó con otro nombre)")
    print(f"Informe: {destino}")


if __name__ == "__main__":
    main()
