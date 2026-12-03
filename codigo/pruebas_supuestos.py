"""Pruebas formales de los supuestos: normalidad, heterocedasticidad, independencia, estacionariedad y estacionalidad.

Usa la misma serie diaria y la misma descomposición STL que tendencia.py. Salida: resultados/tendencia/pruebas_supuestos.json
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.stats.diagnostic import acorr_ljungbox, het_breuschpagan, lilliefors
from statsmodels.stats.stattools import durbin_watson, jarque_bera
from statsmodels.tsa.stattools import adfuller, kpss
import statsmodels.api as sm

sys.path.insert(0, str(Path(__file__).parent))
from tendencia import CSV, descomponer, serie_diaria  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
SALIDA = RAIZ / "resultados" / "tendencia" / "pruebas_supuestos.json"


def r(x, n=4):
    return float(round(float(x), n))


def main():
    d, _ = serie_diaria()
    ll = descomponer(d["Llamadas"], d["excluido"], logaritmo=True)
    ah = descomponer(d["AHT"], d["excluido"], logaritmo=False)
    validos = ~d["excluido"] & ~d["festivo"]
    out = {"dias": int(validos.sum())}

    # residuos del STL (lo que no explican tendencia ni efecto semanal), sin festivos ni días excluidos
    res = {"Llamadas": np.log(ll["resto"][validos]), "AHT": ah["resto"][validos]}

    # 1. normalidad
    out["normalidad"] = {}
    for k, e in res.items():
        e = e.dropna().values
        ks, p_ks = lilliefors(e, dist="norm")
        sw, p_sw = stats.shapiro(e)
        jb, p_jb, sk, ku = jarque_bera(e)
        out["normalidad"][k] = {"ks_lilliefors": r(ks), "p_ks": r(p_ks, 6), "shapiro": r(sw), "p_shapiro": r(p_sw, 6),
                                "jarque_bera": r(jb, 2), "p_jb": r(p_jb, 6), "asimetria": r(sk, 2), "curtosis": r(ku, 2)}

    # 2. independencia: Ljung-Box y Durbin-Watson sobre los mismos residuos
    out["independencia"] = {}
    for k, e in res.items():
        e = e.dropna()
        lb = acorr_ljungbox(e.values, lags=[7, 14], return_df=True)
        out["independencia"][k] = {"ljung_box_7": r(lb["lb_stat"].iloc[0], 1), "p_lb_7": r(lb["lb_pvalue"].iloc[0], 8),
                                   "ljung_box_14": r(lb["lb_stat"].iloc[1], 1), "p_lb_14": r(lb["lb_pvalue"].iloc[1], 8),
                                   "durbin_watson": r(durbin_watson(e.values), 3), "acf1": r(e.autocorr(1), 3)}

    # 3. estacionariedad: ADF (H0 raíz unitaria) y KPSS (H0 estacionaria) sobre la serie sin efecto semanal
    out["estacionariedad"] = {}
    series = {"Llamadas": np.log(ll["valor"].where(~ll["excluido"]).interpolate(limit_direction="both")) - np.log(ll["semanal"]),
              "AHT": ah["valor"].where(~ah["excluido"]).interpolate(limit_direction="both") - ah["semanal"]}
    for k, s in series.items():
        s = s.dropna().values
        adf = adfuller(s, autolag="AIC", regression="c")
        kp = kpss(s, regression="c", nlags="auto")
        out["estacionariedad"][k] = {"adf": r(adf[0], 3), "p_adf": r(adf[1], 6), "kpss": r(kp[0], 3), "p_kpss": r(kp[1], 4)}

    # 4. estacionalidad: Kruskal-Wallis por día de la semana (diario) y por hora (intervalo)
    dd = d[validos].copy()
    dd["dow"] = dd.index.dayofweek
    out["estacionalidad"] = {}
    for k in ["Llamadas", "AHT"]:
        g = [x[k].dropna().values for _, x in dd.groupby("dow")]
        h, p = stats.kruskal(*g)
        out["estacionalidad"][k] = {"kruskal_dia": r(h, 1), "p_dia": float(p)}
    df = pd.read_csv(CSV, encoding="utf-8")
    df["Fecha"] = pd.to_datetime(df["Fecha"])
    pi = df.groupby(["Fecha", "Intervalo"], as_index=False)["Llamadas"].sum()
    pi = pi[pi["Fecha"].isin(dd.index)]
    pi["hora"] = pi["Intervalo"].astype(str).str[:2]
    pi["dow"] = pi["Fecha"].dt.dayofweek
    h, p = stats.kruskal(*[x["Llamadas"].values for _, x in pi.groupby("hora")])
    out["estacionalidad"]["Llamadas"].update({"kruskal_hora": r(h, 1), "p_hora": float(p)})

    # 5. heterocedasticidad: Breusch-Pagan en el modelo por intervalo (día de la semana + intervalo)
    X = pd.get_dummies(pi[["dow", "Intervalo"]].astype(str), drop_first=True).astype(float)
    X = sm.add_constant(X)
    m = sm.OLS(pi["Llamadas"].astype(float).values, X.values).fit()
    bp = het_breuschpagan(m.resid, sm.add_constant(m.fittedvalues))
    # cómo crece la dispersión con el nivel: pendiente de log(|resid|) frente a log(ajustado)
    ok = m.fittedvalues > 1
    pend = np.polyfit(np.log(m.fittedvalues[ok]), np.log(np.abs(m.resid[ok]) + 1e-9), 1)[0]
    out["heterocedasticidad"] = {"Llamadas": {"breusch_pagan": r(bp[0], 1), "p_bp": float(bp[1]), "n": int(len(pi)), "pendiente_log": r(pend, 2)}}
    # AHT por intervalo: misma prueba
    ai = df.groupby(["Fecha", "Intervalo"], as_index=False)[["Llamadas", "Suma_AHT"]].sum() if "Suma_AHT" in df else None
    if ai is not None:
        ai = ai[ai["Fecha"].isin(dd.index) & (ai["Llamadas"] > 0)]
        ai["AHT"] = ai["Suma_AHT"] / ai["Llamadas"]
        ai["dow"] = ai["Fecha"].dt.dayofweek
        Xa = sm.add_constant(pd.get_dummies(ai[["dow", "Intervalo"]].astype(str), drop_first=True).astype(float))
        ma = sm.OLS(ai["AHT"].values, Xa.values).fit()
        # la varianza del AHT de un intervalo depende de cuántas llamadas promedia
        bpa = het_breuschpagan(ma.resid, sm.add_constant(1 / ai["Llamadas"].values))
        out["heterocedasticidad"]["AHT"] = {"breusch_pagan": r(bpa[0], 1), "p_bp": float(bpa[1]), "n": int(len(ai))}

    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
