"""
Visual de lo REAL frente a lo que se predijo en un mes ya cerrado (octubre): un HTML que se abre en el navegador, con:
  1. una gráfica como la del portal: los 60 días reales anteriores, el mes proyectado (discontinua, con su banda) y lo que pasó de verdad, con las llamadas de fondo;
  2. cómo se eligió cada modelo (28 semanas de prueba) y cómo se calcula cada indicador y cada modelo, explicado para cualquier persona;
  3. una tabla con el resultado de cada modelo en el mes;
  4. el detalle cada 15 minutos de un día (plegado).

Lo genera backtest_mes.py (python codigo/backtest_mes.py).
"""
import json
import sys
from pathlib import Path

import holidays
import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "codigo"))
from visual_comparacion import COLUMNAS_COMPLETAS, DIAS, bandas_diarias, historico_real, redondear  # noqa: E402

CARPETA = RAIZ / "resultados" / "comparacion"
MODELOS = [("me", "Media de 4 semanas", "gris", "media estacional"), ("ri", "Regresión lineal", "azul", "lineal"), ("gb", "Gradient boosting", "naranja", "gradient boosting"),
           ("xg", "XGBoost", "rosa", "xgboost"), ("ml", "Red neuronal (MLP)", "lila", "red neuronal")]
VENTANAS = [("", "Todo el historial"), ("90", "Últimos 3 meses"), ("30", "Último mes")]
CHIPS = [{"id": "ll", "nombre": "Llamadas", "dia": "ll", "int": "ll", "cols": ["ll"]}, {"id": "aht", "nombre": "AHT", "dia": "aht", "int": "aht", "cols": ["aht"]},
         {"id": "tmo", "nombre": "TMO", "dia": "tmo", "int": "tmo", "cols": ["tmo"]},
         {"id": "r24", "nombre": "Rellamada 24 h", "dia": "t24", "int": "r24", "cols": ["r24", "t24"]}, {"id": "r72", "nombre": "Rellamada 72 h", "dia": "t72", "int": "r72", "cols": ["r72", "t72"]},
         {"id": "ns", "nombre": "No solución", "dia": "tns", "int": "ns", "cols": ["ns", "tns"]}]
KPIS = [("Llamadas", "ll"), ("AHT", "aht"), ("TMO", "tmo"), ("Rellamada 24 h", "r24"), ("Rellamada 72 h", "r72"), ("No solución", "ns")]
NOMBRE_MODELO = {k: n for k, n, _, _ in MODELOS}
CLAVE_PKL = {k: m for k, _, _, m in MODELOS}


def datos_dias(fut, fest, intervalos, etiquetas=None):
    """etiquetas: {fecha: nombre del día especial}. Si fut no trae lo real (R_Llamadas), 'real' va a null (proyección de un mes que aún no ha ocurrido)."""
    dias = []
    hay_real = "R_Llamadas" in fut.columns
    for f, g in fut.groupby("Fecha"):
        g = g.set_index("Intervalo").reindex(intervalos)
        d = {"f": f.strftime("%Y-%m-%d"), "dow": DIAS[f.dayofweek], "festivo": f.date() in fest, "etiqueta": (etiquetas or {}).get(f, ""),
             "real": {"ll": [redondear(x, 0) for x in g["R_Llamadas"]], "aht": [redondear(x, 1) for x in g["R_AHT"]], "tmo": [redondear(x, 1) for x in g["R_TMO"]],
                      **{k: [redondear(x, 0) for x in g["R_" + k]] for k in ("r24", "ev72", "r72", "resp", "ns")}} if hay_real else None}
        for k, _, _, nombre in MODELOS:
            for v, _ in VENTANAS:
                if k == "me" and v:
                    continue
                suf = f"|{v}" if (v and k != "me") else ""
                s = {"ll": [redondear(x, 2) for x in g[f"Llamadas|{nombre}{suf}"]], "aht": [redondear(x, 1) for x in g[f"AHT|{nombre}{suf}"]], "tmo": [redondear(x, 1) for x in g[f"TMO|{nombre}{suf}"]]}
                for kk in ("r24", "ev72", "r72", "resp", "ns"):
                    s[kk] = [redondear(x, 2) for x in g[f"{kk}_{k}{v}"]]
                d[k + v] = s
        dias.append(d)
    return dias


def tabla_eleccion():
    """Cómo se eligió cada modelo: 28 semanas de prueba (modelos_errores.pkl y modelos_resultado.xlsx de comparar_modelos.py). [] si no se han calculado."""
    ruta_e, ruta_r = CARPETA / "modelos_errores.pkl", CARPETA / "modelos_resultado.xlsx"
    if not (ruta_e.exists() and ruta_r.exists()):
        return []
    h = pd.read_pickle(ruta_e)
    res = pd.read_excel(ruta_r)
    nombre_res = {"media estacional": "Media 4 semanas", "lineal": "Regresión lineal / logística", "gradient boosting": "Gradient boosting", "xgboost": "XGBoost", "red neuronal": "Red neuronal (MLP)"}
    filas = []
    for kpi, _ in KPIS:
        x = h[h["kpi"] == kpi]
        tasa = kpi in ("Rellamada 24 h", "Rellamada 72 h", "No solución")
        bloque = []
        for k, nombre, _, clave in MODELOS:
            g = x[x["modelo"] == clave]
            ok = g[g["r"] > 0]
            r = res[(res["Indicador"] == kpi) & (res["Modelo"] == nombre_res[clave])].iloc[0]
            bloque.append({"k": k, "modelo": nombre, "err_int": None if tasa else float(100 * g["num"].sum() / g["den"].sum()),
                           "err_dia": float(100 * ((ok["p"] - ok["r"]).abs() / ok["r"]).mean()), "criterio": float(100 * g["num"].sum() / g["den"].sum()),
                           "delta": float(r["Δ frente a la regresión (pp)"]), "lo": float(r["IC95 inf"]), "hi": float(r["IC95 sup"]), "ganados": int(r["Orígenes ganados"])})
        mejor = min(bloque, key=lambda b: b["criterio"])
        for b in bloque:
            b["elegido"] = b["k"] == mejor["k"]
        if mejor["k"] == "ri":
            otros = [b for b in bloque if b["k"] != "ri"]
            lectura = "La regresión es la mejor de forma clara" if all(b["lo"] > 0 for b in otros) else "La regresión tiene el menor error, pero hay empate técnico con " + ", ".join(b["modelo"] for b in otros if b["lo"] <= 0)
        else:
            lectura = (f"{mejor['modelo']} es el mejor de forma clara" if mejor["hi"] < 0 else f"{mejor['modelo']} tiene el menor error, pero sin diferencia clara con la regresión (empate técnico)")
        for b in bloque:
            b["lectura"] = lectura
            filas.append({"kpi": kpi, **b})
    return filas


def tabla_resultados(fut):
    """Resultado de cada modelo en el mes: error por tramo de 15 minutos, error por día y sesgo con todo el historial, y error por día con 3 meses y con el último mes."""
    def sufijo(k, v):
        return f"|{v}" if (v and k != "me") else ""

    def dia_vals(g, kpi, nombre, k, v):
        suf = sufijo(k, v)
        if kpi == "ll":
            return g[f"Llamadas|{nombre}{suf}"].sum(), g["R_Llamadas"].sum()
        if kpi in ("aht", "tmo"):
            w = g[f"Llamadas|{nombre}{suf}"]
            return (g[f"{kpi.upper()}|{nombre}{suf}"] * w).sum() / w.sum(), (g["R_" + kpi.upper()].fillna(0) * g["R_Llamadas"]).sum() / g["R_Llamadas"].sum()
        den_p = {"r24": g[f"Llamadas|{nombre}{suf}"], "r72": g[f"ev72_{k}{v}"], "ns": g[f"resp_{k}{v}"]}[kpi].sum()
        den_r = {"r24": "R_Llamadas", "r72": "R_ev72", "ns": "R_resp"}[kpi]
        return g[f"{kpi}_{k}{v}"].sum() / den_p, g["R_" + kpi].sum() / g[den_r].sum()

    filas = []
    for etiqueta, kpi in KPIS:
        for k, nombre_m, _, nombre in MODELOS:
            fila = {"kpi": etiqueta, "k": k, "modelo": nombre_m}
            for v in ("", "90", "30"):
                if k == "me" and v:
                    fila["dia" + (v or "")] = fila["dia"]
                    continue
                e, p_, r_ = [], [], []
                for f, g in fut.groupby("Fecha"):
                    p, r = dia_vals(g, kpi, nombre, k, v)
                    e.append(abs(p - r) / r if r else np.nan); p_.append(p); r_.append(r)
                fila["dia" + (v or "")] = float(100 * np.nanmean(e))
                if v == "":
                    tasa = kpi in ("r24", "r72", "ns")
                    fila["sesgo"] = float(100 * (np.mean(p_) - np.mean(r_))) if tasa else float(100 * (np.sum(p_) - np.sum(r_)) / np.sum(r_))
                    fila["sesgo_pp"] = tasa
                    # error por tramo de 15 minutos
                    if kpi == "ll":
                        p, r, w = fut[f"Llamadas|{nombre}"], fut["R_Llamadas"], 1.0
                    elif kpi in ("aht", "tmo"):
                        p, r, w = fut[f"{kpi.upper()}|{nombre}"], fut["R_" + kpi.upper()], fut["R_Llamadas"]
                    else:
                        p, r, w = fut[f"{kpi}_{k}"], fut["R_" + kpi], 1.0
                    ok = r.notna()
                    fila["inter"] = float(100 * ((p - r).abs() * w)[ok].sum() / (r * w)[ok].sum())
            filas.append(fila)
    return filas


def datos_comparar(fut, fest, intervalos, mes, hasta):
    dias = datos_dias(fut, fest, intervalos)
    return {"titulo": f"Octubre de {mes[:4]}: lo real frente a lo que se predijo", "subtitulo": f"Todo se predijo con datos hasta el {hasta:%d/%m/%Y}; el mes ya está cerrado y se compara con lo que pasó",
            "intervalos": intervalos, "dias": dias, "columnas": COLUMNAS_COMPLETAS, "chips": CHIPS, "ventanas": [{"v": v, "nombre": n} for v, n in VENTANAS],
            "modelos": [{"k": k, "nombre": n, "color": c} for k, n, c, _ in MODELOS], "modelo_defecto": "ri", "historico": historico_real(dias[0]["f"]), "banda": bandas_diarias(),
            "eleccion": tabla_eleccion(), "resultados": tabla_resultados(fut), "inicio": dias[0]["f"], "modo": "comparativo", "pagina": 0, "nav": NAV,
            "corte": "1 de octubre", "mes_largo": "octubre"}


NAV = [{"t": "Comparativo: octubre real frente a predicho", "href": "visual_backtest_2026-10.html"}, {"t": "Mes siguiente: diciembre", "href": "visual_mes_siguiente_2026-12.html"}]


def datos_siguiente(fut, fest, intervalos, desde, ultimo, etiquetas, especiales, tipologias=None):
    """Proyección del mes que viene (sin real). fut llega desde el día siguiente al último dato real hasta el final del mes; 'desde' es el primer día del mes que se enseña en las tablas."""
    dias = datos_dias(fut, fest, intervalos, etiquetas)
    mes = pd.Timestamp(desde)
    nombre = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"][mes.month - 1]
    return {"titulo": f"{nombre.capitalize()} de {mes.year}: predicción del mes siguiente", "subtitulo": f"Datos reales hasta el {ultimo:%d/%m/%Y}; los días especiales (Black Friday, 6 a 9 y 20/12 a 31/12) usan lo que pasó en las 3 temporadas anteriores ({(mes.year if mes.month >= 10 else mes.year - 1) - 3} a {(mes.year if mes.month >= 10 else mes.year - 1) - 1})",
            "intervalos": intervalos, "dias": dias, "columnas": COLUMNAS_COMPLETAS, "chips": CHIPS, "ventanas": [{"v": v, "nombre": n} for v, n in VENTANAS],
            "modelos": [{"k": k, "nombre": n, "color": c} for k, n, c, _ in MODELOS], "modelo_defecto": "ri", "historico": historico_real(dias[0]["f"]), "banda": bandas_diarias(),
            "eleccion": tabla_eleccion(), "resultados": [], "inicio": mes.strftime("%Y-%m-%d"), "desde": mes.strftime("%Y-%m-%d"), "modo": "siguiente", "pagina": 1, "nav": NAV,
            "corte": f"{(ultimo + pd.Timedelta(days=1)):%d/%m/%Y}", "mes_largo": nombre, "especiales": especiales, "tipologias": tipologias}


def construir(datos, salida):
    html = PLANTILLA.replace("/*DATOS*/null", json.dumps(datos, ensure_ascii=False, separators=(",", ":"))).replace("<!--TITULO-->", datos["titulo"])
    Path(salida).parent.mkdir(parents=True, exist_ok=True)
    Path(salida).write_text(html, encoding="utf-8")
    return salida


PLANTILLA = r"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title><!--TITULO--></title>
<style>
:root { color-scheme: light; --fondo: #f4f3ef; --tarjeta: #ffffff; --tarjeta2: #f0eee8; --borde: #dedbd2; --tinta: #1c1d20; --tinta2: #5b6068; --suave: #8a8f98; --real: #4b5563; --proy: #7a5fc4; --rejilla: rgba(0,0,0,.08); --barra: rgba(91,96,104,.22);
  --bueno: #1e8e5a; --medio: #b7791f; --malo: #c0392b; --acento: #7a5fc4; }
@media (prefers-color-scheme: dark) { :root:not([data-tema="claro"]) { color-scheme: dark; --fondo: #0d0e11; --tarjeta: #14161b; --tarjeta2: #1b1e25; --borde: #23262e; --tinta: #eceef2; --tinta2: #a3a8b3; --suave: #747a86; --real: #cfd2d8; --proy: #b48cff; --rejilla: rgba(255,255,255,.07); --barra: rgba(255,255,255,.08);
  --bueno: #4ad69a; --medio: #f0b44c; --malo: #ff6b5b; --acento: #b48cff; } }
:root[data-tema="oscuro"] { color-scheme: dark; --fondo: #0d0e11; --tarjeta: #14161b; --tarjeta2: #1b1e25; --borde: #23262e; --tinta: #eceef2; --tinta2: #a3a8b3; --suave: #747a86; --real: #cfd2d8; --proy: #b48cff; --rejilla: rgba(255,255,255,.07); --barra: rgba(255,255,255,.08);
  --bueno: #4ad69a; --medio: #f0b44c; --malo: #ff6b5b; --acento: #b48cff; }
.pest { display: flex; flex-wrap: wrap; gap: 6px; margin: 10px 0 12px; } .pest a { text-decoration: none; color: var(--tinta2); border: 1px solid var(--borde); background: var(--tarjeta); border-radius: 999px; padding: 6px 16px; font-weight: 500; }
.pest a:hover { border-color: var(--acento); } .pest a.on { background: var(--proy); color: #fff; border-color: var(--proy); }
.arriba { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 16px; margin: 10px 0 12px; } .arriba .pest { margin: 0; }
.arriba .hist { margin-left: auto; }  /* la historia usada, arriba a la derecha (en el móvil baja a su propia fila, también a la derecha) */
table.tip2 td, table.tip2 th { text-align: right; padding: 6px 9px; } table.tip2 td:first-child, table.tip2 th:first-child { text-align: left; font-weight: 600; position: sticky; left: 0; background: var(--tarjeta); z-index: 1; }
table.tip2 th:first-child { background: var(--tarjeta2); z-index: 3; } table.tip2 td.pr { outline: 1.5px solid var(--acento); outline-offset: -2px; border-radius: 3px; font-weight: 600; }
table.tip2 th { white-space: normal; max-width: 120px; text-transform: none; font-size: 11.5px; }
.tres.solo { grid-template-columns: minmax(0, 1fr); } .tres.solo .ocr { display: none; }
.cab { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: wrap; }
.dos .tarjeta { display: flex; flex-direction: column; height: 600px; } .dos .cuerpo { overflow: auto; flex: 1; min-height: 0; }
@media (max-width: 980px) { .dos .tarjeta { height: 520px; } }
tr.kp { cursor: pointer; } tr.kp:hover td { background: color-mix(in srgb, var(--acento) 8%, var(--tarjeta)); }
tr.kp td { font-weight: 600; } tr.sub2 td { color: var(--tinta2); background: var(--tarjeta2); } tr.sub2.ganador td { color: var(--tinta); font-weight: 600; }
.tres { display: grid; grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr); gap: 8px; } @media (max-width: 1100px) { .tres { grid-template-columns: minmax(0, 1fr); } }
.tres h3 { margin: 0 0 6px; font-size: 12.5px; font-weight: 600; color: var(--tinta2); text-transform: uppercase; letter-spacing: .03em; }
#mesDif td, #mesDif th { text-align: right; } #mesDif td:first-child, #mesDif th:first-child { text-align: right; }
#mesDif td:first-child { text-align: center; }
* { box-sizing: border-box; }
body { margin: 0; background: var(--fondo); color: var(--tinta); font: 14px/1.5 "Segoe UI", system-ui, sans-serif; font-variant-numeric: tabular-nums; padding: 24px 16px 48px; }
.contenedor { max-width: 1240px; margin: 0 auto; display: grid; gap: 16px; grid-template-columns: minmax(0, 1fr); }
.contenedor > *, .dos > * { min-width: 0; }
.hs { overflow-x: auto; }
.chips { max-width: 100%; }
h1 { font-size: 19px; margin: 0; font-weight: 600; } .sub { color: var(--tinta2); font-size: 13px; margin: 2px 0 6px; }
.controles { display: flex; flex-wrap: wrap; gap: 8px 20px; align-items: center; }
.rotulo { font-size: 11px; color: var(--tinta2); text-transform: uppercase; letter-spacing: .04em; margin-right: 6px; }
.chips { display: inline-flex; gap: 2px; background: var(--tarjeta); border: 1px solid var(--borde); border-radius: 999px; padding: 3px; flex-wrap: wrap; }
.chips button { font: inherit; color: var(--tinta2); background: transparent; border: 0; border-radius: 999px; padding: 5px 14px; cursor: pointer; }
.chips button.on { background: var(--proy); color: #fff; }
.chips button:disabled { opacity: .4; cursor: default; }
.tarjeta { background: var(--tarjeta); border: 1px solid var(--borde); border-radius: 18px; padding: 18px 22px 16px; position: relative; }
.tarjeta h2 { font-size: 15.5px; margin: 0 0 3px; font-weight: 600; }
.nota { margin: 0 0 10px; color: var(--tinta2); font-size: 12.5px; }
.dos { display: grid; grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr); gap: 16px; align-items: start; }
@media (max-width: 980px) { .dos { grid-template-columns: minmax(0, 1fr); } }
svg { display: block; width: 100%; height: auto; }
.tip { position: absolute; pointer-events: none; background: var(--tarjeta); border: 1px solid var(--borde); border-radius: 10px; padding: 8px 10px; font-size: 12.5px; box-shadow: 0 6px 22px rgba(0,0,0,.3); display: none; min-width: 190px; z-index: 5; }
.tip b { display: block; margin-bottom: 3px; }
.leyenda { display: flex; flex-wrap: wrap; gap: 6px 18px; justify-content: center; font-size: 12.5px; color: var(--tinta2); margin-top: 4px; }
.leyenda span { display: inline-flex; align-items: center; gap: 7px; }
.sw { width: 22px; border-top: 3px solid var(--c); display: inline-block; } .sw.disc { border-top-style: dashed; } .sw.cu { border: 0; height: 10px; background: var(--c); border-radius: 3px; width: 14px; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th { text-align: right; font-size: 11px; text-transform: uppercase; letter-spacing: .03em; color: var(--tinta2); background: var(--tarjeta2); padding: 8px 10px; font-weight: 600; white-space: nowrap; }
td { text-align: right; padding: 7px 10px; border-bottom: 1px solid var(--borde); white-space: nowrap; }
th:first-child, td:first-child, th:nth-child(2), td:nth-child(2) { text-align: left; }
tr.el td { font-weight: 600; background: color-mix(in srgb, var(--acento) 7%, transparent); }
tr.sep td { border-top: 2px solid var(--borde); }
.etq { display: inline-block; font-size: 10.5px; font-weight: 600; background: color-mix(in srgb, var(--acento) 22%, transparent); color: var(--acento); border-radius: 999px; padding: 1px 9px; margin-left: 6px; letter-spacing: .03em; }
.empate { font-size: 11px; color: var(--tinta2); font-weight: 400; display: block; white-space: normal; }
.ok { color: var(--bueno); font-weight: 600; } .md { color: var(--medio); font-weight: 600; } .ml { color: var(--malo); font-weight: 600; }
ul.exp { margin: 0; padding-left: 18px; } ul.exp li { margin: 0 0 9px; font-size: 13px; } ul.exp b { font-weight: 600; }
.scroll { max-height: 520px; overflow: auto; border-radius: 10px; }
details { background: var(--tarjeta); border: 1px solid var(--borde); border-radius: 18px; padding: 14px 22px; }
summary { cursor: pointer; font-weight: 600; font-size: 15px; }
.sticky th { position: sticky; top: 0; z-index: 2; }
.parejas { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; } @media (max-width: 900px) { .parejas { grid-template-columns: minmax(0, 1fr); } }
.parejas h3 { margin: 0 0 6px; font-size: 12.5px; font-weight: 600; color: var(--tinta2); text-transform: uppercase; letter-spacing: .03em; }
.barra2 { display: flex; flex-wrap: wrap; gap: 8px 14px; align-items: center; margin-bottom: 10px; }
.barra2 > button { font: inherit; color: var(--tinta); background: transparent; border: 1px solid var(--borde); border-radius: 999px; padding: 5px 14px; cursor: pointer; }
.barra2 > button:hover { border-color: var(--acento); }
tr.fm { cursor: pointer; } tr.fm:hover td { background: color-mix(in srgb, var(--acento) 8%, var(--tarjeta)); }
tr.n0 td { font-weight: 700; background: color-mix(in srgb, var(--acento) 9%, var(--tarjeta)); } tr.n1 td { font-weight: 600; } tr.n2 td { color: var(--tinta2); }
tr.n1 td:first-child { padding-left: 24px; } tr.n2 td:first-child { padding-left: 46px; }
td small.d { display: block; font-size: 10.5px; line-height: 1.1; font-weight: 500; }
.fl { display: inline-block; width: 13px; color: var(--acento); font-size: 11px; }
#mesReal td, #mesPred td { padding: 5px 9px; }
</style>
</head>
<body>
<div class="contenedor">
  <div><div class="cab"><div><h1 id="h1"></h1><div class="sub" id="sub"></div></div>
    <div><span class="rotulo">Tema</span><span class="chips" id="selTema"><button data-t="auto">Automático</button><button data-t="claro">Claro</button><button data-t="oscuro">Oscuro</button></span></div></div>
    <div class="arriba"><nav class="pest" id="pest"></nav>
      <div class="hist"><span class="rotulo">Historia usada</span><span class="chips" id="selVentana"></span></div></div>
    <div class="controles">
      <div><span class="rotulo">Indicador</span><span class="chips" id="selChip"></span></div>
      <div><span class="rotulo">Modelo</span><span class="chips" id="selModelo"></span></div>
    </div>
  </div>
  <div class="tarjeta">
    <h2 id="tituloG"></h2>
    <p class="nota" id="notaG"></p>
    <div id="grafica"></div>
    <div class="tip" id="tip"></div>
    <div class="leyenda" id="ley"></div>
  </div>
  <div class="tarjeta">
    <h2 id="h2Mes">Total del mes, por día y cada 15 minutos</h2>
    <p class="nota" id="notaMes">A la izquierda, lo que pasó; a la derecha, lo que se predijo con el modelo elegido arriba (en medio, cuánto se falló en cada cifra). Empieza en el total del mes: pulsa el mes para ver sus días y un día para ver sus tramos de 15 minutos (8:00, 8:15…). Las dos tablas se abren y se desplazan a la vez.</p>
    <div class="barra2">
      <button id="abrirMes">Ver todos los días</button><button id="cerrarMes">Contraer</button>
      <span class="chips" id="selCols"><button data-t="uno" class="on">Solo el indicador elegido</button><button data-t="todos">Todos los indicadores</button></span>
    </div>
    <div class="tres" id="tres">
      <div class="ocr"><h3>Datos reales</h3><div class="scroll sinc" id="scReal"><table id="mesReal" class="sticky"></table></div></div>
      <div class="ocr"><h3>Diferencia</h3><div class="scroll sinc" id="scDif"><table id="mesDif" class="sticky"></table></div></div>
      <div><h3 id="rotMesPred">Predicción</h3><div class="scroll sinc" id="scPred"><table id="mesPred" class="sticky"></table></div></div>
    </div>
  </div>
  <div class="tarjeta" id="cardTip" style="display:none">
    <div class="cab"><div><h2 id="h2Tip">Tipologías proyectadas por franja</h2>
    <p class="nota">Qué parte de las llamadas de cada franja será de cada Motivo 2 (regresión logística multinomial entrenada con las últimas 16 semanas de Insights; no se ajusta por día especial). Más intenso, más peso; el borde marca la tipología principal. Sigue al día que pulses en la gráfica y a las llamadas del modelo elegido arriba.</p></div>
    <span class="chips" id="selTip"><button data-g="h" class="on">Por hora</button><button data-g="q">Cada 15 min</button></span></div>
    <div class="scroll" style="max-height:560px"><table id="tablaTip" class="sticky tip2"></table></div>
  </div>
  <div class="dos">
    <div class="tarjeta">
      <h2>Cómo se eligió cada modelo</h2>
      <p class="nota">28 semanas de prueba (de abril a octubre): cada semana se entrena solo con lo anterior y se compara con lo que pasó en los 28 días siguientes. Error por tramo = lo que se falla en cada tramo de 15 minutos sobre el total real; error diario = lo que se falla de media en el total de cada día. Gana el de menos error; si la diferencia con los demás no es clara, es un empate técnico.</p>
      <div class="cuerpo"><table id="tablaEleccion" class="sticky"></table></div>
    </div>
    <div class="tarjeta">
      <h2>Cómo se calcula</h2>
      <div class="cuerpo"><ul class="exp" id="expl">
        <li><b>Llamadas</b>: llamadas entrantes atendidas en las 8 colas de Atención de Yoigo y MásMóvil, por cada tramo de 15 minutos. El total del día es la suma de sus tramos.</li>
        <li><b>AHT</b>: lo que dura de media una llamada atendida = espera + conversación + postllamada, sin el timbre, en segundos. El del día es la media de sus tramos, dando más peso a los que tienen más llamadas.</li>
        <li><b>TMO</b>: lo mismo que el AHT más el timbre = timbre + espera + conversación + postllamada (suele ser un segundo más).</li>
        <li><b>Rellamada a 24 h / 72 h</b>: de cada 100 llamadas atendidas, cuántas veces la misma persona vuelve a llamar al mismo servicio antes de 24 (o 72) horas. En 72 h solo cuentan las llamadas que ya se pudieron evaluar (cerca del 88 %).</li>
        <li><b>No solución</b>: solo responde la encuesta alrededor del 3 % de las llamadas; de esas respuestas, el porcentaje que dice que su problema no se solucionó.</li>
        <li><b>Cómo se predicen llamadas, AHT y TMO</b>: el modelo aprende de los días anteriores (cada día pesa menos cuanto más antiguo, con una vida media de 8 semanas) qué pasa según el día de la semana, el tramo del día, el día de la semana por hora, si es festivo y la tendencia. Los festivos de España se tratan como un domingo.</li>
        <li><b>Cómo se predicen rellamada y no solución</b>: se predice el porcentaje de cada día con las mismas ideas (día de la semana, festivo, tendencia) y se reparte por tramo según cómo varía ese porcentaje a lo largo del día en los últimos 90 días.</li>
        <li><b>Los modelos</b>: <i>Media de 4 semanas</i> = el mismo día de la semana de las 4 últimas semanas. <i>Regresión lineal</i> = suma de efectos (Poisson para llamadas, Ridge para AHT y TMO, logística para los porcentajes). <i>Gradient boosting</i> y <i>XGBoost</i> = muchos árboles de decisión pequeños que se corrigen entre sí. <i>Red neuronal (MLP)</i> = una red de dos capas.</li>
        <li><b>Historia usada</b>: con cuántos datos se entrena antes del __CORTE__: todo el historial (desde enero), los últimos 90 días o los últimos 30.</li>
        <li><b>Banda</b>: entre el percentil 10 y el 90 de lo que falló la regresión en las 28 semanas de prueba, aplicada a cada día proyectado: el 80 % de las veces lo real cae dentro.</li>
      </ul></div>
    </div>
  </div>
  <div class="tarjeta" id="cardEsp" style="display:none">
    <h2>Días especiales de la temporada: qué se aplicó a cada uno</h2>
    <p class="nota">Cada día especial se ajusta con lo que pasó ese mismo día en las 3 temporadas anteriores (al menos 2 en el mismo tipo de día): la predicción normal del modelo se multiplica por el efecto histórico (llamadas, AHT y TMO) y el día se reparte por tramos con la forma horaria que tuvo en esos años. Los festivos se miden contra un día entre semana normal porque se parecen a un domingo. Las 8 colas solo existen desde abril de 2025; antes se usa el conjunto ATC + ATENFIDE (solo el efecto relativo) y se calibra con 2025. Confianza baja = pocos años comparables.</p>
    <div class="scroll"><table id="tablaEsp" class="sticky"></table></div>
  </div>
  <div class="tarjeta" id="cardRes">
    <h2 id="h2Res">Resultado de cada modelo en octubre</h2>
    <p class="nota" id="notaRes">Cada modelo entrenó con datos hasta el 30/09 y proyectó los 31 días de octubre, que se compararon con lo que pasó. En verde, el mejor de cada indicador. Sesgo: si se queda corto (−) o se pasa (+). Las dos últimas columnas repiten el error diario entrenando solo con los últimos 3 meses y con el último mes. Es un solo mes: la prueba de 28 semanas de arriba es más fiable para elegir.</p>
    <div class="scroll"><table id="tablaRes" class="sticky"></table></div>
  </div>
  <details id="det">
    <summary id="detTitulo">Detalle de los 15 minutos</summary>
    <p class="nota" style="margin-top:10px" id="notaDet">Pulsa un día de octubre en la gráfica para verlo aquí. Real y predicción del modelo elegido arriba, tramo a tramo.</p>
    <div class="scroll"><table id="tablaDet" class="sticky"></table></div>
  </details>
</div>
<script>
const D = /*DATOS*/null;
const C = D.columnas, CH = D.chips, IV = D.intervalos, H = D.historico || [], $ = id => document.getElementById(id), COLC = Object.fromEntries(C.map(c => [c.id, c]));
const NUM = ["ll", "r24", "ev72", "r72", "resp", "ns"], ULT = IV.length - 1;
const fmt = (x, d = 0) => x == null || isNaN(x) ? "—" : x.toLocaleString("es-ES", {minimumFractionDigits: d, maximumFractionDigits: d});
const sg = (x, d = 1) => x == null || isNaN(x) ? "—" : (x >= 0 ? "+" : "−") + Math.abs(x).toLocaleString("es-ES", {minimumFractionDigits: d, maximumFractionDigits: d});
const MES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sept", "oct", "nov", "dic"], corta = f => `${+f.slice(8)} ${MES[+f.slice(5, 7) - 1]}`, fecha = f => f.split("-").reverse().join("/");
const diaSem = f => ["domingo", "lunes", "martes", "miércoles", "jueves", "viernes", "sábado"][new Date(f + "T12:00:00").getDay()];
const estado = {chip: 1, modelo: D.modelo_defecto, v: "", dia: 0};
const clave = (m, v) => m === "me" ? "me" : m + v, nomM = m => D.modelos.find(x => x.k === m).nombre, nomV = v => D.ventanas.find(x => x.v === v).nombre;
$("h1").textContent = D.titulo; $("sub").textContent = D.subtitulo;
const SIN = D.modo === "siguiente", DESDE = D.desde || D.inicio, MESL = D.mes_largo;  // SIN: mes que aún no ha ocurrido (solo predicción)
$("pest").innerHTML = D.nav.map((n, i) => `<a href="${n.href}" class="${i === D.pagina ? "on" : ""}">${n.t}</a>`).join("");
$("expl").innerHTML = $("expl").innerHTML.replace("__CORTE__", D.corte);
if (SIN) estado.dia = Math.max(0, D.dias.findIndex(d => d.f >= DESDE));

function curva(p) {  // curva suave entre los puntos (interpolación cúbica monótona); los datos no se tocan
  const n = p.length; if (n < 2) return n ? `M${p[0][0]},${p[0][1]}` : "";
  const dx = [], m = [], t = [];
  for (let i = 0; i < n - 1; i++) { dx[i] = p[i + 1][0] - p[i][0] || 1e-9; m[i] = (p[i + 1][1] - p[i][1]) / dx[i]; }
  t[0] = m[0]; t[n - 1] = m[n - 2];
  for (let i = 1; i < n - 1; i++) t[i] = m[i - 1] * m[i] <= 0 ? 0 : (m[i - 1] + m[i]) / 2;
  for (let i = 0; i < n - 1; i++) { if (m[i] === 0) t[i] = t[i + 1] = 0; else { const a = t[i] / m[i], b = t[i + 1] / m[i], s = a * a + b * b; if (s > 9) { const k = 3 / Math.sqrt(s); t[i] = k * a * m[i]; t[i + 1] = k * b * m[i]; } } }
  let d = `M${p[0][0]},${p[0][1]}`;
  for (let i = 0; i < n - 1; i++) { const h = dx[i]; d += `C${p[i][0] + h / 3},${p[i][1] + t[i] * h / 3} ${p[i + 1][0] - h / 3},${p[i + 1][1] - t[i + 1] * h / 3} ${p[i + 1][0]},${p[i + 1][1]}`; }
  return d;
}
function agg(src, a, b) {
  if (!src) return null;
  const n = Object.fromEntries(NUM.map(k => [k, 0])), hay = {}; let wa = 0, sa = 0, wt = 0, st = 0;
  for (let i = a; i <= b; i++) {
    NUM.forEach(k => { if (src[k] && src[k][i] != null) { n[k] += src[k][i]; hay[k] = true; } });
    const l = src.ll ? src.ll[i] : null;
    if (l > 0) { if (src.aht[i] != null) { wa += l; sa += l * src.aht[i]; } if (src.tmo[i] != null) { wt += l; st += l * src.tmo[i]; } }
  }
  const m = {}; NUM.forEach(k => m[k] = hay[k] ? n[k] : null);
  m.aht = wa > 0 ? sa / wa : null; m.tmo = wt > 0 ? st / wt : null;
  C.filter(c => c.tipo === "pct").forEach(c => m[c.id] = m[c.den] > 0 && m[c.num] != null ? m[c.num] / m[c.den] : null);
  return m;
}
// agregación de varios trozos [[src, desde, hasta], ...] (un día, un mes…) con las mismas reglas que agg
function aggL(items) {
  const n = Object.fromEntries(NUM.map(k => [k, 0])), hay = {}; let wa = 0, sa = 0, wt = 0, st = 0;
  items.forEach(([src, a, b]) => { if (!src) return;
    for (let i = a; i <= b; i++) {
      NUM.forEach(k => { if (src[k] && src[k][i] != null) { n[k] += src[k][i]; hay[k] = true; } });
      const l = src.ll ? src.ll[i] : null;
      if (l > 0) { if (src.aht[i] != null) { wa += l; sa += l * src.aht[i]; } if (src.tmo[i] != null) { wt += l; st += l * src.tmo[i]; } }
    } });
  const m = {}; NUM.forEach(k => m[k] = hay[k] ? n[k] : null);
  m.aht = wa > 0 ? sa / wa : null; m.tmo = wt > 0 ? st / wt : null;
  C.filter(c => c.tipo === "pct").forEach(c => m[c.id] = m[c.den] > 0 && m[c.num] != null ? m[c.num] / m[c.den] : null);
  return m;
}
const esPct = c => COLC[c].tipo === "pct";
const fmtCol = (c, v) => v == null ? "—" : esPct(c) ? fmt(100 * v, 1) + " %" : fmt(v, 0);
const dif = (c, p, r) => p == null || r == null ? null : esPct(c) ? p - r : (r === 0 ? null : (p - r) / r);
const clase = (c, e) => e == null ? "" : Math.abs(e) < (esPct(c) ? .01 : .05) ? "ok" : Math.abs(e) < (esPct(c) ? .03 : .15) ? "md" : "ml";
const txtDif = (c, e) => e == null ? "—" : esPct(c) ? sg(100 * e) + " pp" : sg(100 * e) + " %";
const valDia = (src, ch) => src ? agg(src, 0, ULT)[ch.dia] : null;
const valHist = (h, ch) => { const c = ch.dia; if (c === "ll" || c === "aht" || c === "tmo") return h[c]; const col = COLC[c]; return h[col.den] > 0 && h[col.num] != null ? h[col.num] / h[col.den] : null; };

function selectores() {
  const sinV = estado.modelo === "me";
  $("selChip").innerHTML = CH.map((c, i) => `<button data-i="${i}" class="${i === estado.chip ? "on" : ""}">${c.nombre}</button>`).join("");
  $("selChip").querySelectorAll("button").forEach(b => b.onclick = () => { estado.chip = +b.dataset.i; todo(); });
  $("selModelo").innerHTML = D.modelos.map(m => `<button data-k="${m.k}" class="${m.k === estado.modelo ? "on" : ""}">${m.nombre}</button>`).join("");
  $("selModelo").querySelectorAll("button").forEach(b => b.onclick = () => { estado.modelo = b.dataset.k; if (estado.modelo === "me") estado.v = ""; todo(); });
  $("selVentana").innerHTML = D.ventanas.map(x => `<button data-v="${x.v}" class="${x.v === estado.v ? "on" : ""}" ${sinV && x.v ? "disabled" : ""}>${x.nombre}</button>`).join("");
  $("selVentana").querySelectorAll("button").forEach(b => b.onclick = () => { estado.v = b.dataset.v; todo(); });
}

// ---- gráfica (como la del portal): 60 días reales, el mes proyectado con su banda y lo que pasó de verdad
function grafica() {
  const ch = CH[estado.chip], k = ch.dia, nH = H.length, nP = D.dias.length, n = nH + nP, W = 1100, Ht = 330, pi = 52, pd = 12, ps = 14, pb = 28;
  const hist = H.map(h => valHist(h, ch)), real = D.dias.map(d => valDia(d.real, ch)), src = d => d[clave(estado.modelo, estado.v)], proy = D.dias.map(d => valDia(src(d), ch));
  const banda = D.banda && D.banda[ch.id], lo = banda ? proy.map(v => v == null ? null : v * banda[0]) : null, hi = banda ? proy.map(v => v == null ? null : v * banda[1]) : null;
  const llH = H.map(h => h.ll), llR = D.dias.map(d => d.real ? agg(d.real, 0, ULT).ll : null), llP = D.dias.map(d => agg(src(d), 0, ULT).ll);
  const vv = [...hist, ...real, ...proy, ...(banda ? [...lo, ...hi] : [])].filter(x => x != null);
  let mn = Math.min(...vv), mx = Math.max(...vv); const pad = (mx - mn) * .07 || 1; mn = ch.id === "ll" ? 0 : mn - pad * 2.4; mx += pad;
  const X = i => pi + (W - pi - pd) * i / (n - 1), Y = v => ps + (Ht - ps - pb) * (1 - (v - mn) / (mx - mn));
  const fechas = [...H.map(h => h.f), ...D.dias.map(d => d.f)];
  let s = `<svg viewBox="0 0 ${W} ${Ht}" id="svg">`;
  for (let t = 0; t <= 4; t++) { const v = mn + (mx - mn) * t / 4, y = Y(v); s += `<line x1="${pi}" x2="${W - pd}" y1="${y}" y2="${y}" stroke="var(--rejilla)"/><text x="${pi - 8}" y="${y + 4}" text-anchor="end" font-size="11" fill="var(--suave)">${fmtCol(k, v)}</text>`; }
  fechas.forEach((f, i) => { if (i % 7 === 0 || i === n - 1) s += `<text x="${X(i)}" y="${Ht - 8}" text-anchor="middle" font-size="11" fill="var(--suave)">${diaSem(f).slice(0, 3)} ${corta(f)}</text>`; });
  const mb = Math.max(...llH, ...llR, ...llP), bw = Math.max(2, (W - pi - pd) / n * .5);
  [...llH, ...llR].forEach((b, i) => { if (b == null) return; const h = (Ht - ps - pb) * .26 * b / mb; s += `<rect x="${X(i) - bw / 2 - (i >= nH ? bw * .5 : 0)}" y="${Ht - pb - h}" width="${bw}" height="${h}" rx="1.5" fill="var(--barra)"/>`; });
  llP.forEach((b, i) => { if (b == null) return; const h = (Ht - ps - pb) * .26 * b / mb; s += `<rect x="${X(nH + i) - bw / 2 + bw * .5}" y="${Ht - pb - h}" width="${bw}" height="${h}" rx="1.5" fill="var(--proy)" fill-opacity=".28"/>`; });
  const xh = (X(nH - 1) + X(nH)) / 2;
  s += `<line x1="${xh}" x2="${xh}" y1="${ps}" y2="${Ht - pb}" stroke="var(--suave)" stroke-dasharray="3 4"/><text x="${xh + 6}" y="${ps + 12}" font-size="11" fill="var(--suave)">Inicio de la proyección</text>`;
  s += `<rect x="${X(nH + estado.dia) - (W - pi - pd) / n / 2}" y="${ps}" width="${(W - pi - pd) / n}" height="${Ht - ps - pb}" fill="var(--proy)" fill-opacity=".12"/>`;
  if (banda) { const up = [], dn = []; proy.forEach((v, i) => { if (v != null) { up.push([X(nH + i), Y(hi[i])]); dn.unshift([X(nH + i), Y(lo[i])]); } }); if (up.length > 1) s += `<path d="${curva(up)}${curva(dn).replace(/^M/, "L")}Z" fill="var(--proy)" fill-opacity=".16"/>`; }
  const rl = [...hist, ...real], pr = rl.map((v, i) => v == null ? null : [X(i), Y(v)]).filter(Boolean);
  s += `<path d="${curva(pr)}" fill="none" stroke="var(--real)" stroke-width="2.2" stroke-linecap="round"/>`; pr.forEach(p => s += `<circle cx="${p[0]}" cy="${p[1]}" r="2.4" fill="var(--real)"/>`);
  const pp = proy.map((v, i) => v == null ? null : [X(nH + i), Y(v)]).filter(Boolean);
  s += `<path d="${curva(pp)}" fill="none" stroke="var(--proy)" stroke-width="2.4" stroke-dasharray="7 5" stroke-linecap="round"/>`;
  proy.forEach((v, i) => { if (v != null) s += `<circle cx="${X(nH + i)}" cy="${Y(v)}" r="3.2" fill="var(--tarjeta)" stroke="var(--proy)" stroke-width="2"/>`; });
  s += `<line id="guia" x1="0" x2="0" y1="${ps}" y2="${Ht - pb}" stroke="var(--suave)" stroke-dasharray="2 3" style="display:none"/></svg>`;
  $("grafica").innerHTML = s;
  const svg = $("svg"), tip = $("tip");
  const idx = ev => { const r = svg.getBoundingClientRect(); return Math.max(0, Math.min(n - 1, Math.round(((ev.clientX - r.left) / r.width * W - pi) / (W - pi - pd) * (n - 1)))); };
  svg.onmousemove = ev => {
    const i = idx(ev), g = $("guia"); g.setAttribute("x1", X(i)); g.setAttribute("x2", X(i)); g.style.display = "";
    const esP = i >= nH, j = i - nH, rv = rl[i];
    const et = esP && D.dias[j].etiqueta ? ` · ${D.dias[j].etiqueta}` : "";
    let h = `<b>${diaSem(fechas[i])} ${fecha(fechas[i])}${et}</b>` + (SIN && esP ? "" : `Real: <b style="display:inline">${fmtCol(k, rv)}</b>`);
    if (esP && proy[j] != null) { const e = SIN ? null : dif(k, proy[j], rv); h += `${SIN ? "" : "<br>"}Predicción: <b style="display:inline">${fmtCol(k, proy[j])}</b>${SIN ? "" : ` <span class="${clase(k, e)}">(${txtDif(k, e)})</span>`}` + (banda ? `<br>Banda: ${fmtCol(k, lo[j])} – ${fmtCol(k, hi[j])}` : ""); }
    tip.innerHTML = h; tip.style.display = "block"; const c = $("grafica").parentElement.getBoundingClientRect(); tip.style.left = Math.min(ev.clientX - c.left + 14, c.width - 215) + "px"; tip.style.top = (ev.clientY - c.top + 14) + "px";
  };
  svg.onmouseleave = () => { tip.style.display = "none"; $("guia").style.display = "none"; };
  svg.onclick = ev => { const i = idx(ev); if (i >= nH) { estado.dia = i - nH; detalle(); grafica(); } };
  const dn = {ll: "Llamadas diarias", aht: "AHT diario", tmo: "TMO diario", r24: "Rellamada a 24 h diaria", r72: "Rellamada a 72 h diaria", ns: "No solución diaria"}[ch.id];
  const mv = `${nomM(estado.modelo)}${estado.modelo === "me" ? "" : " (" + nomV(estado.v).toLowerCase() + ")"}`;
  $("tituloG").textContent = SIN ? `${dn}: los ${nH} días anteriores, lo que queda hasta fin de mes y ${MESL}` : `${dn}: los ${nH} días anteriores y octubre`;
  $("notaG").textContent = SIN ? `Línea continua: lo que pasó de verdad hasta ${fecha(H[nH - 1].f)}. Línea discontinua con banda: lo que se predice con ${mv}. Barras: llamadas atendidas (en lila, las predichas). Pulsa un día para ver su detalle más abajo; los días especiales de Navidad llevan su ajuste histórico.`
    : `Línea continua: lo que pasó de verdad. Línea discontinua con banda: lo que se predijo con ${mv}. Barras: llamadas atendidas (en lila, las predichas). Pulsa un día de octubre para ver su detalle más abajo.`;
  $("ley").innerHTML = `<span style="--c:var(--real)"><i class="sw"></i>Real</span><span style="--c:var(--proy)"><i class="sw disc"></i>Predicción</span><span style="--c:var(--proy)"><i class="sw cu" style="opacity:.3"></i>Banda p10–p90</span><span style="--c:var(--barra)"><i class="sw cu"></i>Llamadas</span>`;
}

// ---- cómo se eligió cada modelo
const abK = new Set();
function eleccion() {
  const grupos = []; D.eleccion.forEach(f => { let g = grupos.find(x => x.kpi === f.kpi); if (!g) grupos.push(g = {kpi: f.kpi, f: []}); g.f.push(f); });
  const pc = x => x == null ? "—" : fmt(x, 2) + " %";
  let h = `<thead><tr><th>Indicador</th><th>Modelo ganador</th><th>Error por tramo</th><th>Error diario</th></tr></thead><tbody>`;
  grupos.forEach(g => {
    const w = g.f.find(f => f.elegido) || g.f[0], ab = abK.has(g.kpi);
    h += `<tr class="kp" data-k="${g.kpi}"><td><span class="fl">${ab ? "▾" : "▸"}</span>${g.kpi}</td><td>${w.modelo}<span class="etq">ELEGIDO</span></td><td>${pc(w.err_int)}</td><td>${pc(w.err_dia)}</td></tr>`;
    if (ab) {
      h += `<tr class="sub2"><td colspan="4" style="text-align:left;white-space:normal;font-size:12px">${w.lectura}</td></tr>`;
      g.f.forEach(f => h += `<tr class="sub2 ${f === w ? "ganador" : ""}"><td></td><td>${f.modelo}</td><td>${pc(f.err_int)}</td><td>${pc(f.err_dia)}</td></tr>`);
    }
  });
  $("tablaEleccion").innerHTML = h + "</tbody>";
  document.querySelectorAll("#tablaEleccion tr.kp").forEach(tr => tr.onclick = () => { const k = tr.dataset.k; abK.has(k) ? abK.delete(k) : abK.add(k); eleccion(); });
}
// ---- tema claro / oscuro / automático
function tema(t) {
  if (t === "auto") document.documentElement.removeAttribute("data-tema"); else document.documentElement.setAttribute("data-tema", t);
  try { localStorage.setItem("tema_visual", t); } catch (e) {}
  document.querySelectorAll("#selTema button").forEach(b => b.classList.toggle("on", b.dataset.t === t));
}
document.querySelectorAll("#selTema button").forEach(b => b.onclick = () => tema(b.dataset.t));
let t0 = "auto"; try { t0 = localStorage.getItem("tema_visual") || "auto"; } catch (e) {} tema(t0);

// ---- resultado de cada modelo en octubre
function resultados() {
  if (SIN) return resumenModelos();
  let h = `<thead><tr><th>Indicador</th><th>Modelo</th><th>Error por tramo</th><th>Error diario</th><th>Sesgo</th><th>Error diario con 3 meses</th><th>Error diario con el último mes</th></tr></thead><tbody>`; let ant = null;
  const mejor = {}; D.resultados.forEach(f => { if (!(f.kpi in mejor) || f.dia < mejor[f.kpi]) mejor[f.kpi] = f.dia; });
  D.resultados.forEach(f => {
    const b = f.dia === mejor[f.kpi] ? ' class="ok"' : "";
    h += `<tr class="${f.kpi !== ant && ant ? "sep" : ""}"><td>${f.kpi !== ant ? f.kpi : ""}</td><td>${f.modelo}</td><td>${fmt(f.inter, 1)} %</td><td${b}>${fmt(f.dia, 1)} %</td><td>${sg(f.sesgo)} ${f.sesgo_pp ? "pp" : "%"}</td><td>${fmt(f.dia90, 1)} %</td><td>${fmt(f.dia30, 1)} %</td></tr>`; ant = f.kpi;
  });
  $("tablaRes").innerHTML = h + "</tbody>";
}

// ---- mes siguiente: días especiales aplicados y qué predice cada modelo para el mes
function especiales() {
  $("cardEsp").style.display = "";
  const f = D.especiales || [], num = (x, d = 2) => x == null ? "—" : fmt(x, d);
  let h = `<thead><tr><th>Fecha</th><th>Evento</th><th>Cómo se mide</th><th>Efecto histórico</th><th>Multiplicador final</th><th>AHT ×</th><th>TMO ×</th><th>Años usados</th><th>Confianza</th><th>Llamadas sin ajuste</th><th>Llamadas con ajuste</th></tr></thead><tbody>`;
  f.forEach(r => h += `<tr><td>${r.dia} ${fecha(r.f)}</td><td>${r.evento}</td><td>${r.metodo}</td><td>${num(r.efecto)}</td><td>${num(r.mult)}</td><td>${num(r.aht)}</td><td>${num(r.tmo)}</td><td>${r.anios}</td><td class="${r.confianza === "alta" ? "ok" : r.confianza === "media" ? "md" : "ml"}">${r.confianza}</td><td>${fmt(r.sin, 0)}</td><td>${fmt(r.con, 0)}</td></tr>`);
  $("tablaEsp").innerHTML = h + "</tbody>";
}
// ---- tipologías proyectadas (Motivo 2) del día elegido, por hora o cada 15 minutos
let tipG = "h";
function tipologias() {
  const T = D.tipologias; if (!T) return; $("cardTip").style.display = "";
  const d = D.dias[estado.dia], P = T[d.f], p = d[clave(estado.modelo, estado.v)]; if (!P) return;
  $("h2Tip").textContent = `Tipologías proyectadas por franja · ${diaSem(d.f).slice(0, 3)} ${corta(d.f)}${d.etiqueta ? " · " + d.etiqueta : ""}`;
  const filas = []; // cada fila: etiqueta y los índices de tramos que agrupa
  if (tipG === "q") IV.forEach((t, k) => filas.push([t, [k]])); else { const g = new Map(); IV.forEach((t, k) => { const h = t.slice(0, 2); if (!g.has(h)) g.set(h, []); g.get(h).push(k); }); g.forEach((ks, h) => filas.push([h + ":00", ks])); }
  let h = `<thead><tr><th>Franja</th><th>Llamadas</th>${T.clases.map(c => `<th title="${c}">${c}</th>`).join("")}</tr></thead><tbody>`;
  filas.forEach(([et, ks]) => {
    const ll = ks.map(k => p.ll[k] || 0), tot = ll.reduce((a, b) => a + b, 0);
    const sh = T.clases.map((c, j) => ks.reduce((a, k, n) => a + (tot > 0 ? ll[n] : 1) * (P[k] ? P[k][j] : 0) / 1000, 0) / (tot > 0 ? tot : ks.length));
    const mx = Math.max(...sh);
    h += `<tr><td>${et}</td><td>${fmt(tot, 0)}</td>` + sh.map(v => `<td class="${v === mx ? "pr" : ""}" style="background:color-mix(in srgb, var(--acento) ${Math.min(55, v * 150)}%, transparent)">${fmt(100 * v, 1)} %</td>`).join("") + `</tr>`;
  });
  $("tablaTip").innerHTML = h + "</tbody>";
}
document.querySelectorAll("#selTip button").forEach(b => b.onclick = () => { tipG = b.dataset.g; document.querySelectorAll("#selTip button").forEach(x => x.classList.toggle("on", x === b)); tipologias(); });
function resumenModelos() {
  $("h2Res").textContent = `Qué predice cada modelo para ${MESL}`;
  $("notaRes").textContent = `Total del mes con la historia usada elegida arriba (${nomV(estado.v).toLowerCase()}; la media de 4 semanas no cambia). Todos llevan ya el ajuste de los días especiales. Sirve para ver cuánto se parecen entre sí: si los modelos coinciden, la predicción es más firme.`;
  const cols = ["ll", "aht", "tmo", "t24", "t72", "tns"], idx = D.dias.map((x, i) => i).filter(i => D.dias[i].f >= DESDE);
  let h = `<thead><tr><th>Modelo</th>${cols.map(c => `<th>${COLC[c].t}</th>`).join("")}</tr></thead><tbody>`;
  D.modelos.forEach(m => {
    const k = clave(m.k, m.k === "me" ? "" : estado.v), a = aggL(idx.map(i => [D.dias[i][k], 0, ULT]));
    h += `<tr class="${m.k === "ri" ? "el" : ""}"><td>${m.nombre}${m.k === "ri" ? '<span class="etq">ELEGIDO</span>' : ""}</td>${cols.map(c => `<td>${fmtCol(c, a[c])}</td>`).join("")}</tr>`;
  });
  $("tablaRes").innerHTML = h + "</tbody>";
}

// ---- detalle de un día cada 15 minutos (plegado)
function detalle() {
  const d = D.dias[estado.dia], ch = CH[estado.chip], cols = ch.cols, p = d[clave(estado.modelo, estado.v)];
  if (SIN) {
    $("detTitulo").textContent = `Detalle de los 15 minutos · ${d.dow} ${fecha(d.f)}${d.etiqueta ? " · " + d.etiqueta : d.festivo ? " (festivo)" : ""} · ${ch.nombre}`;
    $("notaDet").textContent = "Pulsa un día en la gráfica para verlo aquí. Predicción del modelo elegido arriba, tramo a tramo."; tipologias();
    const f2 = (et, a, b) => { const m = agg(p, a, b); return `<tr><td>${et}</td>` + cols.map(c => `<td>${fmtCol(c, m[c])}</td>`).join("") + `</tr>`; };
    $("tablaDet").innerHTML = `<thead><tr><th>Tramo</th>${cols.map(c => `<th>${COLC[c].t} predicción</th>`).join("")}</tr></thead><tbody>` + IV.map((t, k) => f2(t, k, k)).join("") + `</tbody><tfoot>${f2("TOTAL del día", 0, ULT).replace(/<td>/g, '<td style="font-weight:600;border-top:2px solid var(--tinta2)">')}</tfoot>`;
    return;
  }
  $("detTitulo").textContent = `Detalle de los 15 minutos · ${d.dow} ${fecha(d.f)}${d.festivo ? " (festivo)" : ""} · ${ch.nombre}`;
  let h = `<thead><tr><th>Tramo</th>${cols.map(c => esPct(c) ? `<th>${COLC[c].t} real</th><th>Predicción</th><th>Diferencia</th>` : `<th>${COLC[c].t} real</th><th>Predicción</th><th>Diferencia</th><th>Error</th>`).join("")}</tr></thead><tbody>`;
  const fila = (et, a, b) => { const r = agg(d.real, a, b), m = agg(p, a, b);
    return `<tr><td>${et}</td>` + cols.map(c => { const e = dif(c, m[c], r[c]), ab = m[c] != null && r[c] != null ? m[c] - r[c] : null;
      return esPct(c) ? `<td>${fmtCol(c, r[c])}</td><td>${fmtCol(c, m[c])}</td><td class="${clase(c, e)}">${ab == null ? "—" : sg(100 * ab) + " pp"}</td>` : `<td>${fmtCol(c, r[c])}</td><td>${fmtCol(c, m[c])}</td><td class="${clase(c, e)}">${ab == null ? "—" : sg(ab, 0)}</td><td class="${clase(c, e)}">${txtDif(c, e)}</td>`; }).join("") + `</tr>`; };
  IV.forEach((t, k) => h += fila(t, k, k));
  $("tablaDet").innerHTML = h + `</tbody><tfoot>${fila("TOTAL del día", 0, ULT).replace(/<td>/g, '<td style="font-weight:600;border-top:2px solid var(--tinta2)">')}</tfoot>`;
}

// ---- total del mes, por día y cada 15 minutos: datos reales y predicción lado a lado
const abiertos = new Set(["m"]); let todasCols = false;
function filasMes() {
  const mesNombre = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"][+D.inicio.slice(5, 7) - 1] + " " + D.inicio.slice(0, 4);
  const idxs = D.dias.map((x, i) => i).filter(i => D.dias[i].f >= DESDE);
  const f = [{id: "m", nivel: 0, et: mesNombre.charAt(0).toUpperCase() + mesNombre.slice(1), items: d => idxs.map(i => [d(D.dias[i]), 0, ULT]), hijos: true}];
  if (!abiertos.has("m")) return f;
  idxs.forEach(i => { const x = D.dias[i];
    f.push({id: "d" + i, nivel: 1, et: `${x.dow.slice(0, 3)} ${fecha(x.f).slice(0, 5)}${x.etiqueta ? " · " + x.etiqueta : x.festivo ? " · festivo" : ""}`, items: d => [[d(x), 0, ULT]], hijos: true});
    if (abiertos.has("d" + i)) IV.forEach((t, k) => f.push({id: `d${i}q${k}`, nivel: 2, et: t, items: d => [[d(x), k, k]], hijos: false}));
  });
  return f;
}
function tablaMes() {
  const ch = CH[estado.chip], cols = todasCols ? C.map(c => c.id) : ch.cols, fs = filasMes(), real = d => d.real, pred = d => d[clave(estado.modelo, estado.v)];
  $("rotMesPred").textContent = `Predicción · ${nomM(estado.modelo)}${estado.modelo === "me" ? "" : " · " + nomV(estado.v).toLowerCase()}`;
  $("tres").classList.toggle("solo", SIN);
  if (SIN) { $("h2Mes").textContent = `Total de ${MESL}, por día y cada 15 minutos`; $("notaMes").textContent = `Lo que se predice con el modelo elegido arriba. Empieza en el total del mes: pulsa el mes para ver sus días (con el nombre del día especial) y un día para ver sus tramos de 15 minutos (8:00, 8:15…).`; }
  const cab = `<thead><tr><th>Mes / día / tramo</th>${cols.map(c => `<th>${COLC[c].t}</th>`).join("")}</tr></thead><tbody>`;
  let hr = cab, hp = cab, hd = `<thead><tr><th>·</th>${cols.map(c => `<th>${COLC[c].t}</th>`).join("")}</tr></thead><tbody>`;
  fs.forEach(f => {
    const r = aggL(f.items(real)), p = aggL(f.items(pred)), fl = `<span class="fl">${f.hijos ? (abiertos.has(f.id) ? "▾" : "▸") : ""}</span>`;
    const tr = `<tr class="${f.hijos ? "fm" : ""} n${f.nivel}" data-id="${f.id}">`;
    hr += tr + `<td>${fl}${f.et}</td>` + cols.map(c => `<td>${fmtCol(c, r[c])}</td>`).join("") + `</tr>`;
    hp += tr + `<td>${fl}${f.et}</td>` + cols.map(c => `<td>${fmtCol(c, p[c])}</td>`).join("") + `</tr>`;
    hd += tr + `<td></td>` + cols.map(c => { const e = dif(c, p[c], r[c]); return `<td class="${clase(c, e)}">${txtDif(c, e)}</td>`; }).join("") + `</tr>`;
  });
  $("mesReal").innerHTML = hr + "</tbody>"; $("mesPred").innerHTML = hp + "</tbody>"; $("mesDif").innerHTML = hd + "</tbody>";
  document.querySelectorAll("#mesReal tr.fm, #mesPred tr.fm, #mesDif tr.fm").forEach(tr => tr.onclick = () => {
    const id = tr.dataset.id;
    if (abiertos.has(id)) { [...abiertos].forEach(x => { if (x === id || x.startsWith(id + "q")) abiertos.delete(x); if (id === "m") abiertos.delete(x); }); if (id === "m") abiertos.delete("m"); }
    else abiertos.add(id);
    tablaMes();
  });
}
$("abrirMes").onclick = () => { abiertos.add("m"); tablaMes(); };
$("cerrarMes").onclick = () => { abiertos.clear(); abiertos.add("m"); tablaMes(); };
$("selCols").querySelectorAll("button").forEach(b => b.onclick = () => { todasCols = b.dataset.t === "todos"; $("selCols").querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b)); tablaMes(); });
(() => { const s = [$("scReal"), $("scDif"), $("scPred")]; let lock = false; s.forEach(x => x.addEventListener("scroll", () => { if (lock) return; lock = true; s.forEach(y => { if (y !== x) y.scrollTop = x.scrollTop; }); lock = false; })); })();

function todo() { if (estado.modelo === "me") estado.v = ""; selectores(); grafica(); detalle(); tablaMes(); if (SIN) { resumenModelos(); tipologias(); } }
eleccion(); if (SIN) especiales(); resultados(); todo();
</script>
</body>
</html>
"""
