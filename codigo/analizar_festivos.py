"""
Lee resultados/comparacion/festivos_errores.pkl (lo deja probar_festivos.py) y compara los tratamientos de festivos:
error en los festivos, error en el resto de días (para comprobar que no empeora) y error en todo.

Uso (desde C:\\Prediccion):   python codigo/analizar_festivos.py
"""
from pathlib import Path

import holidays
import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
CARPETA = RAIZ / "resultados" / "comparacion"
pd.set_option("display.width", 230)


def main():
    h = pd.read_pickle(CARPETA / "festivos_errores.pkl")
    h["Fecha"] = pd.to_datetime(h["Fecha"])
    es = holidays.Spain(years=2026)
    h["festivo"] = h["Fecha"].dt.date.map(lambda d: d in es)
    # El 02/04 (Jueves Santo) es festivo en casi toda España pero no nacional: bajó un 28 %. Se deja aparte para no mezclarlo.
    h["dudoso"] = h["Fecha"].isin([pd.Timestamp("2026-04-02")])
    h = h[~h["dudoso"]]
    h["clave"] = h["modelo"] + " · " + h["variante"]

    def wape(s):
        return 100 * s["num"].sum() / s["den"].sum()

    def dia(s):
        return 100 * (np.abs(s["p"] - s["r"]) / s["r"]).mean()

    for obj in ("Llamadas", "AHT", "TMO"):
        x = h[h["obj"] == obj]
        filas = []
        for k, g in x.groupby("clave"):
            f, n = g[g["festivo"]], g[~g["festivo"]]
            filas.append({"Modelo · variante": k, "Festivos: error por intervalo %": wape(f), "Festivos: error del día %": dia(f),
                          "Resto: error por intervalo %": wape(n), "Todo: error por intervalo %": wape(g)})
        t = pd.DataFrame(filas).sort_values("Festivos: error por intervalo %").round(2)
        print(f"\n=== {obj} (festivos: {sorted({d.strftime('%d/%m') for d in x[x['festivo']]['Fecha']})}; {x[x['festivo']]['Fecha'].nunique()} días)")
        print(t.to_string(index=False))
    # detalle por festivo en llamadas
    x = h[(h["obj"] == "Llamadas") & h["festivo"]]
    d = x.groupby(["Fecha", "clave"]).apply(lambda s: 100 * (s["p"].sum() - s["r"].sum()) / s["r"].sum()).unstack("clave").round(0)
    print("\nLlamadas: error del día en cada festivo (proyectado − real) / real, %")
    print(d[[c for c in d.columns if c.startswith(("lineal", "gradient", "media"))]].T.to_string())


if __name__ == "__main__":
    main()
