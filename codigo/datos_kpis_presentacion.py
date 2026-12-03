"""Datos de los seis indicadores para la presentación: validación (28 semanas de backtest), noviembre real frente a proyectado y diciembre.

Llamadas, AHT y TMO ya vienen de presentacion/fuente/calcular.py; aquí se añaden la rellamada a 24 h, la rellamada a 72 h y la no solución
(tasas diarias, con los mismos cinco modelos de kpis_calidad.tasas_dia) y se rehace validacion.json para los seis.

Entradas: resultados/comparacion/modelos_errores.pkl y modelos_resultado.xlsx (de comparar_modelos.py) y real_calidad_15min.pkl (de kpis_calidad.py).
Salidas:  presentacion/fuente/validacion.json y presentacion/fuente/calidad.json (los lee construir.py)
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "codigo"))
sys.path.insert(0, str(RAIZ / "Herramientas" / "proyecciones"))
import kpis_calidad as kc  # noqa: E402
import proyectar_atencion as pa  # noqa: E402

CARPETA = RAIZ / "resultados" / "comparacion"
FUENTE = RAIZ / "presentacion" / "fuente"
KPIS = ["Llamadas", "AHT", "TMO", "Rellamada 24 h", "Rellamada 72 h", "No solución"]
TASAS = {"Rellamada 24 h": "r24", "Rellamada 72 h": "r72", "No solución": "ns"}
MODELOS = {"me": "media estacional", "ri": "lineal", "gb": "gradient boosting", "xg": "xgboost", "ml": "red neuronal"}
NOMBRE_TABLA = {"Media 4 semanas": "Media 4 semanas", "Gradient boosting": "Gradient boosting", "XGBoost": "XGBoost", "Red neuronal (MLP)": "Red neuronal (MLP)"}


def r(x, n=2):
    return None if x is None or not np.isfinite(x) else float(round(float(x), n))


def holm(p):
    k = sorted(p, key=p.get)
    out, mx = {}, 0.0
    for i, m in enumerate(k):
        mx = max(mx, min(1.0, (len(k) - i) * p[m]))
        out[m] = mx
    return out


def validacion():
    h = pd.read_pickle(CARPETA / "modelos_errores.pkl")
    h["origen"] = pd.to_datetime(h["origen"])
    res = pd.read_excel(CARPETA / "modelos_resultado.xlsx")
    val, comp = {}, {}
    for kpi in KPIS:
        x = h[h["kpi"] == kpi]
        g = x.groupby(["origen", "modelo"])[["num", "den"]].sum()
        e = (100 * g["num"] / g["den"]).unstack()
        base = e["lineal"]
        p = {m: float(stats.wilcoxon(e[m] - base).pvalue) for m in e.columns if m != "lineal"}
        val[kpi] = {"origenes": [o.strftime("%Y-%m-%d") for o in e.index], "err": {m: [r(v) for v in e[m]] for m in e.columns},
                    "p": {m: r(v, 6) for m, v in p.items()}, "holm": {m: r(v, 6) for m, v in holm(p).items()},
                    "peor_semanas": {m: int((e[m] > base).sum()) for m in e.columns if m != "lineal"}}
        t = res[res["Indicador"] == kpi]
        filas = []
        for _, f in t.iterrows():
            nombre = ("Regresión logística" if kpi in TASAS else "Regresión lineal") if f["Modelo"].startswith("Regresión") else f["Modelo"]
            filas.append([nombre, r(f["Error %"]), r(f["Δ frente a la regresión (pp)"]), r(f["IC95 inf"]), r(f["IC95 sup"]), int(f["Orígenes ganados"])])
        comp[kpi] = filas
    return val, comp


def tasas_mes(cal, fest, corte, fechas, val):
    """Tasa diaria (%) proyectada por los cinco modelos, con la banda p10–p90 del cociente real / proyectado del backtest de la regresión."""
    out = {}
    h = pd.read_pickle(CARPETA / "modelos_errores.pkl")
    for kpi, k in TASAS.items():
        t = kc.tasas_dia(cal, fest, corte, fechas, k)
        b = h[(h["kpi"] == kpi) & (h["modelo"] == "lineal") & (h["p"] > 0)]
        q = np.percentile(b["r"] / b["p"], [10, 90])
        out[kpi] = {"pred": {m: [100 * float(v) for v in t[m]] for m in MODELOS}, "banda": [r(q[0], 4), r(q[1], 4)]}
    return out


def main():
    val, comp = validacion()
    (FUENTE / "validacion.json").write_text(json.dumps(val, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    cal = kc.cargar()
    fest = pa.festivos(range(2025, 2028))
    dia = cal.groupby("Fecha")[["ll", "r24", "ev72", "r72", "resp", "ns"]].sum()
    hasta_real = dia.index.max()
    salida = {"comp": comp, "noviembre": {}, "diciembre": {}}

    # noviembre: entrenado hasta el 31/10, como llamadas, AHT y TMO
    nov = pd.date_range("2026-11-01", "2026-11-30")
    pn = tasas_mes(cal, fest, pd.Timestamp("2026-10-31"), nov, val)
    for kpi, k in TASAS.items():
        ev, base = kc.TASAS[k]
        maduro = nov <= hasta_real - pd.Timedelta(days=kc.MADUREZ[k])
        rd = dia.reindex(nov)
        real = (100 * rd[ev] / rd[base]).where(maduro & (rd[base] > 0))
        b = pn[kpi]["banda"]
        dias = []
        for i, f in enumerate(nov):
            pr = {m: r(pn[kpi]["pred"][m][i], 3) for m in MODELOS}
            dias.append({"real": r(real.iloc[i], 3), "pred": pr, "lo": r(pr["ri"] * b[0], 3), "hi": r(pr["ri"] * b[1], 3), "base": int(rd[base].iloc[i])})
        # error del mes: |tasa proyectada − real| × base / eventos reales (como en el backtest) y sesgo
        ok = real.notna().to_numpy()
        bs, ev_r = rd[base].to_numpy()[ok], rd[ev].to_numpy()[ok]
        met = {}
        for m in MODELOS:
            tp = np.array(pn[kpi]["pred"][m])[ok] / 100
            met[m] = {"ed": r(100 * np.abs(tp * bs - ev_r).sum() / ev_r.sum()), "sesgo": r(100 * ((tp * bs).sum() - ev_r.sum()) / ev_r.sum()), "ei": None}
        salida["noviembre"][kpi] = {"dias": dias, "met": met, "mes_real": r(100 * ev_r.sum() / bs.sum(), 3),
                                    "mes_pred": r(100 * (np.array(pn[kpi]["pred"]["ri"])[ok] / 100 * bs).sum() / bs.sum(), 3), "dias_maduros": int(ok.sum())}

    # diciembre: entrenado con todo lo maduro hasta el 30/11
    dic = pd.date_range("2026-12-01", "2026-12-31")
    pdc = tasas_mes(cal, fest, pd.Timestamp("2026-11-30"), dic, val)
    for kpi in TASAS:
        b = pdc[kpi]["banda"]
        salida["diciembre"][kpi] = {"pred": {m: [r(v, 3) for v in pdc[kpi]["pred"][m]] for m in MODELOS}, "banda": b}
    salida["real_hasta"] = hasta_real.strftime("%Y-%m-%d")
    (FUENTE / "calidad.json").write_text(json.dumps(salida, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for kpi in TASAS:
        n = salida["noviembre"][kpi]
        print(f"{kpi}: noviembre real {n['mes_real']} % / proyectado {n['mes_pred']} % ({n['dias_maduros']} días), error diario {n['met']['ri']['ed']} %, "
              f"banda {pdc[kpi]['banda']}; diciembre {np.mean(salida['diciembre'][kpi]['pred']['ri']):.2f} %")
    for kpi in KPIS:
        print(kpi, val[kpi]["holm"], val[kpi]["peor_semanas"])


if __name__ == "__main__":
    main()
