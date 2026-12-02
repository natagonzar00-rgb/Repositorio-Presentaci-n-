"""
Compara el método de arriba abajo (3 últimos meses × peso del intervalo) con la proyección actual, con los errores de probar_topdown.py.

Uso (desde C:\\Prediccion):   python codigo/analizar_topdown.py
"""
from pathlib import Path

import holidays
import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
CARPETA = RAIZ / "resultados" / "comparacion"
pd.set_option("display.width", 220)


def main():
    h = pd.read_pickle(CARPETA / "topdown_errores.pkl")
    h["Fecha"] = pd.to_datetime(h["Fecha"])
    h["origen"] = pd.to_datetime(h["origen"])
    es = holidays.Spain(years=2026)
    h["festivo"] = h["Fecha"].dt.date.map(lambda d: d in es)
    h["dh"] = (h["Fecha"] - h["origen"]).dt.days
    rng = np.random.default_rng(5)
    print(f"Orígenes: {h['origen'].nunique()} (del {h['origen'].min():%d/%m} al {h['origen'].max():%d/%m}); cada uno proyecta los 28 días siguientes.\n")
    filas = []
    for obj in ("Llamadas", "AHT", "TMO"):
        x = h[h["obj"] == obj]
        base = x[x["variante"] == "actual"].groupby("origen")[["num", "den"]].sum()
        for v, g in x.groupby("variante"):
            y = g.groupby("origen")[["num", "den"]].sum().reindex(base.index)
            n = len(base); idx = rng.integers(0, n, size=(4000, n))
            d = 100 * (y["num"].to_numpy()[idx].sum(1) / y["den"].to_numpy()[idx].sum(1) - base["num"].to_numpy()[idx].sum(1) / base["den"].to_numpy()[idx].sum(1))
            f, nf = g[g["festivo"]], g[~g["festivo"]]
            sem = {k: 100 * s["num"].sum() / s["den"].sum() for k, s in g.groupby(((g["dh"] - 1) // 7 + 1))}
            filas.append({"Indicador": obj, "Método": v, "Error %": 100 * g["num"].sum() / g["den"].sum(),
                          "Δ frente al actual (pp)": 100 * (y["num"].sum() / y["den"].sum() - base["num"].sum() / base["den"].sum()),
                          "IC95 inf": np.percentile(d, 2.5), "IC95 sup": np.percentile(d, 97.5),
                          "Sin festivos %": 100 * nf["num"].sum() / nf["den"].sum(), "Festivos %": 100 * f["num"].sum() / f["den"].sum(),
                          "Semana 1": sem.get(1), "Semana 4": sem.get(4)})
    t = pd.DataFrame(filas).round(2)
    print(t.to_string(index=False))
    t.to_excel(CARPETA / "topdown_resultado.xlsx", index=False)


if __name__ == "__main__":
    main()
