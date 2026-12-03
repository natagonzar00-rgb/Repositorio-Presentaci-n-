"""Datos de las gráficas de la diapositiva de supuestos (los mismos residuos y series que pruebas_supuestos.py).

Salida: presentacion/fuente/supuestos.json (lo lee construir.py)
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.tsa.stattools import acf

sys.path.insert(0, str(Path(__file__).parent))
from tendencia import CSV, cambio_de_nivel, descomponer, serie_diaria, sobredispersion  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
SALIDA = RAIZ / "presentacion" / "fuente" / "supuestos.json"
PRUEBAS = RAIZ / "resultados" / "tendencia" / "pruebas_supuestos.json"


def r(x, n=3):
    return None if x is None or not np.isfinite(x) else float(round(float(x), n))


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
    SALIDA.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{SALIDA} ({SALIDA.stat().st_size / 1024:.0f} KB); índice var/media = {out['heterocedasticidad']['Llamadas']['indice']}; cambio {out['estacionariedad']['cambio']}")


if __name__ == "__main__":
    main()
