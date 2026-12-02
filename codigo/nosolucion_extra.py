"""
Dos pruebas más para la NO SOLUCIÓN (answer_2 = 2), pensadas para la forma de este KPI (una proporción de respuestas de encuesta):

  A) SERIE TEMPORAL de la tasa por cola y día (próximas 4 semanas):
       - Media de las últimas 4 semanas (referencia, la que usa nosolucion.py)
       - Suavizado exponencial: el nivel pesa más lo reciente (vida media elegida con orígenes ANTERIORES a los de prueba) x índice del día de la semana
       - Nivel local (filtro de Kalman, `UnobservedComponents` de statsmodels) sobre la tasa semanal x índice del día de la semana
     Misma validación rolling-origin de 8 orígenes y misma estadística pareada que el resto del proyecto.

  B) TASA POR AGENTE (el indicador del Excel es por agente y cada uno tiene pocas respuestas, así que la tasa cruda es muy ruidosa):
       - Cola (sin efecto del agente): la tasa de su cola
       - Agente crudo: su tasa propia en la ventana
       - Agente suavizado: modelo jerárquico empírico beta-binomial, la tasa del agente se encoge hacia la de su cola según cuántas respuestas tiene
     Se predice la tasa de cada agente en los 28 días siguientes (5 ventanas de prueba sin solaparse) y se mide con la log-verosimilitud
     binomial de las respuestas que llegan. También se mide si los intervalos predictivos cubren lo que ocurre.

Uso (desde C:\\Prediccion):   python nosolucion_extra.py [--recargar]
Salida: resultados/nosolucion/nosolucion_extra.xlsx y gráficas ns_extra_*.png (no se escriben identificadores de agente).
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
import nosolucion as ns  # noqa: E402
import rellamada as r  # noqa: E402

SALIDA = ns.SALIDA
MEDIA = ns.MEDIA
warnings.filterwarnings("ignore")


# ------------------------------------------------------------------------------------------------ datos por agente
def cargar_agentes(recargar: bool) -> pd.DataFrame:
    p = SALIDA / "agentes_ns.pkl"
    if recargar or not p.exists():
        sql = f"""
WITH {r._base()}
SELECT day, agent_id AS agente, agent_queue_name AS cola, COUNTIF(answer_2 IN (1, 2)) AS n, COUNTIF(answer_2 = 2) AS ns
FROM base GROUP BY day, agente, cola HAVING COUNTIF(answer_2 IN (1, 2)) > 0
"""
        d = r.consultar(sql, "respuestas por agente y día")
        d["day"] = pd.to_datetime(d["day"])
        d["n"] = pd.to_numeric(d["n"])
        d["ns"] = pd.to_numeric(d["ns"])
        d.to_pickle(p)
    return pd.read_pickle(p)


# ------------------------------------------------------------------------------------------------ A) serie temporal
def indice_dow(g: pd.DataFrame, T, ventana=84, k=200.0):
    """Cociente entre la tasa de cada día de la semana y la tasa media de las últimas 12 semanas, encogido hacia 1 si hay pocas respuestas."""
    w = g[(g.index > T - pd.Timedelta(days=ventana)) & (g.index <= T)]
    p0 = w["r"].sum() / max(w["n"].sum(), 1)
    out = {}
    for d in range(7):
        s = w[w.index.dayofweek == d]
        out[d] = float(np.clip(((s["r"].sum() + k * p0) / (s["n"].sum() + k)) / max(p0, 1e-9), 0.7, 1.3))
    return out


def nivel_ewma(g: pd.DataFrame, T, hl: float) -> float:
    w = g[g.index <= T]
    peso = 0.5 ** ((T - w.index).days.to_numpy() / hl)
    return float((peso * w["r"].to_numpy()).sum() / max((peso * w["n"].to_numpy()).sum(), 1e-9))


def nivel_local(g: pd.DataFrame, T) -> float:
    """Filtro de Kalman de nivel local sobre la tasa de bloques de 7 días que acaban en el origen."""
    w = g[g.index <= T]
    bloque = ((T - w.index).days // 7)
    s = w.groupby(bloque)[["n", "r"]].sum()
    s = s[s["n"] > 0].sort_index(ascending=False)  # de más antiguo a más reciente
    tasa = (s["r"] / s["n"]).to_numpy()
    if len(tasa) < 8:
        return float(w["r"].sum() / max(w["n"].sum(), 1))
    from statsmodels.tsa.statespace.structural import UnobservedComponents
    try:
        m = UnobservedComponents(tasa, level="llevel").fit(disp=False)
        return float(np.clip(m.forecast(1)[0], 0.02, 0.6))
    except Exception:
        return float(tasa[-4:].mean())


def serie(diario: pd.DataFrame, fest: set, log):
    res2 = r.nivel2(diario, fest, log, objetivos=("ns",))
    pf = res2["predicciones"].copy()
    filas = res2["futuro"]["ns"]["filas"]
    test_orig = sorted(pf["origen"].unique())
    ds = diario.assign(n=diario["respuestas"], r=diario["no_solucion"])
    por_cola = {c: g.set_index("day") for c, g in ds.groupby("cola")}
    idx_cache, lvl_cache = {}, {}

    def idx(c, T):
        if (c, T) not in idx_cache:
            idx_cache[(c, T)] = indice_dow(por_cola[c], T)
        return idx_cache[(c, T)]

    # 1) vida media del suavizado exponencial, con orígenes ANTERIORES a los de prueba
    primero = test_orig[0]
    val = filas[(filas["origen"] < primero) & (filas["dia"] <= primero) & (filas["n"] > 0)]
    val = val[val["origen"] >= val["origen"].max() - pd.Timedelta(weeks=14)]
    errores = {}
    for hl in (7, 14, 28, 56):
        pred = np.array([nivel_ewma(por_cola[c], T, hl) * idx(c, T)[d.dayofweek] for c, T, d in zip(val["cola"], val["origen"], val["dia"])])
        errores[hl] = float(np.abs(pred * val["n"].to_numpy() - val["r"].to_numpy()).sum() / val["r"].sum())
    hl_sel = min(errores, key=errores.get)
    log("  vida media del suavizado (elegida con orígenes anteriores a la prueba): " + ", ".join(f"{h} d: {100 * e:.2f} %" for h, e in errores.items()) + f" → {hl_sel} d")
    # 2) predicciones sobre las filas de prueba
    nombres = {"ewma": f"Suavizado exponencial (vida media {hl_sel} d)", "kalman": "Nivel local (Kalman semanal)"}
    p_ewma, p_kal = [], []
    for c, T, d in zip(pf["cola"], pf["origen"], pf["dia"]):
        k = (c, T)
        if k not in lvl_cache:
            lvl_cache[k] = (nivel_ewma(por_cola[c], T, hl_sel), nivel_local(por_cola[c], T))
        a, b = lvl_cache[k]
        i = idx(c, T)[d.dayofweek]
        p_ewma.append(a * i)
        p_kal.append(b * i)
    pf["p_" + nombres["ewma"]] = p_ewma
    pf["p_" + nombres["kalman"]] = p_kal
    modelos = {MEDIA: "p_ref", "Regresión logística": "p_Regresión logística", "Red neuronal (MLP)": "p_Red neuronal (MLP)",
               nombres["ewma"]: "p_" + nombres["ewma"], nombres["kalman"]: "p_" + nombres["kalman"]}
    for m, col in modelos.items():
        pf["rp_" + m] = pf[col] * pf["n"]
    filas_t, est = [], []
    for nivel, claves, bloque in (("Total semanal (origen x semana)", ["origen", "semana_h"], "origen"), ("Cola x día", ["cola", "dia"], "dia")):
        agg = {"real": ("r", "sum"), **{"pred_" + m: ("rp_" + m, "sum") for m in modelos}}
        u = pf.groupby(claves).agg(**agg).reset_index()
        num = {m: (u["real"] - u["pred_" + m]).abs().to_numpy() for m in modelos}
        t = estadistica.comparar_errores(num, u["real"].to_numpy(), u[bloque].to_numpy(), MEDIA)
        t.insert(0, "Nivel", nivel)
        est.append(t)
        for m in modelos:
            filas_t.append({"Nivel": nivel, "Modelo": m, "Error %": 100 * num[m].sum() / u["real"].sum(),
                            "Sesgo %": 100 * (u["pred_" + m].sum() - u["real"].sum()) / u["real"].sum()})
    est = pd.concat(est, ignore_index=True)
    log("\n  Serie temporal, error de las no soluciones (8 orígenes de prueba):")
    for nivel in ("Total semanal (origen x semana)", "Cola x día"):
        s = est[est["Nivel"] == nivel]
        for _, x in s.iterrows():
            d_ = "" if x["Modelo"] == MEDIA else f" · Δ {x['Δ error vs ref (pp)']:+.2f} pp [{x['Δ IC95 inf']:+.2f}; {x['Δ IC95 sup']:+.2f}] p Holm {x['p Holm']:.2f} ({x['Mejor que la referencia']})"
            log(f"    {nivel.split(' (')[0]:<14} {x['Modelo']:<46} {x['Error %']:.2f} % [{x['Error IC95 inf']:.2f}; {x['Error IC95 sup']:.2f}]{d_}")
    return {"estadistica": est, "tabla": pd.DataFrame(filas_t), "hl": hl_sel, "errores_hl": errores}


# ------------------------------------------------------------------------------------------------ B) agentes
def ajustar_kappa(n, k, mu):
    """Fuerza del a priori (alfa + beta) de un beta-binomial con media `mu` por agente, por máxima verosimilitud."""
    from scipy.optimize import minimize_scalar
    from scipy.special import betaln, gammaln

    def nll(lk):
        kap = np.exp(lk)
        a, b = mu * kap, (1 - mu) * kap
        return -np.sum(betaln(k + a, n - k + b) - betaln(a, b) + gammaln(n + 1) - gammaln(k + 1) - gammaln(n - k + 1))

    res = minimize_scalar(nll, bounds=(np.log(2), np.log(20000)), method="bounded")
    return float(np.exp(res.x))


def agentes(ag: pd.DataFrame, corte, log, horizonte=28, ventanas=(28, 56, 84), n_origenes=5):
    from scipy.stats import betabinom, binom, spearmanr
    filas, kapas, cobertura = [], [], []
    origenes = [corte - pd.Timedelta(days=horizonte * k) for k in range(1, n_origenes + 1)]
    for T in origenes:
        fut = ag[(ag["day"] > T) & (ag["day"] <= T + pd.Timedelta(days=horizonte))].groupby("agente")[["n", "ns"]].sum().rename(columns={"n": "nf", "ns": "kf"})
        for W in ventanas:
            w = ag[(ag["day"] > T - pd.Timedelta(days=W)) & (ag["day"] <= T)]
            if w.empty:
                continue
            principal = w.groupby(["agente", "cola"])["n"].sum().reset_index().sort_values("n").drop_duplicates("agente", keep="last").set_index("agente")["cola"]
            tot = w.groupby("agente")[["n", "ns"]].sum()
            tot["cola"] = principal
            mu_cola = w.groupby("cola")[["n", "ns"]].sum()
            mu_cola = (mu_cola["ns"] / mu_cola["n"])
            tot["mu"] = tot["cola"].map(mu_cola)
            base = tot[tot["n"] >= 10]
            kap = ajustar_kappa(base["n"].to_numpy(), base["ns"].to_numpy(), base["mu"].to_numpy())
            p_glob = w["ns"].sum() / w["n"].sum()
            sd_real = float(np.sqrt(p_glob * (1 - p_glob) / (kap + 1)))
            kapas.append({"Origen": T.date().isoformat(), "Ventana (días)": W, "Agentes": len(base), "Respuestas por agente (mediana)": float(base["n"].median()),
                          "κ (fuerza del a priori)": kap, "Desviación de la tasa real entre agentes (pp)": 100 * sd_real,
                          "Ruido de la tasa cruda con la mediana de respuestas (pp)": 100 * float(np.sqrt(p_glob * (1 - p_glob) / base["n"].median())),
                          "Correlación intraclase": 1 / (kap + 1)})
            e = tot.join(fut, how="inner")
            e = e[(e["n"] >= 1) & (e["nf"] >= 1)].copy()
            e["p_cola"] = e["mu"].clip(0.01, 0.99)
            e["p_crudo"] = (e["ns"] / e["n"]).clip(0.01, 0.99)
            e["p_eb"] = ((e["ns"] + e["mu"] * kap) / (e["n"] + kap)).clip(0.01, 0.99)
            for nombre, col in (("Cola (sin efecto del agente)", "p_cola"), ("Agente crudo", "p_crudo"), ("Agente suavizado (beta-binomial)", "p_eb")):
                p = e[col].to_numpy()
                perdida = -(e["kf"].to_numpy() * np.log(p) + (e["nf"] - e["kf"]).to_numpy() * np.log(1 - p))
                filas.append(pd.DataFrame({"Origen": T.date().isoformat(), "Ventana": W, "Modelo": nombre, "agente": e.index, "perdida": perdida,
                                           "n": e["nf"].to_numpy(), "cuad": e["nf"].to_numpy() * (p - e["kf"].to_numpy() / e["nf"].to_numpy()) ** 2,
                                           "pred": p, "obs": (e["kf"] / e["nf"]).to_numpy()}))
            # cobertura de los intervalos predictivos del recuento futuro
            a, b = e["mu"] * kap + e["ns"], (1 - e["mu"]) * kap + (e["n"] - e["ns"])
            for conf in (0.80, 0.95):
                lo, hi = betabinom(e["nf"].astype(int), a, b).interval(conf)
                cb = float(((e["kf"] >= lo) & (e["kf"] <= hi)).mean())
                lo2, hi2 = binom(e["nf"].astype(int), e["p_crudo"]).interval(conf)
                cr = float(((e["kf"] >= lo2) & (e["kf"] <= hi2)).mean())
                lo3, hi3 = binom(e["nf"].astype(int), e["p_cola"]).interval(conf)
                cc = float(((e["kf"] >= lo3) & (e["kf"] <= hi3)).mean())
                cobertura.append({"Origen": T.date().isoformat(), "Ventana": W, "Nominal": conf, "Beta-binomial suavizado": cb, "Binomial con la tasa cruda": cr,
                                  "Binomial con la tasa de la cola": cc, "Agentes": len(e)})
    det = pd.concat(filas, ignore_index=True)
    kap_df, cob = pd.DataFrame(kapas), pd.DataFrame(cobertura)
    res, est, rank = [], [], []
    for W in ventanas:
        d = det[det["Ventana"] == W]
        ref = "Cola (sin efecto del agente)"
        num = {m: g.groupby("agente")["perdida"].sum() for m, g in d.groupby("Modelo")}
        den = d[d["Modelo"] == ref].groupby("agente")["n"].sum()
        t = estadistica.comparar_errores({m: v.reindex(den.index).to_numpy() for m, v in num.items()}, den.to_numpy(), den.index.to_numpy(), ref, n_boot=2000)
        t.insert(0, "Ventana (días)", W)
        est.append(t)
        for m, g in d.groupby("Modelo"):
            rk = [spearmanr(x["pred"], x["obs"])[0] for _, x in g[g["n"] >= 30].groupby("Origen") if len(x) > 20]
            res.append({"Ventana (días)": W, "Modelo": m, "Log-verosimilitud negativa por respuesta": g["perdida"].sum() / g["n"].sum(),
                        "RMSE ponderado (pp)": 100 * float(np.sqrt(g["cuad"].sum() / g["n"].sum())), "Agentes x ventanas": len(g),
                        "Correlación de Spearman con lo observado (agentes con >= 30 respuestas)": float(np.nanmean(rk)) if rk else np.nan})
    return {"resumen": pd.DataFrame(res), "estadistica": pd.concat(est, ignore_index=True), "kappa": kap_df, "cobertura": cob, "detalle": det}


# ------------------------------------------------------------------------------------------------ gráficas
def graficas(rs, ra):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    azul, naranja, aqua, gris, lila = "#2a78d6", "#eb6834", "#1baf7a", "#8a8f98", "#7a5fc4"
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.alpha": .25})
    fig, ejes = plt.subplots(1, 2, figsize=(11, 4.0))
    s = rs["estadistica"]
    s = s[(s["Nivel"] == "Total semanal (origen x semana)") & (s["Comparado con"] == MEDIA)].reset_index(drop=True)
    colores = [gris, azul, lila, naranja, aqua]
    for k, x in s.iterrows():
        ejes[0].errorbar(x["Error %"], k, xerr=[[x["Error %"] - x["Error IC95 inf"]], [x["Error IC95 sup"] - x["Error %"]]], fmt="o", ms=7, color=colores[k % 5], capsize=4, lw=2)
        ejes[0].text(x["Error IC95 sup"] + 0.15, k, f"{x['Error %']:.1f} %".replace(".", ","), va="center", fontsize=9)
    ejes[0].set_yticks(range(len(s)))
    ejes[0].set_yticklabels([m.replace(" (referencia)", "").replace(" (vida media", "\n(vida media") for m in s["Modelo"]], fontsize=8)
    ejes[0].invert_yaxis()
    ejes[0].set_title("Tasa de no solución, total semanal", fontsize=10)
    ejes[0].set_xlabel("Error % (IC 95 %; menos es mejor)")
    cob = ra["cobertura"]
    c = cob[cob["Ventana"] == 84].groupby("Nominal")[["Beta-binomial suavizado", "Binomial con la tasa cruda", "Binomial con la tasa de la cola"]].mean() * 100
    x = np.arange(len(c))
    ancho = 0.26
    for k, (col_, color) in enumerate((("Beta-binomial suavizado", naranja), ("Binomial con la tasa cruda", gris), ("Binomial con la tasa de la cola", azul))):
        ejes[1].bar(x + (k - 1) * ancho, c[col_], ancho, color=color, label=col_)
        for xi, v in zip(x + (k - 1) * ancho, c[col_]):
            ejes[1].text(xi, v + 1, f"{v:.0f}", ha="center", fontsize=8)
    ejes[1].set_xticks(x)
    ejes[1].set_xticklabels([f"Intervalo del {int(100 * n)} %" for n in c.index])
    for n_, xi in zip(c.index, x):
        ejes[1].plot([xi - 0.42, xi + 0.42], [100 * n_] * 2, color="#333", lw=1, ls="--")
    ejes[1].set_ylim(0, 108)
    ejes[1].set_ylabel("% de agentes cuyo resultado cae dentro")
    ejes[1].set_title("Cobertura de los intervalos por agente (línea = nominal)", fontsize=10)
    ejes[1].legend(frameon=False, fontsize=8, loc="lower right")
    fig.tight_layout()
    p = SALIDA / "ns_extra_serie_agentes.png"
    fig.savefig(p, dpi=150)
    plt.close(fig)
    # forest de la log-verosimilitud por agente
    fig, ax = plt.subplots(figsize=(7.5, 3.4))
    e = ra["estadistica"]
    e = e[(e["Ventana (días)"] == 84) & (e["Comparado con"] == "Cola (sin efecto del agente)") & (e["Modelo"] != "Cola (sin efecto del agente)")].reset_index(drop=True)
    for k, x in e.iterrows():
        ax.errorbar(x["Δ error vs ref (pp)"] / 100, k, xerr=[[(x["Δ error vs ref (pp)"] - x["Δ IC95 inf"]) / 100], [(x["Δ IC95 sup"] - x["Δ error vs ref (pp)"]) / 100]], fmt="o", ms=7,
                    color=[gris, naranja][k % 2], capsize=4, lw=2)
    ax.axvline(0, color="#555", lw=1)
    ax.set_yticks(range(len(e)))
    ax.set_yticklabels(e["Modelo"])
    ax.invert_yaxis()
    ax.set_xlabel("Δ log-verosimilitud negativa por respuesta frente a la cola (negativo = mejor)")
    ax.set_title("Predicción de la tasa por agente (ventana de 84 días)", fontsize=10)
    fig.tight_layout()
    p2 = SALIDA / "ns_extra_agentes_forest.png"
    fig.savefig(p2, dpi=150)
    plt.close(fig)
    return [p, p2]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--recargar", action="store_true")
    a = ap.parse_args()
    lineas = []

    def log(t=""):
        print(t, flush=True)
        lineas.append(t)

    ll, diario, li = ns.cargar(False, log)
    fest = r.festivos(range(2026, 2028))
    diario, descartados = ns.quitar_dias_a_medias(diario, fest)
    corte = r.fecha_corte(diario, "ns")
    log(f"Último día maduro: {corte.date()}")
    log("\n[A] Serie temporal de la tasa por cola y día")
    rs = serie(diario, fest, log)
    log("\n[B] Tasa por agente")
    ag = cargar_agentes(a.recargar)
    ag = ag[ag["day"] <= corte]
    ra = agentes(ag, corte, log)
    k = ra["kappa"]
    for W in (28, 56, 84):
        x = k[k["Ventana (días)"] == W]
        log(f"  ventana {W} d: {x['Agentes'].mean():.0f} agentes, mediana de {x['Respuestas por agente (mediana)'].mean():.0f} respuestas por agente; κ medio {x['κ (fuerza del a priori)'].mean():.0f}; "
            f"las diferencias reales entre agentes tienen una desviación de {x['Desviación de la tasa real entre agentes (pp)'].mean():.1f} pp "
            f"(el ruido de la tasa cruda es de {x['Ruido de la tasa cruda con la mediana de respuestas (pp)'].mean():.1f} pp)")
    log("\n  Log-verosimilitud negativa por respuesta (menos es mejor):")
    for _, x in ra["resumen"].iterrows():
        log(f"    ventana {int(x['Ventana (días)'])} d · {x['Modelo']:<36} {x['Log-verosimilitud negativa por respuesta']:.4f} · RMSE {x['RMSE ponderado (pp)']:.2f} pp · Spearman {x['Correlación de Spearman con lo observado (agentes con >= 30 respuestas)']:.2f}")
    e = ra["estadistica"]
    log("\n  Frente a la cola (sin efecto del agente):")
    for _, x in e[e["Comparado con"] == "Cola (sin efecto del agente)"].dropna(subset=["Δ error vs ref (pp)"]).iterrows():
        log(f"    ventana {int(x['Ventana (días)'])} d · {x['Modelo']:<36} Δ {x['Δ error vs ref (pp)'] / 100:+.4f} [{x['Δ IC95 inf'] / 100:+.4f}; {x['Δ IC95 sup'] / 100:+.4f}] p Holm {x['p Holm']:.3f} ({x['Mejor que la referencia']})")
    c = ra["cobertura"].groupby(["Ventana", "Nominal"])[["Beta-binomial suavizado", "Binomial con la tasa cruda", "Binomial con la tasa de la cola"]].mean() * 100
    log("\n  Cobertura de los intervalos predictivos (% de agentes dentro; nominal 80 / 95):\n" + c.round(1).to_string())
    rutas = graficas(rs, ra)
    with pd.ExcelWriter(SALIDA / "nosolucion_extra.xlsx") as xw:
        rs["tabla"].round(4).to_excel(xw, sheet_name="Serie_resumen", index=False)
        rs["estadistica"].to_excel(xw, sheet_name="Serie_estadistica", index=False)
        ra["resumen"].to_excel(xw, sheet_name="Agentes_resumen", index=False)
        ra["estadistica"].to_excel(xw, sheet_name="Agentes_estadistica", index=False)
        ra["kappa"].to_excel(xw, sheet_name="Agentes_variabilidad", index=False)
        ra["cobertura"].to_excel(xw, sheet_name="Agentes_cobertura", index=False)
    (SALIDA / "nosolucion_extra_resumen.txt").write_text("\n".join(lineas), encoding="utf-8")
    log(f"\nListo. Resultados en {SALIDA / 'nosolucion_extra.xlsx'}")


if __name__ == "__main__":
    main()
