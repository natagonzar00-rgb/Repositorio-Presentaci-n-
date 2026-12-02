"""
Predicción de la rellamada de Atención (fuente: mm-datamart-kd.ATC.genesys_cloud_agent_kpi, vía el DSN BQCOL).

Dos objetivos:
  RELL 24H = redial_attended_service_24h_kpi           (nulo en una llamada atendida -> 0, regla de limpieza.py)
  RELL 72H = redial_customer_operations_72h_kpi_eval   (nulo = llamada no evaluada: se excluye, no se pone a 0)

Dos niveles, con los mismos cinco modelos:
  Nivel 1 · POR LLAMADA  -> probabilidad de que esta llamada tenga rellamada. Clasificación sobre una muestra reproducible de
                            conversaciones (1 de cada N, por hash). Prueba en las 4 últimas semanas completas.
  Nivel 2 · CUÁNTOS VOLVERÁN -> tasa de rellamada por cola y día en las próximas 4 semanas, con validación "rolling origin":
                            en cada origen semanal se entrena solo con lo conocido entonces y se predice 28 días.

Modelos: 1) media de las últimas 4 semanas (referencia), 2) regresión logística, 3) gradient boosting (HistGradientBoosting),
         4) XGBoost, 5) red neuronal MLP (scikit-learn).

Uso (desde C:\\Prediccion):
  python rellamada.py                 descarga (si no hay caché), prueba los modelos y escribe resultados/rellamada/
  python rellamada.py --recargar      vuelve a descargar de BigQuery
  python rellamada.py --muestra 4     1 de cada 4 conversaciones (por defecto 4)
  python rellamada.py --solo-nivel1   /  --solo-nivel2
Salida en resultados/rellamada/: rellamada_resultados.xlsx, graficas PNG, rellamada_resumen.txt
"""
import argparse
import re
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]  # carpeta del proyecto (el código vive en codigo/)
sys.path.insert(0, str(RAIZ))
SALIDA = RAIZ / "resultados" / "rellamada"
EXCEL_PROYECCION = RAIZ / "App_Data" / "proyecciones" / "proyecciones_atencion.xlsx"
TABLA = "`mm-datamart-kd.ATC.genesys_cloud_agent_kpi`"
DESDE = "2026-01-01"           # inicio de la serie diaria (proyección)
HIST_DESDE = "2025-04-01"      # inicio del historial para calcular variables del cliente y del agente
DESDE_LLAMADAS = "2025-07-01"  # primera llamada que se descarga (con 90 días de historial detrás)
DESDE_INSIGHTS = "2026-08-05"  # primer día con datos en Insights-YGMM
DESDE_MODELO = "2026-01-31"    # inicio del entrenamiento "comparable" con la primera versión
SEMILLA = 42
OBJETIVOS = {"24h": "redial_attended_service_24h_kpi", "72h": "redial_customer_operations_72h_kpi_eval"}
DIAS_MADUREZ = {"24h": 1, "72h": 3, "ns": 0}  # días finales que se descartan: la rellamada aún no ha podido producirse
# columnas (denominador, numerador) de la serie diaria por objetivo: la rellamada a 24 h sobre todas las llamadas, a 72 h sobre las evaluadas
OBJ_COLS = {"24h": ("llamadas", "rell_24h"), "72h": ("evaluadas_72h", "rell_72h"), "ns": ("respuestas", "no_solucion")}
SEMANAS_TEST = 4
HORIZONTE = 28

warnings.filterwarnings("ignore")


# ------------------------------------------------------------------------------------------------ BigQuery
def _driver():
    try:
        import pyodbc
        return pyodbc
    except ImportError:
        import pypyodbc
        pypyodbc.lowercase = False
        return pypyodbc


def consultar(sql: str, etiqueta: str) -> pd.DataFrame:
    drv = _driver()
    for intento in range(1, 5):
        try:
            t = time.time()
            con = drv.connect("DSN=BQCOL;", autocommit=True, timeout=600)
            cur = con.cursor()
            cur.execute(sql)
            cols = [d[0] for d in cur.description]
            filas = cur.fetchall()
            con.close()
            df = pd.DataFrame([list(f) for f in filas], columns=cols)
            print(f"  {etiqueta}: {len(df):,} filas en {time.time() - t:.0f} s")
            return df
        except Exception as ex:
            print(f"  {etiqueta}: intento {intento} fallido: {str(ex)[:160]}")
            time.sleep(4)
    raise RuntimeError(f"No se pudo ejecutar la consulta '{etiqueta}'")


def _filtro_universo() -> str:
    import limpieza
    return limpieza.filtro_universo()


def _base(desde: str = DESDE) -> str:
    """Filas únicas en las 140 columnas (regla de limpieza.py), del universo de la proyección y hasta ayer."""
    return (f"base AS (\n  SELECT DISTINCT * FROM {TABLA}\n  WHERE {_filtro_universo()} AND day >= '{desde}' AND day < CURRENT_DATE()\n)")


def sql_llamadas(n: int, insights: bool = False, encuesta: bool = False) -> str:
    """
    Una fila por tramo atendido con variables conocidas ANTES de la llamada (nada del futuro):
      historial del cliente (24 h, 7, 30 y 90 días; tasa de rellamada de sus llamadas ya maduras; misma cola que la anterior),
      abandonos y llamadas salientes previas al cliente, y tasa histórica de rellamada del agente (días 60 a 3 antes).
    El historial se calcula desde HIST_DESDE para que las primeras semanas del modelo ya tengan pasado.
    """
    colas_ab = _filtro_universo().replace("attended_call_kpi = 1", "abandoned_call_kpi = 1")
    desde_ll = DESDE_INSIGHTS if insights else DESDE_LLAMADAS
    enc_filas = enc_ventana = enc_final = enc_where = ""
    if encuesta:  # solo las llamadas con respuesta a la pregunta 2 de la encuesta (1 = solucionó, 2 = no solucionó) y la tasa pasada del agente
        enc_filas = (",\n    b.answer_2, COUNTIF(b.answer_2 IN (1, 2)) OVER w2 AS ag_nresp, COUNTIF(b.answer_2 = 2) OVER w2 AS ag_nns")
        enc_ventana = ",\n    w2 AS (PARTITION BY b.agent_id ORDER BY UNIX_SECONDS(b.start_time) RANGE BETWEEN 5184000 PRECEDING AND 86400 PRECEDING)"
        enc_final = ", f.answer_2, f.ag_nresp, f.ag_nns"
        enc_where = "\nWHERE f.answer_2 IN (1, 2)"
    cols_ins = ["motivo_1", "motivo_2", "motivo_3", "soluciono", "estado_resolucion", "confirmo_solucion", "soluciono_tecnico",
                "confirmo_sol_tecnico", "solucion_a_problemas", "sent_ini", "sent_fin", "intento_venta", "terminada_brusca", "motivo_baja"]
    cte_motivos = """,
motivos AS (
  SELECT externalConversationId AS externo, """ + ", ".join(
        f"ANY_VALUE({o}) AS {a}" for a, o in [
            ("motivo_1", "Zoom_Motivo_1"), ("motivo_2", "Zoom_Motivo_2"), ("motivo_3", "Zoom_Motivo_3"), ("soluciono", "Soluciono"),
            ("estado_resolucion", "EstadoResolucion"), ("confirmo_solucion", "Confirmo_Solucion"), ("soluciono_tecnico", "SolucionoTecnico"),
            ("confirmo_sol_tecnico", "ConfirmoSolucionTecnico"), ("solucion_a_problemas", "Solucion_A_Problemas"),
            ("sent_ini", "SentimientoInicial"), ("sent_fin", "SentimientoFinal"), ("intento_venta", "CAST(IntentoVenta AS STRING)"),
            ("terminada_brusca", "LlamadaTerminadaBruscamente"), ("motivo_baja", "MotivoBaja")]) + f"""
  FROM `mo-vendor-management-reporting.JZZBOGOTA.Insights-YGMM`
  WHERE DATE(Fecha_Tiempo) >= DATE '{DESDE_INSIGHTS}'
  GROUP BY 1
)""" if insights else ""
    extra_cols = "".join(f", mo.{c}" for c in cols_ins) if insights else ""
    extra_join = " LEFT JOIN motivos mo ON mo.externo = CONCAT(f.conversation_id, '_', CAST(f.agent_step_order AS STRING))" if insights else ""
    return f"""
WITH {_base(HIST_DESDE)},
conv AS (
  SELECT conversation_id, COALESCE(CAST(ANY_VALUE(customer_id) AS STRING), conversation_id) AS cliente,
    ANY_VALUE(customer_id) IS NULL AS customer_id_nulo, MIN(start_time) AS inicio, ANY_VALUE(agent_queue_name) AS cola_c,
    MAX(COALESCE(redial_attended_service_24h_kpi, 0)) AS r24, MAX(redial_customer_operations_72h_kpi_eval) AS r72
  FROM base GROUP BY conversation_id
),
hist AS (
  SELECT conversation_id, cliente, inicio, customer_id_nulo,
    COUNT(*) OVER (PARTITION BY cliente ORDER BY UNIX_SECONDS(inicio) RANGE BETWEEN 86400 PRECEDING AND 1 PRECEDING) AS prev_1d,
    COUNT(*) OVER (PARTITION BY cliente ORDER BY UNIX_SECONDS(inicio) RANGE BETWEEN 604800 PRECEDING AND 1 PRECEDING) AS prev_7d,
    COUNT(*) OVER (PARTITION BY cliente ORDER BY UNIX_SECONDS(inicio) RANGE BETWEEN 2592000 PRECEDING AND 1 PRECEDING) AS prev_30d,
    COUNT(*) OVER (PARTITION BY cliente ORDER BY UNIX_SECONDS(inicio) RANGE BETWEEN 7776000 PRECEDING AND 1 PRECEDING) AS prev_90d,
    COUNT(*) OVER (PARTITION BY cliente ORDER BY UNIX_SECONDS(inicio) RANGE BETWEEN 7776000 PRECEDING AND 259200 PRECEDING) AS cli_mad_90d,
    SUM(r24) OVER (PARTITION BY cliente ORDER BY UNIX_SECONDS(inicio) RANGE BETWEEN 7776000 PRECEDING AND 259200 PRECEDING) AS cli_r24_90d,
    COUNT(r72) OVER (PARTITION BY cliente ORDER BY UNIX_SECONDS(inicio) RANGE BETWEEN 7776000 PRECEDING AND 259200 PRECEDING) AS cli_n72_90d,
    SUM(r72) OVER (PARTITION BY cliente ORDER BY UNIX_SECONDS(inicio) RANGE BETWEEN 7776000 PRECEDING AND 259200 PRECEDING) AS cli_r72_90d,
    TIMESTAMP_DIFF(inicio, LAG(inicio) OVER (PARTITION BY cliente ORDER BY inicio), SECOND) / 3600.0 AS horas_desde_prev,
    COALESCE(LAG(cola_c) OVER (PARTITION BY cliente ORDER BY inicio) = cola_c, FALSE) AS misma_cola_prev
  FROM conv
),
muestra AS (
  SELECT * FROM hist WHERE MOD(ABS(FARM_FINGERPRINT(conversation_id)), {n}) = 0 AND DATE(inicio) >= '{desde_ll}'
),
eventos AS (
  SELECT CAST(customer_id AS STRING) AS cliente, start_time AS t, 'ab' AS tipo
  FROM {TABLA} WHERE {colas_ab} AND customer_id IS NOT NULL AND day >= '{HIST_DESDE}'
  UNION ALL
  SELECT CAST(customer_id AS STRING), start_time, 'sal'
  FROM {TABLA} WHERE direction = 'OUTBOUND' AND agent_brand IN ('YOIGO', 'MASMOVIL') AND customer_id IS NOT NULL AND day >= '{HIST_DESDE}'
),
ev AS (
  SELECT m.conversation_id,
    COUNTIF(e.tipo = 'ab' AND e.t >= TIMESTAMP_SUB(m.inicio, INTERVAL 1 DAY)) AS ab_1d,
    COUNTIF(e.tipo = 'ab' AND e.t >= TIMESTAMP_SUB(m.inicio, INTERVAL 7 DAY)) AS ab_7d,
    COUNTIF(e.tipo = 'sal' AND e.t >= TIMESTAMP_SUB(m.inicio, INTERVAL 1 DAY)) AS sal_1d,
    COUNTIF(e.tipo = 'sal' AND e.t >= TIMESTAMP_SUB(m.inicio, INTERVAL 7 DAY)) AS sal_7d,
    COUNTIF(e.tipo = 'sal') AS sal_30d
  FROM muestra m JOIN eventos e ON e.cliente = m.cliente AND e.t < m.inicio AND e.t >= TIMESTAMP_SUB(m.inicio, INTERVAL 30 DAY)
  GROUP BY m.conversation_id
),
filas AS (
  SELECT b.conversation_id, b.agent_step_order, b.day, b.start_time,
    COUNT(*) OVER w AS ag_n, SUM(COALESCE(b.redial_attended_service_24h_kpi, 0)) OVER w AS ag_r24,
    COUNT(b.redial_customer_operations_72h_kpi_eval) OVER w AS ag_n72, SUM(b.redial_customer_operations_72h_kpi_eval) OVER w AS ag_r72,
    b.agent_queue_name, b.agent_brand, b.agent_agency, b.agent_service, b.disconnect_type, b.segment_ds, b.billing_type_ds,
    b.ringing_time, b.waiting_time, b.hold_time, b.talk_time, b.after_call_time, b.transfer_kpi,
    COALESCE(b.redial_attended_service_24h_kpi, 0) AS rell_24h, b.redial_customer_operations_72h_kpi_eval AS rell_72h{enc_filas}
  FROM base b
  WINDOW w AS (PARTITION BY b.agent_id ORDER BY UNIX_SECONDS(b.start_time) RANGE BETWEEN 5184000 PRECEDING AND 259200 PRECEDING){enc_ventana}
){cte_motivos}
SELECT f.day,
  EXTRACT(HOUR FROM DATETIME(f.start_time, 'Europe/Madrid')) AS hora,
  EXTRACT(MINUTE FROM DATETIME(f.start_time, 'Europe/Madrid')) AS minuto,
  f.agent_queue_name AS cola, f.agent_brand AS marca, f.agent_agency AS agencia, f.agent_service AS servicio,
  f.disconnect_type, f.segment_ds, f.billing_type_ds,
  f.ringing_time, f.waiting_time, f.hold_time, f.talk_time, f.after_call_time, f.transfer_kpi,
  m.prev_1d, m.prev_7d, m.prev_30d, m.prev_90d, m.horas_desde_prev, m.customer_id_nulo, m.misma_cola_prev,
  m.cli_mad_90d, m.cli_r24_90d, m.cli_n72_90d, m.cli_r72_90d,
  COALESCE(e.ab_1d, 0) AS ab_1d, COALESCE(e.ab_7d, 0) AS ab_7d, COALESCE(e.sal_1d, 0) AS sal_1d,
  COALESCE(e.sal_7d, 0) AS sal_7d, COALESCE(e.sal_30d, 0) AS sal_30d,
  f.ag_n, f.ag_r24, f.ag_n72, f.ag_r72, f.rell_24h, f.rell_72h{enc_final}{extra_cols}
FROM filas f JOIN muestra m USING (conversation_id) LEFT JOIN ev e USING (conversation_id){extra_join}{enc_where}
"""

def sql_diario() -> str:
    return f"""
WITH {_base()}
SELECT day, agent_queue_name AS cola, COUNT(*) AS llamadas,
  SUM(COALESCE(redial_attended_service_24h_kpi, 0)) AS rell_24h,
  COUNTIF(redial_customer_operations_72h_kpi_eval IS NOT NULL) AS evaluadas_72h,
  SUM(COALESCE(redial_customer_operations_72h_kpi_eval, 0)) AS rell_72h
FROM base GROUP BY day, cola ORDER BY day, cola
"""


def cargar(recargar: bool, n: int):
    SALIDA.mkdir(exist_ok=True)
    p_ll, p_di = SALIDA / f"llamadas_v2_1de{n}.pkl", SALIDA / "diario.pkl"
    if recargar or not p_di.exists():
        d = consultar(sql_diario(), "diario por cola")
        d["day"] = pd.to_datetime(d["day"])
        for c in ["llamadas", "rell_24h", "evaluadas_72h", "rell_72h"]:
            d[c] = pd.to_numeric(d[c])
        d.to_pickle(p_di)
    if recargar or not p_ll.exists():
        ll = consultar(sql_llamadas(n), f"llamadas (1 de cada {n})")
        ll["day"] = pd.to_datetime(ll["day"])
        for c in ll.columns:
            if c not in ("day", "cola", "marca", "agencia", "servicio", "disconnect_type", "segment_ds", "billing_type_ds"):
                ll[c] = pd.to_numeric(ll[c], errors="coerce")
        ll.to_pickle(p_ll)
    return pd.read_pickle(p_ll), pd.read_pickle(p_di)


# ------------------------------------------------------------------------------------------------ calendario
def festivos(anios) -> set:
    try:
        import holidays
        return {pd.Timestamp(d) for d in holidays.country_holidays("ES", subdiv="MD", years=list(anios))}
    except Exception:
        return set()


def fecha_corte(diario: pd.DataFrame, objetivo: str) -> pd.Timestamp:
    """Último día con la rellamada ya madura: se comprueba que la tasa del día no cae por no haber pasado el plazo."""
    # Regla: la ventana de la rellamada (1 o 3 días tras la llamada) debe caber entera en los datos descargados.
    # Comprobado en datos: el 04/11 (24 h) cae a 7,7 % frente a ~11 % y el 03/11 (72 h) a 18 % frente a ~20-25 %.
    return diario["day"].max() - pd.Timedelta(days=DIAS_MADUREZ[objetivo])


# ------------------------------------------------------------------------------------------------ métricas
def metricas_probabilidad(y, p) -> dict:
    from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return {"AUC": roc_auc_score(y, p), "Log-loss": log_loss(y, p), "Brier": brier_score_loss(y, p),
            "Tasa real %": 100 * y.mean(), "Tasa predicha %": 100 * p.mean()}


def wape(real, pred) -> float:
    real, pred = np.asarray(real, float), np.asarray(pred, float)
    return 100 * np.abs(real - pred).sum() / max(real.sum(), 1e-9)


# ------------------------------------------------------------------------------------------------ NIVEL 1: por llamada
CAT_BASE = ["cola", "marca", "disconnect_type", "segment_ds", "billing_type_ds"]
CAT_AGENTE = ["agencia", "servicio"]
NUM_BASE = ["hora", "cuarto", "dow", "mes", "festivo", "l_timbre", "l_espera", "l_retencion", "l_conversacion", "l_postllamada",
            "transfer_kpi"]
NUM_HISTORIAL = ["prev_1d", "prev_7d", "prev_30d", "horas_desde_prev", "sin_previa", "customer_id_nulo"]       # versión 1
NUM_HIST90 = ["prev_90d", "cli_mad_90d", "cli_tasa24", "cli_tasa72", "misma_cola_prev"]                         # nuevo
NUM_EVENTOS = ["ab_1d", "ab_7d", "sal_1d", "sal_7d", "sal_30d"]                                                 # nuevo
NUM_AGENTE = ["ag_n", "ag_tasa24", "ag_tasa72"]                                                                 # nuevo
NUMERICAS = NUM_BASE + NUM_HISTORIAL + NUM_HIST90 + NUM_EVENTOS + NUM_AGENTE
CATEGORICAS = CAT_BASE + CAT_AGENTE
PRIOR_24, PRIOR_72 = 0.115, 0.23  # tasas generales, para suavizar tasas calculadas con pocas llamadas

def caracteristicas(df: pd.DataFrame, fest: set) -> pd.DataFrame:
    x = pd.DataFrame(index=df.index)
    x["day"] = df["day"]
    x["hora"] = df["hora"]
    x["cuarto"] = df["hora"] * 4 + df["minuto"] // 15
    x["dow"] = df["day"].dt.dayofweek
    x["mes"] = df["day"].dt.month
    x["festivo"] = df["day"].isin(fest).astype(int)
    for nombre, col in [("l_timbre", "ringing_time"), ("l_espera", "waiting_time"), ("l_retencion", "hold_time"),
                        ("l_conversacion", "talk_time"), ("l_postllamada", "after_call_time")]:
        x[nombre] = np.log1p(df[col].fillna(0).clip(lower=0))
    x["transfer_kpi"] = df["transfer_kpi"].fillna(0)
    for c in ["prev_1d", "prev_7d", "prev_30d"]:
        x[c] = df[c].fillna(0)
    x["sin_previa"] = df["horas_desde_prev"].isna().astype(int)
    x["horas_desde_prev"] = np.log1p(df["horas_desde_prev"].fillna(720).clip(upper=720))
    x["customer_id_nulo"] = df["customer_id_nulo"].astype(float).fillna(1)
    x["prev_90d"] = np.log1p(df["prev_90d"].fillna(0))
    x["cli_mad_90d"] = np.log1p(df["cli_mad_90d"].fillna(0))
    k = 2.0  # peso del valor general al suavizar la tasa del cliente
    x["cli_tasa24"] = (df["cli_r24_90d"].fillna(0) + k * PRIOR_24) / (df["cli_mad_90d"].fillna(0) + k)
    x["cli_tasa72"] = (df["cli_r72_90d"].fillna(0) + k * PRIOR_72) / (df["cli_n72_90d"].fillna(0) + k)
    x["misma_cola_prev"] = df["misma_cola_prev"].astype(float).fillna(0)
    for c in NUM_EVENTOS:
        x[c] = np.log1p(df[c].fillna(0))
    k = 30.0  # peso del valor general al suavizar la tasa del agente
    x["ag_n"] = np.log1p(df["ag_n"].fillna(0))
    x["ag_tasa24"] = (df["ag_r24"].fillna(0) + k * PRIOR_24) / (df["ag_n"].fillna(0) + k)
    x["ag_tasa72"] = (df["ag_r72"].fillna(0) + k * PRIOR_72) / (df["ag_n72"].fillna(0) + k)
    for c in CATEGORICAS:
        x[c] = df[c].astype("string").fillna("(vacío)")
    return x


def modelos_nivel1(num=None, cat=None):
    """Los cuatro modelos entrenados; la referencia se calcula aparte. Cada uno es una función (X_train, y, X_test) -> probabilidad."""
    num = list(NUMERICAS if num is None else num)
    cat = list(CATEGORICAS if cat is None else cat)
    from sklearn.compose import ColumnTransformer
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.neural_network import MLPClassifier
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import OneHotEncoder, OrdinalEncoder, StandardScaler

    def lineal():
        pre = ColumnTransformer([("num", StandardScaler(), num),
                                 ("cat", OneHotEncoder(handle_unknown="infrequent_if_exist", min_frequency=200), cat)])
        return make_pipeline(pre, LogisticRegression(C=0.5, max_iter=300))

    def boosting():
        pre = ColumnTransformer([("num", "passthrough", num),
                                 ("cat", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=np.nan), cat)])
        return make_pipeline(pre, HistGradientBoostingClassifier(
            learning_rate=0.06, max_iter=400, max_leaf_nodes=31, min_samples_leaf=100, l2_regularization=1.0,
            categorical_features=list(range(len(num), len(num) + len(cat))),
            early_stopping=True, validation_fraction=0.1, n_iter_no_change=20, random_state=SEMILLA))

    def xgb():
        from xgboost import XGBClassifier
        pre = ColumnTransformer([("num", "passthrough", num),
                                 ("cat", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=np.nan), cat)])
        return make_pipeline(pre, XGBClassifier(n_estimators=500, learning_rate=0.05, max_depth=6, subsample=0.8, colsample_bytree=0.8,
                                                min_child_weight=20, reg_lambda=2.0, reg_alpha=0.5, tree_method="hist",
                                                eval_metric="logloss", random_state=SEMILLA, n_jobs=-1))

    def red():
        pre = ColumnTransformer([("num", StandardScaler(), num),
                                 ("cat", OneHotEncoder(handle_unknown="infrequent_if_exist", min_frequency=200), cat)])
        return make_pipeline(pre, MLPClassifier(hidden_layer_sizes=(64, 32), alpha=1e-3, batch_size=512, learning_rate_init=1e-3,
                                                early_stopping=True, validation_fraction=0.1, n_iter_no_change=5,
                                                max_iter=40, random_state=SEMILLA))

    return {"Regresión logística": lineal, "Gradient boosting": boosting, "XGBoost": xgb, "Red neuronal (MLP)": red}


def referencia_llamada(entrena: pd.DataFrame, test: pd.DataFrame, y: str) -> np.ndarray:
    """Media de las últimas 4 semanas: tasa de la misma cola y día de la semana en los 28 días finales del entrenamiento."""
    ult = entrena[entrena["day"] > entrena["day"].max() - pd.Timedelta(days=28)]
    t = ult.groupby(["cola", "dow"])[y].mean()
    t_cola = ult.groupby("cola")[y].mean()
    clave = list(zip(test["cola"], test["dow"]))
    return np.array([t.get(k, t_cola.get(k[0], ult[y].mean())) for k in clave])


def _gb(num, cat):
    """Gradient boosting con las variables indicadas (numéricas primero, categorías al final, con soporte nativo de categorías)."""
    from sklearn.compose import ColumnTransformer
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import OrdinalEncoder
    pre = ColumnTransformer([("num", "passthrough", num),
                             ("cat", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=np.nan), cat)])
    return make_pipeline(pre, HistGradientBoostingClassifier(
        learning_rate=0.06, max_iter=400, max_leaf_nodes=31, min_samples_leaf=100, l2_regularization=1.0,
        categorical_features=list(range(len(num), len(num) + len(cat))),
        early_stopping=True, validation_fraction=0.1, n_iter_no_change=20, random_state=SEMILLA))

def nivel1(ll: pd.DataFrame, diario: pd.DataFrame, fest: set, max_entrena: int, log) -> dict:
    X = caracteristicas(ll, fest)
    resultados, curvas, importancias, predichas, estadisticas = [], {}, {}, {}, []
    for obj, col in [("24h", "rell_24h"), ("72h", "rell_72h")]:
        corte = fecha_corte(diario, obj)
        log(f"\n[Nivel 1 · RELL {obj}] último día maduro: {corte.date()}")
        m = ll[col].notna() & (ll["day"] <= corte)
        d = X[m].copy()
        d["y"] = ll.loc[m, col].astype(int).values
        ini_test = corte - pd.Timedelta(days=7 * SEMANAS_TEST - 1)
        tr_todo = d[d["day"] < ini_test]  # incluye 2025 (ver el experimento "con datos de 2025" más abajo)
        d = d[d["day"] >= pd.Timestamp(DESDE_MODELO)]  # mismo periodo de entrenamiento que la primera versión, para comparar
        tr, te = d[d["day"] < ini_test], d[d["day"] >= ini_test]
        log(f"  entrena {len(tr):,} llamadas ({tr['day'].min().date()} a {tr['day'].max().date()}) · prueba {len(te):,} "
            f"({te['day'].min().date()} a {te['day'].max().date()}) · tasa train {100*tr['y'].mean():.2f} % / test {100*te['y'].mean():.2f} %")
        base = metricas_probabilidad(te["y"].values, referencia_llamada(tr, te, "y"))
        resultados.append({"Objetivo": obj, "Modelo": "Media últimas 4 semanas (referencia)", **base, "Segundos": 0.0})
        predichas[(obj, "Media últimas 4 semanas (referencia)")] = referencia_llamada(tr, te, "y")
        tr_fit = tr if len(tr) <= max_entrena else tr.sample(max_entrena, random_state=SEMILLA)
        for nombre, fabrica in modelos_nivel1().items():
            t0 = time.time()
            modelo = fabrica()
            muestra = tr_fit if nombre != "Red neuronal (MLP)" else tr_fit.sample(min(len(tr_fit), 250_000), random_state=SEMILLA)
            modelo.fit(muestra[NUMERICAS + CATEGORICAS], muestra["y"])
            p = modelo.predict_proba(te[NUMERICAS + CATEGORICAS])[:, 1]
            met = metricas_probabilidad(te["y"].values, p)
            resultados.append({"Objetivo": obj, "Modelo": nombre, **met, "Segundos": time.time() - t0})
            predichas[(obj, nombre)] = p
            log(f"  {nombre:<22} AUC {met['AUC']:.4f} · log-loss {met['Log-loss']:.4f} · Brier {met['Brier']:.4f} ({time.time()-t0:.0f} s)")
            if nombre == "Gradient boosting":
                from sklearn.inspection import permutation_importance
                sub = te.sample(min(len(te), 30000), random_state=SEMILLA)
                pi = permutation_importance(modelo, sub[NUMERICAS + CATEGORICAS], sub["y"], scoring="roc_auc", n_repeats=3,
                                            random_state=SEMILLA, n_jobs=1)
                importancias[obj] = pd.Series(pi.importances_mean, index=NUMERICAS + CATEGORICAS).sort_values(ascending=False)
        # aporte por grupo de variables: el mismo gradient boosting, sumando un grupo cada vez (ablación acumulada)
        pasos = [("Paso 0 · solo llamada (sin historial)", NUM_BASE, CAT_BASE),
                 ("Paso 1 · + historial 24 h / 7 / 30 días (versión 1)", NUM_BASE + NUM_HISTORIAL, CAT_BASE),
                 ("Paso 2 · + historial 90 días y tasa de rellamada del cliente", NUM_BASE + NUM_HISTORIAL + NUM_HIST90, CAT_BASE),
                 ("Paso 3 · + abandonos y salientes previos", NUM_BASE + NUM_HISTORIAL + NUM_HIST90 + NUM_EVENTOS, CAT_BASE),
                 ("Paso 4 · + agente y agencia (todo)", NUMERICAS, CATEGORICAS)]
        for etiqueta, num_p, cat_p in pasos:
            t0 = time.time()
            gb = _gb(num_p, cat_p)
            gb.fit(tr_fit[num_p + cat_p], tr_fit["y"])
            met = metricas_probabilidad(te["y"].values, gb.predict_proba(te[num_p + cat_p])[:, 1])
            resultados.append({"Objetivo": obj, "Modelo": "GB " + etiqueta, **met, "Segundos": time.time() - t0})
            log(f"  {etiqueta:<62} AUC {met['AUC']:.4f} · log-loss {met['Log-loss']:.4f}")
        # experimento: entrenar también con 2025 (más meses y estaciones)
        t0 = time.time()
        tr_25 = tr_todo if len(tr_todo) <= 2 * max_entrena else tr_todo.sample(2 * max_entrena, random_state=SEMILLA)
        gb = _gb(NUMERICAS, CATEGORICAS)
        gb.fit(tr_25[NUMERICAS + CATEGORICAS], tr_25["y"])
        met = metricas_probabilidad(te["y"].values, gb.predict_proba(te[NUMERICAS + CATEGORICAS])[:, 1])
        resultados.append({"Objetivo": obj, "Modelo": f"GB todo, entrenando desde {tr_todo['day'].min().date()} (con 2025)", **met,
                           "Segundos": time.time() - t0})
        log(f"  {'GB todo con datos de 2025 (' + str(len(tr_25)) + ' llamadas)':<62} AUC {met['AUC']:.4f} · log-loss {met['Log-loss']:.4f}")        # error agregado: suma de probabilidades vs rellamadas reales por cola y semana de la prueba
        te = te.assign(sem=(te["day"] - ini_test).dt.days // 7)
        for (o, nombre), p in list(predichas.items()):
            if o != obj:
                continue
            g = te.assign(p=p).groupby(["cola", "sem"]).agg(real=("y", "sum"), pred=("p", "sum"))
            for r in resultados:
                if r["Objetivo"] == obj and r["Modelo"] == nombre:
                    r["WAPE cola-semana %"] = wape(g["real"], g["pred"])
                    r["Sesgo total %"] = 100 * (g["pred"].sum() - g["real"].sum()) / g["real"].sum()
        # calibración por deciles del mejor
        curvas[obj] = (te["y"].values, {k[1]: v for k, v in predichas.items() if k[0] == obj})
        # intervalos de confianza (bootstrap por días) y pruebas pareadas: frente a la referencia y frente al gradient boosting
        import estadistica
        pr = curvas[obj][1]
        for ref in ("Media últimas 4 semanas (referencia)", "Gradient boosting"):
            sub = {k: v for k, v in pr.items() if ref == "Media últimas 4 semanas (referencia)" or k != "Media últimas 4 semanas (referencia)"}
            est = estadistica.comparar_clasificacion(te["y"].values, sub, te["day"].values, ref)
            est.insert(0, "Objetivo", obj)
            estadisticas.append(est)
        g = estadisticas[-2].set_index("Modelo").loc["Gradient boosting"]
        x = estadisticas[-1].set_index("Modelo").loc["XGBoost"]
        log(f"  estadística pareada: AUC del gradient boosting {g['AUC']:.3f} [IC95 {g['AUC IC95 inf']:.3f}, {g['AUC IC95 sup']:.3f}]; "
            f"Δ frente a la media {g['Δ AUC vs ref']:+.3f} (p {g['p AUC']:.3f}); XGBoost frente a gradient boosting Δ {x['Δ AUC vs ref']:+.4f} "
            f"[{x['Δ AUC IC95 inf']:+.4f}, {x['Δ AUC IC95 sup']:+.4f}] (p {x['p AUC']:.3f})")
    return {"tabla": pd.DataFrame(resultados), "curvas": curvas, "importancias": importancias,
            "estadistica": pd.concat(estadisticas, ignore_index=True)}


# ------------------------------------------------------------------------------------------------ NIVEL 1 + Insights-YGMM
CAT_MOTIVOS = ["motivo_1", "motivo_2", "motivo_3"]
NUM_RESOLUCION = ["soluciono", "confirmo_solucion", "soluciono_tecnico", "confirmo_sol_tecnico", "solucion_a_problemas"]
CAT_RESOLUCION = ["estado_resolucion"]
NUM_OTROS = ["terminada_brusca"]
CAT_OTROS = ["sent_ini", "sent_fin", "intento_venta", "motivo_baja"]


def cargar_insights(recargar: bool) -> pd.DataFrame:
    """Llamadas de las 8 colas desde el primer día de Insights-YGMM (todas, sin muestrear), con motivo, resolución y sentimiento."""
    p = SALIDA / "llamadas_insights.pkl"
    if recargar or not p.exists():
        ll = consultar(sql_llamadas(1, insights=True), "llamadas con Insights-YGMM")
        ll["day"] = pd.to_datetime(ll["day"])
        cats = ("cola", "marca", "agencia", "servicio", "disconnect_type", "segment_ds", "billing_type_ds", *CAT_MOTIVOS, *CAT_RESOLUCION, *CAT_OTROS)
        for c in ll.columns:
            if c != "day" and c not in cats:
                ll[c] = pd.to_numeric(ll[c], errors="coerce")
        ll.to_pickle(p)
    return pd.read_pickle(p)


def nivel1_insights(ll: pd.DataFrame, diario: pd.DataFrame, fest: set, max_entrena: int, log) -> dict:
    """¿Cuánto sube el AUC si se conoce el motivo, si se resolvió y el sentimiento? (variables de DESPUÉS de la llamada)"""
    X = caracteristicas(ll, fest)
    for c in NUM_RESOLUCION + NUM_OTROS:
        X[c] = ll[c].astype(float).fillna(-1)  # -1 = sin dato
    for c in CAT_MOTIVOS + CAT_RESOLUCION + CAT_OTROS:
        X[c] = ll[c].astype("string").fillna("(vacío)")
    con_dato = ll["motivo_2"].notna() | ll["soluciono"].notna()
    log(f"\n[Con Insights-YGMM] {len(ll):,} llamadas desde {ll['day'].min().date()}; con dato de Insights: {100 * con_dato.mean():.1f} %")
    pasos = [("Paso 0 · sin Insights (mismas llamadas)", NUMERICAS, CATEGORICAS),
             ("Paso 1 · + motivos 1, 2 y 3", NUMERICAS, CATEGORICAS + CAT_MOTIVOS),
             ("Paso 2 · + si se resolvió (Soluciono, estado, confirmaciones)", NUMERICAS + NUM_RESOLUCION, CATEGORICAS + CAT_MOTIVOS + CAT_RESOLUCION),
             ("Paso 3 · + sentimiento, venta, baja y corte brusco (todo)", NUMERICAS + NUM_RESOLUCION + NUM_OTROS,
              CATEGORICAS + CAT_MOTIVOS + CAT_RESOLUCION + CAT_OTROS)]
    resultados, importancias, curvas, estad, lift, calib, soluciono = [], {}, {}, [], [], [], []
    for obj, col in [("24h", "rell_24h"), ("72h", "rell_72h")]:
        todas = {}
        corte = fecha_corte(diario, obj)
        m = ll[col].notna() & (ll["day"] <= corte) & con_dato
        d = X[m].copy()
        d["y"] = ll.loc[m, col].astype(int).values
        ini_test = corte - pd.Timedelta(days=7 * SEMANAS_TEST - 1)
        tr, te = d[d["day"] < ini_test], d[d["day"] >= ini_test]
        log(f"\n[Con Insights · RELL {obj}] entrena {len(tr):,} ({tr['day'].min().date()} a {tr['day'].max().date()}) · prueba {len(te):,} "
            f"({te['day'].min().date()} a {te['day'].max().date()}) · tasa {100*tr['y'].mean():.2f} % / {100*te['y'].mean():.2f} %")
        tr_fit = tr if len(tr) <= max_entrena else tr.sample(max_entrena, random_state=SEMILLA)
        resultados.append({"Objetivo": obj, "Modelo": "Media últimas 4 semanas (referencia)",
                           **metricas_probabilidad(te["y"].values, referencia_llamada(tr, te, "y")), "Segundos": 0.0})
        for etiqueta, num_p, cat_p in pasos:
            t0 = time.time()
            gb = _gb(num_p, cat_p)
            gb.fit(tr_fit[num_p + cat_p], tr_fit["y"])
            p_paso = gb.predict_proba(te[num_p + cat_p])[:, 1]
            todas["GB " + etiqueta] = p_paso
            met = metricas_probabilidad(te["y"].values, p_paso)
            resultados.append({"Objetivo": obj, "Modelo": "GB " + etiqueta, **met, "Segundos": time.time() - t0})
            log(f"  {etiqueta:<66} AUC {met['AUC']:.4f} · log-loss {met['Log-loss']:.4f}")
        num_t, cat_t = pasos[-1][1], pasos[-1][2]
        preds = {}
        for nombre, fabrica in modelos_nivel1(num_t, cat_t).items():
            t0 = time.time()
            modelo = fabrica()
            mu = tr_fit if nombre != "Red neuronal (MLP)" else tr_fit.sample(min(len(tr_fit), 250_000), random_state=SEMILLA)
            modelo.fit(mu[num_t + cat_t], mu["y"])
            p = modelo.predict_proba(te[num_t + cat_t])[:, 1]
            preds[nombre] = p
            met = metricas_probabilidad(te["y"].values, p)
            resultados.append({"Objetivo": obj, "Modelo": nombre + " (con Insights)", **met, "Segundos": time.time() - t0})
            log(f"  {nombre + ' (todo)':<66} AUC {met['AUC']:.4f} · log-loss {met['Log-loss']:.4f}")
            if nombre == "Gradient boosting":
                from sklearn.inspection import permutation_importance
                sub = te.sample(min(len(te), 30000), random_state=SEMILLA)
                pi = permutation_importance(modelo, sub[num_t + cat_t], sub["y"], scoring="roc_auc", n_repeats=3, random_state=SEMILLA, n_jobs=1)
                importancias[obj] = pd.Series(pi.importances_mean, index=num_t + cat_t).sort_values(ascending=False)
        curvas[obj] = (te["y"].values, preds)
        # significación: cada paso frente al Paso 0 (sin Insights) y cada modelo frente al gradient boosting con todo
        import estadistica
        for k_, v_ in preds.items():
            todas[k_ + " (con Insights)"] = v_
        paso0 = "GB " + pasos[0][0]
        solo_pasos = {k: v for k, v in todas.items() if k.startswith("GB Paso")}
        t1 = estadistica.comparar_clasificacion(te["y"].values, solo_pasos, te["day"].values, paso0)
        t1.insert(0, "Comparación", "Pasos de variables frente al Paso 0 (sin Insights)")
        modelos_ins = {k: v for k, v in todas.items() if k.endswith("(con Insights)")}
        t2 = estadistica.comparar_clasificacion(te["y"].values, modelos_ins, te["day"].values, "Gradient boosting (con Insights)")
        t2.insert(0, "Comparación", "Modelos con Insights frente al gradient boosting")
        for t_ in (t1, t2):
            t_.insert(0, "Objetivo", obj)
            estad.append(t_)
        u1 = t1[t1["Modelo"] == "GB " + pasos[-1][0]].iloc[0]
        log(f"  significación: Insights completo frente al Paso 0: ΔAUC {u1['Δ AUC vs ref']:+.3f} [IC95 {u1['Δ AUC IC95 inf']:+.3f}, "
            f"{u1['Δ AUC IC95 sup']:+.3f}], p {u1['p AUC']:.3f}")
        # utilidad práctica del mejor modelo: tasa de rellamada y captura en los tramos de mayor riesgo, y calibración por deciles
        pg, yv = preds["Gradient boosting"], te["y"].values
        orden = np.argsort(-pg)
        for q in (0.05, 0.10, 0.20, 0.50):
            k = int(len(pg) * q)
            top = yv[orden[:k]]
            lift.append({"Objetivo": obj, "Tramo": f"{int(q * 100)} % de mayor riesgo", "Llamadas": k, "Tasa de rellamada %": 100 * top.mean(),
                         "Veces la media": top.mean() / yv.mean(), "Rellamadas capturadas %": 100 * top.sum() / yv.sum()})
        bajo = yv[orden[-int(len(pg) * 0.10):]]
        lift.append({"Objetivo": obj, "Tramo": "10 % de menor riesgo", "Llamadas": len(bajo), "Tasa de rellamada %": 100 * bajo.mean(),
                     "Veces la media": bajo.mean() / yv.mean(), "Rellamadas capturadas %": 100 * bajo.sum() / yv.sum()})
        dec = pd.qcut(pd.Series(pg).rank(method="first"), 10, labels=False)
        cal = pd.DataFrame({"p": pg, "y": yv, "d": dec.values}).groupby("d").mean()
        for k_, r_ in cal.iterrows():
            calib.append({"Objetivo": obj, "Decil": int(k_) + 1, "Predicha %": 100 * r_["p"], "Real %": 100 * r_["y"]})
        # ¿Cuánto cambia la rellamada según Soluciono? (descriptivo)
        if "soluciono" in ll:
            g = ll[m].groupby("soluciono")[col].agg(["mean", "size"])
            log("  Tasa de rellamada según Soluciono: " + ", ".join(f"{int(k) if k == k else 'sin dato'}: {100*v['mean']:.1f} % (n={int(v['size']):,})" for k, v in g.iterrows()))
            for k_, v_ in g.iterrows():
                soluciono.append({"Objetivo": obj, "Soluciono": "sin dato" if k_ != k_ else int(k_), "Tasa de rellamada %": 100 * v_["mean"],
                                  "Llamadas": int(v_["size"])})
    return {"tabla": pd.DataFrame(resultados), "importancias": importancias, "estadistica": pd.concat(estad, ignore_index=True),
            "lift": pd.DataFrame(lift), "calibracion": pd.DataFrame(calib), "soluciono": pd.DataFrame(soluciono)}


# ------------------------------------------------------------------------------------------------ NIVEL 2: cuántos volverán
FEATS2_NUM = ["h", "festivo", "dia_mes", "mes", "tasa28", "tasa7", "tasa28_cola_dow", "log_llamadas28", "semana_h"]


ENT2 = FEATS2_NUM + ["dow", "cola"]  # columnas de entrada de los modelos del nivel 2


def construir_filas(diario: pd.DataFrame, fest: set, obj: str, corte: pd.Timestamp, origenes: list) -> pd.DataFrame:
    """Una fila por (origen, cola, día objetivo) con solo información disponible en el origen."""
    n_col, r_col = OBJ_COLS[obj]
    ds = diario.copy()
    ds["n"], ds["r"] = ds[n_col], ds[r_col]
    colas = sorted(ds["cola"].unique())
    idx = pd.MultiIndex.from_product([pd.date_range(ds["day"].min(), corte), colas], names=["day", "cola"])
    ds = ds.set_index(["day", "cola"]).reindex(idx)[["n", "r", "llamadas"]].fillna(0).reset_index()
    ds["dow"] = ds["day"].dt.dayofweek
    filas = []
    por_cola = {c: g.set_index("day") for c, g in ds.groupby("cola")}
    for T in origenes:
        for c, g in por_cola.items():
            pasado = g[g.index <= T]  # el origen T es el último día conocido
            p28, p7 = pasado.iloc[-28:], pasado.iloc[-7:]
            t28 = p28["r"].sum() / max(p28["n"].sum(), 1)
            t7 = p7["r"].sum() / max(p7["n"].sum(), 1)
            ll28 = p28["llamadas"].sum()
            for h in range(1, HORIZONTE + 1):
                d = T + pd.Timedelta(days=h)
                if d > corte:
                    break
                real = g.loc[d]
                same = pasado[(pasado["dow"] == d.dayofweek)].iloc[-4:]  # misma cola y día de la semana, últimas 4 semanas
                t_dow = same["r"].sum() / max(same["n"].sum(), 1)
                filas.append((T, c, d, h, d.dayofweek, int(d in fest), d.day, d.month, t28, t7, t_dow, np.log1p(ll28), (h - 1) // 7 + 1,
                              real["n"], real["r"]))
    cols = ["origen", "cola", "dia", "h", "dow", "festivo", "dia_mes", "mes", "tasa28", "tasa7", "tasa28_cola_dow", "log_llamadas28",
            "semana_h", "n", "r"]
    return pd.DataFrame(filas, columns=cols)


def modelos_nivel2():
    from sklearn.compose import ColumnTransformer
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.neural_network import MLPClassifier
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import OneHotEncoder, OrdinalEncoder, StandardScaler
    num = FEATS2_NUM
    cat = ["cola"]

    def lineal():
        pre = ColumnTransformer([("n", StandardScaler(), num), ("c", OneHotEncoder(handle_unknown="ignore"), cat + ["dow"])])
        return make_pipeline(pre, LogisticRegression(C=1.0, max_iter=500))

    def boosting():
        pre = ColumnTransformer([("n", "passthrough", num + ["dow"]), ("c", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=np.nan), cat)])
        return make_pipeline(pre, HistGradientBoostingClassifier(learning_rate=0.05, max_iter=200, max_leaf_nodes=15, min_samples_leaf=40,
                                                                 l2_regularization=1.0, categorical_features=[len(num) + 1], random_state=SEMILLA))

    def xgb():
        from xgboost import XGBClassifier
        pre = ColumnTransformer([("n", "passthrough", num + ["dow"]), ("c", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=np.nan), cat)])
        return make_pipeline(pre, XGBClassifier(n_estimators=300, learning_rate=0.05, max_depth=4, subsample=0.8, colsample_bytree=0.8,
                                                min_child_weight=5, reg_lambda=2.0, tree_method="hist", random_state=SEMILLA, n_jobs=-1))

    def red():
        pre = ColumnTransformer([("n", StandardScaler(), num), ("c", OneHotEncoder(handle_unknown="ignore"), cat + ["dow"])])
        return make_pipeline(pre, MLPClassifier(hidden_layer_sizes=(32, 16), alpha=1e-2, early_stopping=False, max_iter=300,
                                                random_state=SEMILLA))

    return {"Regresión logística": lineal, "Gradient boosting": boosting, "XGBoost": xgb, "Red neuronal (MLP)": red}


def expandir(f: pd.DataFrame):
    """Cada fila (cola-día) pasa a dos: rellamadas (y=1, peso r) y no rellamadas (y=0, peso n-r). Es la verosimilitud binomial."""
    f = f[f["n"] > 0]
    pos = f.assign(y=1, w=f["r"].clip(lower=0))
    neg = f.assign(y=0, w=(f["n"] - f["r"]).clip(lower=0))
    e = pd.concat([pos, neg], ignore_index=True)
    return e[e["w"] > 0]


def nivel2(diario: pd.DataFrame, fest: set, log, n_origenes_test: int = 8, objetivos=("24h", "72h")) -> dict:
    resultados, semanales, futuro, estadisticas2 = [], [], {}, []
    for obj in objetivos:
        corte = fecha_corte(diario, obj)
        log(f"\n[Nivel 2 · {'NO SOLUCIÓN' if obj == 'ns' else 'RELL ' + obj}] último día maduro: {corte.date()}")
        primer = pd.Timestamp(DESDE) + pd.Timedelta(days=35)
        origenes = list(pd.date_range(primer, corte - pd.Timedelta(days=1), freq="7D"))
        # alinear los orígenes con el último día maduro para que el último origen tenga horizonte
        origenes = [corte - pd.Timedelta(days=7 * k) for k in range(len(origenes))][::-1]
        origenes = [o for o in origenes if o >= primer]
        filas = construir_filas(diario, fest, obj, corte, origenes)
        log(f"  {len(filas):,} filas origen-cola-día ({len(origenes)} orígenes semanales)")
        test_orig = origenes[-n_origenes_test:]
        modelos = modelos_nivel2()
        pred_filas = []
        for T in test_orig:
            tr = filas[(filas["dia"] <= T)]  # solo objetivos ya conocidos en el origen
            te = filas[(filas["origen"] == T) & (filas["n"] > 0)].copy()
            if te.empty or tr.empty:
                continue
            te["p_ref"] = te["tasa28_cola_dow"]
            e = expandir(tr)
            for nombre, fabrica in modelos.items():
                m = fabrica()
                kw = {m.steps[-1][0] + "__sample_weight": e["w"].values}
                try:
                    m.fit(e[ENT2], e["y"], **kw)
                except TypeError:  # MLP sin sample_weight: se repite por peso redondeado en una muestra (ver nota en el informe)
                    reps = np.maximum((e["w"] / e["w"].sum() * 60000).round().astype(int), 0)
                    e2 = e.loc[e.index.repeat(reps)]
                    m.fit(e2[ENT2], e2["y"])
                te["p_" + nombre] = m.predict_proba(te[ENT2])[:, 1]
            pred_filas.append(te)
        pf = pd.concat(pred_filas)
        modelos_cols = {"Media últimas 4 semanas (referencia)": "p_ref", **{k: "p_" + k for k in modelos}}
        for nombre, col in modelos_cols.items():
            pf["rp_" + nombre] = pf[col] * pf["n"]  # predicción de rellamadas con las llamadas reales: aísla el error de la tasa
        pf["semana_h"] = pf["semana_h"].astype(int)
        err_ref = None
        for nombre in modelos_cols:
            tot = pf.groupby(["origen", "semana_h"]).agg(real=("r", "sum"), pred=("rp_" + nombre, "sum"))
            err = (tot["real"] - tot["pred"]).abs()
            if err_ref is None:
                err_ref = err
            cd = pf.groupby(["cola", "dia"]).agg(real=("r", "sum"), pred=("rp_" + nombre, "sum"), n=("n", "sum"))
            fila = {"Objetivo": obj, "Modelo": nombre,
                    "WAPE semana (total) %": wape(tot["real"], tot["pred"]),
                    "WAPE cola-día %": wape(cd["real"], cd["pred"]),
                    "Error tasa (pp, ponderado)": 100 * (np.abs(pf[modelos_cols[nombre]] - pf["r"] / pf["n"]) * pf["n"]).sum() / pf["n"].sum(),
                    "Sesgo %": 100 * (pf["rp_" + nombre].sum() - pf["r"].sum()) / pf["r"].sum(),
                    "Semanas mejor que la referencia %": 100 * (err < err_ref).mean() if nombre != "Media últimas 4 semanas (referencia)" else np.nan,
                    "Semanas evaluadas": len(tot)}
            for k in range(1, 5):
                s = pf[pf["semana_h"] == k].groupby(["origen"]).agg(real=("r", "sum"), pred=("rp_" + nombre, "sum"))
                fila[f"WAPE semana +{k} %"] = wape(s["real"], s["pred"])
            resultados.append(fila)
            log(f"  {nombre:<38} WAPE semanal {fila['WAPE semana (total) %']:.2f} % · cola-día {fila['WAPE cola-día %']:.2f} % · sesgo {fila['Sesgo %']:+.2f} %")
        # intervalos de confianza y pruebas pareadas (bootstrap por bloques) del error de cada modelo y de su diferencia con la referencia
        import estadistica
        media = "Media últimas 4 semanas (referencia)"
        agg = {"real": ("r", "sum"), **{"pred_" + n: ("rp_" + n, "sum") for n in modelos_cols}}
        unidades = {"Total semanal (origen x semana)": (pf.groupby(["origen", "semana_h"]).agg(**agg).reset_index(), "origen"),
                    "Cola x día": (pf.groupby(["cola", "dia"]).agg(**agg).reset_index(), "dia")}
        for nivel, (u, bloque) in unidades.items():
            num = {n: (u["real"] - u["pred_" + n]).abs().to_numpy() for n in modelos_cols}
            for ref in (media, "Gradient boosting"):
                sub = {k: v for k, v in num.items() if ref == media or k != media}
                t = estadistica.comparar_errores(sub, u["real"].to_numpy(), u[bloque].to_numpy(), ref)
                t.insert(0, "Nivel", nivel)
                t.insert(0, "Objetivo", obj)
                estadisticas2.append(t)
        semanales.append(pf.assign(objetivo=obj))
        # ajuste final: entrena con todo lo conocido y proyecta 28 días a partir del último día maduro
        futuro[obj] = {"filas": filas, "corte": corte, "modelos": modelos}
    return {"tabla": pd.DataFrame(resultados), "predicciones": pd.concat(semanales), "futuro": futuro,
            "estadistica": pd.concat(estadisticas2, ignore_index=True)}


def proyectar_futuro(diario: pd.DataFrame, fest: set, res2: dict, ganadores: dict, log) -> pd.DataFrame:
    """Rellamadas esperadas por día en las próximas 4 semanas = tasa del modelo ganador x llamadas proyectadas (hoja Diario de la proyección)."""
    try:
        pr = pd.read_excel(EXCEL_PROYECCION, sheet_name="Diario")
        pr["Fecha"] = pd.to_datetime(pr["Fecha"])
    except Exception as ex:
        log(f"  (no se pudo leer {EXCEL_PROYECCION.name}: {ex})")
        return pd.DataFrame()
    salida = []
    for obj, info in res2["futuro"].items():
        corte = info["corte"]
        colas = sorted(diario["cola"].unique())
        # origen = último día maduro; objetivos = días siguientes (aún sin datos)
        n_col, r_col = OBJ_COLS[obj]
        ds = diario.copy()
        ds["n"], ds["r"] = ds[n_col], ds[r_col]
        filas_fut = []
        peso = diario[diario["day"] > corte - pd.Timedelta(days=28)].groupby("cola")["llamadas"].sum()
        peso = peso / peso.sum()
        por_cola = {c: g.set_index("day") for c, g in ds.groupby("cola")}
        for c, g in por_cola.items():
            pasado = g[g.index <= corte]
            p28, p7 = pasado.iloc[-28:], pasado.iloc[-7:]
            for h in range(1, HORIZONTE + DIAS_MADUREZ[obj] + 1):
                d = corte + pd.Timedelta(days=h)
                if d <= diario["day"].max():
                    continue  # días que ya tienen llamadas (aún sin rellamada madura): se proyectan desde el primer día sin datos
                same = pasado[pasado.index.dayofweek == d.dayofweek].iloc[-4:]
                hf = min(h, HORIZONTE)  # el modelo se entrenó con horizontes de hasta 28 días
                filas_fut.append((c, d, hf, d.dayofweek, int(d in fest), d.day, d.month, p28["r"].sum() / max(p28["n"].sum(), 1),
                                  p7["r"].sum() / max(p7["n"].sum(), 1), same["r"].sum() / max(same["n"].sum(), 1),
                                  np.log1p(p28["llamadas"].sum()), (hf - 1) // 7 + 1, peso[c]))
        ff = pd.DataFrame(filas_fut, columns=["cola", "dia", "h", "dow", "festivo", "dia_mes", "mes", "tasa28", "tasa7", "tasa28_cola_dow",
                                              "log_llamadas28", "semana_h", "peso"])
        filas_tr = info["filas"]
        filas_tr = filas_tr[filas_tr["dia"] <= corte]
        gan = ganadores[obj]
        if gan.startswith("Media"):
            ff["tasa"] = ff["tasa28_cola_dow"]
        else:
            m = info["modelos"][gan]()
            e = expandir(filas_tr)
            try:
                m.fit(e[ENT2], e["y"], **{m.steps[-1][0] + "__sample_weight": e["w"].values})
            except TypeError:
                reps = np.maximum((e["w"] / e["w"].sum() * 60000).round().astype(int), 0)
                e2 = e.loc[e.index.repeat(reps)]
                m.fit(e2[ENT2], e2["y"])
            ff["tasa"] = m.predict_proba(ff[ENT2])[:, 1]
        dia = ff.groupby("dia").apply(lambda g: pd.Series({"tasa": (g["tasa"] * g["peso"]).sum() / g["peso"].sum()}), include_groups=False).reset_index()
        dia = dia.merge(pr[["Fecha", "Llamadas"]], left_on="dia", right_on="Fecha", how="left")
        # más allá del horizonte de la proyección de llamadas (14 días), se usa la media de las 4 últimas semanas del mismo día
        tot = diario.groupby("day")["llamadas"].sum()
        media_dow = tot[tot.index > diario["day"].max() - pd.Timedelta(days=28)].groupby(lambda f: f.dayofweek).mean()
        dia["Origen_llamadas"] = np.where(dia["Llamadas"].notna(), "proyección", "media 4 semanas")
        dia["Llamadas"] = dia["Llamadas"].fillna(dia["dia"].dt.dayofweek.map(media_dow))
        dia["Objetivo"], dia["Modelo"] = obj, gan
        dia["Rellamadas_esperadas"] = dia["tasa"] * dia["Llamadas"]
        salida.append(dia.drop(columns="Fecha"))
    return pd.concat(salida, ignore_index=True) if salida else pd.DataFrame()


# ------------------------------------------------------------------------------------------------ gráficas
def graficas(res1, res2, futuro):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    azul, naranja, aqua, gris, rojo, lila = "#2a78d6", "#eb6834", "#1baf7a", "#8a8f98", "#d14343", "#7a5fc4"
    colores = {"Media últimas 4 semanas (referencia)": gris, "Regresión logística": azul, "Gradient boosting": naranja,
               "XGBoost": aqua, "Red neuronal (MLP)": lila}
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.alpha": .25})
    rutas = []
    if res1:
        t = res1["tabla"]
        fig, ejes = plt.subplots(1, 2, figsize=(11, 4.2))
        for ax, obj in zip(ejes, ("24h", "72h")):
            s = t[t["Objetivo"] == obj].set_index("Modelo")
            s = s[[m in colores for m in s.index]]  # solo los 5 modelos; los pasos de variables están en el Excel
            ax.barh([m.replace(" (referencia)", "") for m in s.index], s["AUC"], color=[colores[m] for m in s.index])
            ax.set_xlim(max(0.45, s["AUC"].min() - 0.03), s["AUC"].max() + 0.03)
            for i, v in enumerate(s["AUC"]):
                ax.text(v + 0.002, i, f"{v:.3f}", va="center")
            ax.set_title(f"Por llamada · RELL {obj}: AUC (más es mejor)")
            ax.invert_yaxis()
        fig.tight_layout(); p = SALIDA / "nivel1_auc.png"; fig.savefig(p, dpi=150); plt.close(fig); rutas.append(p)
        fig, ejes = plt.subplots(1, 2, figsize=(11, 4.4))
        for ax, obj in zip(ejes, ("24h", "72h")):
            y, preds = res1["curvas"][obj]
            ax.plot([0, 1], [0, 1], color="#bbb", lw=1)
            for nombre, p_ in preds.items():
                dec = pd.qcut(pd.Series(p_).rank(method="first"), 10, labels=False)
                g = pd.DataFrame({"p": p_, "y": y, "d": dec.values}).groupby("d").mean()
                ax.plot(g["p"], g["y"], marker="o", ms=4, lw=1.6, color=colores[nombre], label=nombre.replace(" (referencia)", ""))
            ax.set_xlabel("Probabilidad predicha"); ax.set_ylabel("Tasa real"); ax.set_title(f"Calibración · RELL {obj} (deciles)")
        ejes[0].legend(frameon=False, fontsize=8)
        fig.tight_layout(); p = SALIDA / "nivel1_calibracion.png"; fig.savefig(p, dpi=150); plt.close(fig); rutas.append(p)
        imp = res1["importancias"]
        if imp:
            fig, ejes = plt.subplots(1, 2, figsize=(11, 4.4))
            for ax, obj in zip(ejes, ("24h", "72h")):
                s = imp[obj].head(10)[::-1]
                ax.barh(s.index, s.values, color=naranja)
                ax.set_title(f"Qué pesa en el gradient boosting · RELL {obj}\n(caída de AUC al barajar la variable)")
            fig.tight_layout(); p = SALIDA / "nivel1_importancia.png"; fig.savefig(p, dpi=150); plt.close(fig); rutas.append(p)
    if res2:
        t = res2["tabla"]
        fig, ejes = plt.subplots(1, 2, figsize=(11, 4.2))
        for ax, obj in zip(ejes, ("24h", "72h")):
            s = t[t["Objetivo"] == obj].set_index("Modelo")
            ax.barh([m.replace(" (referencia)", "") for m in s.index], s["WAPE semana (total) %"], color=[colores.get(m, "#c9ccd1") for m in s.index])
            for i, v in enumerate(s["WAPE semana (total) %"]):
                ax.text(v + 0.03, i, f"{v:.2f} %", va="center")
            ax.set_title(f"RELL {obj}: error semanal (menos es mejor)")
            ax.invert_yaxis()
        fig.tight_layout(); p = SALIDA / "nivel2_error.png"; fig.savefig(p, dpi=150); plt.close(fig); rutas.append(p)
        if futuro is not None and not futuro.empty:
            fig, ejes = plt.subplots(1, 2, figsize=(11, 4.2))
            for ax, obj in zip(ejes, ("24h", "72h")):
                s = futuro[futuro["Objetivo"] == obj]
                ax.bar(s["dia"], s["Rellamadas_esperadas"], color=azul if obj == "24h" else naranja)
                ax.set_title(f"Rellamadas esperadas por día · RELL {obj}\n({s['Modelo'].iloc[0]})")
                ax.tick_params(axis="x", rotation=45)
            fig.tight_layout(); p = SALIDA / "nivel2_proyeccion.png"; fig.savefig(p, dpi=150); plt.close(fig); rutas.append(p)
    return rutas


# ------------------------------------------------------------------------------------------------ principal
def main():
    ap = argparse.ArgumentParser(description="Predicción de la rellamada a 24 h y 72 h")
    ap.add_argument("--recargar", action="store_true")
    ap.add_argument("--muestra", type=int, default=4)
    ap.add_argument("--max-entrena", type=int, default=600_000)
    ap.add_argument("--solo-nivel1", action="store_true")
    ap.add_argument("--solo-nivel2", action="store_true")
    ap.add_argument("--insights", action="store_true", help="solo el cruce con Insights-YGMM (motivo, resolución, sentimiento)")
    a = ap.parse_args()
    SALIDA.mkdir(exist_ok=True)
    lineas = []

    def log(txt=""):
        print(txt, flush=True)
        lineas.append(txt)

    log("Cargando datos…")
    ll, diario = cargar(a.recargar, a.muestra)
    log(f"  llamadas (muestra 1 de {a.muestra}): {len(ll):,} · diario por cola: {len(diario):,} filas, {diario['day'].min().date()} a {diario['day'].max().date()}")
    fest = festivos(range(2026, 2028))
    if a.insights:
        res_i = nivel1_insights(cargar_insights(a.recargar), diario, fest, a.max_entrena, log)
        with pd.ExcelWriter(SALIDA / "rellamada_insights.xlsx") as xw:
            res_i["tabla"].to_excel(xw, sheet_name="Con_Insights", index=False)
            res_i["estadistica"].to_excel(xw, sheet_name="Estadistica", index=False)
            res_i["lift"].to_excel(xw, sheet_name="Lift", index=False)
            res_i["calibracion"].to_excel(xw, sheet_name="Calibracion", index=False)
            res_i["soluciono"].to_excel(xw, sheet_name="Soluciono", index=False)
            for obj, imp in res_i["importancias"].items():
                imp.rename("caida_AUC").to_frame().to_excel(xw, sheet_name=f"Importancia_{obj}")
        (SALIDA / "rellamada_insights_resumen.txt").write_text("\n".join(lineas), encoding="utf-8")
        log(f"\nListo. Resultados en {SALIDA / 'rellamada_insights.xlsx'}")
        return
    res1 = res2 = None
    if not a.solo_nivel2:
        res1 = nivel1(ll, diario, fest, a.max_entrena, log)
    futuro = None
    ganadores = {}
    if not a.solo_nivel1:
        res2 = nivel2(diario, fest, log)
        for obj in ("24h", "72h"):
            s = res2["tabla"][res2["tabla"]["Objetivo"] == obj].sort_values("WAPE semana (total) %")
            ganadores[obj] = s.iloc[0]["Modelo"]
        log("\nGanador nivel 2: " + ", ".join(f"{o} -> {g}" for o, g in ganadores.items()))
        futuro = proyectar_futuro(diario, fest, res2, ganadores, log)
    rutas = graficas(res1, res2, futuro)
    parcial = a.solo_nivel1 or a.solo_nivel2  # un Excel parcial no debe pisar el completo
    with pd.ExcelWriter(SALIDA / ("rellamada_resultados_parcial.xlsx" if parcial else "rellamada_resultados.xlsx")) as xw:
        if res1:
            res1["tabla"].to_excel(xw, sheet_name="Nivel1_por_llamada", index=False)
            res1["estadistica"].to_excel(xw, sheet_name="Nivel1_estadistica", index=False)
            for obj, imp in res1["importancias"].items():
                imp.rename("caida_AUC").to_frame().to_excel(xw, sheet_name=f"Importancia_{obj}")
        if res2:
            res2["tabla"].to_excel(xw, sheet_name="Nivel2_cuantos_volveran", index=False)
            res2["estadistica"].to_excel(xw, sheet_name="Nivel2_estadistica", index=False)
            if futuro is not None and not futuro.empty:
                futuro.to_excel(xw, sheet_name="Proyeccion_28_dias", index=False)
    (SALIDA / "rellamada_resumen.txt").write_text("\n".join(lineas), encoding="utf-8")
    log(f"\nListo. Resultados en {SALIDA}")


if __name__ == "__main__":
    main()

