"""
Prueba XGBoost y una red neuronal (MLP) en LLAMADAS, AHT y TMO, con el mismo backtest que usa la proyección de Atención.

La proyección (Herramientas/proyecciones/proyectar_atencion.py) solo compara regresión lineal (Ridge / Poisson), gradient boosting y la
media estacional de 4 semanas. Aquí se añaden dos modelos más con LAS MISMAS variables, los mismos datos y las mismas medidas:

  - XGBoost: mismas variables que el gradient boosting (día de la semana, intervalo, festivo, tendencia, día del mes);
  - Red neuronal MLP: mismas variables que la regresión lineal (día, intervalo, día x hora, festivo, tendencia), promedio de 3 semillas.

Los datos son los de la proyección (App_Data/proyecciones/reales_atencion_15min.csv, ya sin duplicados exactos y con los huecos de
llamadas imputados con la regla de evidencia). Para no depender de una sola prueba se hace el backtest en TRES orígenes: se aparta
cada vez un bloque de 4 semanas y se entrena solo con lo anterior (origen -12, -8 y -4 semanas). La tabla final es la media de los tres.

Uso (desde C:\\Prediccion):   python modelos_atencion.py          (usa el CSV que ya hay; no consulta BigQuery)
Salida: resultados/modelos_atencion/modelos_atencion.xlsx y modelos_atencion.png
"""
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]  # carpeta del proyecto (el código vive en codigo/)
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "Herramientas" / "proyecciones"))
import limpieza  # noqa: E402
import proyectar_atencion as pa  # noqa: E402

SALIDA = RAIZ / "resultados" / "modelos_atencion"
SEMILLAS_MLP = (11, 22, 33)
ORIGENES_SEMANAS = (12, 8, 4)  # semanas antes del final en las que se corta
warnings.filterwarnings("ignore")

NOMBRES = {**pa.NOMBRE_MODELO, "xgboost": "XGBoost", "red neuronal": "Red neuronal (MLP)"}
ORDEN = ["Media estacional (4 semanas)", "Regresión lineal (Ridge)", "Gradient boosting", "XGBoost", "Red neuronal (MLP)"]


def preparar_datos():
    """Mismo tratamiento que main() de la proyección: CSV, días a medio cargar fuera, malla completa e imputación de huecos."""
    df = pd.read_csv(pa.CSV_REALES, encoding="utf-8")
    evidencia = pa.cargar_evidencia(True)
    df, pi = pa.preparar(df)
    fest = pa.festivos(range(pi["Fecha"].min().year, pi["Fecha"].max().year + 2))
    por_dia = pi.groupby("Fecha")["Llamadas"].sum()
    descartados = []
    while len(por_dia) > 35:
        ultimo = por_dia.index[-1]
        previos = pa.semanas_previas(por_dia, ultimo, fest)  # la misma regla que la proyección (cada semana festiva se salta por separado)
        if ultimo.date() in fest or not previos or por_dia.iloc[-1] >= 0.85 * float(np.median(previos)):
            break
        descartados.append(ultimo)
        por_dia = por_dia.iloc[:-1]
    pi = pi[~pi["Fecha"].isin(descartados)]
    hasta = pi["Fecha"].max()
    vol = pi[pi["Fecha"] > hasta - pd.Timedelta(weeks=8)].groupby("Intervalo")["Llamadas"].sum()
    intervalos = sorted(vol[vol >= pa.MINIMO_LLAMADAS_INTERVALO].index)
    completa = pa.malla(pd.date_range(pi["Fecha"].min(), hasta, freq="D"), intervalos).merge(pi, on=["Fecha", "Intervalo"], how="left")
    if evidencia is not None:
        completa, _ = limpieza.imputar_huecos_llamadas(completa, evidencia)
    completa[["Llamadas", "Suma_AHT", "Suma_TMO"]] = completa[["Llamadas", "Suma_AHT", "Suma_TMO"]].fillna(0)
    con = completa["Llamadas"] > 0
    completa.loc[con, "AHT"] = completa["Suma_AHT"] / completa["Llamadas"]
    completa.loc[con, "TMO"] = completa["Suma_TMO"] / completa["Llamadas"]
    completa[["AHT", "TMO"]] = completa[["AHT", "TMO"]].fillna(0)
    return completa, intervalos, fest, hasta, descartados


def ajustar_extra(nombre, objetivo, entreno, var):
    """XGBoost y MLP con la misma ponderación que los demás: recencia (media vida 56 días) y, en AHT/TMO, también llamadas."""
    hasta = entreno["Fecha"].max()
    w = pa.pesos_recencia(entreno["Fecha"], hasta)
    if objetivo != "Llamadas":
        w = w * entreno["Llamadas"].to_numpy()
    y = entreno[objetivo].to_numpy(dtype=float)

    if nombre == "xgboost":
        from xgboost import XGBRegressor
        X = var.arbol(entreno["Fecha"], entreno["Intervalo"])
        m = XGBRegressor(n_estimators=400, learning_rate=0.05, max_depth=6, subsample=0.8, colsample_bytree=1.0, min_child_weight=1,
                         reg_lambda=1.0, tree_method="hist", random_state=7, n_jobs=-1,
                         objective="count:poisson" if objetivo == "Llamadas" else "reg:squarederror")
        m.fit(X, y, sample_weight=w)
        return lambda f, i: np.maximum(m.predict(var.arbol(f, i)), 0)

    # red neuronal: el objetivo se divide por su media para que la red trabaje con valores cercanos a 1
    from sklearn.neural_network import MLPRegressor
    X = var.lineal(entreno["Fecha"], entreno["Intervalo"])
    escala = max(float(np.average(y, weights=w)), 1e-6)
    modelos = []
    for semilla in SEMILLAS_MLP:
        m = MLPRegressor(hidden_layer_sizes=(64, 32), alpha=1e-3, learning_rate_init=1e-3, max_iter=400, early_stopping=False,
                         random_state=semilla)
        try:
            m.fit(X, y / escala, sample_weight=w)
        except TypeError:  # versión de scikit-learn sin sample_weight en MLP
            idx = np.random.default_rng(semilla).choice(len(y), size=len(y), p=w / w.sum())
            m.fit(X[idx], y[idx] / escala)
        modelos.append(m)
    return lambda f, i: np.maximum(np.mean([m.predict(var.lineal(f, i)) for m in modelos], axis=0), 0) * escala


def predecir(nombre, objetivo, entreno, var):
    if nombre in ("xgboost", "red neuronal"):
        return ajustar_extra(nombre, objetivo, entreno, var)
    return pa.ajustar(nombre, objetivo, entreno, var)


def errores(prueba, objetivo, pred):
    real = prueba[objetivo].to_numpy(dtype=float)
    peso = prueba["Llamadas"].to_numpy(dtype=float)
    if objetivo == "Llamadas":
        err_int = np.abs(pred - real).sum() / real.sum()
        d = prueba.assign(p=pred).groupby("Fecha")[["Llamadas", "p"]].sum()
        err_dia = (np.abs(d["p"] - d["Llamadas"]) / d["Llamadas"]).mean()
        sesgo = (pred.sum() - real.sum()) / real.sum()
        num, den = np.abs(pred - real), real  # por intervalo, para la estadística pareada
    else:
        err_int = (np.abs(pred - real) * peso).sum() / (real * peso).sum()
        d = prueba.assign(p=pred * peso, r=real * peso).groupby("Fecha")[["p", "r"]].sum()
        err_dia = (np.abs(d["p"] - d["r"]) / d["r"]).mean()
        sesgo = (d["p"].sum() - d["r"].sum()) / d["r"].sum()
        num, den = np.abs(pred - real) * peso, real * peso
    por_dia = pd.DataFrame({"Fecha": prueba["Fecha"].to_numpy(), "num": num, "den": den}).groupby("Fecha")[["num", "den"]].sum()
    return 100 * err_int, 100 * err_dia, 100 * sesgo, por_dia


def main():
    SALIDA.mkdir(exist_ok=True)
    completa, intervalos, fest, hasta, descartados = preparar_datos()
    print(f"Datos: {completa['Fecha'].min().date()} a {hasta.date()} · {len(intervalos)} intervalos · "
          f"días descartados por estar a medias: {[d.strftime('%d/%m') for d in descartados] or 'ninguno'}")
    var = pa.Variables(intervalos, completa["Fecha"].min(), fest)
    modelos = ["media estacional", "lineal", "gradient boosting", "xgboost", "red neuronal"]
    filas, diarios = [], {}
    for semanas in ORIGENES_SEMANAS:
        corte = hasta - pd.Timedelta(weeks=semanas)
        fin = corte + pd.Timedelta(weeks=4)
        entreno = completa[completa["Fecha"] <= corte]
        prueba = completa[(completa["Fecha"] > corte) & (completa["Fecha"] <= fin)].copy()
        print(f"\nOrigen {corte.date()} (prueba {prueba['Fecha'].min().date()} a {prueba['Fecha'].max().date()}, {len(prueba):,} intervalos)")
        for objetivo in ["Llamadas", "AHT", "TMO"]:
            for nombre in modelos:
                t0 = time.time()
                pred = predecir(nombre, objetivo, entreno, var)(prueba["Fecha"], prueba["Intervalo"])
                ei, ed, sg, por_dia = errores(prueba, objetivo, pred)
                diarios.setdefault((objetivo, NOMBRES[nombre]), []).append(por_dia)
                filas.append({"Origen": corte.date().isoformat(), "Indicador": objetivo, "Modelo": NOMBRES[nombre],
                              "Error intervalo %": ei, "Error diario %": ed, "Sesgo %": sg, "Segundos": time.time() - t0})
            u = [f for f in filas if f["Origen"] == corte.date().isoformat() and f["Indicador"] == objetivo]
            print("  " + objetivo.ljust(9) + " · ".join(f"{f['Modelo'].split(' (')[0][:14]} {f['Error intervalo %']:.2f}" for f in u))
    det = pd.DataFrame(filas)
    res = (det.groupby(["Indicador", "Modelo"], as_index=False)
           .agg(**{"Error intervalo %": ("Error intervalo %", "mean"), "Error diario %": ("Error diario %", "mean"),
                   "Sesgo %": ("Sesgo %", "mean"), "Peor origen %": ("Error intervalo %", "max")}))
    ref = res[res["Modelo"] == "Media estacional (4 semanas)"].set_index("Indicador")["Error intervalo %"]
    res["Mejora vs media estacional %"] = [100 * (ref[i] - e) / ref[i] for i, e in zip(res["Indicador"], res["Error intervalo %"])]
    # en cuántos de los 3 orígenes gana cada modelo (por error de intervalo)
    gan = det.loc[det.groupby(["Origen", "Indicador"])["Error intervalo %"].idxmin()].groupby(["Indicador", "Modelo"]).size().rename("Orígenes ganados")
    res = res.merge(gan.reset_index(), on=["Indicador", "Modelo"], how="left").fillna({"Orígenes ganados": 0})
    res["_o"] = res["Modelo"].map({m: k for k, m in enumerate(ORDEN)})
    res = res.sort_values(["Indicador", "_o"]).drop(columns="_o")
    print("\n=== Media de los 3 orígenes (error de intervalo, menos es mejor) ===")
    print(res.round(2).to_string(index=False))
    # intervalos de confianza y pruebas pareadas: error agrupado de los 84 días de prueba, bootstrap por días
    import estadistica
    est = []
    for ind in ["Llamadas", "AHT", "TMO"]:
        dia = {m: pd.concat(diarios[(ind, m)]) for m in ORDEN}
        ref0 = dia[ORDEN[0]]
        for ref in (ORDEN[0], "Regresión lineal (Ridge)"):
            sub = {m: dia[m]["num"].to_numpy() for m in ORDEN if ref == ORDEN[0] or m != ORDEN[0]}
            t = estadistica.comparar_errores(sub, ref0["den"].to_numpy(), ref0.index.to_numpy(), ref)
            t.insert(0, "Indicador", ind)
            est.append(t)
    est = pd.concat(est, ignore_index=True)
    print("\n=== Estadística pareada (error agrupado de 84 días, IC95 y Δ frente a la referencia, bootstrap por días) ===")
    print(est[est["Comparado con"] == ORDEN[0]][["Indicador", "Modelo", "Error %", "Error IC95 inf", "Error IC95 sup", "Δ error vs ref (pp)",
                                                  "Δ IC95 inf", "Δ IC95 sup", "p Holm", "Mejor que la referencia"]].round(3).to_string(index=False))
    print("\n--- frente a la regresión lineal ---")
    print(est[est["Comparado con"] == "Regresión lineal (Ridge)"][["Indicador", "Modelo", "Δ error vs ref (pp)", "Δ IC95 inf", "Δ IC95 sup",
                                                                  "p Holm", "Mejor que la referencia"]].round(3).to_string(index=False))
    with pd.ExcelWriter(SALIDA / "modelos_atencion.xlsx") as xw:
        res.round(3).to_excel(xw, sheet_name="Resumen", index=False)
        det.round(3).to_excel(xw, sheet_name="Por_origen", index=False)
        est.round(4).to_excel(xw, sheet_name="Estadistica", index=False)
    grafica(res)
    print(f"\nListo. Resultados en {SALIDA}")


def grafica(res):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    col = {"Media estacional (4 semanas)": "#8a8f98", "Regresión lineal (Ridge)": "#2a78d6", "Gradient boosting": "#eb6834",
           "XGBoost": "#1baf7a", "Red neuronal (MLP)": "#7a5fc4"}
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.alpha": .25})
    fig, ejes = plt.subplots(1, 3, figsize=(13, 4.2))
    for ax, ind in zip(ejes, ["Llamadas", "AHT", "TMO"]):
        s = res[res["Indicador"] == ind].set_index("Modelo").reindex(ORDEN)
        ax.barh([m.replace(" (4 semanas)", "") for m in s.index], s["Error intervalo %"], color=[col[m] for m in s.index])
        for k, v in enumerate(s["Error intervalo %"]):
            ax.text(v + 0.1, k, f"{v:.2f} %", va="center")
        ax.set_title(f"{ind}: error por intervalo (menos es mejor)", fontsize=10)
        ax.invert_yaxis()
    fig.tight_layout()
    fig.savefig(SALIDA / "modelos_atencion.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    main()
