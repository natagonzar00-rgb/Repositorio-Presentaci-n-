"""
Anexo D del informe exploratorio: mete en el Word todos los resultados sueltos del análisis exploratorio, para que el EDA quede en
un solo archivo (informe/Informe_EDA_genesys_cloud_agent_kpi.docx).

Qué añade, en páginas apaisadas al final del Word:
  D.1  el resumen completo de eda.py (resultados/eda/eda_resumen.txt)
  D.2  las gráficas de eda.py (resultados/eda/*.png)
  D.3  el informe de atipicos_duplicados.py (resultados/atipicos/atipicos_duplicados.txt y .png)
  D.4  las tablas de atipicos_duplicados.py (dias_atipicos.csv, atipicos_extremos.csv, duplicados_ejemplos.csv)
La tendencia, la estacionalidad semanal y el cambio de hora (tendencia.py) ya van en el cuerpo del informe (3.10 y 3.11).

Solo usa la librería estándar (edita el XML del .docx), así que funciona aunque no esté python-docx. informe_word.py lo llama al
terminar. Si falta alguna fuente (porque ya se integró y se borró), lo dice en su apartado: para tenerla, vuelve a ejecutar
python codigo/eda.py y python codigo/atipicos_duplicados.py antes de python codigo/informe_word.py.

Uso:  python codigo/anexo_eda.py [ruta.docx]
"""
import csv
import re
import struct
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

RAIZ = Path(__file__).resolve().parents[1]
WORD = RAIZ / "informe" / "Informe_EDA_genesys_cloud_agent_kpi.docx"
EDA = RAIZ / "resultados" / "eda"
ATIPICOS = RAIZ / "resultados" / "atipicos"
MARCA = "Anexo D. Resultados completos del análisis exploratorio"

GRAFICAS_EDA = [
    ("01_nulos_por_columna.png", "Porcentaje de nulos por columna (eda.py)."),
    ("02_volumen_diario.png", "Volumen diario de la tabla (eda.py)."),
    ("03_distribucion_aht.png", "Distribución del AHT (eda.py)."),
    ("04_dia_y_semana.png", "Llamadas por día de la semana y hora (eda.py)."),
    ("05_servicios.png", "Servicios con más llamadas (eda.py)."),
]
TABLAS = [
    ("dias_atipicos.csv", "Días atípicos: atendidas frente a la mediana de las 4 semanas anteriores (atipicos_duplicados.py)."),
    ("atipicos_extremos.csv", "Los tramos más largos del universo de la proyección, en segundos (atipicos_duplicados.py)."),
    ("duplicados_ejemplos.csv", "Ejemplos de tramos duplicados (atipicos_duplicados.py)."),
]

# Página A4 apaisada con los márgenes del informe (twips)
PAG_W, PAG_H, MARGEN = 16838, 11906, 1134
UTIL_W = PAG_W - 2 * MARGEN
EMU_CM = 360000
GRIS, TINTA2 = "F3F2EE", "52514E"
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _t(texto: str) -> str:
    return escape(_CONTROL.sub("", texto))


def _run(texto, tam=None, negrita=False, color=None, consolas=False):
    rpr = ""
    if consolas:
        rpr += '<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" w:eastAsia="Consolas"/>'
    rpr += "<w:b/>" if negrita else '<w:b w:val="0"/>'
    if color:
        rpr += f'<w:color w:val="{color}"/>'
    if tam:
        rpr += f'<w:sz w:val="{int(tam * 2)}"/>'
    return f'<w:r><w:rPr>{rpr}</w:rPr><w:t xml:space="preserve">{_t(texto)}</w:t></w:r>'


def _parrafo(contenido="", estilo=None, despues=None, centrado=False, junto=False):
    ppr = ""
    if estilo:
        ppr += f'<w:pStyle w:val="{estilo}"/>'
    if junto:
        ppr += "<w:keepNext/>"
    if despues is not None:
        ppr += f'<w:spacing w:after="{despues}"/>'
    if centrado:
        ppr += '<w:jc w:val="center"/>'
    return f"<w:p><w:pPr>{ppr}</w:pPr>{contenido}</w:p>"


def _titulo(texto, nivel):
    return _parrafo(f"<w:r><w:t>{_t(texto)}</w:t></w:r>", estilo=f"Heading{nivel}", junto=True)


def _pie(tipo, n, texto):
    return _parrafo(_run(f"{tipo} {n}.", 9, True, TINTA2) + _run(f" {texto}", 9, False, TINTA2),
                    despues=200 if tipo == "Figura" else 60, centrado=tipo == "Figura", junto=tipo == "Tabla")


def _bloque_texto(texto: str, tam=6.5) -> str:
    """Texto de consola en una celda gris, una línea por párrafo (como el bloque de código del informe)."""
    lineas = texto.rstrip("\n").split("\n") or [""]
    pars = "".join(
        f'<w:p><w:pPr><w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr>{_run(l, tam, consolas=True)}</w:p>'
        for l in lineas)
    return (f'<w:tbl><w:tblPr><w:tblW w:w="{UTIL_W}" w:type="dxa"/><w:tblLayout w:type="fixed"/>'
            '<w:tblCellMar><w:top w:w="80" w:type="dxa"/><w:left w:w="120" w:type="dxa"/><w:bottom w:w="80" w:type="dxa"/>'
            f'<w:right w:w="120" w:type="dxa"/></w:tblCellMar></w:tblPr><w:tblGrid><w:gridCol w:w="{UTIL_W}"/></w:tblGrid>'
            f'<w:tr><w:tc><w:tcPr><w:tcW w:w="{UTIL_W}" w:type="dxa"/><w:shd w:val="clear" w:color="auto" w:fill="{GRIS}"/></w:tcPr>'
            f"{pars}</w:tc></w:tr></w:tbl>" + _parrafo(despues=120))


def _tabla(filas: list[list[str]], tam=6.0) -> str:
    cab, cuerpo = filas[0], filas[1:]
    n = len(cab)
    # anchos proporcionales a lo más largo de cada columna (con tope), repartidos en el ancho útil
    largo = [min(max(len(str(f[i])) if i < len(f) else 0 for f in filas), 40) + 2 for i in range(n)]
    anchos = [int(UTIL_W * l / sum(largo)) for l in largo]

    def celda(v, ancho, cabecera, par):
        fill = "2B2B2B" if cabecera else ("F6F5F2" if par else None)
        shd = f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>' if fill else ""
        color = "FFFFFF" if cabecera else None
        p = f'<w:p><w:pPr><w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr>{_run(str(v), tam, cabecera, color)}</w:p>'
        return f'<w:tc><w:tcPr><w:tcW w:w="{ancho}" w:type="dxa"/>{shd}</w:tcPr>{p}</w:tc>'

    xml = (f'<w:tbl><w:tblPr><w:tblW w:w="{UTIL_W}" w:type="dxa"/><w:jc w:val="center"/><w:tblLayout w:type="fixed"/>'
           '<w:tblBorders><w:top w:val="single" w:sz="4" w:color="D9D8D0"/><w:bottom w:val="single" w:sz="4" w:color="D9D8D0"/>'
           '<w:insideH w:val="single" w:sz="4" w:color="D9D8D0"/></w:tblBorders>'
           '<w:tblCellMar><w:top w:w="30" w:type="dxa"/><w:left w:w="50" w:type="dxa"/><w:bottom w:w="30" w:type="dxa"/>'
           '<w:right w:w="50" w:type="dxa"/></w:tblCellMar></w:tblPr><w:tblGrid>'
           + "".join(f'<w:gridCol w:w="{a}"/>' for a in anchos) + "</w:tblGrid>")
    xml += '<w:tr><w:trPr><w:tblHeader w:val="true"/></w:trPr>' + "".join(celda(v, a, True, False) for v, a in zip(cab, anchos)) + "</w:tr>"
    for k, f in enumerate(cuerpo):
        f = list(f) + [""] * (n - len(f))
        xml += '<w:tr><w:trPr><w:cantSplit w:val="true"/></w:trPr>' + "".join(
            celda(v, a, False, k % 2 == 1) for v, a in zip(f[:n], anchos)) + "</w:tr>"
    return xml + "</w:tbl>" + _parrafo(despues=120)


def _tam_png(datos: bytes) -> tuple[int, int]:
    if datos[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("no es un PNG")
    return struct.unpack(">II", datos[16:24])


def _figura(rid, doc_id, nombre, ancho_px, alto_px, max_w_cm=22.0, max_h_cm=13.5):
    w_cm = min(max_w_cm, max_h_cm * ancho_px / alto_px)
    cx, cy = int(w_cm * EMU_CM), int(w_cm * EMU_CM * alto_px / ancho_px)
    dibujo = (
        '<w:r><w:drawing><wp:inline xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        f'<wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="{doc_id}" name="Picture {doc_id}"/>'
        '<wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr>'
        '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic>'
        f'<pic:nvPicPr><pic:cNvPr id="0" name="{_t(nombre)}"/><pic:cNvPicPr/></pic:nvPicPr>'
        f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
        f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"/></pic:spPr>'
        "</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>")
    return _parrafo(dibujo, despues=40, centrado=True, junto=True)


def _falta(ruta: Path, script: str) -> str:
    return _parrafo(_run(f"No estaba {ruta.relative_to(RAIZ).as_posix()} al generar el informe. Para incluirlo: python codigo/{script} "
                         "y después python codigo/informe_word.py.", 9, color=TINTA2, consolas=False), despues=120)


def anadir_anexo(docx: Path = WORD) -> bool:
    docx = Path(docx)
    with zipfile.ZipFile(docx) as z:
        partes = {n: z.read(n) for n in z.namelist()}
    doc = partes["word/document.xml"].decode("utf-8")
    if MARCA in doc:
        print(f"{docx.name} ya tiene el anexo D; no se toca.")
        return False

    rels = partes["word/_rels/document.xml.rels"].decode("utf-8")
    sig_rid = max(int(x) for x in re.findall(r'Id="rId(\d+)"', rels)) + 1
    sig_doc = max([int(x) for x in re.findall(r'docPr id="(\d+)"', doc)] + [0]) + 1
    fig_n = len(re.findall(r">Figura \d+\.<", doc))
    tab_n = len(re.findall(r">Tabla \d+\.<", doc))
    nuevas_rels, medios, cuerpo = [], {}, []

    def figura(ruta: Path, pie: str):
        nonlocal sig_rid, sig_doc, fig_n
        datos = ruta.read_bytes()
        w, h = _tam_png(datos)
        rid, destino = f"rId{sig_rid}", f"media/anexo_d_{sig_rid}.png"
        medios["word/" + destino] = datos
        nuevas_rels.append(f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" '
                           f'Target="{destino}"/>')
        fig_n += 1
        cuerpo.append(_figura(rid, sig_doc, ruta.name, w, h) + _pie("Figura", fig_n, pie))
        sig_rid += 1
        sig_doc += 1

    cuerpo.append(_titulo(MARCA, 2))
    cuerpo.append(_parrafo(_run(
        "Todo lo que dejan los scripts del análisis exploratorio, completo, para que el EDA quede en este único archivo. "
        "La tendencia, la estacionalidad semanal y el cambio de hora (tendencia.py) están en los apartados 3.10 y 3.11.", 10), despues=160))

    # D.1 resumen de eda.py
    cuerpo.append(_titulo("D.1 Resumen de eda.py", 3))
    ruta = EDA / "eda_resumen.txt"
    cuerpo.append(_bloque_texto(ruta.read_text(encoding="utf-8")) if ruta.exists() else _falta(ruta, "eda.py"))

    # D.2 gráficas de eda.py
    cuerpo.append(_titulo("D.2 Gráficas de eda.py", 3))
    for nombre, pie in GRAFICAS_EDA:
        ruta = EDA / nombre
        figura(ruta, pie) if ruta.exists() else cuerpo.append(_falta(ruta, "eda.py"))

    # D.3 atípicos y duplicados
    cuerpo.append(_titulo("D.3 Atípicos y duplicados (atipicos_duplicados.py)", 3))
    ruta = ATIPICOS / "atipicos_duplicados.txt"
    cuerpo.append(_bloque_texto(ruta.read_text(encoding="utf-8")) if ruta.exists() else _falta(ruta, "atipicos_duplicados.py"))
    ruta = ATIPICOS / "atipicos_duplicados.png"
    figura(ruta, "Atípicos y duplicados (atipicos_duplicados.py).") if ruta.exists() else cuerpo.append(_falta(ruta, "atipicos_duplicados.py"))

    # D.4 tablas
    cuerpo.append(_titulo("D.4 Tablas de atípicos y duplicados", 3))
    for nombre, titulo in TABLAS:
        ruta = ATIPICOS / nombre
        if not ruta.exists():
            cuerpo.append(_falta(ruta, "atipicos_duplicados.py"))
            continue
        with open(ruta, encoding="utf-8", newline="") as f:
            filas = [fila for fila in csv.reader(f)]
        tab_n += 1
        cuerpo.append(_pie("Tabla", tab_n, f"{titulo} {len(filas) - 1} filas."))
        cuerpo.append(_tabla(filas))

    # El anexo va en una sección apaisada: la sección vertical de antes se cierra con un sectPr en un párrafo.
    m = re.search(r"<w:sectPr[ >].*?</w:sectPr>(?=</w:body>)", doc, re.S)
    if not m:
        raise ValueError("No encuentro el sectPr final del documento")
    vertical = m.group(0)
    apaisada = re.sub(r"<w:pgSz [^>]*/>", f'<w:pgSz w:w="{PAG_W}" w:h="{PAG_H}" w:orient="landscape"/>', vertical)
    apaisada = re.sub(r'w:top="\d+"', f'w:top="{MARGEN}"', apaisada, count=1)
    corte = f"<w:p><w:pPr>{vertical}</w:pPr></w:p>"
    doc = doc[:m.start()] + corte + "".join(cuerpo) + apaisada + doc[m.end():]

    partes["word/document.xml"] = doc.encode("utf-8")
    partes["word/_rels/document.xml.rels"] = rels.replace("</Relationships>", "".join(nuevas_rels) + "</Relationships>").encode("utf-8")
    partes.update(medios)
    ct = partes["[Content_Types].xml"].decode("utf-8")
    if 'Extension="png"' not in ct:
        partes["[Content_Types].xml"] = ct.replace("<Default ", '<Default Extension="png" ContentType="image/png"/><Default ', 1).encode("utf-8")

    temporal = docx.with_suffix(".tmp.docx")
    with zipfile.ZipFile(temporal, "w", zipfile.ZIP_DEFLATED) as z:
        for nombre, datos in partes.items():  # [Content_Types].xml sigue siendo la primera entrada
            z.writestr(nombre, datos)
    temporal.replace(docx)
    print(f"Anexo D añadido a {docx.name}: {len(medios)} gráficas y {sum(1 for c in cuerpo if c.startswith('<w:tbl>'))} bloques/tablas.")
    return True


if __name__ == "__main__":
    anadir_anexo(Path(sys.argv[1]) if len(sys.argv) > 1 else WORD)
