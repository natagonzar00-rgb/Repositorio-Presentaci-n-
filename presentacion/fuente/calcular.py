"""Calcula los datos de la presentación sin escribir nada en el proyecto.
 1) Noviembre 2026: entrena hasta el 31/10 con los modelos del proyecto y compara con lo real.
 2) Diciembre 2026: entrena hasta el 30/11 y proyecta el mes (con los multiplicadores de días especiales del proyecto).
 3) Series del EDA (diario, día de la semana, hora).
Uso: python calcular.py <raiz_proyecto> <salida.json>
"""
import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")
RAIZ = Path(sys.argv[1])
SALIDA = Path(sys.argv[2])
sys.path.insert(0, str(RAIZ / "codigo"))
sys.path.insert(0, str(RAIZ / "Herramientas" / "proyecciones"))
import limpieza  # noqa: E402
import proyectar_atencion as pa  # noqa: E402
from modelos_extra import ajustar_extra  # noqa: E402

MODELOS = ["media estacional", "lineal", "gradient boosting", "xgboost", "red neuronal"]
CORTO = {"media estacional": "me", "lineal": "ri", "gradient boosting": "gb", "xgboost": "xg", "red neuronal": "ml"}
OBJ = ["Llamadas", "AHT", "TMO"]


def ajustar(nombre, obj, ent, var):
    if nombre in ("xgboost", "red neuronal"):
        return ajustar_extra(nombre, obj, ent, var)
    return pa.ajustar(nombre, obj, ent, var)


crudo = pd.read_csv(pa.CSV_REALES, encoding="utf-8")
_, pi_todo = pa.preparar(crudo.copy())
evidencia = pd.read_csv(pa.CSV_EVIDENCIA, encoding="utf-8")
fest = pa.festivos(range(2026, 2028))


def base_entreno(hasta):
    pi = pi_todo[pi_todo["Fecha"] <= hasta]
    rec = pi[pi["Fecha"] > hasta - pd.Timedelta(weeks=8)]
    vol = rec.groupby("Intervalo")["Llamadas"].sum()
    intervalos = sorted(vol[vol >= pa.MINIMO_LLAMADAS_INTERVALO].index)
    dias = pd.date_range(pi["Fecha"].min(), hasta, freq="D")
    completa = pa.malla(dias, intervalos).merge(pi, on=["Fecha", "Intervalo"], how="left")
    ev = evidencia[pd.to_datetime(evidencia["Fecha"]) <= hasta]
    completa, huecos = limpieza.imputar_huecos_llamadas(completa, ev)
    completa[["Llamadas", "Suma_AHT", "Suma_TMO"]] = completa[["Llamadas", "Suma_AHT", "Suma_TMO"]].fillna(0)
    con = completa["Llamadas"] > 0
    completa.loc[con, "AHT"] = completa["Suma_AHT"] / completa["Llamadas"]
    completa.loc[con, "TMO"] = completa["Suma_TMO"] / completa["Llamadas"]
    completa[["AHT", "TMO"]] = completa[["AHT", "TMO"]].fillna(0)
    return completa, intervalos, huecos


def proyectar(completa, intervalos, fechas, festivos_):
    var = pa.Variables(intervalos, completa["Fecha"].min(), festivos_)
    fut = pa.malla(fechas, intervalos)
    for obj in OBJ:
        for m in MODELOS:
            fut[f"{obj}|{m}"] = np.asarray(ajustar(m, obj, completa, var)(fut["Fecha"], fut["Intervalo"]), dtype=float)
            print(f"  {obj} {m}", flush=True)
    return fut


def r(x, n=1):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), n)


salida = {}

# ---------------------------------------------------------------- 1) noviembre
ini, fin = pd.Timestamp("2026-11-01"), pd.Timestamp("2026-11-30")
hasta = ini - pd.Timedelta(days=1)
print("Noviembre: entrenando hasta", hasta.date(), flush=True)
completa, intervalos, huecos = base_entreno(hasta)
# backtest previo (4 semanas de octubre) para las bandas p10-p90 de la regresión
met_bt, prueba, preds = pa.backtest(completa, lambda e: pa.Variables(intervalos, completa["Fecha"].min(), fest), hasta - pd.Timedelta(weeks=4))
bandas = pa.bandas(prueba, preds, {o: "lineal" for o in OBJ})
fut = proyectar(completa, intervalos, pd.date_range(ini, fin), fest)
real = pi_todo[(pi_todo["Fecha"] >= ini) & (pi_todo["Fecha"] <= fin)][["Fecha", "Intervalo", "Llamadas", "Suma_AHT", "Suma_TMO"]]
fut = fut.merge(real, on=["Fecha", "Intervalo"], how="left")
fut["Llamadas"] = fut["Llamadas"].fillna(0)
fut["R_AHT"] = fut["Suma_AHT"] / fut["Llamadas"].where(fut["Llamadas"] > 0)
fut["R_TMO"] = fut["Suma_TMO"] / fut["Llamadas"].where(fut["Llamadas"] > 0)
fut["R_Llamadas"] = fut["Llamadas"]
hora = fut["Intervalo"].str[:2]
for obj in OBJ:
    ph, _ = bandas[obj]
    b = fut[f"{obj}|lineal"]
    fut[f"{obj}|lo"] = b * hora.map(ph[0.1]).fillna(ph[0.1].median()).to_numpy()
    fut[f"{obj}|hi"] = b * hora.map(ph[0.9]).fillna(ph[0.9].median()).to_numpy()

metricas = []
for obj in OBJ:
    rr = fut["R_" + obj]
    w = fut["R_Llamadas"] if obj != "Llamadas" else pd.Series(1.0, index=fut.index)
    ok = rr.notna()
    for m in MODELOS:
        p = fut[f"{obj}|{m}"]
        err_i = ((p - rr).abs() * w)[ok].sum() / (rr * w)[ok].sum()
        sesgo = ((p - rr) * w)[ok].sum() / (rr * w)[ok].sum()
        if obj == "Llamadas":
            d = fut.groupby("Fecha").apply(lambda g: pd.Series({"p": g[f"{obj}|{m}"].sum(), "r": g["R_Llamadas"].sum()}))
        else:
            d = fut[ok].groupby("Fecha").apply(lambda g: pd.Series({"p": (g[f"{obj}|{m}"] * g["R_Llamadas"]).sum() / g["R_Llamadas"].sum(),
                                                                     "r": (g["R_" + obj] * g["R_Llamadas"]).sum() / g["R_Llamadas"].sum()}))
        err_d = ((d["p"] - d["r"]).abs() / d["r"]).mean()
        metricas.append({"ind": obj, "mod": CORTO[m], "ei": r(100 * err_i, 2), "ed": r(100 * err_d, 2), "sesgo": r(100 * sesgo, 2)})

dias_nov = []
for f, g in fut.groupby("Fecha"):
    g = g.set_index("Intervalo").reindex(intervalos)
    rl = g["R_Llamadas"].fillna(0)
    item = {"f": f.strftime("%Y-%m-%d"), "fest": f.date() in fest, "real": {}, "pred": {}, "lo": {}, "hi": {}, "int": {}}
    for obj in OBJ:
        if obj == "Llamadas":
            item["real"][obj] = r(rl.sum(), 0)
            for m in MODELOS:
                item["pred"].setdefault(CORTO[m], {})[obj] = r(g[f"{obj}|{m}"].sum(), 0)
            item["lo"][obj], item["hi"][obj] = r(g[f"{obj}|lo"].sum(), 0), r(g[f"{obj}|hi"].sum(), 0)
        else:
            item["real"][obj] = r((g["R_" + obj].fillna(0) * rl).sum() / rl.sum(), 1)
            for m in MODELOS:
                pl = g[f"Llamadas|{m}"]
                item["pred"].setdefault(CORTO[m], {})[obj] = r((g[f"{obj}|{m}"] * pl).sum() / pl.sum(), 1)
            pl = g["Llamadas|lineal"]
            item["lo"][obj] = r((g[f"{obj}|lo"] * pl).sum() / pl.sum(), 1)
            item["hi"][obj] = r((g[f"{obj}|hi"] * pl).sum() / pl.sum(), 1)
        n = 0 if obj == "Llamadas" else 1
        item["int"][obj] = {"real": [r(x, n) for x in g["R_" + obj]], "ri": [r(x, n + 1) for x in g[f"{obj}|lineal"]],
                            "lo": [r(x, n + 1) for x in g[f"{obj}|lo"]], "hi": [r(x, n + 1) for x in g[f"{obj}|hi"]]}
        for m in MODELOS:
            if m != "lineal":
                item["int"][obj][CORTO[m]] = [r(x, n + 1) for x in g[f"{obj}|{m}"]]
    dias_nov.append(item)

salida["noviembre"] = {"entrenado_hasta": hasta.strftime("%Y-%m-%d"), "intervalos": intervalos, "metricas": metricas, "dias": dias_nov,
                       "backtest_octubre": met_bt.to_dict("records"), "huecos": {k: int(v) for k, v in huecos.items() if isinstance(v, (int, np.integer))}}

# ---------------------------------------------------------------- 2) diciembre
hasta = pd.Timestamp("2026-11-30")  # el 01/12 llega a medio cargar
print("Diciembre: entrenando hasta", hasta.date(), flush=True)
completa, intervalos_d, _ = base_entreno(hasta)
esp = pd.read_excel(RAIZ / "resultados" / "comparacion" / "mes_siguiente_2026-12.xlsx", sheet_name="Dias_especiales")
esp["Fecha"] = pd.to_datetime(esp["Fecha"])
esp = esp[esp["Fecha"] >= "2026-12-01"]
especiales = set(esp["Fecha"])
fest_base = set(fest) - {f.date() for f in especiales}
met_bt, prueba, preds = pa.backtest(completa, lambda e: pa.Variables(intervalos_d, completa["Fecha"].min(), fest_base), hasta - pd.Timedelta(weeks=4))
bandas = pa.bandas(prueba, preds, {o: "lineal" for o in OBJ})
futd = proyectar(completa, intervalos_d, pd.date_range("2026-12-01", "2026-12-31"), fest_base)
for _, e in esp.iterrows():
    idx = futd["Fecha"] == e["Fecha"]
    k_ll = e["Llamadas con ajuste (regresión)"] / e["Llamadas sin ajuste"]
    for m in MODELOS:
        futd.loc[idx, f"Llamadas|{m}"] *= k_ll
        futd.loc[idx, f"AHT|{m}"] *= e["Multiplicador AHT"]
        futd.loc[idx, f"TMO|{m}"] *= e["Multiplicador TMO"]
hora = futd["Intervalo"].str[:2]
for obj in OBJ:
    ph, pd_ = bandas[obj]
    b = futd[f"{obj}|lineal"]
    futd[f"{obj}|lo"] = b * hora.map(ph[0.1]).fillna(ph[0.1].median()).to_numpy()
    futd[f"{obj}|hi"] = b * hora.map(ph[0.9]).fillna(ph[0.9].median()).to_numpy()
banda_dia = {o: [r(bandas[o][1][0], 4), r(bandas[o][1][1], 4)] for o in OBJ}
evento = dict(zip(esp["Fecha"], esp["Evento"]))
confianza = dict(zip(esp["Fecha"], esp["Confianza"]))
dias_dic = []
for f, g in futd.groupby("Fecha"):
    g = g.set_index("Intervalo").reindex(intervalos_d)
    item = {"f": f.strftime("%Y-%m-%d"), "evento": evento.get(f, ""), "conf": confianza.get(f, ""), "pred": {}, "int": {}}
    for m in MODELOS:
        pl = g[f"Llamadas|{m}"]
        item["pred"][CORTO[m]] = {"Llamadas": r(pl.sum(), 0), "AHT": r((g[f"AHT|{m}"] * pl).sum() / pl.sum(), 1), "TMO": r((g[f"TMO|{m}"] * pl).sum() / pl.sum(), 1)}
    for obj in OBJ:
        n = 0 if obj == "Llamadas" else 1
        item["int"][obj] = {"ri": [r(x, n + 1) for x in g[f"{obj}|lineal"]], "lo": [r(x, n + 1) for x in g[f"{obj}|lo"]], "hi": [r(x, n + 1) for x in g[f"{obj}|hi"]]}
    dias_dic.append(item)
salida["diciembre"] = {"entrenado_hasta": hasta.strftime("%Y-%m-%d"), "intervalos": intervalos_d, "dias": dias_dic, "banda_dia": banda_dia,
                       "backtest_noviembre": met_bt.to_dict("records")}

# ---------------------------------------------------------------- 3) EDA
dia = pi_todo.groupby("Fecha").agg(Llamadas=("Llamadas", "sum"), sa=("Suma_AHT", "sum"), st=("Suma_TMO", "sum"))
dia = dia[dia.index <= "2026-11-30"]
dia["AHT"], dia["TMO"] = dia["sa"] / dia["Llamadas"], dia["st"] / dia["Llamadas"]
salida["eda"] = {
    "diario": [{"f": f.strftime("%Y-%m-%d"), "ll": int(x.Llamadas), "aht": r(x.AHT, 1), "fest": f.date() in fest} for f, x in dia.iterrows()],
    "filas_csv": int(len(crudo)), "dias": int(len(dia)), "llamadas_total": int(dia["Llamadas"].sum()),
    "motivo_nulo": int(crudo["Motivo_2"].isna().sum()),
}
d2 = pi_todo[(pi_todo["Fecha"] > "2026-08-31") & (pi_todo["Fecha"] <= "2026-11-30")].copy()
d2["dow"] = d2["Fecha"].dt.dayofweek
nd = d2.groupby("dow")["Fecha"].nunique()
sem = d2.groupby("dow").agg(ll=("Llamadas", "sum"), sa=("Suma_AHT", "sum"))
salida["eda"]["semana"] = [{"dow": int(k), "ll": r(v.ll / nd[k], 0), "aht": r(v.sa / v.ll, 1)} for k, v in sem.iterrows()]
d2["h"] = d2["Intervalo"].str[:2]
hh = d2[d2["dow"] < 5].groupby("h").agg(ll=("Llamadas", "sum"), sa=("Suma_AHT", "sum"))
nlab = d2[d2["dow"] < 5]["Fecha"].nunique()
salida["eda"]["hora"] = [{"h": k, "ll": r(v.ll / nlab, 0), "aht": r(v.sa / v.ll, 1)} for k, v in hh.iterrows()]
SALIDA.write_text(json.dumps(salida, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
print("OK", SALIDA, SALIDA.stat().st_size)
for x in metricas:
    print(x)
