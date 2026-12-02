"""
¿Entrenar con los 3 últimos meses en vez de con todo el histórico (desde enero) mejora la proyección? Se usan los MISMOS modelos de siempre (regresión lineal /
Poisson y gradient boosting, con los festivos como domingos) y solo cambia cuánta historia ven: 60, 90, 120 o 180 días antes del origen, o todo.
Cada semana (origen) se entrena con esa ventana y se proyectan los 28 días siguientes (el "mes siguiente"); se mide contra lo real. La media estacional no
depende de la ventana (usa siempre las 4 últimas semanas), así que no entra.

Uso (desde C:\\Prediccion):   python codigo/probar_ventana.py              entrena y guarda resultados/comparacion/ventana_errores.pkl
                              python codigo/probar_ventana.py --analizar   compara las ventanas
"""
import argparse
import sys
import time
from pathlib import Path

import holidays
import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "codigo"))
sys.path.insert(0, str(RAIZ / "Herramientas" / "proyecciones"))
import proyectar_atencion as pa  # noqa: E402
from evaluar_reglas_modelo import preparar_datos  # noqa: E402
from probar_topdown import por_dia  # noqa: E402

CARPETA = RAIZ / "resultados" / "comparacion"
OBJ = ["Llamadas", "AHT", "TMO"]
VENTANAS = [60, 90, 120, 180, None]  # días antes del origen; None = todo el histórico (lo de hoy)
HORIZONTE = 28


def entrenar_y_guardar():
    t0 = time.time()
    completa, real, intervalos, fest, ultimo = preparar_datos()
    cache = CARPETA / "ventana_errores.pkl"
    hechos = pd.read_pickle(cache) if cache.exists() else pd.DataFrame()
    origenes = [pd.Timestamp("2026-04-05") + pd.Timedelta(weeks=k) for k in range(40)]
    origenes = [o for o in origenes if o + pd.Timedelta(days=HORIZONTE) <= ultimo]
    ya = set(hechos["origen"].unique()) if len(hechos) else set()
    for o in origenes:
        if o in ya:
            continue
        prueba = real[(real["Fecha"] > o) & (real["Fecha"] <= o + pd.Timedelta(days=HORIZONTE))]
        filas = []
        for v in VENTANAS:
            entreno = completa[completa["Fecha"] <= o]
            if v:
                entreno = entreno[entreno["Fecha"] > o - pd.Timedelta(days=v)]
            var = pa.Variables(intervalos, entreno["Fecha"].min(), fest)  # la tendencia empieza al inicio de la ventana
            for obj in OBJ:
                for modelo in ("lineal", "gradient boosting"):
                    p = pa.ajustar(modelo, obj, entreno, var)(prueba["Fecha"], prueba["Intervalo"])
                    filas.append(por_dia(prueba, p, obj, f"{modelo}|{v or 'todo'}", o))
        hechos = pd.concat([hechos, pd.concat(filas)], ignore_index=True)
        hechos.to_pickle(cache)
        print(f"  origen {o:%d/%m}: {time.time() - t0:.0f} s", flush=True)
    print("Listo.")


def analizar():
    h = pd.read_pickle(CARPETA / "ventana_errores.pkl")
    h["Fecha"], h["origen"] = pd.to_datetime(h["Fecha"]), pd.to_datetime(h["origen"])
    es = holidays.Spain(years=2026)
    h["festivo"] = h["Fecha"].dt.date.map(lambda d: d in es)
    h[["modelo", "ventana"]] = h["variante"].str.split("|", expand=True)
    rng = np.random.default_rng(11)
    filas = []
    for obj in OBJ:
        for modelo in ("lineal", "gradient boosting"):
            x = h[(h["obj"] == obj) & (h["modelo"] == modelo)]
            base = x[x["ventana"] == "todo"].groupby("origen")[["num", "den"]].sum()
            for v in ["60", "90", "120", "180", "todo"]:
                g = x[x["ventana"] == v]
                y = g.groupby("origen")[["num", "den"]].sum().reindex(base.index)
                n = len(base); idx = rng.integers(0, n, size=(4000, n))
                d = 100 * (y["num"].to_numpy()[idx].sum(1) / y["den"].to_numpy()[idx].sum(1) - base["num"].to_numpy()[idx].sum(1) / base["den"].to_numpy()[idx].sum(1))
                f, nf = g[g["festivo"]], g[~g["festivo"]]
                filas.append({"Indicador": obj, "Modelo": modelo, "Historia usada (días)": v, "Error %": 100 * g["num"].sum() / g["den"].sum(),
                              "Δ frente a todo el histórico (pp)": 100 * (y["num"].sum() / y["den"].sum() - base["num"].sum() / base["den"].sum()),
                              "IC95 inf": np.percentile(d, 2.5), "IC95 sup": np.percentile(d, 97.5),
                              "Sin festivos %": 100 * nf["num"].sum() / nf["den"].sum(), "Festivos %": 100 * f["num"].sum() / f["den"].sum()})
    t = pd.DataFrame(filas).round(2)
    pd.set_option("display.width", 220)
    print(f"Orígenes: {h['origen'].nunique()} ({h['origen'].min():%d/%m} a {h['origen'].max():%d/%m}); 28 días por delante.\n")
    print(t.to_string(index=False))
    t.to_excel(CARPETA / "ventana_resultado.xlsx", index=False)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--analizar", action="store_true")
    a = ap.parse_args()
    analizar() if a.analizar else entrenar_y_guardar()
