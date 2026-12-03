"""Monta la presentación: mete datos.json (de calcular.py), los días especiales y las fuentes (Lora, Work Sans y DejaVu; tema Universidad Santo Tomás) en plantilla.html.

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


OFL = Path.home() / ".claude" / "skills" / "canvas-design" / "canvas-fonts"  # Lora y Work Sans (OFL), de la skill canvas-design


def fuente_css(fichero, peso, texto, familia="DejaVu Sans"):
    opciones = subset.Options()
    opciones.flavor = "woff"
    opciones.layout_features = ["*"]
    origen = OFL / fichero if (OFL / fichero).exists() else FUENTES / fichero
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
d["supuestos"] = json.loads((AQUI / "supuestos.json").read_text(encoding="utf-8"))  # de codigo/graficas_supuestos.py
d["calidad"] = json.loads((AQUI / "calidad.json").read_text(encoding="utf-8"))  # de codigo/datos_kpis_presentacion.py: rellamada y no solución
datos = json.dumps(d, ensure_ascii=False, separators=(",", ":"))
# todos los caracteres que pueden aparecer: los de la plantilla, los de los datos y los de los formatos de fecha y número
texto = "".join(sorted(set(plantilla + datos + "0123456789.,%+−-–—()[]/:; ¿?¡!«»ºªáéíóúüñÁÉÍÓÚÜÑ  ")))
# tema Universidad Santo Tomás: Lora (serif) para títulos y texto, Work Sans para tablas, botones y gráficas; DejaVu de respaldo
css = "\n".join([fuente_css("Lora-Regular.ttf", 400, texto, "Lora"), fuente_css("Lora-Bold.ttf", 700, texto, "Lora"),
                 fuente_css("WorkSans-Regular.ttf", 400, texto, "Work Sans"), fuente_css("WorkSans-Bold.ttf", 700, texto, "Work Sans"),
                 fuente_css("DejaVuSans.ttf", 400, texto), fuente_css("DejaVuSans-Bold.ttf", 700, texto),
                 fuente_css("DejaVuSerif.ttf", 400, texto, "DejaVu Serif")])
logo = "data:image/png;base64," + base64.b64encode((AQUI / "logo_usta.png").read_bytes()).decode("ascii")
html = plantilla.replace("/*FUENTES*/", css).replace("/*DATOS*/null", datos).replace("/*LOGO*/", logo)
salida = AQUI.parent / "presentacion_prediccion_atencion.html"
salida.write_text(html, encoding="utf-8")
print(f"Presentación: {salida} ({salida.stat().st_size / 1024:.0f} KB)")
