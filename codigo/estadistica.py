"""
Intervalos de confianza y pruebas pareadas para comparar modelos.

Por qué así: las llamadas de un mismo día (o las semanas de un mismo origen) no son independientes entre sí, así que remuestrear fila a
fila daría intervalos demasiado estrechos. Se usa un BOOTSTRAP POR BLOQUES: se remuestrean días (o orígenes) enteros con reposición y se
recalcula la métrica; el intervalo es el percentil 2,5 y 97,5 de las réplicas. La comparación es PAREADA: en cada réplica se calculan
todos los modelos sobre las mismas filas, y se mira la diferencia con el modelo de referencia; así el ruido común se cancela.

Dos funciones:
  comparar_clasificacion(y, preds, bloques, ref)   AUC y log-loss de cada modelo con IC 95 %, y su diferencia con `ref` (IC y p).
  comparar_errores(num, den, bloques, ref)         error relativo (suma|error| / suma real) con IC 95 % y diferencia con `ref` (IC y p).

p: bootstrap bilateral = 2 x min(P(d <= 0), P(d >= 0)); con 1.000 réplicas el mínimo que se puede mostrar es 0,002.
p (Wilcoxon): prueba de rangos con signo sobre las diferencias por bloque (día u origen). p ajustado: corrección de Holm entre los modelos.
Significativo = "Sí" si el IC de la diferencia no contiene el 0 y el p de Holm es < 0,05.
"""
import warnings

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")


def _indices_por_bloque(bloques):
    _, inv = np.unique(np.asarray(bloques), return_inverse=True)
    orden = np.argsort(inv, kind="stable")
    cortes = np.flatnonzero(np.diff(inv[orden])) + 1
    return np.split(orden, cortes)


def _auc(y, p):
    from scipy.stats import rankdata
    npos = int(y.sum())
    nneg = len(y) - npos
    if npos == 0 or nneg == 0:
        return np.nan
    r = rankdata(p)
    return (r[y == 1].sum() - npos * (npos + 1) / 2) / (npos * nneg)


def _p_bilateral(d):
    d = d[~np.isnan(d)]
    return float(max(2 * min((d <= 0).mean(), (d >= 0).mean()), 1 / (len(d) + 1)))


def _holm(p):
    p = np.asarray(p, float)
    orden = np.argsort(p)
    aj = np.empty_like(p)
    m = len(p)
    previo = 0.0
    for rango, k in enumerate(orden):
        previo = max(previo, (m - rango) * p[k])
        aj[k] = min(previo, 1.0)
    return aj


def _wilcoxon(d):
    from scipy.stats import wilcoxon
    d = np.asarray(d, float)
    d = d[np.isfinite(d)]
    if len(d) < 6 or np.allclose(d, 0):
        return np.nan
    try:
        return float(wilcoxon(d).pvalue)
    except Exception:
        return np.nan


def comparar_clasificacion(y, preds: dict, bloques, ref: str, n_boot: int = 500, semilla: int = 7) -> pd.DataFrame:
    """AUC y log-loss con IC 95 % por bloques, y diferencia pareada de cada modelo con `ref` (AUC: más es mejor; log-loss: menos es mejor)."""
    y = np.asarray(y).astype(int)
    modelos = list(preds)
    p = {m: np.clip(np.asarray(preds[m], float), 1e-6, 1 - 1e-6) for m in modelos}
    perdida = {m: -(y * np.log(p[m]) + (1 - y) * np.log(1 - p[m])) for m in modelos}
    idx = _indices_por_bloque(bloques)
    rng = np.random.default_rng(semilla)
    auc_b = {m: [] for m in modelos}
    ll_b = {m: [] for m in modelos}
    for _ in range(n_boot):
        sel = np.concatenate([idx[k] for k in rng.integers(0, len(idx), len(idx))])
        for m in modelos:
            auc_b[m].append(_auc(y[sel], p[m][sel]))
            ll_b[m].append(perdida[m][sel].mean())
    auc_b = {m: np.array(v) for m, v in auc_b.items()}
    ll_b = {m: np.array(v) for m, v in ll_b.items()}
    filas = []
    for m in modelos:
        fila = {"Modelo": m, "Comparado con": ref, "AUC": _auc(y, p[m]),
                "AUC IC95 inf": np.percentile(auc_b[m], 2.5), "AUC IC95 sup": np.percentile(auc_b[m], 97.5),
                "Log-loss": perdida[m].mean(), "LL IC95 inf": np.percentile(ll_b[m], 2.5), "LL IC95 sup": np.percentile(ll_b[m], 97.5)}
        if m != ref:
            d_auc = auc_b[m] - auc_b[ref]
            d_ll = ll_b[m] - ll_b[ref]
            fila.update({"Δ AUC vs ref": _auc(y, p[m]) - _auc(y, p[ref]),
                         "Δ AUC IC95 inf": np.percentile(d_auc, 2.5), "Δ AUC IC95 sup": np.percentile(d_auc, 97.5), "p AUC": _p_bilateral(d_auc),
                         "Δ Log-loss vs ref": perdida[m].mean() - perdida[ref].mean(),
                         "Δ LL IC95 inf": np.percentile(d_ll, 2.5), "Δ LL IC95 sup": np.percentile(d_ll, 97.5), "p Log-loss": _p_bilateral(d_ll)})
            dif_bloque = np.array([(perdida[m][i] - perdida[ref][i]).mean() for i in idx])
            fila["p Wilcoxon (log-loss por día)"] = _wilcoxon(dif_bloque)
        filas.append(fila)
    t = pd.DataFrame(filas)
    comp = t["Modelo"] != ref
    for col_p, col_aj in [("p AUC", "p AUC Holm"), ("p Log-loss", "p Log-loss Holm")]:
        t.loc[comp, col_aj] = _holm(t.loc[comp, col_p].to_numpy())
    t["Mejora AUC significativa"] = np.where(comp, np.where((t["Δ AUC IC95 inf"] > 0) & (t["p AUC Holm"] < 0.05), "Sí",
                                                          np.where((t["Δ AUC IC95 sup"] < 0) & (t["p AUC Holm"] < 0.05), "Peor", "No")), "")
    return t


def comparar_errores(num: dict, den, bloques, ref: str, n_boot: int = 2000, semilla: int = 7) -> pd.DataFrame:
    """
    Error relativo = suma(num) / suma(den) (WAPE) con IC 95 % por bloques y diferencia pareada con `ref` en puntos porcentuales.
    num[m]: error absoluto de cada unidad (intervalo, semana…); den: lo real de cada unidad. bloques: día u origen de cada unidad.
    """
    den = np.asarray(den, float)
    idx = _indices_por_bloque(bloques)
    modelos = list(num)
    n_m = {m: np.array([np.asarray(num[m], float)[i].sum() for i in idx]) for m in modelos}
    d_b = np.array([den[i].sum() for i in idx])
    rng = np.random.default_rng(semilla)
    muestras = rng.integers(0, len(idx), (n_boot, len(idx)))
    den_boot = d_b[muestras].sum(axis=1)
    err_b = {m: 100 * n_m[m][muestras].sum(axis=1) / den_boot for m in modelos}
    filas = []
    for m in modelos:
        fila = {"Modelo": m, "Comparado con": ref, "Error %": 100 * n_m[m].sum() / d_b.sum(),
                "Error IC95 inf": np.percentile(err_b[m], 2.5), "Error IC95 sup": np.percentile(err_b[m], 97.5)}
        if m != ref:
            d = err_b[m] - err_b[ref]
            fila.update({"Δ error vs ref (pp)": 100 * (n_m[m].sum() - n_m[ref].sum()) / d_b.sum(),
                         "Δ IC95 inf": np.percentile(d, 2.5), "Δ IC95 sup": np.percentile(d, 97.5), "p bootstrap": _p_bilateral(d)})
            with np.errstate(divide="ignore", invalid="ignore"):
                dif_bloque = (n_m[m] - n_m[ref]) / d_b
            fila["p Wilcoxon (por bloque)"] = _wilcoxon(dif_bloque)
        filas.append(fila)
    t = pd.DataFrame(filas)
    comp = t["Modelo"] != ref
    t.loc[comp, "p Holm"] = _holm(t.loc[comp, "p bootstrap"].to_numpy())
    t["Mejor que la referencia"] = np.where(comp, np.where((t["Δ IC95 sup"] < 0) & (t["p Holm"] < 0.05), "Sí",
                                                          np.where((t["Δ IC95 inf"] > 0) & (t["p Holm"] < 0.05), "Peor", "No")), "")
    t["Bloques"] = len(idx)
    return t
