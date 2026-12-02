"""
Rellamada a 24 h, rellamada a 72 h y no solución por día y por intervalo de 15 minutos: datos reales (BigQuery, solo lectura) y proyección con los mismos
tres modelos de la proyección de llamadas (media de 4 semanas, regresión lineal/logística y gradient boosting) para poder compararlos con lo real.

Cómo se proyecta:
  1. Por día: la tasa (rellamadas / llamadas, rellamadas 72 h / evaluadas, no soluciones / respuestas) con cada modelo, entrenado solo con días ya maduros.
       media 4 semanas   suma de eventos / suma de base del mismo día de la semana en las 4 últimas semanas (un festivo usa los domingos)
       lineal            regresión logística sobre día de la semana (festivo = domingo), marca de festivo y tendencia, con los pesos de recencia (media vida 56 días)
       gradient boosting árboles sobre las mismas variables
  2. Por intervalo: las llamadas proyectadas del intervalo × la tasa del día × un índice horario (cómo se desvía la tasa de ese intervalo de la media del día,
     en los últimos 90 días y por tipo de día: laboral o fin de semana/festivo), normalizado para que el día sume exactamente tasa × llamadas.
     En 72 h la base son las llamadas evaluadas (el 88 %), y en no solución las que responden la encuesta (el 3 %).

Uso (desde C:\\Prediccion):   python codigo/kpis_calidad.py       descarga los reales (resultados/comparacion/real_calidad_15min.pkl)
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "codigo"))
sys.path.insert(0, str(RAIZ / "Herramientas" / "proyecciones"))
CARPETA = RAIZ / "resultados" / "comparacion"
PKL = CARPETA / "real_calidad_15min.pkl"
MEDIA_VIDA = 56
MLP_OCULTAS, MLP_ALPHA = (32, 16), 1e-2  # red neuronal de las tasas diarias
MADUREZ = {"r24": 1, "r72": 3, "ns": 0}  # días que tardan en madurar (rellamada a 24 h y 72 h)
# cada indicador: columna de eventos, columna base, madurez
TASAS = {"r24": ("r24", "ll"), "r72": ("r72", "ev72"), "ns": ("ns", "resp")}


def sql():
    import rellamada as r
    return f"""
WITH {r._base('2025-12-31')}
SELECT DATE(start_time, 'Europe/Madrid') AS Fecha,  -- el día de España, como el intervalo (day es la fecha UTC del inicio)
  FORMAT_TIME('%H:%M', TIME(EXTRACT(HOUR FROM DATETIME(start_time, 'Europe/Madrid')), DIV(EXTRACT(MINUTE FROM DATETIME(start_time, 'Europe/Madrid')), 15) * 15, 0)) AS Intervalo,
  COUNT(*) AS ll,
  SUM(COALESCE(redial_attended_service_24h_kpi, 0)) AS r24,
  COUNTIF(redial_customer_operations_72h_kpi_eval IS NOT NULL) AS ev72,
  SUM(COALESCE(redial_customer_operations_72h_kpi_eval, 0)) AS r72,
  COUNTIF(answer_2 IN (1, 2)) AS resp,
  COUNTIF(answer_2 = 2) AS ns
FROM base
WHERE DATE(start_time, 'Europe/Madrid') BETWEEN DATE '2026-01-01' AND DATE_SUB(CURRENT_DATE('Europe/Madrid'), INTERVAL 1 DAY)
GROUP BY 1, 2
"""


def descargar():
    import main as principal
    principal.usar_pypyodbc()
    import rellamada as r
    df = r.consultar(sql(), "calidad por 15 min")
    df["Fecha"] = pd.to_datetime(df["Fecha"])
    for c in ("ll", "r24", "ev72", "r72", "resp", "ns"):
        df[c] = pd.to_numeric(df[c])
    CARPETA.mkdir(parents=True, exist_ok=True)
    df.to_pickle(PKL)
    return df


def cargar():
    df = pd.read_pickle(PKL)
    df["Fecha"] = pd.to_datetime(df["Fecha"])
    return df


def _dow(fechas, fest):
    dow = fechas.dt.dayofweek.to_numpy().copy()
    esf = fechas.dt.date.map(lambda d: d in fest).to_numpy()
    dow[esf] = 6
    return dow, esf


def tasas_dia(cal, fest, corte, fechas, kpi, ventana=None):
    """Tasa diaria proyectada por modelo para las fechas dadas. cal: reales por día e intervalo (se agrupa por día). ventana: solo los últimos N días de historia (None = todo)."""
    ev, base = TASAS[kpi]
    dia = cal.groupby("Fecha")[[ev, base]].sum().reset_index()
    dia = dia[dia["Fecha"] <= corte - pd.Timedelta(days=MADUREZ[kpi])]  # solo días maduros
    dia = dia[dia[base] > 0]
    if ventana:
        dia = dia[dia["Fecha"] > corte - pd.Timedelta(days=ventana)]
    dow, esf = _dow(dia["Fecha"], fest)
    dia["dow"], dia["esf"] = dow, esf
    fechas = pd.Series(pd.to_datetime(fechas))
    dow_f, esf_f = _dow(fechas, fest)
    hasta = dia["Fecha"].max()
    out = {}
    # media 4 semanas
    ult = dia[(dia["Fecha"] > hasta - pd.Timedelta(days=28)) & (~dia["esf"])]
    tabla = ult.groupby("dow")[[ev, base]].sum()
    total = ult[ev].sum() / ult[base].sum()
    out["me"] = np.array([tabla.loc[d, ev] / tabla.loc[d, base] if d in tabla.index and tabla.loc[d, base] > 0 else total for d in dow_f])
    # variables de los modelos
    origen = dia["Fecha"].min()

    def X(f, d, e):
        t = ((f - origen).dt.days.to_numpy() / 30.0)
        oh = np.zeros((len(f), 7)); oh[np.arange(len(f)), d] = 1
        return np.column_stack([oh, e.astype(float), t])

    rw = np.power(0.5, (hasta - dia["Fecha"]).dt.days.to_numpy() / MEDIA_VIDA)
    Xd = X(dia["Fecha"], dia["dow"].to_numpy(), dia["esf"].to_numpy())
    X2 = np.vstack([Xd, Xd])
    y2 = np.r_[np.ones(len(dia)), np.zeros(len(dia))]
    w2 = np.r_[dia[ev].to_numpy() * rw, (dia[base] - dia[ev]).to_numpy() * rw]
    lin = LogisticRegression(C=1.0, max_iter=3000).fit(X2, y2, sample_weight=w2)
    Xf = X(fechas, dow_f, esf_f)
    out["ri"] = lin.predict_proba(Xf)[:, 1]
    # árboles: día de la semana (categórica), festivo y tendencia
    A = lambda f, d, e: np.column_stack([d, e.astype(float), (f - origen).dt.days.to_numpy()])
    gb = HistGradientBoostingClassifier(max_iter=150, learning_rate=0.05, max_leaf_nodes=6, categorical_features=[0], l2_regularization=1.0, random_state=7)
    gb.fit(np.vstack([A(dia["Fecha"], dia["dow"].to_numpy(), dia["esf"].to_numpy())] * 2), y2, sample_weight=w2)
    out["gb"] = gb.predict_proba(A(fechas, dow_f, esf_f))[:, 1]
    # XGBoost: lo mismo que los árboles anteriores con la implementación de XGBoost
    from xgboost import XGBClassifier
    xg = XGBClassifier(n_estimators=200, learning_rate=0.05, max_depth=3, subsample=0.8, random_state=7, n_jobs=1, tree_method="hist")
    xg.fit(np.vstack([A(dia["Fecha"], dia["dow"].to_numpy(), dia["esf"].to_numpy())] * 2), y2, sample_weight=w2 / w2.mean())  # pesos de media 1: con miles XGBoost se desmanda
    out["xg"] = xg.predict_proba(A(fechas, dow_f, esf_f))[:, 1]
    # red neuronal (MLP): aprende la tasa diaria; el MLP de scikit-learn no admite pesos, así que se remuestrean los días con probabilidad proporcional a su peso
    from sklearn.neural_network import MLPRegressor
    tasa = (dia[ev] / dia[base]).to_numpy()
    peso = (dia[base].to_numpy() * rw)
    preds = []
    escala = np.r_[np.ones(8), 10.0]  # la tendencia (meses) a una escala parecida a la de las demás variables
    for semilla in (11, 22, 33):
        idx = np.random.default_rng(semilla).choice(len(dia), size=3 * len(dia), p=peso / peso.sum())
        mlp = MLPRegressor(hidden_layer_sizes=MLP_OCULTAS, alpha=MLP_ALPHA, max_iter=2000, tol=1e-6, random_state=semilla).fit(Xd[idx] / escala, tasa[idx])
        preds.append(mlp.predict(Xf / escala))
    out["ml"] = np.clip(np.mean(preds, axis=0), 0, 1)
    return out


def perfiles(cal, fest, corte):
    """Por (tipo de día, intervalo): índice de la tasa del intervalo frente a la del día y parte de llamadas que son evaluadas / responden."""
    w = cal[(cal["Fecha"] > corte - pd.Timedelta(days=90 + 3)) & (cal["Fecha"] <= corte - pd.Timedelta(days=3))].copy()
    w = w[~w["Fecha"].dt.date.map(lambda d: d in fest)]
    w["tipo"] = np.where(w["Fecha"].dt.dayofweek >= 5, "finde", "laboral")
    g = w.groupby(["tipo", "Intervalo"])[["ll", "r24", "ev72", "r72", "resp", "ns"]].sum()
    tot = w.groupby("tipo")[["ll", "r24", "ev72", "r72", "resp", "ns"]].sum()
    p = pd.DataFrame(index=g.index)
    for kpi, (ev, base) in TASAS.items():
        tasa_i = (g[ev] / g[base]).replace([np.inf, -np.inf], np.nan)
        tasa_d = tot[ev] / tot[base]
        p["idx_" + kpi] = (tasa_i / tasa_d.reindex(g.index.get_level_values(0)).to_numpy()).fillna(1.0)
    p["share_ev72"] = g["ev72"] / g["ll"]
    p["share_resp"] = g["resp"] / g["ll"]
    return p.fillna(0.0)


def proyectar(cal, fest, corte, intervalo_df, modelos, ventana=None):
    """
    intervalo_df: DataFrame con Fecha, Intervalo y, para cada modelo m en `modelos` (claves cortas me/ri/gb), la columna 'll_<m>' con las llamadas proyectadas.
    Devuelve el mismo DataFrame con, por modelo, r24_<m>, ev72_<m>, r72_<m>, resp_<m> y ns_<m> (cuentas por intervalo).
    """
    df = intervalo_df.copy()
    fechas = pd.Series(sorted(df["Fecha"].unique()))
    tipo_dia = pd.Series(np.where(pd.to_datetime(fechas).dt.dayofweek >= 5, "finde", "laboral"), index=fechas)
    esf = pd.to_datetime(fechas).dt.date.map(lambda d: d in fest)
    tipo_dia[esf.to_numpy()] = "finde"  # un festivo se comporta como un domingo
    prof = perfiles(cal, fest, corte)
    tasas = {kpi: tasas_dia(cal, fest, corte, fechas, kpi, ventana) for kpi in TASAS}
    df["tipo"] = df["Fecha"].map(tipo_dia)
    clave = list(zip(df["tipo"], df["Intervalo"]))
    get = lambda col: np.array([prof[col].get(k, 0.0) if k in prof.index else 0.0 for k in clave])
    idx = {k: np.array([prof.loc[c, "idx_" + k] if c in prof.index else 1.0 for c in clave]) for k in TASAS}
    sh72, shr = get("share_ev72"), get("share_resp")
    pos = {f: k for k, f in enumerate(fechas)}
    dia_idx = df["Fecha"].map(pos).to_numpy()

    def reparto(base_i, tasa_dia, idx_i, den_total=None):
        """eventos del intervalo = tasa del día × base total del día × (base_i × idx_i) / suma(base × idx) del día."""
        w = base_i * idx_i
        s = pd.Series(w).groupby(dia_idx).transform("sum").to_numpy()
        b = pd.Series(base_i).groupby(dia_idx).transform("sum").to_numpy()
        return np.where(s > 0, tasa_dia[dia_idx] * b * w / np.where(s > 0, s, 1), 0.0)

    for m in modelos:  # una clave que no es de modelo (por ejemplo 'r0', la regresión sin ajustes) usa las tasas de la regresión
        T = lambda kpi: tasas[kpi].get(m, tasas[kpi]["ri"])
        ll = df["ll_" + m].to_numpy()
        df["r24_" + m] = reparto(ll, T("r24"), idx["r24"])
        ev = ll * sh72
        df["ev72_" + m] = ev
        df["r72_" + m] = reparto(ev, T("r72"), idx["r72"])
        rs = ll * shr
        df["resp_" + m] = rs
        df["ns_" + m] = reparto(rs, T("ns"), idx["ns"])
    df["tasas"] = None
    return df.drop(columns=["tipo", "tasas"]), tasas


if __name__ == "__main__":
    d = descargar()
    print(d.groupby("Fecha")[["ll", "r24", "ev72", "r72", "resp", "ns"]].sum().tail(5))
