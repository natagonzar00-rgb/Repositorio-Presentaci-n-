"""
Predicción de la NO SOLUCIÓN de Atención (fuente: mm-datamart-kd.ATC.genesys_cloud_agent_kpi, vía el DSN BQCOL).

Definición (la del Excel de seguimiento). `answer_2` es la pregunta 2 de la encuesta: 1 = solucionó, 2 = no solucionó.
    No solución % = llamadas con answer_2 = 2 / (llamadas con answer_2 = 1 + llamadas con answer_2 = 2), entrantes
Solo cuentan las llamadas que contestaron la encuesta (answer_2 con valor); las demás no entran ni en el numerador ni en el denominador.
(En la fórmula del Excel, el primer término del denominador no filtra "INBOUND"; da igual porque answer_2 solo viene en entrantes.)

Mismo planteamiento y mismos cinco modelos que la rellamada (rellamada.py), dos niveles:
  Nivel 1 · POR LLAMADA     probabilidad de que una llamada que contesta la encuesta sea "no solución". Se entrena hasta 4 semanas
                            antes del final y se prueba en las 4 últimas semanas completas.
  Nivel 2 · TASA POR COLA Y DÍA   tasa de no solución de cada cola y día en las próximas 4 semanas (rolling origin semanal), ponderada por
                            las respuestas. Con la proyección de cuántas llamadas de no solución se esperan.
Y un experimento con motivo, resolución y sentimiento de Insights-YGMM (solo desde el 05/08/2026).

Modelos: media de las últimas 4 semanas (referencia), regresión logística, gradient boosting, XGBoost y red neuronal MLP.
Todo con intervalos de confianza por bootstrap de bloques y pruebas pareadas (estadistica.py).

Uso (desde C:\\Prediccion):
  python nosolucion.py                 descarga (si no hay caché), prueba los modelos y escribe resultados/nosolucion/
  python nosolucion.py --recargar      vuelve a descargar de BigQuery
  python nosolucion.py --sin-insights  salta el experimento con Insights-YGMM
Salida en resultados/nosolucion/: nosolucion_resultados.xlsx, gráficas PNG y nosolucion_resumen.txt
"""
import argparse
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]  # carpeta del proyecto (el código vive en codigo/)
sys.path.insert(0, str(RAIZ))
import estadistica  # noqa: E402
import rellamada as r  # noqa: E402

SALIDA = RAIZ / "resultados" / "nosolucion"
MEDIA = "Media últimas 4 semanas (referencia)"
PRIOR_NS, K_AGENTE = 0.175, 30.0  # tasa general y peso para suavizar la tasa de un agente con pocas respuestas
CATS_LLAMADA = ("cola", "marca", "agencia", "servicio", "disconnect_type", "segment_ds", "billing_type_ds")
warnings.filterwarnings("ignore")


# ------------------------------------------------------------------------------------------------ datos
def sql_diario_ns() -> str:
    return f"""
WITH {r._base()}
SELECT day, agent_queue_name AS cola, COUNT(*) AS llamadas,
  COUNTIF(answer_2 IN (1, 2)) AS respuestas, COUNTIF(answer_2 = 2) AS no_solucion
FROM base GROUP BY day, cola ORDER BY day, cola
"""


def _numeros(ll: pd.DataFrame, extra_cat=()) -> pd.DataFrame:
    ll["day"] = pd.to_datetime(ll["day"])
    cats = set(CATS_LLAMADA) | set(extra_cat) | {"day"}
    for c in ll.columns:
        if c not in cats:
            ll[c] = pd.to_numeric(ll[c], errors="coerce")
    return ll


def cargar(recargar: bool, log):
    SALIDA.mkdir(exist_ok=True)
    p_d, p_l, p_i = SALIDA / "diario_ns.pkl", SALIDA / "llamadas_ns.pkl", SALIDA / "llamadas_ns_insights.pkl"
    if recargar or not p_d.exists():
        d = r.consultar(sql_diario_ns(), "diario de la encuesta por cola")
        d["day"] = pd.to_datetime(d["day"])
        for c in ["llamadas", "respuestas", "no_solucion"]:
            d[c] = pd.to_numeric(d[c])
        d.to_pickle(p_d)
        # comprobación de la definición: answer_2 solo debe venir en entrantes
        chk = r.consultar(f"SELECT direction, COUNTIF(answer_2 IN (1, 2)) AS con_answer_2, COUNT(*) AS filas FROM {r.TABLA} "
                          f"WHERE agent_brand IN ('YOIGO', 'MASMOVIL') AND day >= '{r.DESDE}' AND day < CURRENT_DATE() GROUP BY 1", "answer_2 por dirección")
        chk.to_csv(SALIDA / "answer_2_por_direccion.csv", index=False)
        log("  answer_2 con valor por dirección: " + ", ".join(f"{x.direction} {int(x.con_answer_2):,}" for x in chk.itertuples()))
    if recargar or not p_l.exists():
        ll = r.consultar(r.sql_llamadas(1, insights=False, encuesta=True), "llamadas con respuesta (answer_2)")
        _numeros(ll).to_pickle(p_l)
    if recargar or not p_i.exists():
        li = r.consultar(r.sql_llamadas(1, insights=True, encuesta=True), "llamadas con respuesta e Insights-YGMM")
        cats_ins = (*r.CAT_MOTIVOS, *r.CAT_RESOLUCION, *r.CAT_OTROS)
        _numeros(li, cats_ins).to_pickle(p_i)
    return pd.read_pickle(p_l), pd.read_pickle(p_d), pd.read_pickle(p_i)


# ------------------------------------------------------------------------------------------------ días a medio cargar
def quitar_dias_a_medias(diario: pd.DataFrame, fest: set):
    """Mismo criterio que la proyección: se quitan del final los días por debajo del 85 % de la mediana de su mismo día de la semana."""
    por_dia = diario.groupby("day")["llamadas"].sum()
    descartados = []
    while len(por_dia) > 35:
        ultimo = por_dia.index[-1]
        previos = [por_dia.get(ultimo - pd.Timedelta(weeks=k)) for k in range(1, 5)]
        previos = [v for v in previos if v is not None]
        if ultimo in fest or not previos or por_dia.iloc[-1] >= 0.85 * float(np.median(previos)):
            break
        descartados.append(ultimo)
        por_dia = por_dia.iloc[:-1]
    return diario[~diario["day"].isin(descartados)], descartados


# ------------------------------------------------------------------------------------------------ variables
NUM_AG_NS = ["ag_tasa_ns", "ag_resp"]
PASOS = [("Paso 0 · solo datos de la llamada", r.NUM_BASE, r.CAT_BASE),
         ("Paso 1 · + historial 24 h / 7 / 30 días del cliente", r.NUM_BASE + r.NUM_HISTORIAL, r.CAT_BASE),
         ("Paso 2 · + historial 90 días, abandonos y salientes previos", r.NUM_BASE + r.NUM_HISTORIAL + r.NUM_HIST90 + r.NUM_EVENTOS, r.CAT_BASE),
         ("Paso 3 · + agente, agencia y su tasa pasada de no solución (todo)",
          r.NUMERICAS + NUM_AG_NS, r.CATEGORICAS)]


def variables(ll: pd.DataFrame, fest: set, insights: bool = False) -> pd.DataFrame:
    X = r.caracteristicas(ll, fest)
    X["ag_resp"] = np.log1p(ll["ag_nresp"].fillna(0))
    X["ag_tasa_ns"] = (ll["ag_nns"].fillna(0) + K_AGENTE * PRIOR_NS) / (ll["ag_nresp"].fillna(0) + K_AGENTE)
    if insights:
        for c in r.NUM_RESOLUCION + r.NUM_OTROS:
            X[c] = ll[c].astype(float).fillna(-1)
        for c in r.CAT_MOTIVOS + r.CAT_RESOLUCION + r.CAT_OTROS:
            X[c] = ll[c].astype("string").fillna("(vacío)")
    return X


# ------------------------------------------------------------------------------------------------ nivel 1
def correr(X: pd.DataFrame, y: np.ndarray, ini_test, pasos, titulo, log, max_entrena=600_000, desde_entrena=None):
    """Referencia, pasos de variables (gradient boosting), cuatro modelos con todo, estadística pareada, utilidad por tramos y calibración."""
    d = X.copy()
    d["y"] = y.astype(int)
    if desde_entrena is not None:
        d = d[d["day"] >= pd.Timestamp(desde_entrena)]
    tr, te = d[d["day"] < ini_test], d[d["day"] >= ini_test]
    log(f"\n[{titulo}] entrena {len(tr):,} respuestas ({tr['day'].min().date()} a {tr['day'].max().date()}) · prueba {len(te):,} "
        f"({te['day'].min().date()} a {te['day'].max().date()}) · % no solución {100 * tr['y'].mean():.2f} / {100 * te['y'].mean():.2f}")
    tr_fit = tr if len(tr) <= max_entrena else tr.sample(max_entrena, random_state=r.SEMILLA)
    filas, preds, pasos_pred = [], {}, {}
    p_ref = r.referencia_llamada(tr, te, "y")
    preds[MEDIA] = p_ref
    filas.append({"Modelo": MEDIA, **r.metricas_probabilidad(te["y"].values, p_ref), "Segundos": 0.0})
    for etiqueta, num_p, cat_p in pasos:
        t0 = time.time()
        gb = r._gb(num_p, cat_p).fit(tr_fit[num_p + cat_p], tr_fit["y"])
        p = gb.predict_proba(te[num_p + cat_p])[:, 1]
        pasos_pred["GB " + etiqueta] = p
        met = r.metricas_probabilidad(te["y"].values, p)
        filas.append({"Modelo": "GB " + etiqueta, **met, "Segundos": time.time() - t0})
        log(f"  {etiqueta:<72} AUC {met['AUC']:.4f} · log-loss {met['Log-loss']:.4f}")
    num_t, cat_t = pasos[-1][1], pasos[-1][2]
    importancia = None
    for nombre, fabrica in r.modelos_nivel1(num_t, cat_t).items():
        t0 = time.time()
        m = fabrica()
        mu = tr_fit if nombre != "Red neuronal (MLP)" else tr_fit.sample(min(len(tr_fit), 250_000), random_state=r.SEMILLA)
        m.fit(mu[num_t + cat_t], mu["y"])
        p = m.predict_proba(te[num_t + cat_t])[:, 1]
        preds[nombre] = p
        met = r.metricas_probabilidad(te["y"].values, p)
        filas.append({"Modelo": nombre, **met, "Segundos": time.time() - t0})
        log(f"  {nombre + ' (todo)':<72} AUC {met['AUC']:.4f} · log-loss {met['Log-loss']:.4f} ({time.time() - t0:.0f} s)")
        if nombre == "Gradient boosting":
            from sklearn.inspection import permutation_importance
            sub = te.sample(min(len(te), 30000), random_state=r.SEMILLA)
            pi = permutation_importance(m, sub[num_t + cat_t], sub["y"], scoring="roc_auc", n_repeats=3, random_state=r.SEMILLA, n_jobs=1)
            importancia = pd.Series(pi.importances_mean, index=num_t + cat_t).sort_values(ascending=False)
    # estadística pareada
    yv, dias = te["y"].values, te["day"].values
    est = []
    t = estadistica.comparar_clasificacion(yv, preds, dias, MEDIA)
    t.insert(0, "Comparación", "Modelos frente a la media de 4 semanas")
    est.append(t)
    sin_media = {k: v for k, v in preds.items() if k != MEDIA}
    t = estadistica.comparar_clasificacion(yv, sin_media, dias, "Gradient boosting")
    t.insert(0, "Comparación", "Modelos frente al gradient boosting")
    est.append(t)
    todos = {**{k: v for k, v in pasos_pred.items()}}
    t = estadistica.comparar_clasificacion(yv, todos, dias, "GB " + pasos[0][0])
    t.insert(0, "Comparación", "Pasos de variables frente al Paso 0")
    est.append(t)
    # utilidad práctica y calibración del gradient boosting
    pg = preds["Gradient boosting"]
    orden = np.argsort(-pg)
    lift = []
    for q in (0.05, 0.10, 0.20, 0.50):
        k = int(len(pg) * q)
        top = yv[orden[:k]]
        lift.append({"Tramo": f"{int(q * 100)} % de mayor riesgo", "Llamadas": k, "% no solución": 100 * top.mean(),
                     "Veces la media": top.mean() / yv.mean(), "No soluciones capturadas %": 100 * top.sum() / yv.sum()})
    bajo = yv[orden[-int(len(pg) * 0.10):]]
    lift.append({"Tramo": "10 % de menor riesgo", "Llamadas": len(bajo), "% no solución": 100 * bajo.mean(),
                 "Veces la media": bajo.mean() / yv.mean(), "No soluciones capturadas %": 100 * bajo.sum() / yv.sum()})
    dec = pd.qcut(pd.Series(pg).rank(method="first"), 10, labels=False)
    cal = pd.DataFrame({"p": pg, "y": yv, "d": dec.values}).groupby("d").mean()
    calib = pd.DataFrame({"Decil": np.arange(1, 11), "Predicha %": 100 * cal["p"].values, "Real %": 100 * cal["y"].values})
    g = est[0].set_index("Modelo").loc["Gradient boosting"]
    log(f"  estadística: AUC del gradient boosting {g['AUC']:.3f} [IC95 {g['AUC IC95 inf']:.3f}, {g['AUC IC95 sup']:.3f}]; Δ frente a la media "
        f"{g['Δ AUC vs ref']:+.3f} (p {g['p AUC']:.3f})")
    x = est[1].set_index("Modelo").loc["XGBoost"]
    log(f"  XGBoost frente a gradient boosting: Δ AUC {x['Δ AUC vs ref']:+.4f} [{x['Δ AUC IC95 inf']:+.4f}, {x['Δ AUC IC95 sup']:+.4f}] (p {x['p AUC']:.3f})")
    return {"tabla": pd.DataFrame(filas), "estadistica": pd.concat(est, ignore_index=True), "importancia": importancia,
            "lift": pd.DataFrame(lift), "calibracion": calib, "preds": preds, "y": yv, "dias": dias}


# ------------------------------------------------------------------------------------------------ proyección de la tasa
def proyectar(diario: pd.DataFrame, fest: set, info: dict, ganador: str) -> pd.DataFrame:
    corte = info["corte"]
    ds = diario.copy()
    ds["n"], ds["r"] = ds["respuestas"], ds["no_solucion"]
    peso = diario[diario["day"] > corte - pd.Timedelta(days=28)].groupby("cola")["respuestas"].sum()
    peso = peso / peso.sum()
    ultimo = diario["day"].max()
    filas = []
    for c, g in ds.groupby("cola"):
        g = g.set_index("day")
        pasado = g[g.index <= corte]
        p28, p7 = pasado.iloc[-28:], pasado.iloc[-7:]
        for h in range(1, r.HORIZONTE + r.DIAS_MADUREZ["ns"] + 1):
            d = corte + pd.Timedelta(days=h)
            if d <= ultimo:
                continue
            same = pasado[pasado.index.dayofweek == d.dayofweek].iloc[-4:]
            hf = min(h, r.HORIZONTE)
            filas.append((c, d, hf, d.dayofweek, int(d in fest), d.day, d.month, p28["r"].sum() / max(p28["n"].sum(), 1),
                          p7["r"].sum() / max(p7["n"].sum(), 1), same["r"].sum() / max(same["n"].sum(), 1), np.log1p(p28["llamadas"].sum()),
                          (hf - 1) // 7 + 1, peso[c]))
    ff = pd.DataFrame(filas, columns=["cola", "dia", "h", "dow", "festivo", "dia_mes", "mes", "tasa28", "tasa7", "tasa28_cola_dow",
                                      "log_llamadas28", "semana_h", "peso"])
    if ganador == MEDIA:
        ff["tasa"] = ff["tasa28_cola_dow"]
    else:
        e = r.expandir(info["filas"][info["filas"]["dia"] <= corte])
        m = info["modelos"][ganador]()
        try:
            m.fit(e[r.ENT2], e["y"], **{m.steps[-1][0] + "__sample_weight": e["w"].values})
        except TypeError:
            reps = np.maximum((e["w"] / e["w"].sum() * 60000).round().astype(int), 0)
            e2 = e.loc[e.index.repeat(reps)]
            m.fit(e2[r.ENT2], e2["y"])
        ff["tasa"] = m.predict_proba(ff[r.ENT2])[:, 1]
    dia = ff.groupby("dia").apply(lambda g: pd.Series({"tasa": (g["tasa"] * g["peso"]).sum() / g["peso"].sum()}), include_groups=False).reset_index()
    tot = diario.groupby("day")["respuestas"].sum()
    media_dow = tot[tot.index > ultimo - pd.Timedelta(days=28)].groupby(lambda f: f.dayofweek).mean()
    dia["Respuestas_esperadas"] = dia["dia"].dt.dayofweek.map(media_dow)
    dia["No_solucion_esperadas"] = dia["tasa"] * dia["Respuestas_esperadas"]
    dia["Modelo"] = ganador
    return dia


def elegir_modelo(res2: dict) -> str:
    """Regla del proyecto: el modelo con menos error en el total semanal del backtest (la referencia entra en la comparación)."""
    return res2["tabla"].sort_values("WAPE semana (total) %").iloc[0]["Modelo"]


# ------------------------------------------------------------------------------------------------ gráficas
def graficas(res1, res_i, res2, proy, diario):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    azul, naranja, aqua, gris, lila = "#2a78d6", "#eb6834", "#1baf7a", "#8a8f98", "#7a5fc4"
    col = {MEDIA: gris, "Regresión logística": azul, "Gradient boosting": naranja, "XGBoost": aqua, "Red neuronal (MLP)": lila}
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.alpha": .25})
    rutas = []
    orden = [MEDIA, "Regresión logística", "Gradient boosting", "XGBoost", "Red neuronal (MLP)"]
    paneles = [("Solo datos de la llamada, su historial y el agente", res1)]
    if res_i is not None:
        paneles.append(("Con motivo, resolución y sentimiento (Insights-YGMM)", res_i))
    fig, ejes = plt.subplots(1, len(paneles), figsize=(5.6 * len(paneles), 4.0), sharey=True)
    ejes = np.atleast_1d(ejes)
    for ax, (titulo, rr) in zip(ejes, paneles):
        s = rr["estadistica"]
        s = s[s["Comparación"].str.startswith("Modelos frente a la media")].set_index("Modelo").reindex(orden)
        for k, (m, fila) in enumerate(s.iterrows()):
            ax.errorbar(fila["AUC"], k, xerr=[[fila["AUC"] - fila["AUC IC95 inf"]], [fila["AUC IC95 sup"] - fila["AUC"]]], fmt="o", ms=7,
                        color=col[m], capsize=4, lw=2)
            ax.text(fila["AUC IC95 sup"] + 0.004, k, f"{fila['AUC']:.3f}".replace(".", ","), va="center", fontsize=9)
        ax.set_yticks(range(len(orden)))
        ax.set_yticklabels([m.replace(" (referencia)", "") for m in orden])
        ax.invert_yaxis()
        ax.set_title(titulo, fontsize=10)
        ax.set_xlabel("AUC (IC 95 %)")
    fig.tight_layout()
    p = SALIDA / "ns_auc_ic.png"
    fig.savefig(p, dpi=150)
    plt.close(fig)
    rutas.append(p)
    # utilidad y calibración
    fig, ejes = plt.subplots(1, 2, figsize=(11, 4.2))
    for rr, c, nombre in [(res1, azul, "Sin Insights")] + ([(res_i, naranja, "Con Insights")] if res_i is not None else []):
        lf = rr["lift"]
        ejes[0].plot(range(len(lf)), lf["% no solución"], marker="o", color=c, lw=2, label=nombre)
        for k, v in enumerate(lf["% no solución"]):
            ejes[0].text(k, v + 1.5, f"{v:.0f}", ha="center", fontsize=8, color=c)
        ca = rr["calibracion"]
        ejes[1].plot(ca["Predicha %"], ca["Real %"], marker="o", ms=4, color=c, lw=1.8, label=nombre)
    ejes[0].set_xticks(range(5))
    ejes[0].set_xticklabels([t.replace(" de ", "\nde ") for t in res1["lift"]["Tramo"]], fontsize=8)
    ejes[0].set_ylabel("% no solución")
    ejes[0].set_title("% de no solución según el riesgo del modelo", fontsize=10)
    ejes[0].legend(frameon=False)
    ejes[1].plot([0, 80], [0, 80], color="#bbb", lw=1)
    ejes[1].set_xlabel("Probabilidad predicha (%)")
    ejes[1].set_ylabel("Tasa real (%)")
    ejes[1].set_title("Calibración por deciles", fontsize=10)
    ejes[1].legend(frameon=False)
    fig.tight_layout()
    p = SALIDA / "ns_lift_calibracion.png"
    fig.savefig(p, dpi=150)
    plt.close(fig)
    rutas.append(p)
    # nivel 2
    est = res2["estadistica"]
    fig, ejes = plt.subplots(1, 2, figsize=(11, 4.0), sharey=True)
    for ax, nivel in zip(ejes, ("Total semanal (origen x semana)", "Cola x día")):
        s = est[(est["Nivel"] == nivel) & (est["Comparado con"] == MEDIA)].set_index("Modelo").reindex(orden)
        for k, (m, fila) in enumerate(s.iterrows()):
            ax.errorbar(fila["Error %"], k, xerr=[[fila["Error %"] - fila["Error IC95 inf"]], [fila["Error IC95 sup"] - fila["Error %"]]], fmt="o", ms=7,
                        color=col[m], capsize=4, lw=2)
            ax.text(fila["Error IC95 sup"] + 0.1, k, f"{fila['Error %']:.1f} %".replace(".", ","), va="center", fontsize=9)
        ax.set_yticks(range(len(orden)))
        ax.set_yticklabels([m.replace(" (referencia)", "") for m in orden])
        ax.invert_yaxis()
        ax.set_title(f"Error de las no soluciones: {nivel.split(' (')[0].lower()}", fontsize=10)
        ax.set_xlabel("Error % (IC 95 %; menos es mejor)")
    fig.tight_layout()
    p = SALIDA / "ns_nivel2_error.png"
    fig.savefig(p, dpi=150)
    plt.close(fig)
    rutas.append(p)
    # serie diaria y proyección
    t = diario.groupby("day")[["respuestas", "no_solucion"]].sum()
    t = t[t["respuestas"] > 0]
    tasa = 100 * t["no_solucion"] / t["respuestas"]
    fig, ax = plt.subplots(figsize=(11, 3.8))
    ax.plot(tasa.index, tasa.values, color="#c9ccd1", lw=1, label="Diaria")
    ax.plot(tasa.index, tasa.rolling(7, center=True).mean(), color=azul, lw=2.2, label="Media de 7 días")
    if proy is not None and not proy.empty:
        ax.plot(proy["dia"], 100 * proy["tasa"], color=naranja, lw=2.2, label=f"Proyección ({proy['Modelo'].iloc[0].replace(' (referencia)', '')})")
    ax.set_ylabel("% no solución")
    ax.set_title("Tasa de no solución de las respuestas a la encuesta (8 colas de Atención)", fontsize=10)
    ax.legend(frameon=False, loc="upper right", ncol=3)
    fig.tight_layout()
    p = SALIDA / "ns_serie_proyeccion.png"
    fig.savefig(p, dpi=150)
    plt.close(fig)
    rutas.append(p)
    return rutas


# ------------------------------------------------------------------------------------------------ principal
def main():
    ap = argparse.ArgumentParser(description="Predicción de la no solución (answer_2 = 2)")
    ap.add_argument("--recargar", action="store_true")
    ap.add_argument("--sin-insights", action="store_true")
    ap.add_argument("--max-entrena", type=int, default=600_000)
    a = ap.parse_args()
    SALIDA.mkdir(exist_ok=True)
    lineas = []

    def log(txt=""):
        print(txt, flush=True)
        lineas.append(txt)

    log("Cargando datos…")
    ll, diario, li = cargar(a.recargar, log)
    fest = r.festivos(range(2026, 2028))
    diario, descartados = quitar_dias_a_medias(diario, fest)
    if descartados:
        log("  días a medio cargar, fuera: " + ", ".join(d.strftime("%d/%m") for d in descartados))
        ll, li = ll[ll["day"] <= diario["day"].max()], li[li["day"] <= diario["day"].max()]
    tot = diario[["llamadas", "respuestas", "no_solucion"]].sum()
    log(f"  llamadas del universo {int(tot['llamadas']):,} · con respuesta a la pregunta 2: {int(tot['respuestas']):,} "
        f"({100 * tot['respuestas'] / tot['llamadas']:.1f} %) · no solución {100 * tot['no_solucion'] / tot['respuestas']:.2f} %")
    log(f"  llamadas con respuesta y sus variables: {len(ll):,} (desde {ll['day'].min().date()}) · con Insights-YGMM: {len(li):,} (desde {li['day'].min().date()})")
    corte = r.fecha_corte(diario, "ns")
    ini_test = corte - pd.Timedelta(days=7 * r.SEMANAS_TEST - 1)
    log(f"  último día maduro: {corte.date()} · prueba desde {ini_test.date()}")

    # --- datos descriptivos
    mes = diario.assign(mes=diario["day"].dt.strftime("%Y-%m")).groupby("mes")[["llamadas", "respuestas", "no_solucion"]].sum()
    mes["Respuesta a la encuesta %"] = 100 * mes["respuestas"] / mes["llamadas"]
    mes["No solución %"] = 100 * mes["no_solucion"] / mes["respuestas"]
    cola = diario.groupby("cola")[["llamadas", "respuestas", "no_solucion"]].sum()
    cola["No solución %"] = 100 * cola["no_solucion"] / cola["respuestas"]
    cola.index = [c.split("ATENFIDE_")[-1] if "ATENFIDE_" in c else c for c in cola.index]

    # --- nivel 1
    X = variables(ll, fest)
    res1 = correr(X, (ll["answer_2"] == 2).values, ini_test, PASOS, "Nivel 1 · por llamada", log, a.max_entrena, desde_entrena=r.DESDE_MODELO)
    # experimento: entrenar también con 2025
    d25 = X.copy()
    d25["y"] = (ll["answer_2"] == 2).astype(int).values
    tr25 = d25[d25["day"] < ini_test]
    tr25 = tr25 if len(tr25) <= 2 * a.max_entrena else tr25.sample(2 * a.max_entrena, random_state=r.SEMILLA)
    num_t, cat_t = PASOS[-1][1], PASOS[-1][2]
    gb = r._gb(num_t, cat_t).fit(tr25[num_t + cat_t], tr25["y"])
    te = d25[d25["day"] >= ini_test]
    met25 = r.metricas_probabilidad(te["y"].values, gb.predict_proba(te[num_t + cat_t])[:, 1])
    log(f"  GB con datos desde {tr25['day'].min().date()} ({len(tr25):,} respuestas): AUC {met25['AUC']:.4f} · log-loss {met25['Log-loss']:.4f}")

    # --- Insights
    res_i = None
    if not a.sin_insights:
        Xi = variables(li, fest, insights=True)
        pasos_i = [("Paso 0 · sin Insights (mismas llamadas)", r.NUMERICAS + NUM_AG_NS, r.CATEGORICAS),
                   ("Paso 1 · + motivos 1, 2 y 3", r.NUMERICAS + NUM_AG_NS, r.CATEGORICAS + r.CAT_MOTIVOS),
                   ("Paso 2 · + si se resolvió (Soluciono, estado, confirmaciones)", r.NUMERICAS + NUM_AG_NS + r.NUM_RESOLUCION,
                    r.CATEGORICAS + r.CAT_MOTIVOS + r.CAT_RESOLUCION),
                   ("Paso 3 · + sentimiento, venta, baja y corte brusco (todo)", r.NUMERICAS + NUM_AG_NS + r.NUM_RESOLUCION + r.NUM_OTROS,
                    r.CATEGORICAS + r.CAT_MOTIVOS + r.CAT_RESOLUCION + r.CAT_OTROS)]
        con_dato = (li["motivo_2"].notna() | li["soluciono"].notna()).values
        log(f"\n[Con Insights-YGMM] respuestas con dato de Insights: {100 * con_dato.mean():.1f} %")
        res_i = correr(Xi[con_dato], (li["answer_2"] == 2).values[con_dato], ini_test, pasos_i, "Con Insights-YGMM", log, a.max_entrena)
        sol = li[con_dato].assign(ns=(li["answer_2"] == 2)[con_dato]).groupby("soluciono")["ns"].agg(["mean", "size"])
        sol.columns = ["No solución (encuesta) %", "Llamadas"]
        sol["No solución (encuesta) %"] *= 100
        res_i["soluciono"] = sol.reset_index()
        log("  % de no solución (encuesta) según Insights `Soluciono`: " + ", ".join(
            f"{int(k)}: {v['No solución (encuesta) %']:.1f} % (n={int(v['Llamadas']):,})" for k, v in sol.iterrows() if k == k))

    # --- nivel 2
    res2 = r.nivel2(diario.assign(), fest, log, objetivos=("ns",))
    ganador = elegir_modelo(res2)
    est2 = res2["estadistica"]
    sig = est2[est2["Nivel"].str.startswith("Total") & (est2["Comparado con"] == MEDIA) & (est2["Modelo"] == ganador)]
    nota = "" if ganador == MEDIA or sig.empty else f" (frente a la media: Δ {sig.iloc[0]['Δ error vs ref (pp)']:+.2f} pp, {sig.iloc[0]['Mejor que la referencia'].replace('Sí', 'mejora significativa').replace('No', 'sin diferencia significativa')})"
    log(f"\n  Modelo elegido por menor error semanal: {ganador}{nota}")
    proy = proyectar(diario, fest, res2["futuro"]["ns"], ganador)
    rutas = graficas(res1, res_i, res2, proy, diario)

    with pd.ExcelWriter(SALIDA / "nosolucion_resultados.xlsx") as xw:
        mes.round(3).to_excel(xw, sheet_name="Datos_por_mes")
        cola.round(3).to_excel(xw, sheet_name="Datos_por_cola")
        res1["tabla"].to_excel(xw, sheet_name="Nivel1_por_llamada", index=False)
        res1["estadistica"].to_excel(xw, sheet_name="Nivel1_estadistica", index=False)
        res1["importancia"].rename("caida_AUC").to_frame().to_excel(xw, sheet_name="Nivel1_importancia")
        res1["lift"].to_excel(xw, sheet_name="Nivel1_lift", index=False)
        res1["calibracion"].to_excel(xw, sheet_name="Nivel1_calibracion", index=False)
        pd.DataFrame([{"Experimento": "GB todo, entrenando con datos desde 2025", **met25}]).to_excel(xw, sheet_name="Nivel1_con_2025", index=False)
        if res_i is not None:
            res_i["tabla"].to_excel(xw, sheet_name="Insights", index=False)
            res_i["estadistica"].to_excel(xw, sheet_name="Insights_estadistica", index=False)
            res_i["importancia"].rename("caida_AUC").to_frame().to_excel(xw, sheet_name="Insights_importancia")
            res_i["lift"].to_excel(xw, sheet_name="Insights_lift", index=False)
            res_i["calibracion"].to_excel(xw, sheet_name="Insights_calibracion", index=False)
            res_i["soluciono"].to_excel(xw, sheet_name="Insights_soluciono", index=False)
        res2["tabla"].to_excel(xw, sheet_name="Nivel2_tasa_cola_dia", index=False)
        res2["estadistica"].to_excel(xw, sheet_name="Nivel2_estadistica", index=False)
        proy.to_excel(xw, sheet_name="Proyeccion_28_dias", index=False)
    (SALIDA / "nosolucion_resumen.txt").write_text("\n".join(lineas), encoding="utf-8")
    log(f"\nListo. Resultados en {SALIDA}")


if __name__ == "__main__":
    main()
