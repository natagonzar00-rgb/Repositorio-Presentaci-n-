"""
¿Cuál es el mejor modelo de todos los probados? Media de 4 semanas, regresión lineal/logística, gradient boosting, XGBoost y red neuronal (MLP), para los seis
indicadores: llamadas, AHT, TMO (por intervalo de 15 minutos) y rellamada a 24 h, rellamada a 72 h y no solución (tasa diaria).

Cada semana (origen) se entrena con lo anterior y se proyectan los 28 días siguientes; se mide contra lo real. Todos los modelos con el mismo tratamiento
(festivos como domingos, pesos de recencia). Guarda los errores por día en resultados/comparacion/modelos_errores.pkl.

Uso (desde C:\\Prediccion):   python codigo/comparar_modelos.py            entrena (tarda unos 15 minutos)
                              python codigo/comparar_modelos.py --analizar compara y da el mejor por indicador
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
import kpis_calidad as kc  # noqa: E402
import proyectar_atencion as pa  # noqa: E402
from evaluar_reglas_modelo import preparar_datos  # noqa: E402
from modelos_extra import ajustar_extra  # noqa: E402

CARPETA = RAIZ / "resultados" / "comparacion"
MODELOS = ["media estacional", "lineal", "gradient boosting", "xgboost", "red neuronal"]
NOMBRE = {"media estacional": "Media 4 semanas", "lineal": "Regresión lineal / logística", "gradient boosting": "Gradient boosting", "xgboost": "XGBoost", "red neuronal": "Red neuronal (MLP)"}
CLAVE_TASA = {"media estacional": "me", "lineal": "ri", "gradient boosting": "gb", "xgboost": "xg", "red neuronal": "ml"}
HORIZONTE = 28
KPIS = ["Llamadas", "AHT", "TMO", "Rellamada 24 h", "Rellamada 72 h", "No solución"]


def ajustar(nombre, obj, entreno, var):
    return ajustar_extra(nombre, obj, entreno, var) if nombre in ("xgboost", "red neuronal") else pa.ajustar(nombre, obj, entreno, var)


def por_dia(prueba, p, obj, modelo, origen):
    r = prueba[obj].to_numpy(dtype=float)
    w = np.ones(len(prueba)) if obj == "Llamadas" else prueba["Llamadas"].to_numpy(dtype=float)
    t = pd.DataFrame({"Fecha": prueba["Fecha"].to_numpy(), "num": np.abs(p - r) * w, "den": r * w, "p": p * w, "r": r * w})
    g = t.groupby("Fecha")[["num", "den", "p", "r"]].sum().reset_index()
    g["origen"], g["kpi"], g["modelo"] = origen, obj, modelo
    return g


def entrenar(solo_tasas=False):
    t0 = time.time()
    completa, real, intervalos, fest, ultimo = preparar_datos()
    cal = kc.cargar()
    cache = CARPETA / "modelos_errores.pkl"
    hechos = pd.read_pickle(cache) if cache.exists() else pd.DataFrame()
    if solo_tasas and len(hechos):  # rehace solo las tasas diarias (rellamada y no solución); los modelos por intervalo se dejan como están
        hechos = hechos[hechos["kpi"].isin(["Llamadas", "AHT", "TMO"])]
        ya_tasas = set()
    else:
        ya_tasas = None
    origenes = [pd.Timestamp("2026-04-05") + pd.Timedelta(weeks=k) for k in range(40)]
    origenes = [o for o in origenes if o + pd.Timedelta(days=HORIZONTE) <= ultimo]
    ya = set(hechos["origen"].unique()) if len(hechos) and not solo_tasas else set()
    dia_real = cal.groupby("Fecha")[["ll", "r24", "ev72", "r72", "resp", "ns"]].sum()
    for o in origenes:
        if o in ya:
            continue
        entreno = completa[completa["Fecha"] <= o]
        prueba = real[(real["Fecha"] > o) & (real["Fecha"] <= o + pd.Timedelta(days=HORIZONTE))]
        var = pa.Variables(intervalos, completa["Fecha"].min(), fest)
        filas = []
        for obj in () if solo_tasas else ("Llamadas", "AHT", "TMO"):
            for m in MODELOS:
                filas.append(por_dia(prueba, ajustar(m, obj, entreno, var)(prueba["Fecha"], prueba["Intervalo"]), obj, m, o))
        # tasas diarias: error de las cuentas del día manteniendo la base real (|tasa proyectada − tasa real| × base) frente a las cuentas reales
        fechas = sorted(prueba["Fecha"].unique())
        for nombre_kpi, kpi, (ev, base) in (("Rellamada 24 h", "r24", ("r24", "ll")), ("Rellamada 72 h", "r72", ("r72", "ev72")), ("No solución", "ns", ("ns", "resp"))):
            tasas = kc.tasas_dia(cal, fest, o, fechas, kpi)
            dr = dia_real.reindex(fechas)
            ok = (pd.Series(fechas) <= dia_real.index.max() - pd.Timedelta(days=kc.MADUREZ[kpi])).to_numpy() & (dr[base].to_numpy() > 0)
            for m in MODELOS:
                tp = tasas[CLAVE_TASA[m]]
                tr = (dr[ev] / dr[base]).to_numpy()
                g = pd.DataFrame({"Fecha": fechas, "num": np.abs(tp - tr) * dr[base].to_numpy(), "den": dr[ev].to_numpy(), "p": tp * dr[base].to_numpy(), "r": dr[ev].to_numpy()})[ok]
                g["origen"], g["kpi"], g["modelo"] = o, nombre_kpi, m
                filas.append(g)
        hechos = pd.concat([hechos, pd.concat(filas)], ignore_index=True)
        hechos.to_pickle(cache)
        print(f"  origen {o:%d/%m}: {time.time() - t0:.0f} s", flush=True)
    print("Listo.")


def analizar():
    h = pd.read_pickle(CARPETA / "modelos_errores.pkl")
    h["Fecha"], h["origen"] = pd.to_datetime(h["Fecha"]), pd.to_datetime(h["origen"])
    es = holidays.Spain(years=2026)
    h["festivo"] = h["Fecha"].dt.date.map(lambda d: d in es)
    rng = np.random.default_rng(13)
    filas = []
    for kpi in KPIS:
        x = h[h["kpi"] == kpi]
        base = x[x["modelo"] == "lineal"].groupby("origen")[["num", "den"]].sum()
        n = len(base)
        idx = rng.integers(0, n, size=(4000, n))
        mejores = {}
        for m in MODELOS:
            g = x[x["modelo"] == m]
            y = g.groupby("origen")[["num", "den"]].sum().reindex(base.index)
            d = 100 * (y["num"].to_numpy()[idx].sum(1) / y["den"].to_numpy()[idx].sum(1) - base["num"].to_numpy()[idx].sum(1) / base["den"].to_numpy()[idx].sum(1))
            f, nf = g[g["festivo"]], g[~g["festivo"]]
            err = 100 * g["num"].sum() / g["den"].sum()
            mejores[m] = err
            sesgo = 100 * (g["p"].sum() - g["r"].sum()) / g["r"].sum()
            filas.append({"Indicador": kpi, "Modelo": NOMBRE[m], "Error %": err, "Δ frente a la regresión (pp)": 100 * (y["num"].sum() / y["den"].sum() - base["num"].sum() / base["den"].sum()),
                          "IC95 inf": np.percentile(d, 2.5), "IC95 sup": np.percentile(d, 97.5), "Sin festivos %": 100 * nf["num"].sum() / nf["den"].sum(),
                          "Festivos %": 100 * f["num"].sum() / f["den"].sum() if len(f) else np.nan, "Sesgo %": sesgo,
                          "Orígenes ganados": 0})
        # en cuántos orígenes gana cada modelo
        por_o = x.groupby(["origen", "modelo"])[["num", "den"]].sum()
        por_o["e"] = por_o["num"] / por_o["den"]
        gan = por_o["e"].unstack().idxmin(axis=1).value_counts()
        for fila in filas[-len(MODELOS):]:
            clave = next(k for k, v in NOMBRE.items() if v == fila["Modelo"])
            fila["Orígenes ganados"] = int(gan.get(clave, 0))
    t = pd.DataFrame(filas).round(2)
    pd.set_option("display.width", 230)
    print(f"Orígenes: {h['origen'].nunique()} (del {h['origen'].min():%d/%m} al {h['origen'].max():%d/%m}); 28 días por delante.\n")
    print(t.to_string(index=False))
    t.to_excel(CARPETA / "modelos_resultado.xlsx", index=False)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--analizar", action="store_true")
    ap.add_argument("--solo-tasas", action="store_true", help="rehace solo rellamada y no solución (rápido)")
    a = ap.parse_args()
    analizar() if a.analizar else entrenar(a.solo_tasas)
