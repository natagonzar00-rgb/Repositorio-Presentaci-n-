"""
Predicción del MES SIGUIENTE (por defecto diciembre de 2026) con las mismas reglas que el resto del proyecto:

  * los cinco modelos (media de 4 semanas, regresión, gradient boosting, XGBoost y red neuronal) para llamadas, AHT y TMO por tramo de 15 minutos;
  * cada uno entrenado con todo el historial, con los últimos 90 días y con el último mes (como en la visual del comparativo de octubre);
  * los festivos de España como un domingo, salvo los días especiales de la temporada de Navidad (Black Friday, Cyber Monday, 6 a 9 de diciembre,
    20 de diciembre a 8 de enero), que se corrigen con lo que pasó en las 3 temporadas anteriores, 2023 a 2025 para diciembre de 2026 (dias_especiales.py): efecto en llamadas, AHT y TMO
    y forma horaria del día;
  * rellamada a 24 h y 72 h y no solución: tasa diaria de cada modelo (y de cada ventana) repartida por tramo con las llamadas ya ajustadas.

La proyección arranca el día siguiente al último dato real y llega al final del mes, para que la gráfica no tenga huecos; las tablas enseñan solo el mes.

Uso (desde C:\\Prediccion):   python codigo/proyeccion_mes_siguiente.py [--mes 2026-12] [--actualizar]
Salida: resultados/comparacion/mes_siguiente_<mes>.xlsx / .pkl y visual_mes_siguiente_<mes>.html (la segunda hoja de la visual del comparativo).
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
from backtest_mes import IDS, MODELOS_TODOS, NOMBRES, VENTANAS, ajustar_modelo  # noqa: E402
from evaluar_reglas_modelo import preparar_datos  # noqa: E402
from proyeccion_diciembre import calibraciones, temporada_de  # noqa: E402
from visual_comparar import datos_siguiente, construir  # noqa: E402
from visual_comparacion import DIAS  # noqa: E402

CARPETA = RAIZ / "resultados" / "comparacion"
OBJ = ["Llamadas", "AHT", "TMO"]


def datos_tipologias(fut, fest, ultimo, intervalos):
    """Tipologías (Motivo 2) proyectadas por día y tramo: regresión logística multinomial de proyectar_atencion.py con las últimas 16 semanas de Insights.
    Devuelve {"clases": [...], "AAAA-MM-DD": [[‰ de cada clase] por tramo]}. None si no hay el CSV de reales con Motivo 2 (python Herramientas/proyecciones/proyectar_atencion.py)."""
    if not pa.CSV_REALES.exists():
        print("Aviso: sin App_Data/proyecciones/reales_atencion_15min.csv; la visual saldrá sin tipologías.")
        return None
    df, _ = pa.preparar(pd.read_csv(pa.CSV_REALES, encoding="utf-8"))
    df = df[df["Fecha"] <= ultimo]  # el último día llega a medio cargar
    futuro = fut[["Fecha", "Intervalo"]].assign(Llamadas=fut["Llamadas|lineal"].to_numpy())
    tip, met, clases = pa.tipologias(df, ultimo - pd.Timedelta(weeks=pa.SEMANAS_BACKTEST), ultimo, futuro, fest)
    print(met.to_string(index=False))
    out = {"clases": list(clases)}
    for f, g in tip.groupby("Fecha"):
        piv = g.pivot(index="Intervalo", columns="Tipologia", values="Proporcion").reindex(index=intervalos, columns=clases).fillna(0)
        out[f.strftime("%Y-%m-%d")] = (piv.to_numpy() * 1000).round().astype(int).tolist()
    return out


def solo_tipologias(mes):
    """Añade las tipologías a la visual ya generada sin volver a entrenar los modelos."""
    import json
    import re
    from visual_comparar import PLANTILLA
    fut = pd.read_pickle(CARPETA / f"mes_siguiente_{mes}.pkl")
    ruta = CARPETA / f"visual_mes_siguiente_{mes}.html"
    html = ruta.read_text(encoding="utf-8")
    D = json.loads(re.search(r"const D = (\{.*?\});\nconst C = ", html, re.S).group(1))
    _, _, intervalos, fest, ultimo = preparar_datos()
    D["tipologias"] = datos_tipologias(fut, fest, ultimo, intervalos)
    ruta.write_text(PLANTILLA.replace("/*DATOS*/null", json.dumps(D, ensure_ascii=False, separators=(",", ":"))).replace("<!--TITULO-->", D["titulo"]), encoding="utf-8")
    print(f"Visual: {ruta}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mes", default="2026-12")
    ap.add_argument("--actualizar", action="store_true", help="vuelve a descargar los reales")
    ap.add_argument("--solo-tipologias", action="store_true", help="solo añade las tipologías a la visual ya generada (no vuelve a entrenar)")
    a = ap.parse_args()
    if a.solo_tipologias:
        return solo_tipologias(a.mes)
    if a.actualizar:
        import comparar_reales
        comparar_reales.descargar()
        kc.descargar()
    completa, real, intervalos, fest, ultimo = preparar_datos()
    cal = kc.cargar()
    h = de.cargar()
    E, E8 = de.efectos(h, "dep"), de.efectos(h, "q8")
    ini = pd.Timestamp(a.mes + "-01")
    fin = ini + pd.offsets.MonthEnd(0)
    fechas = list(pd.date_range(ultimo + pd.Timedelta(days=1), fin, freq="D"))
    claves = {f: de.clave_y_nombre(f, temporada_de(f)) for f in fechas}
    especiales = {f for f, (k, n) in claves.items() if k is not None}
    print(f"Datos hasta el {ultimo:%d/%m/%Y}; proyección del {fechas[0]:%d/%m/%Y} al {fechas[-1]:%d/%m/%Y}; {len(especiales)} días especiales.", flush=True)

    # --- 1) proyección base: los días especiales como días normales (los festivos nacionales también)
    fest_base = set(fest) - {f.date() for f in especiales}
    fut = pa.malla(fechas, intervalos)
    f_, i_ = fut["Fecha"], fut["Intervalo"]
    var_base = pa.Variables(intervalos, completa["Fecha"].min(), fest_base)
    for m in MODELOS_TODOS:
        for obj in OBJ:
            fut[f"{obj}|{m}"] = ajustar_modelo(m, obj, completa, var_base)(f_, i_)
        print(f"  modelo {m} listo (todo el historial)", flush=True)
    for v in VENTANAS:  # 90 días y 30 días; la media estacional no cambia
        ent = completa[completa["Fecha"] > ultimo - pd.Timedelta(days=v)]
        var_v = pa.Variables(intervalos, ent["Fecha"].min(), fest_base)
        for m in MODELOS_TODOS:
            for obj in OBJ:
                fut[f"{obj}|{m}|{v}"] = fut[f"{obj}|{m}"] if m == "media estacional" else ajustar_modelo(m, obj, ent, var_v)(f_, i_)
        print(f"  ventana de {v} días lista", flush=True)
    for c in [c for c in fut.columns if "|" in c]:  # XGBoost devuelve float32
        fut[c] = fut[c].astype("float64")

    # --- 2) ajuste de los días especiales, en cada modelo y cada ventana
    normales = [f for f in fechas if f not in especiales and f.dayofweek < 5 and (f <= pd.Timestamp("2026-11-21") or pd.Timestamp("2026-12-09") <= f <= pd.Timestamp("2026-12-19"))]
    ajustes = {}
    for f in sorted(especiales):
        clave, nombre = claves[f]
        info = de.multiplicador(E, f, temporada_de(f))
        c_ll, c_aht, c_tmo = calibraciones(E, E8, clave, info["metodo"])
        m_ll = info["m_ll"] * (float(np.clip(c_ll, 0.75, 1.25)) if info["m_ll"] <= 0.8 else 1.0)
        ajustes[f] = {"clave": clave, "nombre": nombre, "info": info, "m_ll": m_ll, "m_aht": info["m_aht"] * c_aht, "m_tmo": info["m_tmo"] * c_tmo, "fac": de.forma_intervalos(h, E, f, temporada_de(f), intervalos)}
    sin_ajuste = {f: float(fut.loc[fut["Fecha"] == f, "Llamadas|lineal"].sum()) for f in especiales}
    sufijos = lambda m: [""] if m == "media estacional" else [""] + [f"|{v}" for v in VENTANAS]  # noqa: E731
    for m in MODELOS_TODOS:
        for suf in sufijos(m):
            col = f"Llamadas|{m}{suf}"
            dia = fut.groupby("Fecha")[col].sum()
            nivel_normal = float(dia.reindex(normales).mean())
            for f, ad in ajustes.items():
                idx = (fut["Fecha"] == f).to_numpy()
                base = fut.loc[idx, col].to_numpy()
                objetivo = ad["m_ll"] * (nivel_normal if ad["info"]["metodo"] == "nivel" else dia[f])
                w = base * ad["fac"].reindex(fut.loc[idx, "Intervalo"]).to_numpy()
                fut.loc[idx, col] = w / w.sum() * objetivo if w.sum() > 0 else base
                fut.loc[idx, f"AHT|{m}{suf}"] = fut.loc[idx, f"AHT|{m}{suf}"] * ad["m_aht"]
                fut.loc[idx, f"TMO|{m}{suf}"] = fut.loc[idx, f"TMO|{m}{suf}"] * ad["m_tmo"]
    filas_esp = []
    for f, ad in sorted(ajustes.items()):
        con = float(fut.loc[fut["Fecha"] == f, "Llamadas|lineal"].sum())
        filas_esp.append({"f": f.strftime("%Y-%m-%d"), "dia": DIAS[f.dayofweek], "evento": ad["nombre"], "metodo": "nivel frente a un día entre semana" if ad["info"]["metodo"] == "nivel" else "frente al mismo día de la semana",
                          "efecto": float(ad["info"]["m_ll"]), "mult": float(ad["m_ll"]), "aht": float(ad["m_aht"]), "tmo": float(ad["m_tmo"]), "anios": ", ".join(str(y) for y in ad["info"]["anios"]),
                          "confianza": ad["info"]["confianza"], "sin": sin_ajuste[f], "con": con})

    # --- 3) rellamada y no solución con las llamadas ya ajustadas (todo el historial, 90 y 30 días)
    for v in [None] + VENTANAS:
        base = fut[["Fecha", "Intervalo"]].copy()
        for nombre, k in IDS.items():
            base["ll_" + k] = fut[f"Llamadas|{nombre}" + (f"|{v}" if v and f"Llamadas|{nombre}|{v}" in fut.columns else "")].to_numpy()
        out, _ = kc.proyectar(cal, fest, ultimo, base, list(IDS.values()), ventana=v)
        for col in out.columns:
            if col not in ("Fecha", "Intervalo") and not col.startswith("ll_"):
                fut[col + (str(v) if v else "")] = out[col].to_numpy()
    fut["Fecha"] = pd.to_datetime(fut["Fecha"])
    fut.to_pickle(CARPETA / f"mes_siguiente_{a.mes}.pkl")

    etiquetas = {f: claves[f][1] for f in especiales}
    html = construir(datos_siguiente(fut, fest, intervalos, ini, ultimo, etiquetas, filas_esp, datos_tipologias(fut, fest, ultimo, intervalos)),CARPETA / f"visual_mes_siguiente_{a.mes}.html")
    escribir_excel(a.mes, fut, filas_esp, etiquetas, fest, ini, ultimo)
    print(f"Visual: {html}\nExcel: {CARPETA / f'mes_siguiente_{a.mes}.xlsx'}")


def escribir_excel(mes, fut, filas_esp, etiquetas, fest, ini, ultimo):
    mesf = fut[fut["Fecha"] >= ini]
    filas = []
    for f, g in mesf.groupby("Fecha"):
        fila = {"Fecha": f, "Día": DIAS[f.dayofweek], "Evento": etiquetas.get(f, "") or ("Festivo" if f.date() in fest else "")}
        for nombre, k in IDS.items():
            for v in ("", "|90", "|30"):
                if k == "me" and v:
                    continue
                etq = f"{NOMBRES[nombre]}{' 90 d' if v == '|90' else ' 30 d' if v == '|30' else ''}"
                ll = g[f"Llamadas|{nombre}{v}"].sum()
                fila[f"Llamadas {etq}"] = ll
                fila[f"AHT {etq}"] = (g[f"AHT|{nombre}{v}"] * g[f"Llamadas|{nombre}{v}"]).sum() / ll
                fila[f"TMO {etq}"] = (g[f"TMO|{nombre}{v}"] * g[f"Llamadas|{nombre}{v}"]).sum() / ll
        for kpi, etq, den in (("r24", "Rellamada 24 h", "Llamadas|lineal"), ("r72", "Rellamada 72 h", "ev72_ri"), ("ns", "No solución", "resp_ri")):
            fila[f"{etq} regresión (n)"] = g[f"{kpi}_ri"].sum()
            fila[f"{etq} regresión (%)"] = 100 * g[f"{kpi}_ri"].sum() / g[den].sum()
        filas.append(fila)
    resumen = pd.DataFrame([
        ("Qué es", f"Predicción de {mes} con los cinco modelos, tres ventanas de historia (todo, 90 y 30 días) y los días especiales ajustados con las 3 temporadas anteriores ({temporada_de(ultimo) - 3} a {temporada_de(ultimo) - 1})"),
        ("Datos reales hasta", f"{ultimo:%d/%m/%Y}"), ("Mejor modelo", "La regresión lineal fue la mejor en llamadas, AHT y TMO con 28 semanas de prueba; en rellamada y no solución hay empate técnico."),
        ("Cuidado", "Los efectos de los días especiales vienen de 2 o 3 temporadas; mira la confianza de cada día. Rellamada y no solución no se ajustan por día especial.")], columns=["Clave", "Valor"])
    esp = pd.DataFrame(filas_esp).rename(columns={"f": "Fecha", "dia": "Día", "evento": "Evento", "metodo": "Cómo se mide", "efecto": "Efecto histórico (llamadas)", "mult": "Multiplicador final", "aht": "Multiplicador AHT",
                                                  "tmo": "Multiplicador TMO", "anios": "Años usados", "confianza": "Confianza", "sin": "Llamadas sin ajuste", "con": "Llamadas con ajuste (regresión)"})
    with pd.ExcelWriter(CARPETA / f"mes_siguiente_{mes}.xlsx") as w:
        resumen.to_excel(w, sheet_name="Resumen", index=False)
        esp.round(3).to_excel(w, sheet_name="Dias_especiales", index=False)
        pd.DataFrame(filas).round(2).to_excel(w, sheet_name="Diario", index=False)
        inter = mesf[["Fecha", "Intervalo"]].copy()
        for nombre in ("lineal", "media estacional", "gradient boosting", "xgboost", "red neuronal"):
            inter[f"Llamadas {nombre}"] = mesf[f"Llamadas|{nombre}"]
        inter["AHT regresión"], inter["TMO regresión"] = mesf["AHT|lineal"], mesf["TMO|lineal"]
        for kpi, etq in (("r24", "Rellamadas 24 h"), ("r72", "Rellamadas 72 h"), ("ns", "No soluciones")):
            inter[etq + " regresión"] = mesf[f"{kpi}_ri"]
        inter.round(2).to_excel(w, sheet_name="Intervalos", index=False)
        for ws in w.book.worksheets:
            for col in ws.columns:
                ws.column_dimensions[col[0].column_letter].width = 60 if (ws.title == "Resumen" and col[0].column_letter == "B") else 17
            ws.freeze_panes = "A2"


if __name__ == "__main__":
    main()
