"""
Excel para comparar lo proyectado con los datos reales: llamadas, AHT y TMO (por día y por intervalo de 15 minutos), rellamada a 24 h y 72 h
y no solución (por día).

Los datos reales se descargan de BigQuery (solo lectura) y se guardan en resultados/comparacion/*.pkl. Las columnas de diferencia, error y
"dentro del intervalo" son fórmulas de Excel: si se escribe un valor real en una celda amarilla, se recalculan solas.

Uso (desde C:\\Prediccion):
    python codigo/comparar_reales.py                  descarga los reales y rehace el Excel
    python codigo/comparar_reales.py --sin-consulta   usa los reales ya guardados
Salida: resultados/comparacion/comparacion_proyeccion_vs_real.xlsx
"""
import argparse
import sys
import time
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as L

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "codigo"))
sys.path.insert(0, str(RAIZ / "Herramientas" / "proyecciones"))
CARPETA = RAIZ / "resultados" / "comparacion"
EXCEL_PROY = RAIZ / "App_Data" / "proyecciones" / "proyecciones_atencion.xlsx"
R_REL = RAIZ / "resultados" / "rellamada" / "rellamada_resultados.xlsx"
R_NS = RAIZ / "resultados" / "nosolucion" / "nosolucion_resultados.xlsx"
SALIDA = CARPETA / "comparacion_proyeccion_vs_real.xlsx"

OSCURO, NARANJA, AZUL = "1C1D20", "EB6834", "2A78D6"
AMARILLO, GRIS, VERDE, ROJO = "FFF4C2", "F3F2EE", "DDF3E8", "FBDDD3"
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
FINO = Side(style="thin", color="D8D6CE")


# ---------------------------------------------------------------- datos reales
def descargar():
    """Reales desde BigQuery (solo lectura): intervalos de 15 min de Atención, rellamada y no solución por día y cola."""
    import main as principal
    principal.usar_pypyodbc()
    import proyectar_atencion as pa
    import rellamada as r
    import nosolucion as ns
    CARPETA.mkdir(parents=True, exist_ok=True)
    v = pa.consultar()
    v.to_pickle(CARPETA / "real_15min.pkl")
    d = r.consultar(r.sql_diario(), "diario rellamada")
    d["day"] = pd.to_datetime(d["day"])
    d[d["day"] >= "2026-10-20"].to_pickle(CARPETA / "real_rellamada.pkl")
    n = r.consultar(ns.sql_diario_ns(), "diario no solución")
    n["day"] = pd.to_datetime(n["day"])
    n[n["day"] >= "2026-10-20"].to_pickle(CARPETA / "real_nosolucion.pkl")


def cargar_reales():
    v = pd.read_pickle(CARPETA / "real_15min.pkl")
    v["Fecha"] = pd.to_datetime(v["Fecha"])
    for c in ("Llamadas", "Suma_AHT", "Suma_TMO"):
        v[c] = pd.to_numeric(v[c])
    iv = v.groupby(["Fecha", "Intervalo"], as_index=False)[["Llamadas", "Suma_AHT", "Suma_TMO"]].sum()
    dia = iv.groupby("Fecha", as_index=False)[["Llamadas", "Suma_AHT", "Suma_TMO"]].sum()
    dia["AHT"] = dia["Suma_AHT"] / dia["Llamadas"]
    dia["TMO"] = dia["Suma_TMO"] / dia["Llamadas"]
    rl = pd.read_pickle(CARPETA / "real_rellamada.pkl").groupby("day")[["llamadas", "rell_24h", "evaluadas_72h", "rell_72h"]].sum()
    ns = pd.read_pickle(CARPETA / "real_nosolucion.pkl").groupby("day")[["llamadas", "respuestas", "no_solucion"]].sum()
    return iv, dia.set_index("Fecha"), rl, ns


# ---------------------------------------------------------------- estilo
def cab(ws, fila, textos, color=OSCURO, ancho_fila=34):
    for j, t in enumerate(textos, start=1):
        c = ws.cell(fila, j, t)
        c.font = Font(bold=True, color="FFFFFF", size=10)
        c.fill = PatternFill("solid", fgColor=color)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[fila].height = ancho_fila


def grupo(ws, fila, c1, c2, texto, color):
    ws.merge_cells(start_row=fila, start_column=c1, end_row=fila, end_column=c2)
    c = ws.cell(fila, c1, texto)
    c.font = Font(bold=True, color="FFFFFF", size=11)
    c.fill = PatternFill("solid", fgColor=color)
    c.alignment = Alignment(horizontal="center", vertical="center")


def pintar(ws, f1, f2, columnas, formato, entrada=False, color=None):
    for fila in range(f1, f2 + 1):
        for col in columnas:
            c = ws.cell(fila, col)
            c.number_format = formato
            c.border = Border(bottom=FINO)
            if entrada:
                c.fill = PatternFill("solid", fgColor=AMARILLO)
            elif color:
                c.fill = PatternFill("solid", fgColor=color)


def valor(x):
    return None if x is None or (isinstance(x, float) and pd.isna(x)) else float(x)


# ---------------------------------------------------------------- hojas
def hoja_diaria(wb, proy, dia_real):
    ws = wb.create_sheet("Diario_llamadas_AHT_TMO")
    ws.sheet_view.showGridLines = False
    bloques = [("Llamadas", "Llamadas", "Llamadas_bajo", "Llamadas_alto", "#,##0", AZUL), ("AHT (s)", "AHT", "AHT_bajo", "AHT_alto", "#,##0.0", NARANJA),
               ("TMO (s)", "TMO", "TMO_bajo", "TMO_alto", "#,##0.0", "1BAF7A")]
    ws.cell(1, 1, "")
    nombres = ["Fecha", "Día"]
    for _ in bloques:
        nombres += ["Proyectado", "Banda baja", "Banda alta", "REAL", "Diferencia (real − proy.)", "Error %", "¿Dentro de la banda?"]
    cab(ws, 2, nombres, ancho_fila=42)
    ws.merge_cells("A1:B1")
    for k, (tit, *_resto, color) in enumerate(bloques):
        grupo(ws, 1, 3 + k * 7, 9 + k * 7, tit, color)
    f0 = 3
    for i, (_, r) in enumerate(proy.iterrows()):
        fila = f0 + i
        f = pd.Timestamp(r["Fecha"])
        ws.cell(fila, 1, f.to_pydatetime()).number_format = "dd/mm/yyyy"
        ws.cell(fila, 2, DIAS[f.dayofweek])
        for k, (tit, col, lo, hi, fmt, _c) in enumerate(bloques):
            c0 = 3 + k * 7
            ws.cell(fila, c0, valor(r[col]))
            ws.cell(fila, c0 + 1, valor(r[lo]))
            ws.cell(fila, c0 + 2, valor(r[hi]))
            real = None
            if f in dia_real.index:
                real = valor(dia_real.loc[f, "Llamadas" if col == "Llamadas" else col])
            ws.cell(fila, c0 + 3, real)
            P, B, A, R_ = (f"{L(c0 + j)}{fila}" for j in range(4))
            ws.cell(fila, c0 + 4, f'=IF({R_}="","",{R_}-{P})')
            ws.cell(fila, c0 + 5, f'=IF({R_}="","",ABS({R_}-{P})/{R_})')
            ws.cell(fila, c0 + 6, f'=IF({R_}="","",IF(AND({R_}>={B},{R_}<={A}),"Sí","No"))')
    n = len(proy)
    for k, (tit, col, lo, hi, fmt, _c) in enumerate(bloques):
        c0 = 3 + k * 7
        pintar(ws, f0, f0 + n - 1, [c0, c0 + 1, c0 + 2], fmt)
        pintar(ws, f0, f0 + n - 1, [c0 + 3], fmt, entrada=True)
        pintar(ws, f0, f0 + n - 1, [c0 + 4], "+#,##0.0;-#,##0.0;0.0" if col != "Llamadas" else "+#,##0;-#,##0;0")
        pintar(ws, f0, f0 + n - 1, [c0 + 5], "0.0%")
        pintar(ws, f0, f0 + n - 1, [c0 + 6], "General")
        rng = f"{L(c0 + 6)}{f0}:{L(c0 + 6)}{f0 + n - 1}"
        ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"Sí"'], fill=PatternFill(start_color=VERDE, end_color=VERDE, fill_type="solid")))
        ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"No"'], fill=PatternFill(start_color=ROJO, end_color=ROJO, fill_type="solid")))
        for j in range(7):
            ws.column_dimensions[L(c0 + j)].width = 12.5
    pintar(ws, f0, f0 + n - 1, [1, 2], "dd/mm/yyyy")
    ws.column_dimensions["A"].width = 12
    ws.column_dimensions["B"].width = 11
    ws.freeze_panes = "C3"
    return ws, f0, f0 + n - 1


def hoja_rell(wb, p24, p72, rl):
    ws = wb.create_sheet("Rellamada_24h_72h")
    ws.sheet_view.showGridLines = False
    ws.merge_cells("A1:C1")
    grupo(ws, 1, 4, 11, "Rellamada a 24 h (la misma persona vuelve a llamar en 24 h)", AZUL)
    grupo(ws, 1, 12, 20, "Rellamada a 72 h (solo llamadas evaluadas)", NARANJA)
    cab(ws, 2, ["Fecha", "Día", "Llamadas reales", "Tasa proyectada", "Rellamadas proyectadas", "REAL rellamadas", "Tasa real", "Diferencia (real − proy.)",
                "Error %", "Diferencia de tasa (pp)", "¿Dato maduro?",
                "Tasa proyectada", "Rellamadas proyectadas (sobre todas)", "Llamadas evaluadas (real)", "REAL rellamadas", "Tasa real (sobre evaluadas)",
                "Diferencia de tasa (pp)", "Rellamadas esperadas sobre evaluadas", "Error % de la tasa", "¿Dato maduro?"], ancho_fila=54)
    ultimo = rl.index.max()
    f0 = 3
    for i, (_, r) in enumerate(p24.iterrows()):
        fila = f0 + i
        f = pd.Timestamp(r["dia"])
        q = p72[p72["dia"] == f].iloc[0]
        ws.cell(fila, 1, f.to_pydatetime())
        ws.cell(fila, 2, DIAS[f.dayofweek])
        hay = f in rl.index
        ws.cell(fila, 3, valor(rl.loc[f, "llamadas"]) if hay else None)
        ws.cell(fila, 4, valor(r["tasa"]))
        ws.cell(fila, 5, valor(r["Rellamadas_esperadas"]))
        # 24 h: el día de ayer aún no ha cumplido las 24 h de todas sus llamadas
        mad24 = hay and f <= ultimo - pd.Timedelta(days=1)
        ws.cell(fila, 6, valor(rl.loc[f, "rell_24h"]) if mad24 else None)
        ws.cell(fila, 7, f'=IF(OR(F{fila}="",C{fila}=""),"",F{fila}/C{fila})')
        ws.cell(fila, 8, f'=IF(F{fila}="","",F{fila}-E{fila})')
        ws.cell(fila, 9, f'=IF(F{fila}="","",ABS(F{fila}-E{fila})/F{fila})')
        ws.cell(fila, 10, f'=IF(G{fila}="","",(G{fila}-D{fila})*100)')
        ws.cell(fila, 11, "Sí" if mad24 else ("No (aún no han pasado 24 h)" if hay else ""))
        mad72 = hay and f <= ultimo - pd.Timedelta(days=3)
        ws.cell(fila, 12, valor(q["tasa"]))
        ws.cell(fila, 13, valor(q["Rellamadas_esperadas"]))
        ws.cell(fila, 14, valor(rl.loc[f, "evaluadas_72h"]) if mad72 else None)
        ws.cell(fila, 15, valor(rl.loc[f, "rell_72h"]) if mad72 else None)
        ws.cell(fila, 16, f'=IF(OR(O{fila}="",N{fila}=""),"",O{fila}/N{fila})')
        ws.cell(fila, 17, f'=IF(P{fila}="","",(P{fila}-L{fila})*100)')
        ws.cell(fila, 18, f'=IF(N{fila}="","",L{fila}*N{fila})')
        ws.cell(fila, 19, f'=IF(P{fila}="","",ABS(P{fila}-L{fila})/P{fila})')
        ws.cell(fila, 20, "Sí" if mad72 else ("No (aún no han pasado 72 h)" if hay else ""))
    n = len(p24)
    f1 = f0 + n - 1
    pintar(ws, f0, f1, [1], "dd/mm/yyyy")
    pintar(ws, f0, f1, [2], "General")
    pintar(ws, f0, f1, [3, 14], "#,##0", entrada=True)
    pintar(ws, f0, f1, [6, 15], "#,##0", entrada=True)
    pintar(ws, f0, f1, [4, 12, 7, 16, 9, 19], "0.0%")
    pintar(ws, f0, f1, [5, 13, 18], "#,##0")
    pintar(ws, f0, f1, [8], "+#,##0;-#,##0;0")
    pintar(ws, f0, f1, [10, 17], "+0.0;-0.0;0.0")
    pintar(ws, f0, f1, [11, 20], "General")
    for col, a in zip(range(1, 21), [12, 11, 11, 11, 13, 12, 10, 13, 9, 12, 20, 11, 15, 13, 12, 12, 12, 15, 11, 22]):
        ws.column_dimensions[L(col)].width = a
    ws.freeze_panes = "C3"
    ws.cell(f1 + 2, 1, "Rellamadas proyectadas (72 h) están calculadas sobre todas las llamadas; los reales solo cuentan las evaluadas (aprox. 88 %). "
                       "Para comparar con justicia usa la tasa (columnas de tasa) o «Rellamadas esperadas sobre evaluadas».").font = Font(italic=True, color="5B6068")
    return ws, f0, f1


def hoja_ns(wb, pn, ns):
    ws = wb.create_sheet("No_solucion")
    ws.sheet_view.showGridLines = False
    ws.merge_cells("A1:B1")
    grupo(ws, 1, 3, 5, "Proyectado (regresión logística)", NARANJA)
    grupo(ws, 1, 6, 12, "Real (respuestas de la encuesta con answer_2 = 1 o 2)", AZUL)
    cab(ws, 2, ["Fecha", "Día", "Tasa proyectada", "Respuestas esperadas", "No soluciones esperadas", "REAL respuestas", "REAL no soluciones", "Tasa real",
                "Diferencia de tasa (pp)", "Error % de la tasa", "Diferencia de no soluciones", "Error % de no soluciones"], ancho_fila=54)
    f0 = 3
    for i, (_, r) in enumerate(pn.iterrows()):
        fila = f0 + i
        f = pd.Timestamp(r["dia"])
        ws.cell(fila, 1, f.to_pydatetime())
        ws.cell(fila, 2, DIAS[f.dayofweek])
        ws.cell(fila, 3, valor(r["tasa"]))
        ws.cell(fila, 4, valor(r["Respuestas_esperadas"]))
        ws.cell(fila, 5, valor(r["No_solucion_esperadas"]))
        hay = f in ns.index
        ws.cell(fila, 6, valor(ns.loc[f, "respuestas"]) if hay else None)
        ws.cell(fila, 7, valor(ns.loc[f, "no_solucion"]) if hay else None)
        ws.cell(fila, 8, f'=IF(OR(F{fila}="",G{fila}=""),"",G{fila}/F{fila})')
        ws.cell(fila, 9, f'=IF(H{fila}="","",(H{fila}-C{fila})*100)')
        ws.cell(fila, 10, f'=IF(H{fila}="","",ABS(H{fila}-C{fila})/H{fila})')
        ws.cell(fila, 11, f'=IF(G{fila}="","",G{fila}-E{fila})')
        ws.cell(fila, 12, f'=IF(G{fila}="","",ABS(G{fila}-E{fila})/G{fila})')
    n = len(pn)
    f1 = f0 + n - 1
    pintar(ws, f0, f1, [1], "dd/mm/yyyy")
    pintar(ws, f0, f1, [2], "General")
    pintar(ws, f0, f1, [3, 8, 10, 12], "0.0%")
    pintar(ws, f0, f1, [4, 5], "#,##0")
    pintar(ws, f0, f1, [6, 7], "#,##0", entrada=True)
    pintar(ws, f0, f1, [9], "+0.0;-0.0;0.0")
    pintar(ws, f0, f1, [11], "+#,##0;-#,##0;0")
    for col, a in zip(range(1, 13), [12, 11, 12, 13, 14, 13, 14, 10, 13, 12, 14, 14]):
        ws.column_dimensions[L(col)].width = a
    ws.freeze_panes = "C3"
    return ws, f0, f1


def hoja_intervalos(wb, intervalos, iv_real, ultimo_real):
    ws = wb.create_sheet("Intervalos_15min")
    ws.sheet_view.showGridLines = False
    ws.merge_cells("A1:B1")
    grupo(ws, 1, 3, 5, "Proyectado", NARANJA)
    grupo(ws, 1, 6, 11, "Real", AZUL)
    cab(ws, 2, ["Fecha", "Intervalo", "Llamadas", "AHT (s)", "TMO (s)", "REAL llamadas", "REAL AHT (s)", "REAL TMO (s)", "Diferencia de llamadas", "Error abs. llamadas",
                "Banda baja / alta de llamadas"], ancho_fila=42)
    real = iv_real.set_index(["Fecha", "Intervalo"])
    f0 = 3
    for i, (_, r) in enumerate(intervalos.iterrows()):
        fila = f0 + i
        f = pd.Timestamp(r["Fecha"])
        ws.cell(fila, 1, f.to_pydatetime())
        ws.cell(fila, 2, str(r["Intervalo"]))
        ws.cell(fila, 3, valor(r["Llamadas"]))
        ws.cell(fila, 4, valor(r["AHT"]))
        ws.cell(fila, 5, valor(r["TMO"]))
        if f <= ultimo_real:
            k = (f, str(r["Intervalo"]))
            if k in real.index:
                x = real.loc[k]
                ws.cell(fila, 6, float(x["Llamadas"]))
                ws.cell(fila, 7, float(x["Suma_AHT"] / x["Llamadas"]) if x["Llamadas"] else None)
                ws.cell(fila, 8, float(x["Suma_TMO"] / x["Llamadas"]) if x["Llamadas"] else None)
            else:
                ws.cell(fila, 6, 0.0)
        ws.cell(fila, 9, f'=IF(F{fila}="","",F{fila}-C{fila})')
        ws.cell(fila, 10, f'=IF(F{fila}="","",ABS(F{fila}-C{fila}))')
        ws.cell(fila, 11, f"{valor(r['Llamadas_bajo']):.1f} – {valor(r['Llamadas_alto']):.1f}" if valor(r["Llamadas_bajo"]) is not None else "")
    f1 = f0 + len(intervalos) - 1
    pintar(ws, f0, f1, [1], "dd/mm/yyyy")
    pintar(ws, f0, f1, [2], "General")
    pintar(ws, f0, f1, [3], "0.0")
    pintar(ws, f0, f1, [4, 5], "#,##0.0")
    pintar(ws, f0, f1, [6, 7, 8], "#,##0.0", entrada=True)
    pintar(ws, f0, f1, [9], "+0.0;-0.0;0.0")
    pintar(ws, f0, f1, [10], "0.0")
    pintar(ws, f0, f1, [11], "General")
    for col, a in zip(range(1, 12), [12, 10, 11, 10, 10, 13, 12, 12, 13, 13, 18]):
        ws.column_dimensions[L(col)].width = a
    ws.freeze_panes = "C3"
    ws.auto_filter.ref = f"A2:K{f1}"
    return ws, f0, f1


def hoja_resumen(wb, d, rl, ns, iv):
    ws = wb["Resumen"]
    (_, da0, da1), (_, r0, r1), (_, n0, n1), (_, i0, i1) = d, rl, ns, iv
    D, R, N, I = "Diario_llamadas_AHT_TMO", "Rellamada_24h_72h", "No_solucion", "Intervalos_15min"
    ws.cell(1, 1, "Resumen de la comparación (se recalcula al escribir datos reales)").font = Font(bold=True, size=14)
    cab(ws, 3, ["Indicador", "Días / filas con real", "Error medio %", "Sesgo % (real − proy. sobre real)", "% dentro de la banda", "Lectura"], ancho_fila=40)
    filas = []

    def dia(nombre, c0, fmt_dec):
        P, B, A, Rl, Df, Er, Dn = (f"{D}!{L(c0 + j)}${da0}:{L(c0 + j)}${da1}" for j in range(7))
        filas.append([nombre, f"=COUNT({Rl})", f'=IFERROR(AVERAGE({Er}),"")', f'=IFERROR(SUM({Df})/SUM({Rl}),"")',
                      f'=IFERROR(COUNTIF({Dn},"Sí")/COUNT({Rl}),"")', "Error medio de los días con real; sesgo negativo = se proyectó de más"])

    dia("Llamadas por día", 3, 0)
    dia("AHT por día", 10, 1)
    dia("TMO por día", 17, 1)
    for nombre, tasa, real, er in (("Rellamada 24 h (tasa)", "D", "G", "I"), ("Rellamada 72 h (tasa)", "L", "P", "S")):
        Rl, Er = f"{R}!{real}${r0}:{real}${r1}", f"{R}!{er}${r0}:{er}${r1}"
        filas.append([nombre, f"=COUNT({Rl})", f'=IFERROR(AVERAGE({Er}),"")', "", "", "Error medio % de la tasa diaria"])
    Rl, Er = f"{N}!H${n0}:H${n1}", f"{N}!J${n0}:J${n1}"
    filas.append(["No solución (tasa)", f"=COUNT({Rl})", f'=IFERROR(AVERAGE({Er}),"")', "", "", "Error medio % de la tasa diaria"])
    Rl, Er = f"{I}!F${i0}:F${i1}", f"{I}!J${i0}:J${i1}"
    filas.append(["Llamadas por intervalo de 15 min", f"=COUNT({Rl})", f'=IFERROR(SUM({Er})/SUM({Rl}),"")',
                  f'=IFERROR(SUM({I}!I${i0}:I${i1})/SUM({Rl}),"")', "", "Error = suma de |real − proy.| / suma de real (WAPE); sesgo = suma de diferencias / suma de real"])
    for k, f in enumerate(filas):
        for j, x in enumerate(f, start=1):
            c = ws.cell(4 + k, j, x)
            c.border = Border(bottom=FINO)
        ws.cell(4 + k, 3).number_format = "0.0%"
        ws.cell(4 + k, 4).number_format = "+0.0%;-0.0%;0.0%"
        ws.cell(4 + k, 5).number_format = "0%"
    for col, a in zip("ABCDEF", [34, 16, 14, 24, 18, 80]):
        ws.column_dimensions[col].width = a


def hoja_leer(wb, ultimo_real, proy, generado):
    ws = wb.active
    ws.title = "Resumen"
    ws.sheet_view.showGridLines = False


def hoja_instrucciones(wb, ultimo):
    ws = wb.create_sheet("Leer_primero", 0)
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 118
    texto = [
        ("Comparación entre lo proyectado y los datos reales de Atención", True),
        (f"Generado el {time.strftime('%d/%m/%Y %H:%M')}. Último día con datos reales: {ultimo:%d/%m/%Y}. Universo: 8 colas de Atención (ATENFIDE) de Yoigo y MásMóvil, entrantes atendidas.", False),
        ("", False),
        ("Qué hay en cada hoja", True),
        ("• Resumen: errores medios, sesgo y % de días dentro de la banda, con fórmulas.", False),
        ("• Diario_llamadas_AHT_TMO: proyección de la web (Excel del 05/11) y real por día, con banda baja y alta del 90 % aproximadamente.", False),
        ("• Rellamada_24h_72h: tasa y rellamadas proyectadas (gradient boosting) frente a las reales, solo con datos maduros.", False),
        ("• No_solucion: tasa y número de no soluciones proyectados (regresión logística) frente a los reales de la encuesta.", False),
        ("• Intervalos_15min: llamadas, AHT y TMO por intervalo de 15 minutos, proyectado y real.", False),
        ("", False),
        ("Cómo usarlo", True),
        ("• Las celdas amarillas son datos reales (entrada). Si se escribe o pega un valor, la diferencia, el error y «¿dentro de la banda?» se recalculan.", False),
        ("• Los días proyectados sin dato real quedan vacíos hasta que existan; la rellamada solo se rellena cuando el dato está maduro.", False),
        ("• Para traer datos nuevos de BigQuery: python codigo/comparar_reales.py", False),
        ("", False),
        ("Cosas que conviene saber", True),
        ("• Rellamada 24 h: un día solo está maduro cuando han pasado 24 h desde su última llamada (se descarta el último día con datos). 72 h: 3 días.", False),
        ("• Rellamada 72 h: el real cuenta solo las llamadas evaluadas (aprox. 88 % del total) y la proyección se calculó sobre todas. Compara las tasas, o usa la columna «Rellamadas esperadas sobre evaluadas».", False),
        ("• AHT y TMO reales por día = suma de segundos / llamadas del día (misma definición y limpieza que la proyección).", False),
        ("• El último día cargado puede estar incompleto (la carga de BigQuery llega con retraso). Si una cifra baja de golpe, vuelve a descargar más tarde.", False),
        ("• La proyección de llamadas, AHT y TMO se generó el 05/11/2026 con datos hasta el 03/11; llegar a un error bajo en días lejanos no se espera.", False),
        ("• Contiene datos de la empresa: no compartir fuera sin permiso.", False),
    ]
    for i, (t, negrita) in enumerate(texto, start=1):
        c = ws.cell(i, 1, t)
        c.font = Font(bold=negrita, size=14 if i == 1 else (11 if negrita else 10), color=NARANJA if (negrita and i > 1) else OSCURO)
        c.alignment = Alignment(wrap_text=True, vertical="top")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sin-consulta", action="store_true", help="usa los datos reales ya guardados en resultados/comparacion/")
    ap.add_argument("--proyeccion", default=str(EXCEL_PROY), help="Excel de la proyección de llamadas, AHT y TMO a comparar (por defecto, el vigente de App_Data)")
    a = ap.parse_args()
    if not a.sin_consulta or not (CARPETA / "real_15min.pkl").exists():
        descargar()
    iv_real, dia_real, rl, ns = cargar_reales()
    ultimo = dia_real.index.max()
    diario = pd.read_excel(a.proyeccion, "Diario")
    proy = diario[diario["Tipo"] != "Real"].copy()
    proy["Fecha"] = pd.to_datetime(proy["Fecha"])
    intervalos = pd.read_excel(a.proyeccion, "Intervalos")
    p_rell = pd.read_excel(R_REL, "Proyeccion_28_dias")
    p24, p72 = p_rell[p_rell["Objetivo"] == "24h"].reset_index(drop=True), p_rell[p_rell["Objetivo"] == "72h"].reset_index(drop=True)
    pn = pd.read_excel(R_NS, "Proyeccion_28_dias")
    wb = Workbook()
    wb.active.title = "Resumen"
    h_d = hoja_diaria(wb, proy, dia_real)
    h_r = hoja_rell(wb, p24, p72, rl)
    h_n = hoja_ns(wb, pn, ns)
    h_i = hoja_intervalos(wb, intervalos, iv_real, ultimo)
    hoja_resumen(wb, h_d, h_r, h_n, h_i)
    hoja_instrucciones(wb, ultimo)
    wb._sheets = [wb["Leer_primero"], wb["Resumen"], wb["Diario_llamadas_AHT_TMO"], wb["Rellamada_24h_72h"], wb["No_solucion"], wb["Intervalos_15min"]]
    CARPETA.mkdir(parents=True, exist_ok=True)
    wb.save(SALIDA)
    print(f"Excel: {SALIDA}  (reales hasta {ultimo:%d/%m/%Y})")


if __name__ == "__main__":
    main()
