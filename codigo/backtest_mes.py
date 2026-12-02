"""
Prueba de la proyección de llamadas, AHT y TMO con un mes ya cargado por completo: se entrena SOLO con lo anterior al mes, se proyecta el
mes entero (por intervalo de 15 minutos) con los tres modelos de la proyección y se compara con lo que pasó de verdad.

Hace exactamente lo que hace Herramientas/proyecciones/proyectar_atencion.py (mismas variables, mismos modelos, misma limpieza de huecos,
mismo backtest de 4 semanas para elegir el modelo y para las bandas p10-p90), pero con el corte en el último día antes del mes.

Uso (desde C:\\Prediccion):
    python codigo/backtest_mes.py                    octubre de 2026
    python codigo/backtest_mes.py --mes 2026-09      otro mes completo
Salida: resultados/comparacion/backtest_<mes>.xlsx, backtest_<mes>.pkl y visual_backtest_<mes>.html
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "codigo"))
sys.path.insert(0, str(RAIZ / "Herramientas" / "proyecciones"))
import limpieza  # noqa: E402
import proyectar_atencion as pa  # noqa: E402
from modelos_extra import ajustar_extra  # noqa: E402

CARPETA = RAIZ / "resultados" / "comparacion"
REALES = CARPETA / "real_15min.pkl"
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
OBJETIVOS = ["Llamadas", "AHT", "TMO"]
MODELOS_TODOS = pa.MODELOS + ["xgboost", "red neuronal"]  # los tres de la proyección y XGBoost y la red neuronal (MLP)
VENTANAS = [90, 30]  # días de historia: "3 meses" y "último mes" (además de todo el historial)
NOMBRES = {**pa.NOMBRE_MODELO, "xgboost": "XGBoost", "red neuronal": "Red neuronal (MLP)"}


def ajustar_modelo(nombre, objetivo, entreno, var):
    return ajustar_extra(nombre, objetivo, entreno, var) if nombre in ("xgboost", "red neuronal") else pa.ajustar(nombre, objetivo, entreno, var)


def cargar():
    df = pd.read_pickle(REALES)
    df["Fecha"] = pd.to_datetime(df["Fecha"]).dt.normalize()
    for c in ("Llamadas", "Suma_AHT", "Suma_TMO"):
        df[c] = pd.to_numeric(df[c])
    return df


def proyectar_mes(df, mes):
    """Devuelve (por intervalo del mes con real y proyecciones, métricas del backtest previo, modelo elegido)."""
    ini = pd.Timestamp(mes + "-01")
    fin = ini + pd.offsets.MonthEnd(0)
    corte_mes = ini - pd.Timedelta(days=1)
    df = df[df["Fecha"] <= fin].copy()
    df, pi_todo = pa.preparar(df)
    ult = pi_todo["Fecha"].max()
    if ult < fin:
        raise SystemExit(f"El mes {mes} no está completo: los datos llegan hasta el {ult:%d/%m/%Y}.")
    fest = pa.festivos(range(pi_todo["Fecha"].min().year, fin.year + 1))

    # lo que habría visto el script el día del corte
    pi = pi_todo[pi_todo["Fecha"] <= corte_mes]
    hasta = pi["Fecha"].max()
    rec = pi[pi["Fecha"] > hasta - pd.Timedelta(weeks=8)]
    vol = rec.groupby("Intervalo")["Llamadas"].sum()
    intervalos = sorted(vol[vol >= pa.MINIMO_LLAMADAS_INTERVALO].index)
    dias = pd.date_range(pi["Fecha"].min(), hasta, freq="D")
    completa = pa.malla(dias, intervalos).merge(pi, on=["Fecha", "Intervalo"], how="left")
    if pa.CSV_EVIDENCIA.exists():
        evidencia = pd.read_csv(pa.CSV_EVIDENCIA, encoding="utf-8")
        evidencia = evidencia[pd.to_datetime(evidencia["Fecha"]) <= hasta]
        completa, huecos = limpieza.imputar_huecos_llamadas(completa, evidencia)
        print(f"Huecos imputados antes del corte: {huecos['con_evidencia']} (a 0: {huecos['a_cero']}).")
    completa[["Llamadas", "Suma_AHT", "Suma_TMO"]] = completa[["Llamadas", "Suma_AHT", "Suma_TMO"]].fillna(0)
    con = completa["Llamadas"] > 0
    completa.loc[con, "AHT"] = completa["Suma_AHT"] / completa["Llamadas"]
    completa.loc[con, "TMO"] = completa["Suma_TMO"] / completa["Llamadas"]
    completa[["AHT", "TMO"]] = completa[["AHT", "TMO"]].fillna(0)

    def var_de(_):
        return pa.Variables(intervalos, completa["Fecha"].min(), fest)

    # elección del modelo y bandas, como el script: 4 últimas semanas antes del corte
    metricas, prueba, preds = pa.backtest(completa, var_de, hasta - pd.Timedelta(weeks=pa.SEMANAS_BACKTEST))
    elegido = pa.elegir(metricas, por_error=True)  # lo que habría elegido la regla antigua (por el error de las 4 últimas semanas)
    bandas = pa.bandas(prueba, preds, elegido)

    var = var_de(completa)
    fut = pa.malla(pd.date_range(ini, fin, freq="D"), intervalos)
    for objetivo in OBJETIVOS:
        for nombre in MODELOS_TODOS:
            fut[f"{objetivo}|{nombre}"] = ajustar_modelo(nombre, objetivo, completa, var)(fut["Fecha"], fut["Intervalo"])
        por_hora, _ = bandas[objetivo]
        hora = fut["Intervalo"].str[:2]
        base = fut[f"{objetivo}|{elegido[objetivo]}"]
        fut[f"{objetivo}|bajo"] = base * hora.map(por_hora[0.1]).fillna(por_hora[0.1].median()).to_numpy()
        fut[f"{objetivo}|alto"] = base * hora.map(por_hora[0.9]).fillna(por_hora[0.9].median()).to_numpy()
    # las mismas proyecciones entrenando solo con los últimos 90 días ("3 meses") o los últimos 30 ("último mes"); la media estacional no cambia (ya usa 4 semanas)
    for v in VENTANAS:
        ent = completa[completa["Fecha"] > hasta - pd.Timedelta(days=v)]
        var_v = pa.Variables(intervalos, ent["Fecha"].min(), fest)
        for objetivo in OBJETIVOS:
            for nombre in MODELOS_TODOS:
                fut[f"{objetivo}|{nombre}|{v}"] = (fut[f"{objetivo}|{nombre}"] if nombre == "media estacional"
                                                   else ajustar_modelo(nombre, objetivo, ent, var_v)(fut["Fecha"], fut["Intervalo"]))
        print(f"  ventana de {v} días lista", flush=True)
    # lo real del mes (los intervalos sin llamadas cuentan como 0 llamadas)
    real = pi_todo[(pi_todo["Fecha"] >= ini) & (pi_todo["Fecha"] <= fin)][["Fecha", "Intervalo", "Llamadas", "Suma_AHT", "Suma_TMO"]]
    fut = fut.merge(real.rename(columns={"Llamadas": "R_Llamadas", "Suma_AHT": "R_sa", "Suma_TMO": "R_st"}), on=["Fecha", "Intervalo"], how="left")
    fut["R_Llamadas"] = fut["R_Llamadas"].fillna(0)
    fut["R_AHT"] = fut["R_sa"] / fut["R_Llamadas"].where(fut["R_Llamadas"] > 0)
    fut["R_TMO"] = fut["R_st"] / fut["R_Llamadas"].where(fut["R_Llamadas"] > 0)
    fut["Fecha"] = pd.to_datetime(fut["Fecha"])
    return fut, metricas, elegido, intervalos, fest, hasta


def metricas_mes(fut, elegido):
    """Error por intervalo, por día, sesgo y error por semana del mes, para cada modelo e indicador."""
    filas, semanal = [], []
    sem = ((fut["Fecha"].dt.day - 1) // 7 + 1)
    for objetivo in OBJETIVOS:
        r = fut["R_" + objetivo]
        w = fut["R_Llamadas"]
        for nombre in MODELOS_TODOS:
            p = fut[f"{objetivo}|{nombre}"]
            ok = r.notna() if objetivo != "Llamadas" else r.notna()
            peso = w if objetivo != "Llamadas" else pd.Series(1.0, index=fut.index)
            err_i = ((p - r).abs() * peso)[ok].sum() / (r * peso)[ok].sum()
            sesgo = ((p - r) * peso)[ok].sum() / (r * peso)[ok].sum()
            d = fut.assign(p=p * (w if objetivo != "Llamadas" else 1), r=r.fillna(0) * (w if objetivo != "Llamadas" else 1)).groupby("Fecha")[["p", "r"]].sum()
            err_d = ((d["p"] - d["r"]).abs() / d["r"]).mean()
            filas.append({"Indicador": objetivo, "Modelo": NOMBRES[nombre], "Elegido por el script": "sí" if elegido[objetivo] == nombre else "",
                          "Error por intervalo %": 100 * err_i, "Error diario medio %": 100 * err_d, "Sesgo % (proy. − real)": 100 * sesgo})
            for s in sorted(sem.unique()):
                m = (sem == s) & ok
                semanal.append({"Indicador": objetivo, "Modelo": NOMBRES[nombre], "Semana del mes": int(s),
                                "Días": int(fut.loc[sem == s, "Fecha"].nunique()),
                                "Error por intervalo %": 100 * ((p - r).abs() * peso)[m].sum() / (r * peso)[m].sum()})
    return pd.DataFrame(filas), pd.DataFrame(semanal)


def diario(fut, elegido, fest):
    filas = []
    for f, g in fut.groupby("Fecha"):
        fila = {"Fecha": f, "Día": DIAS[f.dayofweek], "Festivo": "sí" if f.date() in fest else ""}
        for objetivo in OBJETIVOS:
            w = g["R_Llamadas"] if objetivo != "Llamadas" else 1.0
            def agg(col):
                x = g[col]
                return x.sum() if objetivo == "Llamadas" else (x.fillna(0) * g["R_Llamadas"]).sum() / g["R_Llamadas"].sum()
            fila[f"{objetivo} real"] = agg("R_" + objetivo)
            for nombre in MODELOS_TODOS:
                fila[f"{objetivo} {NOMBRES[nombre]}"] = agg(f"{objetivo}|{nombre}") if objetivo == "Llamadas" else (
                    (g[f"{objetivo}|{nombre}"] * g[f"{objetivo}|{nombre}".replace(objetivo, "Llamadas")]).sum() / g[f"{objetivo}|{nombre}".replace(objetivo, "Llamadas")].sum())
        filas.append(fila)
    return pd.DataFrame(filas)


def escribir_excel(ruta, mes, hasta, fut, res, res_sin, semanal, dia, bt, elegido, festivos_mes):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter as L
    fino = Side(style="thin", color="D8D6CE")
    wb = Workbook()

    def cab(ws, fila, textos):
        for j, t in enumerate(textos, start=1):
            c = ws.cell(fila, j, t)
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1C1D20")
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    def tabla(ws, fila, df, fmt=None):
        cab(ws, fila, list(df.columns))
        for i, (_, r) in enumerate(df.iterrows(), start=1):
            for j, (col, v) in enumerate(r.items(), start=1):
                c = ws.cell(fila + i, j, None if (isinstance(v, float) and np.isnan(v)) else (v.to_pydatetime() if isinstance(v, pd.Timestamp) else v))
                c.border = Border(bottom=fino)
                if isinstance(v, (float, np.floating)):
                    c.number_format = "0.00"
        return fila + len(df) + 1

    ws = wb.active
    ws.title = "Resumen"
    ws.sheet_view.showGridLines = False
    ws["A1"] = f"Prueba de la proyección con {mes}: entrenar solo con lo anterior y comparar con lo real"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = (f"Entrenado con datos hasta el {hasta:%d/%m/%Y}. Proyectado el mes entero (hasta 31 días por delante) por intervalo de 15 minutos con los tres modelos de la "
                "proyección. Error = suma de |proyectado − real| / suma de real (AHT y TMO ponderados por llamadas reales). Sesgo positivo = se proyectó de más.")
    ws["A2"].alignment = Alignment(wrap_text=True, vertical="top")
    ws.merge_cells("A2:G2")
    ws.row_dimensions[2].height = 48
    ws["A4"] = "Modelo que habría elegido el script ese día (backtest de las 4 últimas semanas antes del corte)"
    ws["A4"].font = Font(bold=True, color="EB6834")
    fila = tabla(ws, 5, pd.DataFrame([{"Indicador": k, "Modelo elegido": NOMBRES[v]} for k, v in elegido.items()]))
    ws.cell(fila + 1, 1, "Error en el mes completo").font = Font(bold=True, color="EB6834")
    fila = tabla(ws, fila + 2, res)
    ws.cell(fila + 1, 1, f"Error en el mes sin los festivos ({', '.join(f'{d:%d/%m}' for d in festivos_mes) or 'ninguno'})").font = Font(bold=True, color="EB6834")
    fila = tabla(ws, fila + 2, res_sin)
    ws.cell(fila + 1, 1, "Error por intervalo según la semana del mes (cuanto más lejos del corte, más difícil)").font = Font(bold=True, color="EB6834")
    pv = semanal.pivot_table(index=["Indicador", "Modelo"], columns="Semana del mes", values="Error por intervalo %").reset_index()
    pv.columns = [f"Semana {c}" if isinstance(c, (int, np.integer)) else c for c in pv.columns]
    fila = tabla(ws, fila + 2, pv)
    ws.cell(fila + 1, 1, "Backtest previo al corte: lo que el script veía para elegir modelo (últimas 4 semanas de septiembre)").font = Font(bold=True, color="EB6834")
    tabla(ws, fila + 2, bt)
    for col, a in zip("ABCDEFG", [34, 30, 20, 20, 20, 22, 14]):
        ws.column_dimensions[col].width = a

    ws = wb.create_sheet("Diario")
    ws.sheet_view.showGridLines = False
    nombres = [NOMBRES[m] for m in MODELOS_TODOS]
    cols = ["Fecha", "Día", "Festivo"]
    for o in OBJETIVOS:
        cols += [f"{o} real"] + [f"{o} {n}" for n in nombres] + [f"{o} error {n} %" for n in nombres]
    cab(ws, 1, cols)
    ws.row_dimensions[1].height = 54
    for i, (_, r) in enumerate(dia.iterrows(), start=2):
        ws.cell(i, 1, r["Fecha"].to_pydatetime()).number_format = "dd/mm/yyyy"
        ws.cell(i, 2, r["Día"])
        ws.cell(i, 3, r["Festivo"])
        j = 4
        for o in OBJETIVOS:
            ws.cell(i, j, float(r[f"{o} real"])).number_format = "#,##0.0"
            for k, n in enumerate(nombres):
                ws.cell(i, j + 1 + k, float(r[f"{o} {n}"])).number_format = "#,##0.0"
                ws.cell(i, j + 1 + len(nombres) + k, f"=({L(j + 1 + k)}{i}-{L(j)}{i})/{L(j)}{i}").number_format = "+0.0%;-0.0%;0.0%"
            j += 1 + 2 * len(nombres)
    for j in range(1, len(cols) + 1):
        ws.column_dimensions[L(j)].width = 13
    ws.freeze_panes = "D2"

    ws = wb.create_sheet("Intervalos")
    ws.sheet_view.showGridLines = False
    cab(ws, 1, ["Fecha", "Intervalo", "Llamadas real"] + [f"Llamadas {n}" for n in nombres] + ["Llamadas banda baja (elegido)", "Llamadas banda alta (elegido)",
        "AHT real"] + [f"AHT {n}" for n in nombres] + ["AHT banda baja (elegido)", "AHT banda alta (elegido)", "TMO real"] + [f"TMO {n}" for n in nombres])
    ws.row_dimensions[1].height = 54
    for i, (_, r) in enumerate(fut.iterrows(), start=2):
        vals = [r["Fecha"].to_pydatetime(), r["Intervalo"], r["R_Llamadas"]] + [r[f"Llamadas|{m}"] for m in MODELOS_TODOS] + [r["Llamadas|bajo"], r["Llamadas|alto"],
                r["R_AHT"]] + [r[f"AHT|{m}"] for m in MODELOS_TODOS] + [r["AHT|bajo"], r["AHT|alto"], r["R_TMO"]] + [r[f"TMO|{m}"] for m in MODELOS_TODOS]
        for j, v in enumerate(vals, start=1):
            if isinstance(v, (float, np.floating)):
                v = None if np.isnan(v) else float(v)
            c = ws.cell(i, j, v)
            if j == 1:
                c.number_format = "dd/mm/yyyy"
            elif j > 2:
                c.number_format = "#,##0.0"
    ncol = 3 + len(nombres) + 2 + 1 + len(nombres) + 2 + 1 + len(nombres)
    for j in range(1, ncol + 1):
        ws.column_dimensions[L(j)].width = 14
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = f"A1:{L(ncol)}{len(fut) + 1}"
    wb.save(ruta)


def datos_visual(fut, elegido, intervalos, fest, mes, hasta):
    """Los mismos datos en el formato de la visual: real y tres modelos, con la banda del modelo elegido en cada indicador."""
    from visual_comparacion import COLUMNAS_BASICAS, COLUMNAS_COMPLETAS, CHIPS_BASICOS, CHIPS_COMPLETOS, DIAS as DS, bandas_diarias, historico_real, redondear
    calidad_hay = "R_r24" in fut.columns
    series = [("media", "media estacional", "Media estacional (4 semanas)", "Media 4 semanas", "gris"), ("lineal", "lineal", "Regresión lineal (Ridge)", "Ridge", "azul"),
              ("gradient boosting", "gb", "Gradient boosting", "Gradient boosting", "naranja")]
    modelo_de = {"media estacional": "media estacional", "lineal": "lineal", "gradient boosting": "gradient boosting"}
    ids = IDS
    mapa = {"ll": "Llamadas", "aht": "AHT", "tmo": "TMO"}
    dias = []
    for f, g in fut.groupby("Fecha"):
        g = g.set_index("Intervalo").reindex(intervalos)
        d = {"f": f.strftime("%Y-%m-%d"), "dow": DS[f.dayofweek], "festivo": f.date() in fest,
             "real": {"ll": [redondear(x, 0) for x in g["R_Llamadas"]], "aht": [redondear(x, 1) for x in g["R_AHT"]], "tmo": [redondear(x, 1) for x in g["R_TMO"]],
                      "ultimo": intervalos[-1], "completo": True}}
        calidad = "R_r24" in g.columns
        if calidad:
            for k in ("r24", "ev72", "r72", "resp", "ns"):
                d["real"][k] = [redondear(x, 0) for x in g["R_" + k]]
        for nombre in MODELOS_TODOS:
            s = {m: [redondear(x, 2 if m == "ll" else 1) for x in g[f"{o}|{nombre}"]] for m, o in mapa.items()}
            if calidad:
                for k in ("r24", "ev72", "r72", "resp", "ns"):
                    s[k] = [redondear(x, 2) for x in g[f"{k}_{ids[nombre]}"]]
            for m, o in mapa.items():
                if elegido[o] == nombre:
                    s[m + "_lo"] = [redondear(x, 2 if m == "ll" else 1) for x in g[f"{o}|bajo"]]
                    s[m + "_hi"] = [redondear(x, 2 if m == "ll" else 1) for x in g[f"{o}|alto"]]
            d[ids[nombre]] = s
        dias.append(d)
    ser = [{"k": "me", "nombre": "Media estacional (4 semanas)", "corto": "Media 4 sem.", "color": "gris"},
           {"k": "ri", "nombre": "Regresión lineal (Ridge)", "corto": "Ridge", "color": "azul"},
           {"k": "gb", "nombre": "Gradient boosting", "corto": "Gradient boosting", "color": "naranja"},
           {"k": "xg", "nombre": "XGBoost", "corto": "XGBoost", "color": "rosa"},
           {"k": "ml", "nombre": "Red neuronal (MLP)", "corto": "MLP", "color": "lila"}]
    el = ", ".join(f"{o}: {NOMBRES[v]}" for o, v in elegido.items())
    ranking = ranking_modelos()
    return {"titulo": f"Prueba con {mes}: proyección entrenada hasta el {hasta:%d/%m/%Y} frente a lo real",
            "subtitulo": f"Cinco modelos entrenados solo con datos anteriores al mes · banda p10–p90 del modelo que el script habría elegido ({el})",
            "intervalos": intervalos, "dias": dias, "ultimo_real": dias[-1]["f"], "series": ser, "serie_defecto": "ri",
            "columnas": COLUMNAS_COMPLETAS if calidad_hay else COLUMNAS_BASICAS, "chips": CHIPS_COMPLETOS if calidad_hay else CHIPS_BASICOS,
            "historico": historico_real(dias[0]["f"]), "banda": bandas_diarias(),
            "aviso": "Es la proyección a hasta 31 días vista desde un único corte; en producción se proyectan 14 días y se reentrena cada día, así que esto es más duro."}


IDS = {"media estacional": "me", "lineal": "ri", "gradient boosting": "gb", "xgboost": "xg", "red neuronal": "ml"}


def ranking_modelos():
    """Cuál es el mejor modelo en cada indicador con 28 orígenes semanales (comparar_modelos.py --analizar). None si no se ha ejecutado."""
    ruta = CARPETA / "modelos_resultado.xlsx"
    if not ruta.exists():
        return None
    t = pd.read_excel(ruta)
    base = "Regresión lineal / logística"
    filas = []
    for ind, g in t.groupby("Indicador", sort=False):
        g = g.reset_index(drop=True)
        mejor = g.loc[g["Error %"].idxmin()]
        if mejor["Modelo"] == base:
            peores = g[g["Modelo"] != base]
            lectura = ("La regresión es el mejor de forma significativa" if (peores["IC95 inf"] > 0).all() else
                       "La regresión tiene el menor error, pero sin diferencia significativa con " + ", ".join(peores[peores["IC95 inf"] <= 0]["Modelo"]))
        else:
            lectura = (f"{mejor['Modelo']} es el mejor de forma significativa frente a la regresión" if mejor["IC95 sup"] < 0 else
                       f"{mejor['Modelo']} tiene el menor error, pero sin diferencia significativa con la regresión")
        filas.append({"indicador": ind, "mejor": mejor["Modelo"], "lectura": lectura,
                      "modelos": [{"nombre": r["Modelo"], "error": float(r["Error %"]), "delta": float(r["Δ frente a la regresión (pp)"]), "lo": float(r["IC95 inf"]),
                                   "hi": float(r["IC95 sup"]), "ganados": int(r["Orígenes ganados"])} for _, r in g.iterrows()]})
    return filas


def añadir_calidad(fut, fest, corte):
    """Añade a la proyección por intervalo la rellamada a 24 h y 72 h y la no solución (reales y de cada modelo). Si no hay datos descargados, no añade nada."""
    import kpis_calidad as kc
    if not kc.PKL.exists():
        print("Aviso: sin resultados/comparacion/real_calidad_15min.pkl (python codigo/kpis_calidad.py): la visual saldrá sin rellamada ni no solución.")
        return fut, None
    cal = kc.cargar()
    tasas = None
    for v in [None] + VENTANAS:
        base = fut[["Fecha", "Intervalo"]].copy()
        for nombre, k in IDS.items():
            base["ll_" + k] = fut[f"Llamadas|{nombre}" + (f"|{v}" if v and f"Llamadas|{nombre}|{v}" in fut.columns else "")].to_numpy()
        out, t = kc.proyectar(cal, fest, corte, base, list(IDS.values()), ventana=v)
        tasas = tasas or t
        for col in out.columns:
            if col not in ("Fecha", "Intervalo") and not col.startswith("ll_"):
                fut[col + (str(v) if v else "")] = out[col].to_numpy()
    real = cal.set_index(["Fecha", "Intervalo"])
    claves = list(zip(fut["Fecha"], fut["Intervalo"]))
    for k in ("r24", "ev72", "r72", "resp", "ns"):
        fut["R_" + k] = [float(real[k].get(c, 0.0)) for c in claves]
    return fut, tasas


def calidad_diaria(fut):
    """Real y proyectado por día de rellamada a 24 h, 72 h y no solución (cuentas y tasas)."""
    if "R_r24" not in fut.columns:
        return None
    g = fut.groupby("Fecha")
    filas = []
    for f, x in g:
        fila = {"Fecha": f, "Día": DIAS[f.dayofweek]}
        for nombre_kpi, kpi, base_real, base_pred in (("Rellamada 24 h", "r24", "R_Llamadas", lambda m: f"Llamadas|{[n for n, k in IDS.items() if k == m][0]}"),
                                                        ("Rellamada 72 h", "r72", "R_ev72", lambda m: f"ev72_{m}"), ("No solución", "ns", "R_resp", lambda m: f"resp_{m}")):
            real, den = x["R_" + kpi].sum(), x[base_real].sum()
            fila[f"{nombre_kpi} real"], fila[f"{nombre_kpi} tasa real %"] = real, 100 * real / den if den else np.nan
            for nombre, m in IDS.items():
                p, dp = x[f"{kpi}_{m}"].sum(), x[base_pred(m)].sum()
                fila[f"{nombre_kpi} {NOMBRES[nombre]}"] = p
                fila[f"{nombre_kpi} tasa {NOMBRES[nombre]} %"] = 100 * p / dp if dp else np.nan
        filas.append(fila)
    return pd.DataFrame(filas)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mes", default="2026-10")
    a = ap.parse_args()
    df = cargar()
    fut, bt, elegido, intervalos, fest, hasta = proyectar_mes(df, a.mes)
    fut, tasas_cal = añadir_calidad(fut, fest, hasta)
    res, semanal = metricas_mes(fut, elegido)
    festivos_mes = sorted({f for f in fut["Fecha"].unique() if pd.Timestamp(f).date() in fest})
    res_sin, _ = metricas_mes(fut[~fut["Fecha"].isin(festivos_mes)], elegido)
    dia = diario(fut, elegido, fest)
    print(f"Entrenado con datos hasta el {hasta:%d/%m/%Y}; proyectado {a.mes}.")
    print("Elegidos por el backtest previo:", {k: NOMBRES[v] for k, v in elegido.items()})
    print(res.round(2).to_string(index=False))
    print("Sin festivos:"); print(res_sin.round(2).to_string(index=False))
    pd.to_pickle({"fut": fut, "res": res, "res_sin": res_sin, "semanal": semanal, "dia": dia, "elegido": elegido, "intervalos": intervalos, "bt": bt, "hasta": hasta,
                  "mes": a.mes}, CARPETA / f"backtest_{a.mes}.pkl")
    escribir_excel(CARPETA / f"backtest_{a.mes}.xlsx", a.mes, hasta, fut, res, res_sin, semanal, dia, bt, elegido, [pd.Timestamp(f) for f in festivos_mes])
    cd = calidad_diaria(fut)
    if cd is not None:
        with pd.ExcelWriter(CARPETA / f"backtest_{a.mes}.xlsx", mode="a", engine="openpyxl") as w:
            cd.round(2).to_excel(w, sheet_name="Calidad_diaria", index=False)
            for col in w.book["Calidad_diaria"].columns:
                w.book["Calidad_diaria"].column_dimensions[col[0].column_letter].width = 16
    from visual_comparar import construir, datos_comparar
    html = construir(datos_comparar(fut, fest, intervalos, a.mes, hasta), CARPETA / f"visual_backtest_{a.mes}.html")
    print(f"Excel: {CARPETA / f'backtest_{a.mes}.xlsx'}\nVisual: {html}")


if __name__ == "__main__":
    main()
