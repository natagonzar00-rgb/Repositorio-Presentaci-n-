"""
Visual (un HTML que se abre en el navegador) para ver el dato REAL y una o varias proyecciones:
  - gráfica del histórico (últimos 60 días) y de la proyección por día, con su banda, y las llamadas de fondo;
  - detalle de un día por intervalo de 15 minutos;
  - dos tablas (datos reales, y proyección con su diferencia) por día, por hora o cada 15 minutos.
Todas las curvas van suavizadas.

  python codigo/visual_comparacion.py        real frente a la proyección INICIAL (04/11) y la VIGENTE (05/11) de llamadas, AHT y TMO.
  python codigo/backtest_mes.py              el mes de prueba (octubre): cinco modelos, rellamada a 24 h y 72 h y no solución.
  python codigo/proyeccion_diciembre.py      la proyección hasta el 8 de enero con los días especiales.

Salida: resultados/comparacion/*.html   (un solo archivo cada una, sin conexión a internet)
"""
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
# La "vigente" de esta comparación es la del 05/11 (gradient boosting en llamadas). La del 12/11 (festivos como domingos y regresión lineal fija) ya es otra
# y aún no tiene días reales con los que compararla; el archivo de App_Data es siempre la última.
VIGENTE = RAIZ / "_archivo" / "proyecciones_atencion.antes_festivos_20261112_0728.xlsx"
INICIAL = RAIZ / "_archivo" / "proyecciones_atencion.antes_20261105_0643.xlsx"
CARPETA = RAIZ / "resultados" / "comparacion"
REALES = CARPETA / "real_15min.pkl"
CALIDAD = CARPETA / "real_calidad_15min.pkl"
ERRORES = CARPETA / "modelos_errores.pkl"
SALIDA = CARPETA / "visual_comparacion.html"
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
INTERVALOS = [f"{h:02d}:{m:02d}" for h in range(7, 24) for m in (0, 15, 30, 45) if (h, m) >= (7, 45)]

# Columnas de las tablas (tipo: n = cuenta que suma, s = media en segundos ponderada por llamadas, pct = cociente num/den) y selector de indicadores (dia = lo que se
# dibuja por día; int = lo que se dibuja por intervalo: en las tasas, las cuentas, porque la tasa de 15 minutos es muy ruidosa).
COLUMNAS_BASICAS = [{"id": "ll", "t": "Llamadas", "tipo": "n"}, {"id": "aht", "t": "AHT (s)", "tipo": "s"}, {"id": "tmo", "t": "TMO (s)", "tipo": "s"}]
COLUMNAS_COMPLETAS = COLUMNAS_BASICAS + [
    {"id": "r24", "t": "Rell. 24 h", "tipo": "n"}, {"id": "t24", "t": "Rell. 24 h %", "tipo": "pct", "num": "r24", "den": "ll"},
    {"id": "r72", "t": "Rell. 72 h", "tipo": "n"}, {"id": "t72", "t": "Rell. 72 h %", "tipo": "pct", "num": "r72", "den": "ev72"},
    {"id": "ns", "t": "No solución", "tipo": "n"}, {"id": "tns", "t": "No sol. %", "tipo": "pct", "num": "ns", "den": "resp"}]
CHIPS_BASICOS = [{"id": "ll", "nombre": "Llamadas", "dia": "ll", "int": "ll"}, {"id": "aht", "nombre": "AHT", "dia": "aht", "int": "aht"},
                 {"id": "tmo", "nombre": "TMO", "dia": "tmo", "int": "tmo"}]
CHIPS_COMPLETOS = CHIPS_BASICOS + [{"id": "r24", "nombre": "Rellamada 24 h", "dia": "t24", "int": "r24"}, {"id": "r72", "nombre": "Rellamada 72 h", "dia": "t72", "int": "r72"},
                                   {"id": "ns", "nombre": "No solución", "dia": "tns", "int": "ns"}]


def redondear(x, d=2):
    return None if x is None or pd.isna(x) else round(float(x), d)


def proyeccion(ruta):
    """{fecha: {métrica: [valor por intervalo]}}, más las bandas de llamadas y AHT/TMO si el Excel las trae."""
    iv = pd.read_excel(ruta, "Intervalos")
    iv["Fecha"] = pd.to_datetime(iv["Fecha"])
    iv["Intervalo"] = iv["Intervalo"].astype(str).str[:5]
    out = {}
    for f, g in iv.groupby("Fecha"):
        g = g.set_index("Intervalo").reindex(INTERVALOS)
        out[f.strftime("%Y-%m-%d")] = {
            "ll": [redondear(x, 2) for x in g["Llamadas"]], "aht": [redondear(x, 1) for x in g["AHT"]], "tmo": [redondear(x, 1) for x in g["TMO"]],
            "ll_lo": [redondear(x, 2) for x in g["Llamadas_bajo"]], "ll_hi": [redondear(x, 2) for x in g["Llamadas_alto"]],
            "aht_lo": [redondear(x, 1) for x in g["AHT_bajo"]], "aht_hi": [redondear(x, 1) for x in g["AHT_alto"]],
            "tmo_lo": [redondear(x, 1) for x in g["TMO_bajo"]], "tmo_hi": [redondear(x, 1) for x in g["TMO_alto"]]}
    return out


def reales():
    v = pd.read_pickle(REALES)
    v["Fecha"] = pd.to_datetime(v["Fecha"])
    for c in ("Llamadas", "Suma_AHT", "Suma_TMO"):
        v[c] = pd.to_numeric(v[c])
    iv = v.groupby(["Fecha", "Intervalo"], as_index=False)[["Llamadas", "Suma_AHT", "Suma_TMO"]].sum()
    out = {}
    for f, g in iv.groupby("Fecha"):
        ultimo = g["Intervalo"].max()
        g = g.set_index("Intervalo").reindex(INTERVALOS)
        ll = g["Llamadas"].fillna(0)
        aht = g["Suma_AHT"] / g["Llamadas"].where(g["Llamadas"] > 0)
        tmo = g["Suma_TMO"] / g["Llamadas"].where(g["Llamadas"] > 0)
        out[f.strftime("%Y-%m-%d")] = {"ll": [redondear(x, 0) for x in ll], "aht": [redondear(x, 1) for x in aht], "tmo": [redondear(x, 1) for x in tmo],
                                       "ultimo": ultimo, "completo": ultimo >= "23:30"}
    return out


def historico_real(primer_dia_proyectado, n=60):
    """Los n días reales anteriores al primer día proyectado: llamadas, AHT, TMO y, si hay datos de calidad, rellamada y no solución. Se omiten los días a medias."""
    fin = pd.Timestamp(primer_dia_proyectado) - pd.Timedelta(days=1)
    v = pd.read_pickle(REALES)
    v["Fecha"] = pd.to_datetime(v["Fecha"])
    for c in ("Llamadas", "Suma_AHT", "Suma_TMO"):
        v[c] = pd.to_numeric(v[c])
    d = v.groupby("Fecha").agg(ll=("Llamadas", "sum"), sa=("Suma_AHT", "sum"), st=("Suma_TMO", "sum"), ult=("Intervalo", "max"))
    d = d[(d.index <= fin) & (d.index > fin - pd.Timedelta(days=n)) & (d["ult"] >= "23:30")]
    d["aht"], d["tmo"] = d["sa"] / d["ll"], d["st"] / d["ll"]
    if CALIDAD.exists():
        c = pd.read_pickle(CALIDAD)
        c["Fecha"] = pd.to_datetime(c["Fecha"])
        c = c.groupby("Fecha")[["r24", "ev72", "r72", "resp", "ns"]].sum()
        d = d.join(c)
    filas = []
    for f, r in d.iterrows():
        fila = {"f": f.strftime("%Y-%m-%d"), "ll": redondear(r["ll"], 0), "aht": redondear(r["aht"], 1), "tmo": redondear(r["tmo"], 1)}
        for k in ("r24", "ev72", "r72", "resp", "ns"):
            if k in d.columns:
                fila[k] = redondear(r[k], 0)
        filas.append(fila)
    return filas


def bandas_diarias():
    """Banda de cada indicador por día: percentiles 10 y 90 del cociente real / proyectado de la regresión en las 28 semanas de prueba (modelos_errores.pkl). {} si no existe."""
    if not ERRORES.exists():
        return {}
    h = pd.read_pickle(ERRORES)
    x = h[h["modelo"] == "lineal"].copy()
    x = x[(x["p"] > 0) & (x["r"] > 0)]
    x["c"] = x["r"] / x["p"]
    nombres = {"Llamadas": "ll", "AHT": "aht", "TMO": "tmo", "Rellamada 24 h": "r24", "Rellamada 72 h": "r72", "No solución": "ns"}
    return {nombres[k]: [round(float(g["c"].quantile(0.1)), 3), round(float(g["c"].quantile(0.9)), 3)] for k, g in x.groupby("kpi") if k in nombres}


def construir_html(datos, salida=SALIDA):
    """datos: titulo, subtitulo, intervalos, series [{k, nombre, corto, color}], columnas, chips, serie_defecto, dias [{f, dow, festivo, etiqueta, real, <k>: {...}}], historico, banda, aviso."""
    html = PLANTILLA.replace("/*DATOS*/null", json.dumps(datos, ensure_ascii=False, separators=(",", ":")))
    html = html.replace("<!--TITULO-->", datos["titulo"])
    Path(salida).parent.mkdir(parents=True, exist_ok=True)
    Path(salida).write_text(html, encoding="utf-8")
    return salida


def main():
    real, ini, vig = reales(), proyeccion(INICIAL), proyeccion(VIGENTE)
    fechas = sorted(f for f in set(real) | set(ini) | set(vig) if f in ini or f in vig)
    dias = [{"f": f, "dow": DIAS[pd.Timestamp(f).dayofweek], "festivo": False, "real": real.get(f), "ini": ini.get(f), "vig": vig.get(f)} for f in fechas]
    datos = {"titulo": "Real frente a la proyección inicial y la vigente",
             "subtitulo": "inicial generada 04/11/2026 11:38 (regresión lineal en llamadas) · vigente generada 05/11/2026 07:23 (gradient boosting en llamadas)",
             "intervalos": INTERVALOS, "dias": dias, "generado": time.strftime("%d/%m/%Y %H:%M"), "ultimo_real": max(real), "columnas": COLUMNAS_BASICAS, "chips": CHIPS_BASICOS,
             "serie_defecto": "ini", "historico": historico_real(fechas[0]), "banda": {k: v for k, v in bandas_diarias().items() if k in ("ll", "aht", "tmo")},
             "series": [{"k": "ini", "nombre": "Proyección inicial (04/11)", "corto": "Inicial", "color": "azul"},
                        {"k": "vig", "nombre": "Proyección vigente (05/11)", "corto": "Vigente", "color": "naranja"}]}
    print(f"Visual: {construir_html(datos)}  (reales hasta {datos['ultimo_real']})")


PLANTILLA = r"""<!doctype html>
<html lang="es" data-tema="oscuro">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title><!--TITULO--></title>
<style>
:root {
  --fondo: #f5f4f0; --tarjeta: #ffffff; --tarjeta2: #f0eee8; --borde: #dedbd2; --tinta: #1c1d20; --tinta2: #5b6068; --suave: #8a8f98;
  --real: #138a5c; --azul: #2a78d6; --naranja: #d9541e; --lila: #7a5fc4; --rosa: #c2418a; --amarillo: #a07a00; --gris: #6b7280; --barras: rgba(91,96,104,.20); --rejilla: rgba(0,0,0,.08);
  --bueno: #1e8e5a; --medio: #b7791f; --malo: #c0392b; --acento: #7a5fc4;
}
:root[data-tema="oscuro"] {
  --fondo: #0f1013; --tarjeta: #17181d; --tarjeta2: #1e2027; --borde: #2a2c35; --tinta: #eceef2; --tinta2: #a3a8b3; --suave: #747a86;
  --real: #3ad39a; --azul: #5aa2ff; --naranja: #ff8a5c; --lila: #a78bfa; --rosa: #ff7eb6; --amarillo: #f2d04a; --gris: #a3a8b3; --barras: rgba(160,150,200,.18); --rejilla: rgba(255,255,255,.07);
  --bueno: #4ad69a; --medio: #f0b44c; --malo: #ff6b5b; --acento: #a78bfa;
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--fondo); color: var(--tinta); font: 14px/1.45 "Segoe UI", system-ui, sans-serif; font-variant-numeric: tabular-nums; }
header { position: sticky; top: 0; z-index: 30; background: var(--fondo); border-bottom: 3px solid var(--acento); padding: 12px 24px; display: flex; gap: 14px; align-items: center; flex-wrap: wrap; }
header h1 { font-size: 18px; margin: 0; font-weight: 600; flex: 1 1 340px; }
header h1 small { display: block; font-size: 12px; font-weight: 400; color: var(--tinta2); }
button { font: inherit; color: var(--tinta); background: transparent; border: 1px solid var(--borde); border-radius: 999px; padding: 6px 14px; cursor: pointer; }
button:hover { border-color: var(--acento); }
button.on { background: var(--acento); border-color: var(--acento); color: #fff; }
.segmento { display: inline-flex; gap: 2px; background: var(--tarjeta2); border: 1px solid var(--borde); border-radius: 999px; padding: 3px; flex-wrap: wrap; }
.segmento button { border: 0; padding: 5px 13px; }
.rotulo { font-size: 11px; color: var(--tinta2); text-transform: uppercase; letter-spacing: .04em; margin-right: 6px; }
main { max-width: 1400px; margin: 0 auto; padding: 18px 24px 40px; display: grid; gap: 16px; grid-template-columns: minmax(0, 1fr); }
.tarjeta { background: var(--tarjeta); border: 1px solid var(--borde); border-radius: 16px; padding: 16px 18px; box-shadow: 0 1px 2px rgba(0,0,0,.12); }
.tarjeta h2 { margin: 0 0 2px; font-size: 15px; font-weight: 600; }
.nota { color: var(--tinta2); font-size: 12.5px; margin: 0 0 12px; }
.barra { display: flex; flex-wrap: wrap; gap: 10px 18px; align-items: center; margin-bottom: 10px; }
.dias { display: flex; gap: 6px; overflow-x: auto; padding-bottom: 6px; margin-top: 10px; }
.dia { flex: 0 0 auto; min-width: 54px; text-align: center; border: 1px solid var(--borde); background: var(--tarjeta2); border-radius: 10px; padding: 4px 6px; cursor: pointer; }
.dia:hover { border-color: var(--acento); }
.dia.on { border-color: var(--acento); box-shadow: inset 0 0 0 1px var(--acento); background: var(--tarjeta); }
.dia .d { font-size: 10px; color: var(--tinta2); text-transform: capitalize; }
.dia .n { font-size: 16px; font-weight: 600; line-height: 1.1; }
.dia .f { font-size: 9px; color: var(--malo); }
.kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; }
.kpi { border: 1px solid var(--borde); border-radius: 14px; padding: 12px 14px; background: var(--tarjeta2); border-left: 4px solid var(--c); }
.kpi .e { font-size: 12px; color: var(--tinta2); }
.kpi .g { font-size: 26px; font-weight: 600; line-height: 1.2; }
.kpi .p { font-size: 12.5px; color: var(--tinta2); }
.ok { color: var(--bueno); font-weight: 600; } .md { color: var(--medio); font-weight: 600; } .ml { color: var(--malo); font-weight: 600; }
.leyenda { display: flex; flex-wrap: wrap; gap: 8px 16px; margin-top: 8px; justify-content: center; }
.leyenda button { border: 0; padding: 2px 6px; display: inline-flex; align-items: center; gap: 7px; font-size: 12.5px; color: var(--tinta2); }
.leyenda button.off { opacity: .35; text-decoration: line-through; }
.sw { width: 22px; height: 0; border-top: 3px solid var(--c); display: inline-block; }
.sw.disc { border-top-style: dashed; }
.sw.cuadro { height: 10px; width: 14px; border: 0; background: var(--c); border-radius: 3px; opacity: .55; }
.grafica { position: relative; }
svg { display: block; width: 100%; height: auto; }
.tip { position: absolute; pointer-events: none; z-index: 5; background: var(--tarjeta); border: 1px solid var(--borde); border-radius: 10px; padding: 8px 10px; font-size: 12.5px; box-shadow: 0 6px 22px rgba(0,0,0,.35); min-width: 200px; display: none; }
.tip b { display: block; margin-bottom: 4px; }
.tip i { display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 6px; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th { text-align: right; font-size: 11px; text-transform: uppercase; letter-spacing: .03em; color: var(--tinta2); background: var(--tarjeta2); padding: 7px 10px; font-weight: 600; position: sticky; top: 0; z-index: 2; white-space: nowrap; }
td { text-align: right; padding: 5px 10px; border-bottom: 1px solid var(--borde); vertical-align: top; white-space: nowrap; }
th:first-child, td:first-child { text-align: left; position: sticky; left: 0; background: var(--tarjeta); z-index: 1; font-weight: 600; }
th:first-child { background: var(--tarjeta2); z-index: 3; }
tr.fila.sel td:first-child { box-shadow: inset 3px 0 0 var(--acento); }
tr.fila.clic { cursor: pointer; } tr.fila.clic:hover td { background: color-mix(in srgb, var(--acento) 8%, var(--tarjeta)); }
td small { display: block; font-size: 11px; line-height: 1.1; }
tfoot td { position: sticky; bottom: 0; background: var(--tarjeta); border-top: 2px solid var(--tinta2); font-weight: 600; z-index: 2; }
.scroll { max-height: 560px; overflow: auto; border-radius: 10px; }
.nav { display: inline-flex; align-items: center; gap: 8px; }
.nav button { padding: 3px 12px; }
.nav b { min-width: 190px; text-align: center; font-weight: 600; text-transform: capitalize; }
@media (max-width: 760px) { main { padding: 12px; } header { padding: 10px 12px; } }
</style>
</head>
<body>
<header>
  <h1 id="h1">Visual<small id="sub"></small></h1>
  <div><span class="rotulo">Proyección que se muestra</span><div class="segmento" id="selSerie"></div></div>
  <button id="tema">Tema: oscuro</button>
</header>
<main>
  <section class="tarjeta">
    <div class="barra"><span class="rotulo">Indicador</span><div class="segmento" id="selChip"></div></div>
    <h2 id="tituloHist"></h2>
    <p class="nota" id="notaHist"></p>
    <div class="grafica" id="graficaHist"></div>
    <div class="tip" id="tipHist"></div>
    <div class="leyenda" id="leyenda"></div>
    <div class="dias" id="dias"></div>
  </section>
  <section class="tarjeta"><div class="kpis" id="kpis"></div></section>
  <section class="tarjeta">
    <div class="barra"><h2 id="tituloDia" style="margin:0"></h2></div>
    <p class="nota" id="notaDia"></p>
    <div class="grafica" id="graficaDia"></div>
    <div class="tip" id="tipDia"></div>
  </section>
  <section class="tarjeta">
    <div class="barra">
      <span class="rotulo">Detalle de las tablas</span>
      <div class="segmento" id="selNivel"><button data-n="dias">Por día</button><button data-n="horas">Por hora</button><button data-n="q" class="on">Cada 15 minutos</button></div>
      <span class="nav" id="nav"><button id="ant">‹</button><b id="diaTabla"></b><button id="sig">›</button></span>
    </div>
    <p class="nota" id="notaTabla"></p>
  </section>
  <section class="tarjeta" id="secReal">
    <h2>Datos reales</h2>
    <p class="nota">Las tasas son rellamadas / llamadas (24 h), rellamadas / evaluadas (72 h) y no soluciones / respuestas de la encuesta.</p>
    <div class="scroll"><table id="tablaReal"></table></div>
  </section>
  <section class="tarjeta">
    <h2 id="tituloPred">Proyección y diferencia</h2>
    <p class="nota" id="notaPred"></p>
    <div class="scroll"><table id="tablaPred"></table></div>
  </section>
</main>
<script>
const D = /*DATOS*/null;
const C = D.columnas, CH = D.chips, S = D.series, IV = D.intervalos, H = D.historico || [], $ = id => document.getElementById(id);
const COLC = Object.fromEntries(C.map(c => [c.id, c]));
const NUM = ["ll", "r24", "ev72", "r72", "resp", "ns"];
const fmt = (x, d = 0) => x == null || isNaN(x) ? "—" : x.toLocaleString("es-ES", {minimumFractionDigits: d, maximumFractionDigits: d});
const pct = (x, d = 1) => x == null || isNaN(x) ? "—" : (x >= 0 ? "+" : "−") + Math.abs(100 * x).toLocaleString("es-ES", {minimumFractionDigits: d, maximumFractionDigits: d}) + " %";
const pp = (x, d = 1) => x == null || isNaN(x) ? "—" : (x >= 0 ? "+" : "−") + Math.abs(100 * x).toLocaleString("es-ES", {minimumFractionDigits: d, maximumFractionDigits: d}) + " pp";
const fecha = f => f.split("-").reverse().join("/");
const MES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
const corta = f => `${+f.slice(8)} ${MES[+f.slice(5, 7) - 1]}`;
const colorDe = s => `var(--${s.color})`;
const SINREAL = !!D.sin_real;  // proyección de fechas futuras: no hay dato real con el que comparar
const estado = {chip: 0, dia: Math.max(0, D.dias.findIndex(d => d.real)), serie: D.serie_defecto || S[0].k, nivel: "q", vis: {real: true, banda: true, barras: true}};
S.forEach(s => estado.vis[s.k] = true);
$("h1").firstChild.textContent = D.titulo; $("sub").textContent = D.subtitulo;
const ULT = IV.length - 1;
const srcDe = (d, quien) => quien === "real" ? d.real : d[quien];

// ---- curvas suavizadas (interpolación cúbica monótona: no se pasa de los datos)
function rutaSuave(p) {
  const n = p.length; if (n === 0) return ""; if (n === 1) return `M${p[0][0]},${p[0][1]}`;
  if (n === 2) return `M${p[0][0]},${p[0][1]}L${p[1][0]},${p[1][1]}`;
  const dx = [], m = [], t = [];
  for (let i = 0; i < n - 1; i++) { dx[i] = p[i + 1][0] - p[i][0] || 1e-9; m[i] = (p[i + 1][1] - p[i][1]) / dx[i]; }
  t[0] = m[0]; t[n - 1] = m[n - 2];
  for (let i = 1; i < n - 1; i++) t[i] = m[i - 1] * m[i] <= 0 ? 0 : (m[i - 1] + m[i]) / 2;
  for (let i = 0; i < n - 1; i++) { if (m[i] === 0) { t[i] = t[i + 1] = 0; } else { const a = t[i] / m[i], b = t[i + 1] / m[i], s = a * a + b * b; if (s > 9) { const k = 3 / Math.sqrt(s); t[i] = k * a * m[i]; t[i + 1] = k * b * m[i]; } } }
  let d = `M${p[0][0]},${p[0][1]}`;
  for (let i = 0; i < n - 1; i++) { const h = dx[i]; d += `C${p[i][0] + h / 3},${p[i][1] + t[i] * h / 3} ${p[i + 1][0] - h / 3},${p[i + 1][1] - t[i + 1] * h / 3} ${p[i + 1][0]},${p[i + 1][1]}`; }
  return d;
}
// trozos continuos de una serie (los huecos con null cortan la línea)
function trozos(vals, X, Y) { const out = []; let cur = []; vals.forEach((v, i) => { if (v == null || isNaN(v)) { if (cur.length) out.push(cur); cur = []; } else cur.push([X(i), Y(v)]); }); if (cur.length) out.push(cur); return out; }
function trazo(vals, X, Y, color, dash, grosor) { return trozos(vals, X, Y).map(t => `<path d="${rutaSuave(t)}" fill="none" stroke="${color}" stroke-width="${grosor}" ${dash ? 'stroke-dasharray="6 4"' : ""} stroke-linecap="round"/>`).join(""); }
function suavizar(arr) { return arr.map((v, i) => { if (v == null) return null; let s = 0, n = 0; for (let k = i - 1; k <= i + 1; k++) if (arr[k] != null) { s += arr[k]; n++; } return n ? s / n : v; }); }

// ---- agregación: cuentas suman; AHT y TMO se ponderan por las llamadas de la misma serie; las tasas son cocientes
function acumulador() {
  const a = {n: Object.fromEntries(NUM.map(k => [k, 0])), hay: {}, wa: 0, sa: 0, wt: 0, st: 0};
  a.add = (src, i0, i1) => {
    if (!src) return a;
    for (let i = i0; i <= i1; i++) {
      NUM.forEach(k => { if (src[k] && src[k][i] != null) { a.n[k] += src[k][i]; a.hay[k] = true; } });
      const l = src.ll ? src.ll[i] : null;
      if (l > 0) { if (src.aht && src.aht[i] != null) { a.wa += l; a.sa += l * src.aht[i]; } if (src.tmo && src.tmo[i] != null) { a.wt += l; a.st += l * src.tmo[i]; } }
    }
    return a;
  };
  a.fin = () => {
    const m = {};
    NUM.forEach(k => m[k] = a.hay[k] ? a.n[k] : null);
    m.aht = a.wa > 0 ? a.sa / a.wa : null; m.tmo = a.wt > 0 ? a.st / a.wt : null;
    C.filter(c => c.tipo === "pct").forEach(c => m[c.id] = m[c.den] > 0 && m[c.num] != null ? m[c.num] / m[c.den] : null);
    return m;
  };
  return a;
}
const agg = (src, a, b) => src ? acumulador().add(src, a, b).fin() : null;
const aggSegs = (src_de, segs) => { const ac = acumulador(); segs.forEach(([d, a, b]) => { const s = src_de(d); if (s) ac.add(s, a, b); }); return ac.fin(); };

// ---- diferencias: cuentas en %, tasas en puntos
function dif(c, p, r) { if (p == null || r == null) return null; return COLC[c].tipo === "pct" ? p - r : (r === 0 ? null : (p - r) / r); }
function claseDif(c, e) { if (e == null) return ""; const x = Math.abs(e), t = COLC[c].tipo === "pct" ? [0.01, 0.03] : [0.05, 0.15]; return x < t[0] ? "ok" : x < t[1] ? "md" : "ml"; }
const txtDif = (c, e) => COLC[c].tipo === "pct" ? pp(e) : pct(e);
function fmtCol(c, v) { const t = COLC[c].tipo; return v == null ? "—" : t === "pct" ? fmt(100 * v, 1) + " %" : fmt(v, 0); }
function valorDia(d, quien, chip) { const s = srcDe(d, quien); return s ? agg(s, 0, ULT)[chip.dia] : null; }
function valorHist(h, chip) { const c = chip.dia; if (c === "ll" || c === "aht" || c === "tmo") return h[c]; const col = COLC[c]; return h[col.den] > 0 && h[col.num] != null ? h[col.num] / h[col.den] : null; }
const fmtChip = (chip, v) => fmtCol(chip.dia, v);
const etq = d => d.etiqueta ? ` · ${d.etiqueta}` : (d.festivo ? " · festivo" : "");

function selectores() {
  $("selChip").innerHTML = CH.map((c, i) => `<button data-i="${i}" class="${i === estado.chip ? "on" : ""}">${c.nombre}</button>`).join("");
  $("selChip").querySelectorAll("button").forEach(b => b.onclick = () => { estado.chip = +b.dataset.i; todo(); });
  $("selSerie").innerHTML = S.map(s => `<button data-k="${s.k}" class="${s.k === estado.serie ? "on" : ""}">${s.corto}</button>`).join("");
  $("selSerie").querySelectorAll("button").forEach(b => b.onclick = () => { estado.serie = b.dataset.k; todo(); });
  $("selNivel").querySelectorAll("button").forEach(b => { b.classList.toggle("on", b.dataset.n === estado.nivel); b.onclick = () => { estado.nivel = b.dataset.n; todo(); }; });
}

// ---- histórico y proyección por día (como la gráfica de "AHT diario: los últimos 60 días y lo que viene")
function graficaHist() {
  const ch = CH[estado.chip], nH = H.length, nP = D.dias.length, n = nH + nP, W = 1000, Ht = 340, pi = 58, pd = 14, ps = 16, pb = 34;
  const ser = S.find(s => s.k === estado.serie);
  const hist = H.map(h => valorHist(h, ch));
  const real = D.dias.map(d => d.real ? valorDia(d, "real", ch) : null);
  const proy = S.map(s => ({s, v: D.dias.map(d => srcDe(d, s.k) ? valorDia(d, s.k, ch) : null)}));
  const banda = D.banda && D.banda[ch.id];
  const sel = proy.find(x => x.s.k === estado.serie).v;
  const lo = banda ? sel.map(v => v == null ? null : v * banda[0]) : null, hi = banda ? sel.map(v => v == null ? null : v * banda[1]) : null;
  const llH = H.map(h => h.ll), llP = D.dias.map(d => { const s = d.real || srcDe(d, estado.serie); return s ? agg(s, 0, ULT).ll : null; });
  const vals = [...hist, ...real, ...proy.flatMap(x => estado.vis[x.s.k] ? x.v : [])];
  if (estado.vis.banda && banda) vals.push(...lo.filter(x => x != null), ...hi.filter(x => x != null));
  const vv = vals.filter(x => x != null);
  let mn = Math.min(...vv), mx = Math.max(...vv); const pad = (mx - mn) * .1 || 1; mn = ch.dia === "ll" ? 0 : mn - pad * 2.2; mx += pad;
  const X = i => pi + (W - pi - pd) * (n === 1 ? .5 : i / (n - 1)), Y = v => ps + (Ht - ps - pb) * (1 - (v - mn) / (mx - mn));
  let s = `<svg viewBox="0 0 ${W} ${Ht}" id="svgHist">`;
  for (let t = 0; t <= 4; t++) { const v = mn + (mx - mn) * t / 4, y = Y(v); s += `<line x1="${pi}" x2="${W - pd}" y1="${y}" y2="${y}" stroke="var(--rejilla)"/><text x="${pi - 8}" y="${y + 4}" text-anchor="end" font-size="11" fill="var(--suave)">${fmtChip(ch, v)}</text>`; }
  const fechas = [...H.map(h => h.f), ...D.dias.map(d => d.f)];
  fechas.forEach((f, i) => { if (i % 7 === 0 || i === n - 1) s += `<text x="${X(i)}" y="${Ht - 12}" text-anchor="middle" font-size="10.5" fill="var(--suave)">${corta(f)}</text>`; });
  if (nH) s += `<line x1="${X(nH - .5)}" x2="${X(nH - .5)}" y1="${ps}" y2="${Ht - pb}" stroke="var(--tinta2)" stroke-dasharray="3 4"/><text x="${X(nH - .5) + 6}" y="${ps + 11}" font-size="11" fill="var(--tinta2)">Inicio de la proyección</text>`;
  s += `<rect x="${X(nH + estado.dia) - (W - pi - pd) / n / 2}" y="${ps}" width="${(W - pi - pd) / n}" height="${Ht - ps - pb}" fill="var(--acento)" fill-opacity=".13"/>`;
  if (estado.vis.barras) {
    const todos = [...llH, ...llP].filter(x => x != null), mb = Math.max(...todos), ancho = Math.max(2, (W - pi - pd) / n * .6);
    [...llH, ...llP].forEach((b, i) => { if (b == null) return; const h = (Ht - ps - pb) * .26 * b / mb; s += `<rect x="${X(i) - ancho / 2}" y="${Ht - pb - h}" width="${ancho}" height="${h}" rx="1.5" fill="${i >= nH ? "var(--acento)" : "var(--barras)"}" fill-opacity="${i >= nH ? .28 : 1}"/>`; });
  }
  if (estado.vis.banda && banda) {
    const up = [], dn = []; sel.forEach((v, i) => { if (v != null) { up.push([X(nH + i), Y(hi[i])]); dn.unshift([X(nH + i), Y(lo[i])]); } });
    if (up.length > 1) s += `<path d="${rutaSuave(up)}${rutaSuave(dn).replace(/^M/, "L")}Z" fill="${colorDe(ser)}" fill-opacity=".14"/>`;
  }
  proy.forEach(x => { if (estado.vis[x.s.k]) s += trazo(x.v, i => X(nH + i), Y, colorDe(x.s), true, x.s.k === estado.serie ? 2.4 : 1.6); });
  const realTodo = [...hist, ...real];
  if (estado.vis.real) {
    s += trazo(realTodo, X, Y, "var(--real)", false, 2.4);
    realTodo.forEach((v, i) => { if (v != null) s += `<circle cx="${X(i)}" cy="${Y(v)}" r="2.4" fill="var(--real)"/>`; });
  }
  if (estado.vis[estado.serie]) sel.forEach((v, i) => { if (v != null) s += `<circle cx="${X(nH + i)}" cy="${Y(v)}" r="3" fill="var(--tarjeta)" stroke="${colorDe(ser)}" stroke-width="1.8"/>`; });
  s += `<line id="guiaHist" x1="0" x2="0" y1="${ps}" y2="${Ht - pb}" stroke="var(--tinta2)" stroke-dasharray="2 3" style="display:none"/></svg>`;
  $("graficaHist").innerHTML = s;
  const svg = $("svgHist"), tip = $("tipHist");
  const idx = ev => { const r = svg.getBoundingClientRect(); return Math.max(0, Math.min(n - 1, Math.round(((ev.clientX - r.left) / r.width * W - pi) / (W - pi - pd) * (n - 1)))); };
  svg.onmousemove = ev => {
    const i = idx(ev), g = $("guiaHist"); g.setAttribute("x1", X(i)); g.setAttribute("x2", X(i)); g.style.display = "";
    const esP = i >= nH, d = esP ? D.dias[i - nH] : null, rv = realTodo[i];
    let h = `<b>${esP ? d.dow + " " + fecha(d.f) + etq(d) : "real · " + fecha(H[i].f)}</b>` + (rv != null ? `<div><i style="background:var(--real)"></i>Real: <b style="display:inline">${fmtChip(ch, rv)}</b></div>` : "");
    if (esP) proy.forEach(x => { const v = x.v[i - nH]; if (v == null) return; const e = dif(ch.dia, v, rv); h += `<div><i style="background:${colorDe(x.s)}"></i>${x.s.corto}: <b style="display:inline">${fmtChip(ch, v)}</b>${e == null ? "" : ` <span class="${claseDif(ch.dia, e)}">(${txtDif(ch.dia, e)})</span>`}</div>`; });
    if (esP && banda && sel[i - nH] != null) h += `<div style="color:var(--tinta2)">Banda (${ser.corto}): ${fmtChip(ch, lo[i - nH])} – ${fmtChip(ch, hi[i - nH])}</div>`;
    tip.innerHTML = h; tip.style.display = "block";
    const caja = $("graficaHist").getBoundingClientRect(); tip.style.left = Math.min(ev.clientX - caja.left + 14, caja.width - 225) + "px"; tip.style.top = (ev.clientY - caja.top + 14) + "px";
  };
  svg.onmouseleave = () => { tip.style.display = "none"; $("guiaHist").style.display = "none"; };
  svg.onclick = ev => { const i = idx(ev); if (i >= nH) { estado.dia = i - nH; todo(); } };
  $("tituloHist").textContent = `${ch.nombre}: ${nH ? "los " + nH + " últimos días y " : ""}lo que viene`;
  $("notaHist").textContent = `Línea verde continua: real. Líneas discontinuas: proyección de cada modelo${banda ? "; la banda (percentiles 10 a 90 de lo que falló la regresión en 28 semanas de prueba) es la de " + ser.corto : ""}. Barras: llamadas atendidas (en lila, las proyectadas). Pulsa un día proyectado para ver su detalle.`;
  const L = (k, color, et, tipo) => `<button class="${estado.vis[k] ? "" : "off"}" data-k="${k}" style="--c:${color}"><span class="sw ${tipo}"></span>${et}</button>`;
  $("leyenda").innerHTML = L("real", "var(--real)", "Real", "") + S.map(sr => L(sr.k, colorDe(sr), sr.nombre, "disc")).join("") + (banda ? L("banda", colorDe(ser), "Banda p10–p90", "cuadro") : "") + L("barras", "var(--suave)", "Llamadas", "cuadro");
  $("leyenda").querySelectorAll("button").forEach(b => b.onclick = () => { estado.vis[b.dataset.k] = !estado.vis[b.dataset.k]; graficaHist(); graficaDia(); });
  $("dias").innerHTML = D.dias.map((d, i) => `<div class="dia ${i === estado.dia ? "on" : ""}" data-i="${i}"><div class="d">${d.dow.slice(0, 3)}</div><div class="n">${+d.f.slice(8)}</div>${d.etiqueta ? `<div class="f" style="color:var(--acento);max-width:84px;white-space:normal;line-height:1.1">${d.etiqueta}</div>` : (d.festivo ? '<div class="f">festivo</div>' : "")}</div>`).join("");
  $("dias").querySelectorAll(".dia").forEach(e => e.onclick = () => { estado.dia = +e.dataset.i; todo(); });
}

function tarjetas() {
  const d = D.dias[estado.dia], ch = CH[estado.chip], r = d.real ? valorDia(d, "real", ch) : null;
  let h = SINREAL ? `<div class="kpi" style="--c:var(--acento)"><div class="e">${d.dow} ${fecha(d.f)}</div><div class="g" style="font-size:18px">${d.etiqueta || (d.festivo ? "Festivo" : "Día normal")}</div><div class="p">${ch.nombre}</div></div>`
    : `<div class="kpi" style="--c:var(--real)"><div class="e">Real · ${d.dow} ${fecha(d.f)}${d.festivo ? " (festivo)" : ""}</div><div class="g">${fmtChip(ch, r)}</div><div class="p">${ch.nombre}</div></div>`;
  S.forEach(s => { const v = srcDe(d, s.k) ? valorDia(d, s.k, ch) : null, e = dif(ch.dia, v, r);
    h += `<div class="kpi" style="--c:${colorDe(s)}"><div class="e">${s.nombre}</div><div class="g">${fmtChip(ch, v)}</div><div class="p">${e == null ? (SINREAL ? "proyectado" : "sin dato real para comparar") : `<span class="${claseDif(ch.dia, e)}">${txtDif(ch.dia, e)}</span> frente al real`}</div></div>`; });
  $("kpis").innerHTML = h;
}

// ---- detalle del día por intervalo de 15 minutos
function graficaDia() {
  const d = D.dias[estado.dia], ch = CH[estado.chip], k0 = ch.int, W = 1000, Ht = 330, pi = 52, pd = 14, ps = 14, pb = 30, n = IV.length;
  const f = a => a;  // sin promediar: los datos se dibujan tal cual (solo la línea es curva)
  const real = d.real ? f(d.real[k0]) : null;
  const conBanda = S.find(s => d[s.k] && d[s.k][k0 + "_lo"] && d[s.k][k0 + "_lo"].some(x => x != null));
  const lo = conBanda ? f(d[conBanda.k][k0 + "_lo"]) : null, hi = conBanda ? f(d[conBanda.k][k0 + "_hi"]) : null;
  const series = S.map(s => ({s, v: d[s.k] && d[s.k][k0] ? f(d[s.k][k0]) : null}));
  const vals = [];
  if (real) real.forEach(x => x != null && vals.push(x));
  series.forEach(x => { if (x.v && estado.vis[x.s.k]) x.v.forEach(y => y != null && vals.push(y)); });
  if (estado.vis.banda && lo) lo.forEach(x => x != null && vals.push(x)), hi.forEach(x => x != null && vals.push(x));
  let mn = Math.min(...vals), mx = Math.max(...vals); const pad = (mx - mn) * .08 || 1; mn = (k0 === "aht" || k0 === "tmo") ? mn - pad : 0; mx += pad;
  const X = k => pi + (W - pi - pd) * k / (n - 1), Y = v => ps + (Ht - ps - pb) * (1 - (v - mn) / (mx - mn));
  let s = `<svg viewBox="0 0 ${W} ${Ht}" id="svgDia">`;
  for (let t = 0; t <= 4; t++) { const v = mn + (mx - mn) * t / 4, y = Y(v); s += `<line x1="${pi}" x2="${W - pd}" y1="${y}" y2="${y}" stroke="var(--rejilla)"/><text x="${pi - 8}" y="${y + 4}" text-anchor="end" font-size="11" fill="var(--suave)">${fmt(v, 0)}</text>`; }
  IV.forEach((t, k) => { if (t.endsWith(":00")) s += `<text x="${X(k)}" y="${Ht - 8}" text-anchor="middle" font-size="11" fill="var(--suave)">${t.slice(0, 2)} h</text>`; });
  if (estado.vis.banda && lo) { const up = [], dn = []; for (let k = 0; k < n; k++) if (lo[k] != null) { up.push([X(k), Y(hi[k])]); dn.unshift([X(k), Y(lo[k])]); } if (up.length > 1) s += `<path d="${rutaSuave(up)}${rutaSuave(dn).replace(/^M/, "L")}Z" fill="${colorDe(conBanda)}" fill-opacity=".14"/>`; }
  series.forEach(x => { if (x.v && estado.vis[x.s.k]) s += trazo(x.v, X, Y, colorDe(x.s), true, 2); });
  if (estado.vis.real && real) s += trazo(real, X, Y, "var(--real)", false, 2.6);
  s += `<line id="guiaDia" x1="0" x2="0" y1="${ps}" y2="${Ht - pb}" stroke="var(--tinta2)" stroke-dasharray="2 3" style="display:none"/></svg>`;
  $("graficaDia").innerHTML = s;
  const svg = $("svgDia"), tip = $("tipDia");
  svg.onmousemove = ev => {
    const r = svg.getBoundingClientRect(), x = (ev.clientX - r.left) / r.width * W, k = Math.max(0, Math.min(n - 1, Math.round((x - pi) / (W - pi - pd) * (n - 1))));
    const g = $("guiaDia"); g.setAttribute("x1", X(k)); g.setAttribute("x2", X(k)); g.style.display = "";
    const dd = (k0 === "aht" || k0 === "tmo") ? 0 : 1, rv = d.real && d.real[k0] ? d.real[k0][k] : null;
    let h = `<b>${IV[k]}</b>` + (rv != null ? `<div><i style="background:var(--real)"></i>Real: <b style="display:inline">${fmt(rv, dd)}</b></div>` : "");
    S.forEach(sr => { const v = d[sr.k] && d[sr.k][k0] && d[sr.k][k0][k]; if (v == null) return; const e = rv ? (v - rv) / rv : null;
      h += `<div><i style="background:${colorDe(sr)}"></i>${sr.corto}: <b style="display:inline">${fmt(v, dd)}</b>${e == null ? "" : ` <span class="${claseDif("ll", e)}">(${pct(e, 0)})</span>`}</div>`; });
    tip.innerHTML = h; tip.style.display = "block";
    const caja = $("graficaDia").getBoundingClientRect(); tip.style.left = Math.min(ev.clientX - caja.left + 14, caja.width - 225) + "px"; tip.style.top = (ev.clientY - caja.top + 14) + "px";
  };
  svg.onmouseleave = () => { tip.style.display = "none"; $("guiaDia").style.display = "none"; };
  const nombreK = {ll: "Llamadas", aht: "AHT (s)", tmo: "TMO (s)", r24: "Rellamadas a 24 h", r72: "Rellamadas a 72 h", ns: "No soluciones"}[k0];
  $("tituloDia").textContent = `${nombreK} cada 15 minutos · ${d.dow} ${fecha(d.f)}${d.etiqueta ? " · " + d.etiqueta : ""}`;
  $("notaDia").textContent = (["r24", "r72", "ns"].includes(k0) ? "A 15 minutos la tasa es muy ruidosa (hay pocos eventos por tramo), por eso aquí se dibujan las cuentas; las tasas están en las tablas. " : "");
}

// ---- tablas: por día, por hora o cada 15 minutos del día elegido
function filasTabla() {
  const d = D.dias[estado.dia];
  if (estado.nivel === "dias") return D.dias.map((x, i) => ({et: `${x.dow.slice(0, 3)} ${fecha(x.f).slice(0, 5)}${etq(x)}`, segs: [[x, 0, ULT]], dia: i}));
  if (estado.nivel === "horas") {
    return [...new Set(IV.map(t => +t.slice(0, 2)))].map(H2 => { const a = IV.findIndex(t => +t.slice(0, 2) === H2), b = IV.length - 1 - [...IV].reverse().findIndex(t => +t.slice(0, 2) === H2);
      return {et: `${String(H2).padStart(2, "0")}:00 – ${String(H2).padStart(2, "0")}:59`, segs: [[d, a, b]]}; });
  }
  return IV.map((t, k) => ({et: t, segs: [[d, k, k]]}));
}
function tabla(tipo) {
  const filas = filasTabla(), d = D.dias[estado.dia], quien = tipo === "real" ? "real" : estado.serie, serie = S.find(s => s.k === estado.serie);
  let h = `<thead><tr><th>${estado.nivel === "dias" ? "Día" : estado.nivel === "horas" ? "Hora" : "Tramo"}</th>${C.map(c => `<th>${c.t}</th>`).join("")}</tr></thead><tbody>`;
  const celdas = (m, r) => C.map(c => {
    const v = m[c.id];
    if (tipo === "real") return `<td>${fmtCol(c.id, v)}</td>`;
    const e = r ? dif(c.id, v, r[c.id]) : null, abs = v != null && r && r[c.id] != null ? v - r[c.id] : null;
    const tit = abs == null ? "" : `Real ${fmtCol(c.id, r[c.id])} · Proyectado ${fmtCol(c.id, v)} · Diferencia ${COLC[c.id].tipo === "pct" ? fmt(100 * abs, 2) + " puntos" : fmt(abs, 1)}`;
    return `<td title="${tit}">${fmtCol(c.id, v)}<small class="${claseDif(c.id, e)}">${e == null ? "" : txtDif(c.id, e)}</small></td>`;
  }).join("");
  filas.forEach(f => {
    const m = aggSegs(x => srcDe(x, quien), f.segs), r = tipo === "real" ? null : aggSegs(x => x.real, f.segs);
    h += `<tr class="fila ${estado.nivel === "dias" ? "clic" : ""} ${estado.nivel === "dias" && f.dia === estado.dia ? "sel" : ""}" ${estado.nivel === "dias" ? `data-dia="${f.dia}"` : ""}><td>${f.et}</td>${celdas(m, r)}</tr>`;
  });
  const total = estado.nivel === "dias" ? D.dias.map(x => [x, 0, ULT]) : [[d, 0, ULT]];
  const m = aggSegs(x => srcDe(x, quien), total), r = tipo === "real" ? null : aggSegs(x => x.real, total);
  h += `</tbody><tfoot><tr><td>${estado.nivel === "dias" ? "TOTAL" : "TOTAL del día"}</td>${celdas(m, r)}</tr></tfoot>`;
  $(tipo === "real" ? "tablaReal" : "tablaPred").innerHTML = h;
  if (tipo !== "real") $("tituloPred").textContent = (SINREAL ? "Proyección" : "Proyección y diferencia") + ` · ${serie.nombre}`;
  document.querySelectorAll(`#${tipo === "real" ? "tablaReal" : "tablaPred"} tr.clic`).forEach(tr => tr.onclick = () => { estado.dia = +tr.dataset.dia; todo(); });
}
function detalle() {
  const d = D.dias[estado.dia];
  $("diaTabla").textContent = `${d.dow} ${fecha(d.f)}${d.etiqueta ? " · " + d.etiqueta : ""}`;
  $("nav").style.display = estado.nivel === "dias" ? "none" : "";
  $("notaTabla").textContent = estado.nivel === "dias" ? "Todos los días; pulsa uno para elegirlo." : `Día elegido: ${d.dow} ${fecha(d.f)}. Cambia de día con las flechas, con la tira de días de arriba o con las flechas del teclado.`;
  $("notaPred").textContent = SINREAL ? "Valores proyectados." : "Cada celda muestra lo proyectado y, debajo, la diferencia con lo real: en cuentas, % sobre lo real; en tasas, puntos porcentuales. Verde: menos de 5 % (1 punto en tasas); ámbar: hasta 15 % (3 puntos); rojo: más. Pasa el ratón para ver la diferencia en valor absoluto.";
}

function todo() {
  selectores(); graficaHist(); tarjetas(); graficaDia(); detalle();
  $("secReal").style.display = SINREAL ? "none" : "";
  if (!SINREAL) tabla("real");
  tabla("pred");
}
const mover = k => { estado.dia = Math.max(0, Math.min(D.dias.length - 1, estado.dia + k)); todo(); };
$("ant").onclick = () => mover(-1); $("sig").onclick = () => mover(1);
$("tema").onclick = () => { const o = document.documentElement.dataset.tema === "oscuro"; document.documentElement.dataset.tema = o ? "claro" : "oscuro"; $("tema").textContent = "Tema: " + (o ? "claro" : "oscuro"); };
window.addEventListener("keydown", e => { if (e.key === "ArrowRight") mover(1); if (e.key === "ArrowLeft") mover(-1); });
todo();
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
