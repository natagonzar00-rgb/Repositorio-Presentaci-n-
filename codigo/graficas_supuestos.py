"""Pruebas y gráficas de la diapositiva de supuestos para los seis indicadores.

Llamadas y AHT: las pruebas salen de pruebas_supuestos.py (mismos residuos STL). TMO, rellamada a 24 h, rellamada a 72 h y no solución
se prueban aquí con el mismo procedimiento que el AHT: son cocientes (segundos / llamadas, eventos / base), así que se descomponen sin logaritmo
y la heterocedasticidad se mira frente a la base del intervalo.

Salidas: presentacion/fuente/supuestos.json (lo lee construir.py) y resultados/tendencia/pruebas_supuestos_kpis.json
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats
from statsmodels.stats.diagnostic import acorr_ljungbox, het_breuschpagan, lilliefors
from statsmodels.stats.stattools import durbin_watson, jarque_bera
from statsmodels.tsa.stattools import acf, adfuller, kpss

sys.path.insert(0, str(Path(__file__).parent))
from tendencia import CSV, cambio_de_nivel, descomponer, serie_diaria, sobredispersion  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
SALIDA = RAIZ / "presentacion" / "fuente" / "supuestos.json"
PRUEBAS = RAIZ / "resultados" / "tendencia" / "pruebas_supuestos.json"
PRUEBAS_KPIS = RAIZ / "resultados" / "tendencia" / "pruebas_supuestos_kpis.json"
CALIDAD = RAIZ / "resultados" / "comparacion" / "real_calidad_15min.pkl"  # de kpis_calidad.py


def r(x, n=3):
    return None if x is None or not np.isfinite(x) else float(round(float(x), n))


def cociente(out, nombre, d, validos, dia, iv, escala, dec, xl):
    """Pruebas y gráficas de un indicador que es un cociente. dia: DataFrame por fecha con num y den. iv: por fecha e intervalo con num y den."""
    y = (escala * dia["num"] / dia["den"].where(dia["den"] > 0)).reindex(d.index)
    excl = d["excluido"] | y.isna()
    st = descomponer(y, excl, logaritmo=False)
    ok = validos & ~excl
    e = st["resto"][ok].dropna()
    pr = {}
    ks, p_ks = lilliefors(e.values, dist="norm")
    sw, p_sw = stats.shapiro(e.values)
    jb, p_jb, sk, ku = jarque_bera(e.values)
    pr["normalidad"] = {"ks_lilliefors": r(ks, 4), "p_ks": r(p_ks, 6), "shapiro": r(sw, 4), "p_shapiro": r(p_sw, 6), "jarque_bera": r(jb, 2), "p_jb": r(p_jb, 6),
                        "asimetria": r(sk, 2), "curtosis": r(ku, 2), "n": int(len(e))}
    lb = acorr_ljungbox(e.values, lags=[7, 14], return_df=True)
    pr["independencia"] = {"ljung_box_7": r(lb["lb_stat"].iloc[0], 1), "p_lb_7": r(lb["lb_pvalue"].iloc[0], 8), "ljung_box_14": r(lb["lb_stat"].iloc[1], 1),
                           "p_lb_14": r(lb["lb_pvalue"].iloc[1], 8), "durbin_watson": r(durbin_watson(e.values), 3), "acf1": r(e.autocorr(1), 3)}
    s = (st["valor"].where(~excl).interpolate(limit_direction="both") - st["semanal"]).dropna().values
    a, k = adfuller(s, autolag="AIC", regression="c"), kpss(s, regression="c", nlags="auto")
    pr["estacionariedad"] = {"adf": r(a[0], 3), "p_adf": r(a[1], 6), "kpss": r(k[0], 3), "p_kpss": r(k[1], 4)}
    yd = y[ok]
    hk, pk = stats.kruskal(*[x.values for _, x in yd.groupby(yd.index.dayofweek)])
    iv = iv[iv["Fecha"].isin(d.index[ok]) & (iv["den"] > 0)].copy()
    iv["v"] = escala * iv["num"] / iv["den"]
    iv["hora"] = iv["Intervalo"].astype(str).str[:2].astype(int)
    iv["dow"] = iv["Fecha"].dt.dayofweek
    hh, ph = stats.kruskal(*[x["v"].values for _, x in iv.groupby("hora") if len(x) >= 20])
    pr["estacionalidad"] = {"kruskal_dia": r(hk, 1), "p_dia": float(pk), "kruskal_hora": r(hh, 1), "p_hora": float(ph)}
    X = sm.add_constant(pd.get_dummies(iv[["dow", "Intervalo"]].astype(str), drop_first=True).astype(float))
    m = sm.OLS(iv["v"].values, X.values).fit()
    bp = het_breuschpagan(m.resid, sm.add_constant(1 / iv["den"].values))
    pr["heterocedasticidad"] = {"breusch_pagan": r(bp[0], 1), "p_bp": float(bp[1]), "n": int(len(iv))}
    for clave, v in pr.items():
        out["pruebas"].setdefault(clave, {})[nombre] = v

    z = (e - e.mean()) / e.std()
    bordes = np.arange(-4, 4.01, 0.5)
    cnt, _ = np.histogram(z.clip(-3.99, 3.99), bins=bordes)
    out["normalidad"][nombre] = {"bordes": [r(b, 1) for b in bordes], "obs": [int(c) for c in cnt], "normal": [r(x, 1) for x in len(z) * np.diff(stats.norm.cdf(bordes))],
                                 "fuera2": int((abs(z) > 2).sum()), "fuera2_normal": r(len(z) * 2 * stats.norm.sf(2), 1), "n": int(len(z))}
    out["independencia"][nombre] = {"acf": [r(x) for x in acf(e.values, nlags=21)[1:]], "limite": r(1.96 / np.sqrt(len(e)))}
    out["estacionariedad"][nombre] = {"v": [r(x, dec) for x in (st["valor"] - st["semanal"]).where(ok)], "t": [r(x, dec) for x in st["tendencia"]]}
    dd = dia.reindex(d.index[ok])
    pdow = dd.groupby(dd.index.dayofweek)[["num", "den"]].sum()
    ph_ = iv.groupby("hora")[["num", "den"]].sum().reindex(out["estacionalidad"]["horas"])
    out["estacionalidad"][nombre] = {"dia": [r(x, dec) for x in escala * pdow["num"] / pdow["den"]], "hora": [r(x, dec) for x in escala * ph_["num"] / ph_["den"]]}
    rec = iv[iv["Fecha"] > iv["Fecha"].max() - pd.Timedelta(weeks=12)]
    g = rec.groupby(["dow", "Intervalo"]).agg(media=("den", "mean"), sd=("v", "std"), n=("v", "count")).dropna()
    g = g[(g["n"] >= 6) & (g["media"] >= 1)]
    out["heterocedasticidad"][nombre] = {"x": [r(x, 1) for x in g["media"]], "y": [r(x, dec) for x in g["sd"]], "xl": xl}


def main():
    d, _ = serie_diaria()
    ll = descomponer(d["Llamadas"], d["excluido"], logaritmo=True)
    ah = descomponer(d["AHT"], d["excluido"], logaritmo=False)
    validos = ~d["excluido"] & ~d["festivo"]
    res = {"Llamadas": np.log(ll["resto"][validos]).dropna(), "AHT": ah["resto"][validos].dropna()}
    out = {"pruebas": json.loads(PRUEBAS.read_text(encoding="utf-8"))}

    # normalidad: histograma de los residuos estandarizados frente a la normal
    bordes = np.arange(-4, 4.01, 0.5)
    out["normalidad"] = {}
    for k, e in res.items():
        z = (e - e.mean()) / e.std()
        cnt, _ = np.histogram(z.clip(-3.99, 3.99), bins=bordes)
        esp = len(z) * np.diff(stats.norm.cdf(bordes))
        out["normalidad"][k] = {"bordes": [r(b, 1) for b in bordes], "obs": [int(c) for c in cnt], "normal": [r(x, 1) for x in esp],
                                "fuera2": int((abs(z) > 2).sum()), "fuera2_normal": r(len(z) * 2 * stats.norm.sf(2), 1), "n": int(len(z))}

    # independencia: autocorrelación de los residuos hasta 21 días
    out["independencia"] = {k: {"acf": [r(x) for x in acf(e.values, nlags=21)[1:]], "limite": r(1.96 / np.sqrt(len(e)))} for k, e in res.items()}

    # estacionariedad: serie diaria sin efecto semanal, con su tendencia y el cambio de nivel
    cn = cambio_de_nivel(ll)
    sl = (ll["valor"] / ll["semanal"]).where(validos)  # sin festivos ni días excluidos
    sa = (ah["valor"] - ah["semanal"]).where(validos)
    out["estacionariedad"] = {"fechas": [x.strftime("%Y-%m-%d") for x in d.index],
                              "Llamadas": {"v": [r(x, 0) for x in sl], "t": [r(x, 0) for x in ll["tendencia"]]},
                              "AHT": {"v": [r(x, 1) for x in sa], "t": [r(x, 1) for x in ah["tendencia"]]},
                              "cambio": {"fecha": cn["fecha"].strftime("%Y-%m-%d"), "antes": r(cn["antes"], 0), "despues": r(cn["despues"], 0),
                                         "pct": r(cn["cambio_pct"], 1)}}

    # estacionalidad: media por día de la semana y por hora
    dd = d[validos]
    dow = dd.groupby(dd.index.dayofweek)[["Llamadas", "Suma_AHT"]].mean()
    df = pd.read_csv(CSV, encoding="utf-8")
    df["Fecha"] = pd.to_datetime(df["Fecha"])
    df = df[df["Fecha"].isin(dd.index)]
    df["hora"] = df["Intervalo"].astype(str).str[:2].astype(int)
    h = df.groupby("hora")[["Llamadas", "Suma_AHT"]].sum()
    out["estacionalidad"] = {"dias": ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"],
                             "Llamadas": {"dia": [r(x, 0) for x in dow["Llamadas"]], "hora": [r(x / len(dd), 0) for x in h["Llamadas"]]},
                             "AHT": {"dia": [r(x, 1) for x in dow["Suma_AHT"] / dow["Llamadas"]], "hora": [r(x, 1) for x in h["Suma_AHT"] / h["Llamadas"]]},
                             "horas": [int(x) for x in h.index]}

    # heterocedasticidad: por día de la semana e intervalo (últimas 12 semanas), cómo varía la dispersión con el nivel
    pi = df.groupby(["Fecha", "Intervalo"], as_index=False)[["Llamadas", "Suma_AHT"]].sum()
    pi = pi[pi["Fecha"] > pi["Fecha"].max() - pd.Timedelta(weeks=12)]
    pi["dow"] = pi["Fecha"].dt.dayofweek
    pi["AHT"] = pi["Suma_AHT"] / pi["Llamadas"].where(pi["Llamadas"] > 0)
    g = pi.groupby(["dow", "Intervalo"]).agg(media=("Llamadas", "mean"), var=("Llamadas", "var"), sd_aht=("AHT", "std"), n=("Llamadas", "count")).dropna()
    g = g[(g["n"] >= 6) & (g["media"] >= 1)]
    out["heterocedasticidad"] = {"Llamadas": {"x": [r(x, 1) for x in g["media"]], "y": [r(np.sqrt(x), 1) for x in g["var"]],
                                              "indice": r(sobredispersion()["indice"], 2)},
                                 "AHT": {"x": [r(x, 1) for x in g["media"]], "y": [r(x, 1) for x in g["sd_aht"]]}}
    # TMO y tasas de calidad, con el mismo procedimiento que el AHT
    out["heterocedasticidad"]["AHT"]["xl"] = "Llamadas medias del intervalo"
    tmo_iv = df.groupby(["Fecha", "Intervalo"], as_index=False)[["Suma_TMO", "Llamadas"]].sum().rename(columns={"Suma_TMO": "num", "Llamadas": "den"})
    tmo_dia = d[["Llamadas"]].assign(num=pd.read_csv(CSV, encoding="utf-8").assign(Fecha=lambda x: pd.to_datetime(x["Fecha"])).groupby("Fecha")["Suma_TMO"].sum()).rename(columns={"Llamadas": "den"})
    cociente(out, "TMO", d, validos, tmo_dia, tmo_iv, 1, 1, "Llamadas medias del intervalo")
    cal = pd.read_pickle(CALIDAD)
    cal["Fecha"] = pd.to_datetime(cal["Fecha"])
    cal = cal[cal["Fecha"] <= d.index.max()]
    for nombre, ev, base, xl in (("Rellamada 24 h", "r24", "ll", "Llamadas medias del intervalo"), ("Rellamada 72 h", "r72", "ev72", "Llamadas evaluadas medias"),
                                 ("No solución", "ns", "resp", "Respuestas medias a la encuesta")):
        iv = cal[["Fecha", "Intervalo", ev, base]].rename(columns={ev: "num", base: "den"})
        cociente(out, nombre, d, validos, iv.groupby("Fecha")[["num", "den"]].sum(), iv, 100, 2, xl)
    PRUEBAS_KPIS.write_text(json.dumps(out["pruebas"], ensure_ascii=False, indent=1), encoding="utf-8")
    SALIDA.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{SALIDA} ({SALIDA.stat().st_size / 1024:.0f} KB); índice var/media = {out['heterocedasticidad']['Llamadas']['indice']}; cambio {out['estacionariedad']['cambio']}")


if __name__ == "__main__":
    main()
