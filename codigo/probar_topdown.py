"""
Prueba el método "de arriba abajo": con los 3 últimos meses se calcula el valor esperado de cada día y se reparte por intervalo de 15 minutos con un
peso (la parte del día que cae en ese intervalo, por día de la semana). Valor del intervalo = valor del día × peso del intervalo.
Se compara con la proyección actual (regresión lineal con tendencia y pesos de recencia) en la misma validación: cada semana se entrena con lo anterior y
se proyectan los 28 días siguientes (el "mes siguiente"); se mide contra lo real.

Variantes:
  actual           regresión lineal (Poisson / Ridge) con festivos como domingos, como proyectar_atencion.py
  td_90            valor del día = media de los últimos 90 días de ese día de la semana; peso del intervalo = su parte del día en esos 90 días
  td_90_reciente   lo anterior, ajustando el nivel por (último mes / 3 meses): el nivel reciente manda, el perfil sale de los 3 meses
  td_28_nivel      nivel del día con las últimas 4 semanas y pesos de los 3 meses
  hibrido          valor del día = el de la regresión lineal; peso del intervalo = el de los 3 meses
  Para AHT y TMO el "peso" es el índice del intervalo frente a la media de su día (ponderado por llamadas).
En un festivo se usa el valor y los pesos de los domingos.

Uso (desde C:\\Prediccion):   python codigo/probar_topdown.py        (guarda resultados/comparacion/topdown_errores.pkl)
                              python codigo/analizar_topdown.py
"""
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "codigo"))
sys.path.insert(0, str(RAIZ / "Herramientas" / "proyecciones"))
import proyectar_atencion as pa  # noqa: E402
from evaluar_reglas_modelo import preparar_datos  # noqa: E402

CARPETA = RAIZ / "resultados" / "comparacion"
OBJ = ["Llamadas", "AHT", "TMO"]
HORIZONTE = 28
VENTANA = 90


def tabla_pesos(entreno, fest, obj, dias_ventana):
    """Por (día de la semana efectivo, intervalo): suma de llamadas (o de segundos) en la ventana, sin festivos salvo para el 'domingo'."""
    hasta = entreno["Fecha"].max()
    w = entreno[entreno["Fecha"] > hasta - pd.Timedelta(days=dias_ventana)].copy()
    w = w[~w["Fecha"].dt.date.map(lambda d: d in fest)]
    w["dow"] = w["Fecha"].dt.dayofweek
    return w


def construir(entreno, fest, obj, ventana_pesos=VENTANA, ventana_nivel=VENTANA, reciente=False):
    """Devuelve predecir(fechas, intervalos) por el método de arriba abajo (valor del día × peso del intervalo)."""
    hasta = entreno["Fecha"].max()
    wp = tabla_pesos(entreno, fest, obj, ventana_pesos)
    wn = tabla_pesos(entreno, fest, obj, ventana_nivel)
    col = "Llamadas" if obj == "Llamadas" else "Suma_" + obj
    # peso del intervalo: su parte del día (llamadas) o su índice frente a la media del día (AHT/TMO)
    cols = ["Llamadas"] if obj == "Llamadas" else [col, "Llamadas"]  # (con una sola columna repetida pandas devolvería un DataFrame)
    suma_i = wp.groupby(["dow", "Intervalo"])[cols].sum()
    suma_d = wp.groupby("dow")[cols].sum()
    if obj == "Llamadas":
        peso = suma_i["Llamadas"] / suma_i["Llamadas"].groupby(level=0).transform("sum")
    else:
        medio_i = suma_i[col] / suma_i["Llamadas"]
        medio_d = suma_d[col] / suma_d["Llamadas"]
        peso = medio_i / medio_i.index.get_level_values(0).map(medio_d).to_numpy()
    # valor del día: llamadas por día (media del mismo día de la semana) o AHT medio del día
    if obj == "Llamadas":
        por_dia = wn.groupby(["Fecha", "dow"])["Llamadas"].sum().reset_index()
        nivel = por_dia.groupby("dow")["Llamadas"].mean()
        if reciente:
            ult = wn[wn["Fecha"] > hasta - pd.Timedelta(days=30)].groupby("Fecha")["Llamadas"].sum()
            todo = wn.groupby("Fecha")["Llamadas"].sum()
            nivel = nivel * (ult.mean() / todo.mean())
    else:
        nivel = wn.groupby("dow")[col].sum() / wn.groupby("dow")["Llamadas"].sum()
        if reciente:
            ult = wn[wn["Fecha"] > hasta - pd.Timedelta(days=30)]
            nivel = nivel * ((ult[col].sum() / ult["Llamadas"].sum()) / (wn[col].sum() / wn["Llamadas"].sum()))

    def predecir(f, i):
        dow = f.dt.dayofweek.to_numpy().copy()
        dow[f.dt.date.map(lambda d: d in fest).to_numpy()] = 6
        pesos = np.array([peso.get((a, b), 0.0) for a, b in zip(dow, i)])
        return np.array([nivel.get(a, np.nan) for a in dow]) * pesos
    predecir.nivel, predecir.peso = nivel, peso  # para enseñar el valor del día y la tabla de pesos
    return predecir


def hibrido(obj, p_lineal_llam, p_lineal_obj, entreno, fest, f, i):
    """Valor del día de la regresión lineal; peso del intervalo de los 3 meses."""
    pesos = construir(entreno, fest, obj)(f, i)  # nivel × peso de los 3 meses
    df = pd.DataFrame({"Fecha": f.to_numpy(), "pesos": pesos, "ll": p_lineal_llam, "obj": p_lineal_obj})
    if obj == "Llamadas":
        # reparte el total diario de la lineal con la forma horaria de los 3 meses
        tot_l = df.groupby("Fecha")["obj"].transform("sum")
        tot_p = df.groupby("Fecha")["pesos"].transform("sum")
        return (df["pesos"] / tot_p * tot_l).to_numpy()
    # AHT/TMO: nivel del día de la lineal (ponderado por sus llamadas) × índice de los 3 meses (normalizado a 1 con las mismas llamadas)
    df["wl"] = df["ll"]
    nivel_l = (df["obj"] * df["wl"]).groupby(df["Fecha"]).transform("sum") / df["wl"].groupby(df["Fecha"]).transform("sum")
    idx = df["pesos"]
    medio_idx = (idx * df["wl"]).groupby(df["Fecha"]).transform("sum") / df["wl"].groupby(df["Fecha"]).transform("sum")
    return (nivel_l * idx / medio_idx).to_numpy()


def por_dia(prueba, p, obj, variante, origen):
    r = prueba[obj].to_numpy(dtype=float)
    w = np.ones(len(prueba)) if obj == "Llamadas" else prueba["Llamadas"].to_numpy(dtype=float)
    t = pd.DataFrame({"Fecha": prueba["Fecha"].to_numpy(), "num": np.abs(p - r) * w, "den": r * w, "p": p * w, "r": r * w})
    g = t.groupby("Fecha")[["num", "den", "p", "r"]].sum().reset_index()
    g["origen"], g["obj"], g["variante"] = origen, obj, variante
    return g


def main():
    t0 = time.time()
    completa, real, intervalos, fest, ultimo = preparar_datos()
    cache = CARPETA / "topdown_errores.pkl"
    hechos = pd.read_pickle(cache) if cache.exists() else pd.DataFrame()
    origenes = [pd.Timestamp("2026-04-05") + pd.Timedelta(weeks=k) for k in range(40)]
    origenes = [o for o in origenes if o + pd.Timedelta(days=HORIZONTE) <= ultimo]
    ya = set(hechos["origen"].unique()) if len(hechos) else set()
    for o in origenes:
        if o in ya:
            continue
        entreno = completa[completa["Fecha"] <= o]
        prueba = real[(real["Fecha"] > o) & (real["Fecha"] <= o + pd.Timedelta(days=HORIZONTE))]
        f, i = prueba["Fecha"], prueba["Intervalo"]
        var = pa.Variables(intervalos, completa["Fecha"].min(), fest)
        filas = []
        lin = {obj: pa.ajustar("lineal", obj, entreno, var)(f, i) for obj in OBJ}
        for obj in OBJ:
            filas.append(por_dia(prueba, lin[obj], obj, "actual", o))
            filas.append(por_dia(prueba, construir(entreno, fest, obj)(f, i), obj, "td_90", o))
            filas.append(por_dia(prueba, construir(entreno, fest, obj, reciente=True)(f, i), obj, "td_90_reciente", o))
            filas.append(por_dia(prueba, construir(entreno, fest, obj, ventana_nivel=28)(f, i), obj, "td_28_nivel", o))
            filas.append(por_dia(prueba, hibrido(obj, lin["Llamadas"], lin[obj], entreno, fest, f, i), obj, "hibrido", o))
        hechos = pd.concat([hechos, pd.concat(filas)], ignore_index=True)
        hechos.to_pickle(cache)
        print(f"  origen {o:%d/%m}: {time.time() - t0:.0f} s", flush=True)
    print("Listo.")


if __name__ == "__main__":
    main()
