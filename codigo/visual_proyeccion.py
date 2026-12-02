"""
Una sola gráfica, con los datos de ahora: los 60 últimos días reales (línea continua) y la proyección vigente (línea discontinua con su banda), con las llamadas
atendidas como barras de fondo. Se elige el indicador: llamadas, AHT o TMO.

Lee el Excel de la proyección vigente (App_Data/proyecciones/proyecciones_atencion.xlsx, hoja Diario): sus días reales y sus días proyectados con la banda p10-p90.

Uso (desde C:\\Prediccion):   python codigo/visual_proyeccion.py
Salida: resultados/comparacion/visual_proyeccion.html   (un solo archivo, sin conexión a internet)
"""
import json
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
EXCEL = RAIZ / "App_Data" / "proyecciones" / "proyecciones_atencion.xlsx"
SALIDA = RAIZ / "resultados" / "comparacion" / "visual_proyeccion.html"


def r(x, d=1):
    return None if pd.isna(x) else round(float(x), d)


def main():
    d = pd.read_excel(EXCEL, "Diario")
    res = pd.read_excel(EXCEL, "Resumen").set_index("Clave")["Valor"]
    real = d[d["Tipo"] == "Real"].tail(60)
    proy = d[d["Tipo"] != "Real"]
    datos = {
        "generado": str(res["Generado"]), "modelos": {"Llamadas": str(res["Modelo llamadas"]), "AHT": str(res["Modelo AHT"]), "TMO": str(res["Modelo TMO"])},
        "real": [{"f": str(x["Fecha"])[:10], "ll": r(x["Llamadas"], 0), "aht": r(x["AHT"]), "tmo": r(x["TMO"])} for _, x in real.iterrows()],
        "proy": [{"f": str(x["Fecha"])[:10], "ll": r(x["Llamadas"], 0), "aht": r(x["AHT"]), "tmo": r(x["TMO"]),
                  "ll_lo": r(x["Llamadas_bajo"], 0), "ll_hi": r(x["Llamadas_alto"], 0), "aht_lo": r(x["AHT_bajo"]), "aht_hi": r(x["AHT_alto"]),
                  "tmo_lo": r(x["TMO_bajo"]), "tmo_hi": r(x["TMO_alto"])} for _, x in proy.iterrows()]}
    SALIDA.write_text(PLANTILLA.replace("/*DATOS*/null", json.dumps(datos, ensure_ascii=False, separators=(",", ":"))), encoding="utf-8")
    print(f"Visual: {SALIDA}  (real hasta {datos['real'][-1]['f']}, proyección del {datos['proy'][0]['f']} al {datos['proy'][-1]['f']})")


PLANTILLA = r"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Histórico y proyección</title>
<style>
:root { --fondo: #f4f3ef; --tarjeta: #ffffff; --borde: #dedbd2; --tinta: #1c1d20; --tinta2: #5b6068; --suave: #8a8f98; --real: #4b5563; --proy: #7a5fc4; --rejilla: rgba(0,0,0,.08); --barra: rgba(91,96,104,.22); }
@media (prefers-color-scheme: dark) { :root { --fondo: #0d0e11; --tarjeta: #14161b; --borde: #23262e; --tinta: #eceef2; --tinta2: #a3a8b3; --suave: #747a86; --real: #cfd2d8; --proy: #b48cff; --rejilla: rgba(255,255,255,.07); --barra: rgba(255,255,255,.08); } }
* { box-sizing: border-box; }
body { margin: 0; background: var(--fondo); color: var(--tinta); font: 14px/1.45 "Segoe UI", system-ui, sans-serif; font-variant-numeric: tabular-nums; padding: 24px 16px; }
.contenedor { max-width: 1200px; margin: 0 auto; }
.chips { display: inline-flex; gap: 2px; background: var(--tarjeta); border: 1px solid var(--borde); border-radius: 999px; padding: 3px; margin-bottom: 12px; }
.chips button { font: inherit; color: var(--tinta2); background: transparent; border: 0; border-radius: 999px; padding: 5px 16px; cursor: pointer; }
.chips button.on { background: var(--proy); color: #fff; }
.tarjeta { background: var(--tarjeta); border: 1px solid var(--borde); border-radius: 18px; padding: 18px 22px 14px; position: relative; }
h1 { font-size: 15.5px; margin: 0 0 3px; font-weight: 600; }
p { margin: 0 0 8px; color: var(--tinta2); font-size: 12.5px; }
svg { display: block; width: 100%; height: auto; }
.tip { position: absolute; pointer-events: none; background: var(--tarjeta); border: 1px solid var(--borde); border-radius: 10px; padding: 8px 10px; font-size: 12.5px; box-shadow: 0 6px 22px rgba(0,0,0,.3); display: none; min-width: 170px; z-index: 5; }
.tip b { display: block; margin-bottom: 3px; }
</style>
</head>
<body>
<div class="contenedor">
  <div class="chips" id="chips"></div>
  <div class="tarjeta">
    <h1 id="titulo"></h1>
    <p>Línea continua: real. Discontinua con banda: proyección. Barras: llamadas atendidas.</p>
    <div id="grafica"></div>
    <div class="tip" id="tip"></div>
  </div>
</div>
<script>
const D = /*DATOS*/null;
const IND = [{id: "aht", nombre: "AHT", tit: "AHT diario", unidad: "s"}, {id: "tmo", nombre: "TMO", tit: "TMO diario", unidad: "s"}, {id: "ll", nombre: "Llamadas", tit: "Llamadas diarias", unidad: ""}];
const MES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sept", "oct", "nov", "dic"], corta = f => `${+f.slice(8)} ${MES[+f.slice(5, 7) - 1]}`;
const fmt = (x, d = 0) => x == null ? "—" : x.toLocaleString("es-ES", {minimumFractionDigits: d, maximumFractionDigits: d});
let ind = 0; const $ = id => document.getElementById(id);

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

function dibujar() {
  const I = IND[ind], k = I.id, nR = D.real.length, nP = D.proy.length, n = nR + nP, W = 1100, H = 310, pi = 52, pd = 12, ps = 14, pb = 28;
  const real = D.real.map(x => x[k]), proy = D.proy.map(x => x[k]);
  const lo = k === "ll" ? D.proy.map(x => x.ll_lo) : D.proy.map(x => x[k + "_lo"]), hi = k === "ll" ? D.proy.map(x => x.ll_hi) : D.proy.map(x => x[k + "_hi"]);
  const llR = D.real.map(x => x.ll), llP = D.proy.map(x => x.ll);
  const vv = [...real, ...proy, ...lo, ...hi].filter(x => x != null);
  let mn = Math.min(...vv), mx = Math.max(...vv); const pad = (mx - mn) * .07 || 1; mn = k === "ll" ? 0 : mn - pad * 2.4; mx += pad;
  const X = i => pi + (W - pi - pd) * i / (n - 1), Y = v => ps + (H - ps - pb) * (1 - (v - mn) / (mx - mn));
  const fechas = [...D.real.map(x => x.f), ...D.proy.map(x => x.f)];
  let s = `<svg viewBox="0 0 ${W} ${H}" id="svg">`;
  for (let t = 0; t <= 4; t++) { const v = mn + (mx - mn) * t / 4, y = Y(v); s += `<line x1="${pi}" x2="${W - pd}" y1="${y}" y2="${y}" stroke="var(--rejilla)"/><text x="${pi - 8}" y="${y + 4}" text-anchor="end" font-size="11" fill="var(--suave)">${fmt(v)}</text>`; }
  fechas.forEach((f, i) => { if (i % 7 === 0 || i === n - 1) s += `<text x="${X(i)}" y="${H - 8}" text-anchor="middle" font-size="11" fill="var(--suave)">${corta(f)}</text>`; });
  // barras de llamadas
  const mb = Math.max(...llR, ...llP), bw = Math.max(2, (W - pi - pd) / n * .62);
  [...llR, ...llP].forEach((b, i) => { if (b == null) return; const h = (H - ps - pb) * .27 * b / mb; s += `<rect x="${X(i) - bw / 2}" y="${H - pb - h}" width="${bw}" height="${h}" rx="2" fill="${i < nR ? "var(--barra)" : "var(--proy)"}" fill-opacity="${i < nR ? 1 : .22}"/>`; });
  // Hoy
  const xh = (X(nR - 1) + X(nR)) / 2;
  s += `<line x1="${xh}" x2="${xh}" y1="${ps}" y2="${H - pb}" stroke="var(--suave)" stroke-dasharray="3 4"/><text x="${xh + 6}" y="${ps + 12}" font-size="11" fill="var(--suave)">Hoy</text>`;
  // banda
  const up = [], dn = []; proy.forEach((v, i) => { if (lo[i] != null) { up.push([X(nR + i), Y(hi[i])]); dn.unshift([X(nR + i), Y(lo[i])]); } });
  if (up.length > 1) s += `<path d="${curva(up)}${curva(dn).replace(/^M/, "L")}Z" fill="var(--proy)" fill-opacity=".16"/>`;
  // real (continua) y proyección (discontinua, empieza en el último real)
  const pr = real.map((v, i) => v == null ? null : [X(i), Y(v)]).filter(Boolean);
  s += `<path d="${curva(pr)}" fill="none" stroke="var(--real)" stroke-width="2.2" stroke-linecap="round"/>`;
  pr.forEach(p => s += `<circle cx="${p[0]}" cy="${p[1]}" r="2.6" fill="var(--real)"/>`);
  const pp = []; const ult = real.length - 1 - [...real].reverse().findIndex(v => v != null); if (real[ult] != null) pp.push([X(ult), Y(real[ult])]);
  proy.forEach((v, i) => { if (v != null) pp.push([X(nR + i), Y(v)]); });
  s += `<path d="${curva(pp)}" fill="none" stroke="var(--proy)" stroke-width="2.4" stroke-dasharray="7 5" stroke-linecap="round"/>`;
  proy.forEach((v, i) => { if (v != null) s += `<circle cx="${X(nR + i)}" cy="${Y(v)}" r="3.4" fill="${i === 0 ? "var(--proy)" : "var(--tarjeta)"}" stroke="var(--proy)" stroke-width="2"/>`; });
  s += `<line id="guia" x1="0" x2="0" y1="${ps}" y2="${H - pb}" stroke="var(--suave)" stroke-dasharray="2 3" style="display:none"/></svg>`;
  $("grafica").innerHTML = s;
  $("titulo").textContent = `${I.tit}: los ${nR} últimos días y lo que viene`;
  const svg = $("svg"), tip = $("tip");
  svg.onmousemove = ev => {
    const r = svg.getBoundingClientRect(), x = (ev.clientX - r.left) / r.width * W, i = Math.max(0, Math.min(n - 1, Math.round((x - pi) / (W - pi - pd) * (n - 1)))), g = $("guia");
    g.setAttribute("x1", X(i)); g.setAttribute("x2", X(i)); g.style.display = "";
    const esP = i >= nR, v = esP ? proy[i - nR] : real[i], u = I.unidad ? " " + I.unidad : "";
    tip.innerHTML = `<b>${fechas[i].split("-").reverse().join("/")}</b>${esP ? "Proyección" : "Real"}: <b style="display:inline">${fmt(v, k === "ll" ? 0 : 0)}${u}</b>` + (esP && lo[i - nR] != null ? `<br>Banda: ${fmt(lo[i - nR])} – ${fmt(hi[i - nR])}${u}` : "") + `<br>Llamadas: ${fmt(i < nR ? llR[i] : llP[i - nR])}`;
    tip.style.display = "block"; const c = $("grafica").parentElement.getBoundingClientRect(); tip.style.left = Math.min(ev.clientX - c.left + 14, c.width - 190) + "px"; tip.style.top = (ev.clientY - c.top + 14) + "px";
  };
  svg.onmouseleave = () => { tip.style.display = "none"; $("guia").style.display = "none"; };
  $("chips").innerHTML = IND.map((x, i) => `<button data-i="${i}" class="${i === ind ? "on" : ""}">${x.nombre}</button>`).join("");
  $("chips").querySelectorAll("button").forEach(b => b.onclick = () => { ind = +b.dataset.i; dibujar(); });
}
dibujar();
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
