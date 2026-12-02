"""
Lee los errores que deja evaluar_reglas_modelo.py y simula qué habría elegido cada regla en cada semana y cuánto se habría equivocado en los 14 días
siguientes. Imprime el error por regla y las diferencias pareadas con la regla actual (intervalo de confianza por bootstrap de orígenes).

Uso (desde C:\\Prediccion):   python codigo/analizar_reglas_modelo.py
"""
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
CARPETA = RAIZ / "resultados" / "comparacion"
OBJ = ["Llamadas", "AHT", "TMO"]
MODELOS = ["lineal", "gradient boosting", "media estacional"]
CORTO = {"lineal": "lineal", "gradient boosting": "gradient boosting", "media estacional": "media"}


def main():
    h = pd.read_pickle(CARPETA / "reglas_errores.pkl")
    h["origen"] = pd.to_datetime(h["origen"])
    h["Fecha"] = pd.to_datetime(h["Fecha"])
    h["dh"] = (h["Fecha"] - h["origen"]).dt.days  # días por delante del origen (1..28)
    origenes = sorted(h["origen"].unique())

    def pool(o, objetivo, desde, hasta):
        """num/den por modelo del origen o en los días desde..hasta por delante."""
        s = h[(h["origen"] == o) & (h["obj"] == objetivo) & (h["dh"] >= desde) & (h["dh"] <= hasta)]
        return s.groupby("modelo")[["num", "den"]].sum()

    def elegir_con(o_eval, k_origenes):
        """Modelo por indicador con el error de los k orígenes previos (ventanas de 28 días que acaban antes de o_eval)."""
        previos = [o_eval - pd.Timedelta(weeks=4 + j) for j in range(k_origenes)]
        previos = [p for p in previos if p in origenes]
        if len(previos) < k_origenes:
            return None
        el = {}
        for ob in OBJ:
            tot = sum(pool(p, ob, 1, 28 - 7 * j if False else 28)[["num", "den"]] for j, p in enumerate(previos))
            el[ob] = (tot["num"] / tot["den"]).idxmin()
        el["TMO"] = el["AHT"]  # el script usa el modelo del AHT para el TMO
        return el

    def resultado(o, modelo, ob):
        s = pool(o, ob, 1, 14).loc[modelo]
        return s["num"], s["den"]

    # orígenes evaluables: tienen 4 orígenes previos y 14 días de futuro con datos
    evaluables = [o for o in origenes if (o - pd.Timedelta(weeks=4 + 3)) in origenes and len(h[(h["origen"] == o) & (h["dh"] <= 14)]["Fecha"].unique()) >= 14]
    filas = []
    primero_mes = {}
    for o in evaluables:
        primero_mes.setdefault((o.year, o.month), o)
    reglas = {}
    for o in evaluables:
        a, m = elegir_con(o, 1), elegir_con(o, 4)
        mes = primero_mes[(o.year, o.month)]
        am, mm = elegir_con(mes, 1), elegir_con(mes, 4)
        reglas[o] = {"actual (4 semanas)": a, "varios orígenes (4 ventanas)": m, "actual, revisada cada mes": am, "varios orígenes, revisada cada mes": mm,
                     "siempre lineal": {x: "lineal" for x in OBJ}, "siempre gradient boosting": {x: "gradient boosting" for x in OBJ},
                     "siempre media estacional": {x: "media estacional" for x in OBJ}}
        orac = {}
        for ob in OBJ:
            e = {mo: resultado(o, mo, ob) for mo in MODELOS}
            orac[ob] = min(e, key=lambda k: e[k][0] / e[k][1])
        reglas[o]["mejor posible (mirando el futuro)"] = orac
    nombres = list(next(iter(reglas.values())).keys())
    por_origen = {ob: {n: [] for n in nombres} for ob in OBJ}
    for o in evaluables:
        for n in nombres:
            for ob in OBJ:
                num, den = resultado(o, reglas[o][n][ob], ob)
                por_origen[ob][n].append((num, den))
    print(f"Orígenes evaluados: {len(evaluables)} (del {evaluables[0]:%d/%m} al {evaluables[-1]:%d/%m}); error en los 14 días siguientes a cada origen.\n")
    rng = np.random.default_rng(7)
    tabla = []
    for ob in OBJ:
        base = np.array(por_origen[ob]["actual (4 semanas)"])
        for n in nombres:
            x = np.array(por_origen[ob][n])
            err = 100 * x[:, 0].sum() / x[:, 1].sum()
            idx = rng.integers(0, len(x), size=(4000, len(x)))
            d = 100 * (x[idx, 0].sum(1) / x[idx, 1].sum(1) - base[idx, 0].sum(1) / base[idx, 1].sum(1))
            lo, hi = np.percentile(d, [2.5, 97.5])
            dif = 100 * (x[:, 0].sum() / x[:, 1].sum() - base[:, 0].sum() / base[:, 1].sum())
            tabla.append({"Indicador": ob, "Regla": n, "Error %": round(err, 2), "Δ frente a la actual (pp)": round(dif, 2), "IC95 inf": round(lo, 2), "IC95 sup": round(hi, 2)})
    t = pd.DataFrame(tabla)
    pd.set_option("display.width", 220)
    print(t.to_string(index=False))
    # cuántas veces cambia de modelo cada regla
    print("\nCambios de modelo entre orígenes consecutivos (llamadas):")
    for n in nombres[:4]:
        seq = [reglas[o][n]["Llamadas"] for o in evaluables]
        print(f"  {n}: {sum(a != b for a, b in zip(seq, seq[1:]))} de {len(seq) - 1}")
    t.to_excel(CARPETA / "reglas_resultado.xlsx", index=False)


if __name__ == "__main__":
    main()
