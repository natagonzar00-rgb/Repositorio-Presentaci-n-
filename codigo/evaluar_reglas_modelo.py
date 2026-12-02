"""
¿Mejoraría la proyección cambiar la forma de ELEGIR el modelo? Se prueba con la historia: en cada semana (origen) se entrenan los tres modelos con lo anterior,
se proyectan los 28 días siguientes y se guardan los errores. Después se simula qué habría elegido cada regla ese día y cuánto se habría equivocado en los
14 días siguientes (el horizonte de la proyección real).

Reglas comparadas:
  actual      el modelo de menor error en las 4 últimas semanas (lo que hace proyectar_atencion.py; el TMO usa el modelo del AHT)
  multi       el de menor error medio en los 4 últimos orígenes (varias ventanas de 4 semanas, no solo una)
  lineal / gradient boosting / media     un modelo fijo siempre
  oraculo     el mejor de cada origen mirando el futuro (techo: no se puede conseguir)

Uso (desde C:\\Prediccion):   python codigo/evaluar_reglas_modelo.py   (tarda; guarda cachés en resultados/comparacion/reglas_*.pkl)
"""
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "codigo"))
sys.path.insert(0, str(RAIZ / "Herramientas" / "proyecciones"))
import limpieza  # noqa: E402
import proyectar_atencion as pa  # noqa: E402

CARPETA = RAIZ / "resultados" / "comparacion"
OBJ = ["Llamadas", "AHT", "TMO"]
HORIZONTE = 28


def preparar_datos():
    df = pd.read_pickle(CARPETA / "real_15min.pkl")
    df["Fecha"] = pd.to_datetime(df["Fecha"]).dt.normalize()
    for c in ("Llamadas", "Suma_AHT", "Suma_TMO"):
        df[c] = pd.to_numeric(df[c])
    df, pi = pa.preparar(df)
    por_dia = pi.groupby("Fecha")["Llamadas"].sum()
    ultimo = por_dia.index[-1]
    while por_dia.iloc[-1] < 0.85 * por_dia.iloc[-8:-1].median():  # día a medio cargar
        por_dia = por_dia.iloc[:-1]
        ultimo = por_dia.index[-1]
    pi = pi[pi["Fecha"] <= ultimo]
    fest = pa.festivos(range(pi["Fecha"].min().year, pi["Fecha"].max().year + 2))
    rec = pi[pi["Fecha"] > ultimo - pd.Timedelta(weeks=8)]
    vol = rec.groupby("Intervalo")["Llamadas"].sum()
    intervalos = sorted(vol[vol >= pa.MINIMO_LLAMADAS_INTERVALO].index)
    dias = pd.date_range(pi["Fecha"].min(), ultimo, freq="D")
    completa = pa.malla(dias, intervalos).merge(pi, on=["Fecha", "Intervalo"], how="left")
    real = completa.copy()  # lo observado tal cual, para medir
    real[["Llamadas", "Suma_AHT", "Suma_TMO"]] = real[["Llamadas", "Suma_AHT", "Suma_TMO"]].fillna(0)
    if pa.CSV_EVIDENCIA.exists():
        completa, _ = limpieza.imputar_huecos_llamadas(completa, pd.read_csv(pa.CSV_EVIDENCIA, encoding="utf-8"))
    completa[["Llamadas", "Suma_AHT", "Suma_TMO"]] = completa[["Llamadas", "Suma_AHT", "Suma_TMO"]].fillna(0)
    for t in (completa, real):
        con = t["Llamadas"] > 0
        t.loc[con, "AHT"] = t["Suma_AHT"] / t["Llamadas"]
        t.loc[con, "TMO"] = t["Suma_TMO"] / t["Llamadas"]
        t[["AHT", "TMO"]] = t[["AHT", "TMO"]].fillna(0)
    return completa, real, intervalos, fest, ultimo


def origen(o, completa, real, intervalos, fest, ultimo):
    """Errores por día de cada modelo e indicador para los HORIZONTE días siguientes al origen o."""
    entreno = completa[completa["Fecha"] <= o]
    var = pa.Variables(intervalos, completa["Fecha"].min(), fest)
    prueba = real[(real["Fecha"] > o) & (real["Fecha"] <= min(o + pd.Timedelta(days=HORIZONTE), ultimo))]
    filas = []
    for obj in OBJ:
        for nombre in pa.MODELOS:
            p = pa.ajustar(nombre, obj, entreno, var)(prueba["Fecha"], prueba["Intervalo"])
            r = prueba[obj].to_numpy(dtype=float)
            w = np.ones(len(prueba)) if obj == "Llamadas" else prueba["Llamadas"].to_numpy(dtype=float)
            t = pd.DataFrame({"Fecha": prueba["Fecha"].to_numpy(), "num": np.abs(p - r) * w, "den": r * w})
            g = t.groupby("Fecha")[["num", "den"]].sum().reset_index()
            g["origen"], g["obj"], g["modelo"] = o, obj, nombre
            filas.append(g)
    return pd.concat(filas)


def main():
    t0 = time.time()
    completa, real, intervalos, fest, ultimo = preparar_datos()
    print(f"Datos hasta {ultimo:%d/%m/%Y}; {len(intervalos)} intervalos.")
    cache = CARPETA / "reglas_errores.pkl"
    hechos = pd.read_pickle(cache) if cache.exists() else pd.DataFrame()
    orígenes = [pd.Timestamp("2026-05-03") + pd.Timedelta(weeks=k) for k in range(40)]
    orígenes = [o for o in orígenes if o + pd.Timedelta(days=14) <= ultimo]
    ya = set(hechos["origen"].unique()) if len(hechos) else set()
    for o in orígenes:
        if o in ya:
            continue
        t = time.time()
        hechos = pd.concat([hechos, origen(o, completa, real, intervalos, fest, ultimo)], ignore_index=True)
        hechos.to_pickle(cache)
        print(f"  origen {o:%d/%m}: {time.time() - t:.0f} s (total {time.time() - t0:.0f} s)", flush=True)
    print("Listo.")


if __name__ == "__main__":
    main()
