"""
Proyección "de arriba abajo": con los 3 últimos meses se calcula el valor esperado de cada día (por día de la semana) y se reparte por intervalo de 15 minutos
con un peso. Valor del intervalo = valor del día × peso del intervalo.

  Llamadas   valor del día = media de los últimos 90 días de ese día de la semana, ajustada por (último mes / 3 meses);
             peso del intervalo = la parte del día que cae en ese intervalo (suma 1 por día de la semana).
  AHT, TMO   valor del día = AHT medio de ese día de la semana en 90 días;
             peso del intervalo = su AHT / el AHT medio del día (índice; 1 = igual que la media del día).
  Festivos   un festivo usa el valor y los pesos de los domingos.

Validación (probar_topdown.py y analizar_topdown.py, 28 orígenes semanales, 28 días por delante): ver la hoja Resumen del Excel.

Uso (desde C:\\Prediccion):   python codigo/proyeccion_arriba_abajo.py [--hasta 2026-12-31]
Salida: resultados/comparacion/proyeccion_arriba_abajo.xlsx
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "codigo"))
sys.path.insert(0, str(RAIZ / "Herramientas" / "proyecciones"))
import proyectar_atencion as pa  # noqa: E402
from evaluar_reglas_modelo import preparar_datos  # noqa: E402
from probar_topdown import construir  # noqa: E402

CARPETA = RAIZ / "resultados" / "comparacion"
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hasta", default="2026-12-31")
    a = ap.parse_args()
    completa, real, intervalos, fest, ultimo = preparar_datos()
    ini = ultimo + pd.Timedelta(days=1)
    fut = pa.malla(pd.date_range(ini, pd.Timestamp(a.hasta), freq="D"), intervalos)
    f, i = fut["Fecha"], fut["Intervalo"]
    # el método: llamadas con el nivel del último mes; AHT y TMO con el nivel de los 3 meses
    m_ll = construir(completa, fest, "Llamadas", reciente=True)
    m_aht, m_tmo = construir(completa, fest, "AHT"), construir(completa, fest, "TMO")
    fut["Llamadas"] = m_ll(f, i)
    fut["AHT"], fut["TMO"] = m_aht(f, i), m_tmo(f, i)
    dow = f.dt.dayofweek.to_numpy().copy()
    esf = f.dt.date.map(lambda d: d in fest).to_numpy()
    dow[esf] = 6
    fut["Valor del día (llamadas)"] = [m_ll.nivel.get(d) for d in dow]
    fut["Peso del intervalo (llamadas)"] = [m_ll.peso.get((d, x), 0.0) for d, x in zip(dow, i)]
    fut["Índice AHT del intervalo"] = [m_aht.peso.get((d, x), np.nan) for d, x in zip(dow, i)]
    fut["Valor del día (AHT s)"] = [m_aht.nivel.get(d) for d in dow]
    # la proyección actual (regresión lineal) para contrastar
    var = pa.Variables(intervalos, completa["Fecha"].min(), fest)
    for obj in ("Llamadas", "AHT", "TMO"):
        fut[obj + " actual (lineal)"] = pa.ajustar("lineal", obj, completa, var)(f, i)
    fut["Día"] = [DIAS[d] for d in f.dt.dayofweek]
    fut["Festivo"] = np.where(esf, "sí", "")

    def dia(g):
        ll = g["Llamadas"].sum()
        lla = g["Llamadas actual (lineal)"].sum()
        return pd.Series({"Día": g["Día"].iloc[0], "Festivo": g["Festivo"].iloc[0], "Llamadas": ll, "AHT (s)": (g["AHT"] * g["Llamadas"]).sum() / ll,
                          "TMO (s)": (g["TMO"] * g["Llamadas"]).sum() / ll, "Llamadas actual (lineal)": lla,
                          "AHT actual (lineal) (s)": (g["AHT actual (lineal)"] * g["Llamadas actual (lineal)"]).sum() / lla,
                          "Diferencia de llamadas vs actual %": 100 * (ll / lla - 1)})
    diario = fut.groupby("Fecha").apply(dia).reset_index()
    pesos_ll = pd.DataFrame({DIAS[d]: [m_ll.peso.get((d, x), 0.0) for x in intervalos] for d in range(7)}, index=intervalos).rename_axis("Intervalo").reset_index()
    pesos_aht = pd.DataFrame({DIAS[d]: [m_aht.peso.get((d, x), np.nan) for x in intervalos] for d in range(7)}, index=intervalos).rename_axis("Intervalo").reset_index()
    niveles = pd.DataFrame({"Día de la semana": DIAS, "Llamadas por día (3 meses, ajustado por el último mes)": [m_ll.nivel.get(d) for d in range(7)],
                            "AHT medio del día (s)": [m_aht.nivel.get(d) for d in range(7)], "TMO medio del día (s)": [m_tmo.nivel.get(d) for d in range(7)]})
    try:
        val = pd.read_excel(CARPETA / "topdown_resultado.xlsx")
        val = val[val["Método"].isin(["actual", "td_90", "td_90_reciente", "hibrido", "td_28_nivel"])]
    except Exception:
        val = pd.DataFrame()
    resumen = pd.DataFrame([
        ("Método", "Valor del intervalo = valor del día × peso del intervalo (arriba abajo)"),
        ("Datos", f"últimos 90 días hasta el {ultimo:%d/%m/%Y} (8 colas de Atención)"),
        ("Valor del día", "media de ese día de la semana en 90 días (llamadas: × último mes / 3 meses)"),
        ("Peso del intervalo", "llamadas: parte del día; AHT/TMO: índice frente a la media del día"),
        ("Festivos", "usan el valor y los pesos de los domingos"),
        ("Proyección", f"del {ini:%d/%m/%Y} al {pd.Timestamp(a.hasta):%d/%m/%Y}"),
        ("Aviso", "Solo se ha validado a 28 días vista. Más allá, y en diciembre (sin historia de otro diciembre), es una extrapolación."),
    ], columns=["Clave", "Valor"])
    with pd.ExcelWriter(CARPETA / "proyeccion_arriba_abajo.xlsx") as w:
        resumen.to_excel(w, sheet_name="Resumen", index=False)
        (val if len(val) else pd.DataFrame({"Aviso": ["Ejecuta analizar_topdown.py para ver la validación"]})).to_excel(w, sheet_name="Validacion", index=False)
        diario.round(2).to_excel(w, sheet_name="Diario", index=False)
        fut[["Fecha", "Día", "Festivo", "Intervalo", "Valor del día (llamadas)", "Peso del intervalo (llamadas)", "Llamadas", "Valor del día (AHT s)", "Índice AHT del intervalo",
             "AHT", "TMO", "Llamadas actual (lineal)", "AHT actual (lineal)", "TMO actual (lineal)"]].round(4).to_excel(w, sheet_name="Intervalos", index=False)
        niveles.round(2).to_excel(w, sheet_name="Valor_del_dia", index=False)
        pesos_ll.round(5).to_excel(w, sheet_name="Pesos_llamadas", index=False)
        pesos_aht.round(4).to_excel(w, sheet_name="Indice_AHT", index=False)
        for ws in w.book.worksheets:
            for col in ws.columns:
                ws.column_dimensions[col[0].column_letter].width = 22 if ws.title != "Resumen" else (22 if col[0].column_letter != "B" else 60)
    print(f"Excel: {CARPETA / 'proyeccion_arriba_abajo.xlsx'}")
    print(diario.round(1).head(8).to_string(index=False))


if __name__ == "__main__":
    main()
