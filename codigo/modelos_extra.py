"""
XGBoost y red neuronal (MLP) para llamadas, AHT y TMO por intervalo de 15 minutos, con EXACTAMENTE el mismo tratamiento que los modelos de la proyección
(proyectar_atencion.py): las mismas variables, los festivos como domingos (FESTIVOS_CFG) y los mismos pesos (recencia con media vida de 56 días y, en AHT y TMO,
también las llamadas del intervalo; los festivos sin perder peso donde la configuración lo pide).

Los parámetros son los de modelos_atencion.py (XGBoost: 400 árboles de profundidad 6 con pérdida de Poisson en llamadas; MLP: capas de 64 y 32, promedio de
3 semillas). modelos_atencion.py se deja como estaba (es el que dio las cifras del informe); este módulo es el que usan las pruebas nuevas.
"""
import sys
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "Herramientas" / "proyecciones"))
import proyectar_atencion as pa  # noqa: E402

SEMILLAS_MLP = (11, 22, 33)


def ajustar_extra(nombre, objetivo, entreno, var, semillas=SEMILLAS_MLP):
    """nombre: 'xgboost' o 'red neuronal'. Devuelve predecir(fechas, intervalos)."""
    cfg = pa.FESTIVOS_CFG[objetivo]
    var = var.con(cfg["domingo"], cfg["marca"])
    hasta = entreno["Fecha"].max()
    w = pa.pesos_recencia(entreno["Fecha"], hasta)
    if cfg["peso"]:
        w = np.where(var._esfestivo(entreno["Fecha"]), 1.0, w)
    if objetivo != "Llamadas":
        w = w * entreno["Llamadas"].to_numpy()
    y = entreno[objetivo].to_numpy(dtype=float)

    if nombre == "xgboost":
        from xgboost import XGBRegressor
        X = var.arbol(entreno["Fecha"], entreno["Intervalo"])
        m = XGBRegressor(n_estimators=400, learning_rate=0.05, max_depth=6, subsample=0.8, colsample_bytree=1.0, min_child_weight=1, reg_lambda=1.0,
                         tree_method="hist", random_state=7, n_jobs=-1, objective="count:poisson" if objetivo == "Llamadas" else "reg:squarederror")
        m.fit(X, y, sample_weight=w)
        return lambda f, i: np.maximum(m.predict(var.arbol(f, i)), 0)

    from sklearn.neural_network import MLPRegressor  # el objetivo se divide por su media para que la red trabaje con valores cercanos a 1
    X = var.lineal(entreno["Fecha"], entreno["Intervalo"])
    escala = max(float(np.average(y, weights=w)), 1e-6)
    modelos = []
    for semilla in semillas:
        m = MLPRegressor(hidden_layer_sizes=(64, 32), alpha=1e-3, learning_rate_init=1e-3, max_iter=400, early_stopping=False, random_state=semilla)
        try:
            m.fit(X, y / escala, sample_weight=w)
        except TypeError:  # versión de scikit-learn sin sample_weight en el MLP: se remuestrea con probabilidad proporcional al peso
            idx = np.random.default_rng(semilla).choice(len(y), size=len(y), p=w / w.sum())
            m.fit(X[idx], y[idx] / escala)
        modelos.append(m)
    return lambda f, i: np.maximum(np.mean([m.predict(var.lineal(f, i)) for m in modelos], axis=0), 0) * escala
