"""Monta la presentación: mete datos.json (de calcular.py), los días especiales y las fuentes DejaVu (tema Ocean Depths) en plantilla.html.

Las fuentes salen de matplotlib (trae DejaVu Sans) y se incrustan recortadas a los caracteres que usa la presentación, para que se vean
igual en cualquier PC y sin internet (la red corporativa bloquea las fuentes de Google).

Uso (desde la raíz del proyecto):
    python presentacion/fuente/calcular.py . presentacion/fuente/datos.json
    python presentacion/fuente/construir.py
Salida: presentacion/presentacion_prediccion_atencion.html
"""
import base64
import io
import json
from pathlib import Path

import matplotlib
import pandas as pd
from fontTools import subset

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
FUENTES = Path(matplotlib.__file__).parent / "mpl-data" / "fonts" / "ttf"


OUTFIT = Path.home() / ".claude" / "skills" / "canvas-design" / "canvas-fonts"  # Outfit (OFL), de la skill canvas-design


def fuente_css(fichero, peso, texto, familia="DejaVu Sans"):
    opciones = subset.Options()
    opciones.flavor = "woff"
    opciones.layout_features = ["*"]
    origen = OUTFIT / fichero if familia == "Outfit" else FUENTES / fichero
    fuente = subset.load_font(str(origen), opciones)
    sub = subset.Subsetter(opciones)
    sub.populate(text=texto)
    sub.subset(fuente)
    buf = io.BytesIO()
    subset.save_font(fuente, buf, opciones)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f'@font-face{{font-family:"{familia}";font-weight:{peso};font-style:normal;font-display:swap;src:url(data:font/woff;base64,{b64}) format("woff")}}'


d = json.loads((AQUI / "datos.json").read_text(encoding="utf-8"))
e = pd.read_excel(RAIZ / "resultados" / "comparacion" / "mes_siguiente_2026-12.xlsx", sheet_name="Dias_especiales")
d["especiales"] = {str(r["Fecha"])[:10]: round(r["Llamadas con ajuste (regresión)"] / r["Llamadas sin ajuste"], 4) for _, r in e.iterrows()}
plantilla = (AQUI / "plantilla.html").read_text(encoding="utf-8")
d["validacion"] = json.loads((AQUI / "validacion.json").read_text(encoding="utf-8"))
datos = json.dumps(d, ensure_ascii=False, separators=(",", ":"))
# todos los caracteres que pueden aparecer: los de la plantilla, los de los datos y los de los formatos de fecha y número
texto = "".join(sorted(set(plantilla + datos + "0123456789.,%+−-–—()[]/:; ¿?¡!«»ºªáéíóúüñÁÉÍÓÚÜÑ  ")))
css = "\n".join([fuente_css("Outfit-Regular.ttf", 400, texto, "Outfit"), fuente_css("Outfit-Bold.ttf", 700, texto, "Outfit"),
                 fuente_css("DejaVuSans.ttf", 400, texto), fuente_css("DejaVuSans-Bold.ttf", 700, texto)])
html = plantilla.replace("/*FUENTES*/", css).replace("/*DATOS*/null", datos)
salida = AQUI.parent / "presentacion_prediccion_atencion.html"
salida.write_text(html, encoding="utf-8")
print(f"Presentación: {salida} ({salida.stat().st_size / 1024:.0f} KB)")
