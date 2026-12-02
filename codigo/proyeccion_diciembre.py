"""
Proyección de las próximas semanas hasta el 8 de enero con los cinco modelos y los DÍAS ESPECIALES tratados con lo que pasó en años anteriores.

  1. Cada modelo (media de 4 semanas, regresión, gradient boosting, XGBoost y red neuronal) proyecta llamadas, AHT y TMO por intervalo de 15 minutos como si los días
     especiales fueran días normales de su día de la semana (los festivos nacionales también: no se tratan como domingos).
  2. Para cada día especial (Black Friday y el fin de semana, Cyber Monday, 6 a 9 de diciembre, 20 de diciembre a 8 de enero) se toma de las 3 temporadas anteriores (2023 a 2025 para 2026) cuánto
     cambian las llamadas, el AHT y el TMO (dias_especiales.py) y se multiplica: llamadas del día = proyección normal × efecto histórico, repartidas por intervalo con la forma
     horaria que tuvo ese día en los años anteriores. Los festivos (6 y 8/12, 25/12, 1 y 6/1) se miden contra el nivel de un día entre semana normal, porque ese día se parece
     a un domingo sea cual sea el día de la semana.
  3. Las 8 colas de Atención solo existen desde abril de 2025; antes se usa el conjunto ATC + ATENFIDE y se calibra con 2025, cuando se ve que las 8 colas bajan más (un 10 % a 20 %)
     en los días de más efecto.
  4. Rellamada a 24 h y 72 h y no solución: tasa diaria de cada modelo repartida por intervalo con las llamadas ya ajustadas.

Uso (desde C:\\Prediccion):   python codigo/proyeccion_diciembre.py [--hasta 2027-01-08] [--actualizar]
Salida: resultados/comparacion/proyeccion_diciembre.xlsx y visual_diciembre.html
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "codigo"))
sys.path.insert(0, str(RAIZ / "Herramientas" / "proyecciones"))
import dias_especiales as de  # noqa: E402
import kpis_calidad as kc  # noqa: E402
import proyectar_atencion as pa  # noqa: E402
from backtest_mes import IDS, MODELOS_TODOS, NOMBRES, ajustar_modelo, ranking_modelos  # noqa: E402
from evaluar_reglas_modelo import preparar_datos  # noqa: E402
from visual_comparacion import CHIPS_COMPLETOS, COLUMNAS_COMPLETAS, DIAS, bandas_diarias, construir_html, historico_real, redondear  # noqa: E402

CARPETA = RAIZ / "resultados" / "comparacion"
OBJ = ["Llamadas", "AHT", "TMO"]
CLAVES = {**IDS, "r0": "r0"}  # r0: la regresión sin ajustes de días especiales


def temporada_de(f):
    f = pd.Timestamp(f)
    return f.year if f.month >= 10 else f.year - 1


def calibraciones(E, E8, clave, metodo):
    """Cuánto más (o menos) cambian las 8 colas que el conjunto ATC + ATENFIDE en ese día, medido en 2025. Se aplica solo donde hay efecto claro."""
    a, b = E[(E["temporada"] == 2025) & (E["clave"] == clave)], E8[(E8["temporada"] == 2025) & (E8["clave"] == clave)]
    if a.empty or b.empty:
        return 1.0, 1.0, 1.0
    col = "nivel" if metodo == "nivel" else "ratio"
    c_ll = float(b.iloc[0][col] / a.iloc[0][col])
    c_aht = float(np.clip(b.iloc[0]["aht_ratio"] / a.iloc[0]["aht_ratio"], 0.85, 1.15))
    c_tmo = float(np.clip(b.iloc[0]["tmo_ratio"] / a.iloc[0]["tmo_ratio"], 0.85, 1.15))
    return c_ll, c_aht, c_tmo


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hasta", default="2027-01-08")
    ap.add_argument("--actualizar", action="store_true", help="vuelve a descargar los reales")
    a = ap.parse_args()
    if a.actualizar:
        import comparar_reales
        comparar_reales.descargar()
        kc.descargar()
    completa, real, intervalos, fest, ultimo = preparar_datos()
    cal = kc.cargar()
    h = de.cargar()
    E, E8 = de.efectos(h, "dep"), de.efectos(h, "q8")
    fechas = list(pd.date_range(ultimo + pd.Timedelta(days=1), pd.Timestamp(a.hasta), freq="D"))
    claves = {f: de.clave_y_nombre(f, temporada_de(f)) for f in fechas}
    especiales = {f for f, (k, n) in claves.items() if k is not None}
    print(f"Datos hasta el {ultimo:%d/%m/%Y}; proyección del {fechas[0]:%d/%m/%Y} al {fechas[-1]:%d/%m/%Y}; {len(especiales)} días especiales.")

    # --- 1) proyección base: los días especiales como días normales
    fest_base = set(fest) - {f.date() for f in especiales}
    var_base = pa.Variables(intervalos, completa["Fecha"].min(), fest_base)
    var_fest = pa.Variables(intervalos, completa["Fecha"].min(), fest)
    fut = pa.malla(fechas, intervalos)
    f_, i_ = fut["Fecha"], fut["Intervalo"]
    for m in MODELOS_TODOS:
        for obj in OBJ:
            fut[f"{obj}|{m}"] = ajustar_modelo(m, obj, completa, var_base)(f_, i_)
        print(f"  modelo {m} listo", flush=True)
    for obj in OBJ:  # regresión con los festivos como domingos (lo que hace hoy la proyección), sin ajustes por histórico
        fut[f"{obj}|r0"] = pa.ajustar("lineal", obj, completa, var_fest)(f_, i_)

    for c in [c for c in fut.columns if "|" in c]:  # XGBoost devuelve float32
        fut[c] = fut[c].astype("float64")

    # --- 2) ajuste de los días especiales
    normales = [f for f in fechas if f not in especiales and f.dayofweek < 5 and (f <= pd.Timestamp("2026-11-21") or pd.Timestamp("2026-12-09") <= f <= pd.Timestamp("2026-12-19"))]
    mult, tabla_dias = {}, []
    for m in MODELOS_TODOS:
        dia = fut.groupby("Fecha")[f"Llamadas|{m}"].sum()
        mult[m] = {"L": float(dia.reindex(normales).mean()), "dia": dia}
    ajustes = {}
    for f in sorted(especiales):
        clave, nombre = claves[f]
        info = de.multiplicador(E, f, temporada_de(f))
        c_ll, c_aht, c_tmo = calibraciones(E, E8, clave, info["metodo"])
        m_ll = info["m_ll"] * (float(np.clip(c_ll, 0.75, 1.25)) if info["m_ll"] <= 0.8 else 1.0)
        c_ll_ap = m_ll / info["m_ll"] if info["m_ll"] else 1.0
        fac = de.forma_intervalos(h, E, f, temporada_de(f), intervalos)
        ajustes[f] = {"clave": clave, "nombre": nombre, "info": info, "m_ll": m_ll, "m_aht": info["m_aht"] * c_aht, "m_tmo": info["m_tmo"] * c_tmo, "fac": fac, "c_ll": c_ll_ap}
    for m in MODELOS_TODOS:
        for f, ad in ajustes.items():
            idx = (fut["Fecha"] == f).to_numpy()
            base = fut.loc[idx, f"Llamadas|{m}"].to_numpy()
            total_base = mult[m]["dia"][f]
            objetivo = ad["m_ll"] * (mult[m]["L"] if ad["info"]["metodo"] == "nivel" else total_base)
            w = base * ad["fac"].reindex(fut.loc[idx, "Intervalo"]).to_numpy()
            fut.loc[idx, f"Llamadas|{m}"] = w / w.sum() * objetivo if w.sum() > 0 else base
            fut.loc[idx, f"AHT|{m}"] = fut.loc[idx, f"AHT|{m}"] * ad["m_aht"]
            fut.loc[idx, f"TMO|{m}"] = fut.loc[idx, f"TMO|{m}"] * ad["m_tmo"]
    for f, ad in ajustes.items():
        dia0 = float(fut.loc[fut["Fecha"] == f, "Llamadas|r0"].sum())
        dia1 = float(fut.loc[fut["Fecha"] == f, "Llamadas|lineal"].sum())
        tabla_dias.append({"Fecha": f, "Día": DIAS[f.dayofweek], "Evento": ad["nombre"], "Método": "nivel frente a un día entre semana" if ad["info"]["metodo"] == "nivel" else "frente al mismo día de la semana",
                           "Efecto histórico (llamadas)": ad["info"]["m_ll"], "Calibración 8 colas": ad["c_ll"], "Multiplicador final": ad["m_ll"], "Multiplicador AHT": ad["m_aht"],
                           "Multiplicador TMO": ad["m_tmo"], "Años usados": ", ".join(str(y) for y in ad["info"]["anios"]), "Efecto en cada año": " · ".join(f"{x:.2f}" for x in ad["info"]["ratios"]),
                           "Confianza": ad["info"]["confianza"], "Llamadas sin ajuste (festivos como domingo)": dia0, "Llamadas con el histórico (regresión)": dia1,
                           "Cambio %": 100 * (dia1 / dia0 - 1) if dia0 else np.nan})
    TD = pd.DataFrame(tabla_dias)

    # --- 3) rellamada y no solución con las llamadas ya ajustadas
    base = fut[["Fecha", "Intervalo"]].copy()
    for nombre, k in CLAVES.items():
        base["ll_" + k] = fut[f"Llamadas|{nombre if nombre in IDS else 'r0'}"].to_numpy()
    out, tasas = kc.proyectar(cal, fest, ultimo, base, list(CLAVES.values()))
    for col in out.columns:
        if col not in ("Fecha", "Intervalo") and not col.startswith("ll_"):
            fut[col] = out[col].to_numpy()
    fut.to_pickle(CARPETA / "proyeccion_diciembre.pkl")
    escribir_excel(fut, TD, fest, especiales, ajustes, claves, ultimo)
    datos = datos_visual(fut, fest, claves, intervalos, ultimo)
    html = construir_html(datos, CARPETA / "visual_diciembre.html")
    print(f"Excel: {CARPETA / 'proyeccion_diciembre.xlsx'}\nVisual: {html}")
    print(TD[["Fecha", "Evento", "Efecto histórico (llamadas)", "Multiplicador final", "Confianza", "Llamadas sin ajuste (festivos como domingo)", "Llamadas con el histórico (regresión)", "Cambio %"]].round(2).to_string(index=False))


def datos_visual(fut, fest, claves, intervalos, ultimo):
    series = [("me", "Media estacional (4 semanas)", "Media 4 sem.", "gris"), ("ri", "Regresión lineal / logística", "Regresión", "azul"), ("gb", "Gradient boosting", "Gradient boosting", "naranja"),
              ("xg", "XGBoost", "XGBoost", "rosa"), ("ml", "Red neuronal (MLP)", "MLP", "lila"), ("r0", "Regresión sin ajustes de días especiales (festivos como domingo)", "Sin ajustes", "amarillo")]
    nombre_modelo = {"me": "media estacional", "ri": "lineal", "gb": "gradient boosting", "xg": "xgboost", "ml": "red neuronal", "r0": "r0"}
    dias = []
    for f, g in fut.groupby("Fecha"):
        g = g.set_index("Intervalo").reindex(intervalos)
        d = {"f": f.strftime("%Y-%m-%d"), "dow": DIAS[f.dayofweek], "festivo": f.date() in fest, "etiqueta": claves[f][1], "real": None}
        for k, _, _, _ in series:
            n = nombre_modelo[k]
            s = {"ll": [redondear(x, 2) for x in g[f"Llamadas|{n}"]], "aht": [redondear(x, 1) for x in g[f"AHT|{n}"]], "tmo": [redondear(x, 1) for x in g[f"TMO|{n}"]]}
            for kk in ("r24", "ev72", "r72", "resp", "ns"):
                s[kk] = [redondear(x, 2) for x in g[f"{kk}_{k}"]]
            d[k] = s
        dias.append(d)
    return {"titulo": f"Proyección del {dias[0]['f'][8:]}/{dias[0]['f'][5:7]} al {dias[-1]['f'][8:]}/{dias[-1]['f'][5:7]}/{dias[-1]['f'][:4]}: modelos y días especiales",
            "subtitulo": f"Datos reales hasta el {ultimo:%d/%m/%Y} · los días especiales (Black Friday, 6 a 9 y 20/12 a 8/1) usan lo que pasó en las 3 temporadas anteriores ({temporada_de(ultimo) - 3} a {temporada_de(ultimo) - 1})",
            "intervalos": intervalos, "dias": dias, "ultimo_real": dias[0]["f"], "sin_real": True, "serie_defecto": "ri",
            "series": [{"k": k, "nombre": n, "corto": c, "color": col} for k, n, c, col in series], "columnas": COLUMNAS_COMPLETAS, "chips": CHIPS_COMPLETOS,
            "historico": historico_real(dias[0]["f"]), "banda": bandas_diarias(),
            "aviso": ""}


def escribir_excel(fut, TD, fest, especiales, ajustes, claves, ultimo):
    nombres = {k: NOMBRES.get(next((n for n, kk in IDS.items() if kk == k), "lineal"), k) for k in CLAVES.values()}
    nombres["r0"] = "Regresión sin ajustes"
    dias = fut.groupby("Fecha")
    filas = []
    for f, g in dias:
        fila = {"Fecha": f, "Día": DIAS[f.dayofweek], "Evento": claves[f][1] or ("Festivo" if f.date() in fest else ""), "Festivo nacional": "sí" if f.date() in fest else ""}
        for k in CLAVES.values():
            n = {v: kk for kk, v in IDS.items()}.get(k, "r0")
            ll = g[f"Llamadas|{n}"].sum()
            fila[f"Llamadas {nombres[k]}"] = ll
            fila[f"AHT {nombres[k]}"] = (g[f"AHT|{n}"] * g[f"Llamadas|{n}"]).sum() / ll
            fila[f"TMO {nombres[k]}"] = (g[f"TMO|{n}"] * g[f"Llamadas|{n}"]).sum() / ll
        k = "ri"
        for kpi, etq, den in (("r24", "Rellamada 24 h", "Llamadas|lineal"), ("r72", "Rellamada 72 h", f"ev72_{k}"), ("ns", "No solución", f"resp_{k}")):
            fila[f"{etq} regresión (n)"] = g[f"{kpi}_{k}"].sum()
            fila[f"{etq} regresión (%)"] = 100 * g[f"{kpi}_{k}"].sum() / g[den].sum()
        filas.append(fila)
    D = pd.DataFrame(filas)
    resumen = pd.DataFrame([
        ("Qué es", "Proyección de llamadas, AHT, TMO, rellamada y no solución con cinco modelos, con los días especiales tratados con lo que pasó en años anteriores"),
        ("Datos reales hasta", f"{ultimo:%d/%m/%Y}"), ("Proyección", f"del {D['Fecha'].min():%d/%m/%Y} al {D['Fecha'].max():%d/%m/%Y}"),
        ("Días especiales", "Black Friday y el fin de semana, Cyber Monday, 6 a 9 de diciembre, 20 de diciembre a 8 de enero"),
        ("Historia", f"Las 3 temporadas anteriores, {temporada_de(ultimo) - 3} a {temporada_de(ultimo) - 1} (20/10 al 10/01); al menos 2 con el día en el mismo tipo de día (entre semana o fin de semana). Las 8 colas existen desde abril de 2025; antes se usa el conjunto ATC + ATENFIDE de Yoigo y MásMóvil (solo el efecto relativo) y se calibra con 2025."),
        ("Mejor modelo", "La regresión lineal fue la mejor en llamadas, AHT y TMO con 28 semanas de prueba (ver visual); en rellamada y no solución hay empate técnico."),
        ("Cuidado", "Los efectos de los días especiales vienen de 2 o 3 temporadas. La confianza de cada día está en la hoja Dias_especiales. No se ha ajustado la rellamada ni la no solución por día especial."),
    ], columns=["Clave", "Valor"])
    V, _ = None, None
    try:
        _, V = de.validar()
        pooled = pd.DataFrame({"Método": [c.replace("err ", "") for c in V.columns if c.startswith("err ")],
                               "Error medio en los 84 días especiales de 2023 a 2025 %": [100 * V[c].mean() for c in V.columns if c.startswith("err ")],
                               "Error medio en los días de más efecto %": [100 * V[V["clave"].isin(["12-24", "12-25", "12-31", "01-01", "01-06", "12-08", "BF+0", "BF+3"])][c].mean() for c in V.columns if c.startswith("err ")]})
        por_dia = (100 * V.groupby("clave")[[c for c in V.columns if c.startswith("err ")]].mean()).reset_index()
    except Exception as ex:  # sin el histórico descargado no se puede validar
        pooled, por_dia = pd.DataFrame({"Aviso": [str(ex)]}), pd.DataFrame()
    with pd.ExcelWriter(CARPETA / "proyeccion_diciembre.xlsx") as w:
        resumen.to_excel(w, sheet_name="Resumen", index=False)
        pooled.round(1).to_excel(w, sheet_name="Validacion", index=False)
        por_dia.round(0).to_excel(w, sheet_name="Validacion", index=False, startrow=len(pooled) + 3)
        TD.round(3).to_excel(w, sheet_name="Dias_especiales", index=False)
        D.round(2).to_excel(w, sheet_name="Diario", index=False)
        inter = fut[["Fecha", "Intervalo"]].copy()
        inter["Evento"] = fut["Fecha"].map(lambda f: claves[f][1] or "")
        for n_ in ("lineal", "media estacional", "gradient boosting", "xgboost", "red neuronal", "r0"):
            inter[f"Llamadas {n_ if n_ != 'r0' else 'regresión sin ajustes'}"] = fut[f"Llamadas|{n_}"]
        inter["AHT regresión"], inter["TMO regresión"] = fut["AHT|lineal"], fut["TMO|lineal"]
        for kpi in ("r24", "r72", "ns"):
            inter[{"r24": "Rellamadas 24 h", "r72": "Rellamadas 72 h", "ns": "No soluciones"}[kpi] + " regresión"] = fut[f"{kpi}_ri"]
        inter.round(2).to_excel(w, sheet_name="Intervalos", index=False)
        for ws in w.book.worksheets:
            for col in ws.columns:
                ws.column_dimensions[col[0].column_letter].width = 60 if (ws.title == "Resumen" and col[0].column_letter == "B") else 17
            ws.freeze_panes = "A2" if ws.title != "Validacion" else None


if __name__ == "__main__":
    main()
