"""
Informe en Word del análisis exploratorio y de todo el trabajo hecho sobre mm-datamart-kd.ATC.genesys_cloud_agent_kpi.

Rehace los datos y las gráficas (informe_graficas.py) y monta el documento con python-docx.

Uso (desde C:\\Prediccion):
  python informe_word.py                  consulta BigQuery, dibuja las gráficas y escribe el Word (unos 4 minutos)
  python informe_word.py --sin-consulta   reutiliza informe/datos.pkl (solo recalcula la muestra local) y rehace gráficas y Word
Salida: informe/Informe_EDA_genesys_cloud_agent_kpi.docx
"""
import re
import sys
import time
from pathlib import Path

import pandas as pd
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

import informe_graficas as ig
from informe_graficas import es

RAIZ = Path(__file__).resolve().parents[1]  # carpeta del proyecto (el código vive en codigo/)
SALIDA = ig.CARPETA / "Informe_EDA_genesys_cloud_agent_kpi.docx"

TINTA = RGBColor(0x0B, 0x0B, 0x0B)
TINTA2 = RGBColor(0x52, 0x51, 0x4E)
NARANJA = RGBColor(0xEB, 0x68, 0x34)
AZUL = RGBColor(0x2A, 0x78, 0xD6)
BLANCO = RGBColor(0xFF, 0xFF, 0xFF)
ANCHO_UTIL = 17.0  # cm


# ---------------------------------------------------------------- utilidades del documento

def hexcol(c: RGBColor) -> str:
    return str(c)


def sombrear(celda, color: str):
    pr = celda._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), color)
    pr.append(shd)


def bordes_celda(celda, **lados):
    """lados: left=(tam, color) ... en octavos de punto."""
    pr = celda._tc.get_or_add_tcPr()
    b = OxmlElement("w:tcBorders")
    for lado in ("top", "left", "bottom", "right"):
        e = OxmlElement(f"w:{lado}")
        if lado in lados:
            tam, color = lados[lado]
            e.set(qn("w:val"), "single")
            e.set(qn("w:sz"), str(tam))
            e.set(qn("w:color"), color)
        else:
            e.set(qn("w:val"), "nil")
        b.append(e)
    pr.append(b)


def margenes_tabla(tabla, arriba=40, lados=90):
    pr = tabla._tbl.tblPr
    m = OxmlElement("w:tblCellMar")
    for lado, v in (("top", arriba), ("left", lados), ("bottom", arriba), ("right", lados)):
        e = OxmlElement(f"w:{lado}")
        e.set(qn("w:w"), str(v))
        e.set(qn("w:type"), "dxa")
        m.append(e)
    pr.append(m)


def formato_tabla(tabla, lineas=True):
    pr = tabla._tbl.tblPr
    lay = OxmlElement("w:tblLayout")
    lay.set(qn("w:type"), "fixed")
    pr.append(lay)
    if lineas:
        b = OxmlElement("w:tblBorders")
        for lado in ("top", "bottom", "insideH"):
            e = OxmlElement(f"w:{lado}")
            e.set(qn("w:val"), "single")
            e.set(qn("w:sz"), "4")
            e.set(qn("w:color"), "D9D8D0")
            b.append(e)
        pr.append(b)
    margenes_tabla(tabla)


def texto_con_negrita(par, texto: str, tam=None, color=None, cursiva=False, fuente=None, negrita=False):
    """Escribe en `par` interpretando **negrita** y `código` (este en Consolas)."""
    grueso, codigo = negrita, False
    for trozo in re.split(r"(\*\*|`)", texto):
        if trozo == "**":
            grueso = not grueso
            continue
        if trozo == "`":
            codigo = not codigo
            continue
        if not trozo:
            continue
        r = par.add_run(trozo)
        r.bold = grueso
        r.italic = cursiva
        if tam:
            r.font.size = Pt(tam * 0.93 if codigo else tam)
        elif codigo:
            r.font.size = Pt(9.8)
        if color is not None:
            r.font.color.rgb = color
        if codigo:
            r.font.name = "Consolas"
            r._element.rPr.rFonts.set(qn("w:eastAsia"), "Consolas")
        elif fuente:
            r.font.name = fuente
    return par


def no_partir(fila):
    pr = fila._tr.get_or_add_trPr()
    e = OxmlElement("w:cantSplit")
    e.set(qn("w:val"), "true")
    pr.append(e)


def nombre_cola(cola: str) -> str:
    """Q_VZ_YOIGO_JAZZBOG_RES_ATENFIDE_GENERAL_GENERAL -> GENERAL_GENERAL (la marca ya va en su columna)."""
    return str(cola).split("ATENFIDE_")[-1]


class Informe:
    def __init__(self):
        self.doc = Document()
        self.fig_n = 0
        self.tab_n = 0
        self._estilos()
        self._pagina()

    # -- estilos y página
    def _estilos(self):
        st = self.doc.styles
        n = st["Normal"]
        n.font.name = "Calibri"
        n.font.size = Pt(10.5)
        n.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
        n.paragraph_format.space_after = Pt(6)
        n.paragraph_format.line_spacing = 1.12
        for nombre, tam, color, antes, despues in (("Heading 1", 18, TINTA, 20, 8), ("Heading 2", 13.5, TINTA, 14, 5),
                                                   ("Heading 3", 11.5, TINTA2, 10, 3)):
            h = st[nombre]
            h.font.name = "Calibri"
            h.font.size = Pt(tam)
            h.font.bold = True
            h.font.color.rgb = color
            h.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
            h.element.rPr.rFonts.set(qn("w:ascii"), "Calibri")
            h.element.rPr.rFonts.set(qn("w:hAnsi"), "Calibri")
            h.paragraph_format.space_before = Pt(antes)
            h.paragraph_format.space_after = Pt(despues)
            h.paragraph_format.keep_with_next = True
        for nombre in ("List Bullet", "List Number"):
            st[nombre].font.name = "Calibri"
            st[nombre].font.size = Pt(10.5)
            st[nombre].paragraph_format.space_after = Pt(3)

    def _pagina(self):
        s = self.doc.sections[0]
        s.page_width, s.page_height = Cm(21), Cm(29.7)
        s.left_margin = s.right_margin = Cm(2.0)
        s.top_margin, s.bottom_margin = Cm(2.1), Cm(2.0)
        # pie: nombre y número de página
        p = s.footer.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run("Informe de análisis exploratorio · genesys_cloud_agent_kpi · Página ")
        r.font.size = Pt(8.5)
        r.font.color.rgb = TINTA2
        fld = OxmlElement("w:fldSimple")
        fld.set(qn("w:instr"), "PAGE")
        rr = OxmlElement("w:r")
        rpr = OxmlElement("w:rPr")
        sz = OxmlElement("w:sz")
        sz.set(qn("w:val"), "17")
        rpr.append(sz)
        rr.append(rpr)
        t = OxmlElement("w:t")
        t.text = "1"
        rr.append(t)
        fld.append(rr)
        p._p.append(fld)

    # -- bloques
    def h1(self, texto, salto=True):
        if salto:
            self.doc.add_page_break()
        p = self.doc.add_heading(texto, level=1)
        pb = OxmlElement("w:pBdr")
        b = OxmlElement("w:bottom")
        b.set(qn("w:val"), "single")
        b.set(qn("w:sz"), "12")
        b.set(qn("w:space"), "3")
        b.set(qn("w:color"), "EB6834")
        pb.append(b)
        p._p.get_or_add_pPr().append(pb)
        return p

    def h2(self, texto):
        return self.doc.add_heading(texto, level=2)

    def h3(self, texto):
        return self.doc.add_heading(texto, level=3)

    def p(self, texto, tam=None, color=None, alinear=None, cursiva=False, despues=None):
        par = self.doc.add_paragraph()
        texto_con_negrita(par, texto, tam, color, cursiva)
        if alinear:
            par.alignment = alinear
        if despues is not None:
            par.paragraph_format.space_after = Pt(despues)
        return par

    def lista(self, items, numerada=False):
        for t in items:
            par = self.doc.add_paragraph(style="List Number" if numerada else "List Bullet")
            texto_con_negrita(par, t)

    def callout(self, titulo, items, color="EB6834", fondo="F6F5F2"):
        t = self.doc.add_table(rows=1, cols=1)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        formato_tabla(t, lineas=False)
        c = t.rows[0].cells[0]
        c.width = Cm(ANCHO_UTIL)
        no_partir(t.rows[0])
        sombrear(c, fondo)
        bordes_celda(c, left=(36, color))
        p0 = c.paragraphs[0]
        texto_con_negrita(p0, f"**{titulo}**", 11, TINTA)
        p0.paragraph_format.space_after = Pt(3)
        for it in items:
            par = c.add_paragraph(style="List Bullet")
            texto_con_negrita(par, it, 10)
            par.paragraph_format.space_after = Pt(2)
        self.doc.add_paragraph().paragraph_format.space_after = Pt(2)

    def codigo(self, texto):
        t = self.doc.add_table(rows=1, cols=1)
        formato_tabla(t, lineas=False)
        c = t.rows[0].cells[0]
        c.width = Cm(ANCHO_UTIL)
        no_partir(t.rows[0])
        sombrear(c, "F3F2EE")
        lineas = texto.strip("\n").split("\n")
        c.paragraphs[0].text = ""
        for i, linea in enumerate(lineas):
            par = c.paragraphs[0] if i == 0 else c.add_paragraph()
            par.paragraph_format.space_after = Pt(0)
            par.paragraph_format.line_spacing = 1.0
            r = par.add_run(linea)
            r.font.name = "Consolas"
            r.font.size = Pt(8)
            r._element.rPr.rFonts.set(qn("w:eastAsia"), "Consolas")
        self.doc.add_paragraph().paragraph_format.space_after = Pt(2)

    def tabla(self, cabecera, filas, anchos, alinear=None, tam=8.5, titulo=None, ultima_negrita=False):
        """anchos en cm (suman <= 17). alinear: lista de 'l', 'r' o 'c' por columna."""
        if titulo:
            self.tab_n += 1
            cap = self.doc.add_paragraph()
            texto_con_negrita(cap, f"**Tabla {self.tab_n}.** {titulo}", 9, TINTA2)
            cap.paragraph_format.space_after = Pt(3)
            cap.paragraph_format.keep_with_next = True
        alinear = alinear or ["l"] * len(cabecera)
        t = self.doc.add_table(rows=1, cols=len(cabecera))
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        formato_tabla(t)
        mapa = {"l": WD_ALIGN_PARAGRAPH.LEFT, "r": WD_ALIGN_PARAGRAPH.RIGHT, "c": WD_ALIGN_PARAGRAPH.CENTER}
        for i, (txt, ancho) in enumerate(zip(cabecera, anchos)):
            c = t.rows[0].cells[i]
            c.width = Cm(ancho)
            sombrear(c, "2B2B2B")
            par = c.paragraphs[0]
            par.alignment = mapa[alinear[i]]
            par.paragraph_format.space_after = Pt(0)
            r = par.add_run(str(txt))
            r.bold = True
            r.font.size = Pt(tam)
            r.font.color.rgb = BLANCO
        trPr = t.rows[0]._tr.get_or_add_trPr()
        e = OxmlElement("w:tblHeader")
        e.set(qn("w:val"), "true")
        trPr.append(e)
        for k, fila in enumerate(filas):
            cells = t.add_row().cells
            trPr = t.rows[-1]._tr.get_or_add_trPr()
            cs = OxmlElement("w:cantSplit")
            cs.set(qn("w:val"), "true")
            trPr.append(cs)
            ultima = ultima_negrita and k == len(filas) - 1
            for i, (v, ancho) in enumerate(zip(fila, anchos)):
                c = cells[i]
                c.width = Cm(ancho)
                if k % 2 == 1:
                    sombrear(c, "F6F5F2")
                par = c.paragraphs[0]
                par.alignment = mapa[alinear[i]]
                par.paragraph_format.space_after = Pt(0)
                par.paragraph_format.line_spacing = 1.0
                texto_con_negrita(par, str(v), tam, negrita=ultima)
        if len(filas) <= 22:  # las tablas cortas se quedan enteras en una página
            for fila in t.rows[:-1]:
                for c in fila.cells:
                    for par in c.paragraphs:
                        par.paragraph_format.keep_with_next = True
        self.doc.add_paragraph().paragraph_format.space_after = Pt(2)

    def figura(self, ruta, pie, ancho=15.8):
        self.fig_n += 1
        par = self.doc.add_paragraph()
        par.alignment = WD_ALIGN_PARAGRAPH.CENTER
        par.paragraph_format.keep_with_next = True
        par.paragraph_format.space_after = Pt(2)
        par.add_run().add_picture(str(ruta), width=Cm(ancho))
        cap = self.doc.add_paragraph()
        cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        texto_con_negrita(cap, f"**Figura {self.fig_n}.** {pie}", 9, TINTA2, cursiva=False)
        cap.paragraph_format.space_after = Pt(10)

    def salto(self):
        self.doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def fecha(d) -> str:
    return pd.Timestamp(d).strftime("%d/%m/%Y")


def corto(s: str, n: int) -> str:
    s = str(s)
    return s if len(s) <= n else s[: n - 1] + "…"


# ---------------------------------------------------------------- contenido

def portada(w: Informe, d):
    dia = d["diario"]["dia"]
    doc = w.doc
    for _ in range(5):
        doc.add_paragraph()
    p = doc.add_paragraph()
    r = p.add_run("INFORME DE ANÁLISIS EXPLORATORIO")
    r.font.size = Pt(11)
    r.bold = True
    r.font.color.rgb = NARANJA
    p = doc.add_paragraph()
    r = p.add_run("Base origen de las proyecciones de Atención")
    r.font.size = Pt(30)
    r.bold = True
    r.font.color.rgb = TINTA
    p.paragraph_format.space_after = Pt(4)
    p = doc.add_paragraph()
    r = p.add_run("mm-datamart-kd.ATC.genesys_cloud_agent_kpi")
    r.font.size = Pt(15)
    r.font.name = "Consolas"
    r.font.color.rgb = TINTA2
    pb = OxmlElement("w:pBdr")
    b = OxmlElement("w:bottom")
    b.set(qn("w:val"), "single")
    b.set(qn("w:sz"), "18")
    b.set(qn("w:space"), "8")
    b.set(qn("w:color"), "EB6834")
    pb.append(b)
    p._p.get_or_add_pPr().append(pb)
    p.paragraph_format.space_after = Pt(18)
    for linea in (f"Periodo analizado: del {fecha(dia.min())} al {fecha(dia.max())}",
                  f"{es(d['filas'])} filas · {len(d['esquema'])} columnas",
                  "Incluye: análisis exploratorio, duplicados, valores atípicos, tratamiento de nulos y proyecciones",
                  f"Generado el {time.strftime('%d/%m/%Y')}"):
        q = doc.add_paragraph()
        r = q.add_run(linea)
        r.font.size = Pt(12)
        r.font.color.rgb = TINTA2
        q.paragraph_format.space_after = Pt(4)


def contenido(w: Informe):
    w.h1("Contenido")
    for n, t in enumerate([
        "Resumen ejecutivo", "Alcance, fuentes y herramientas", "Análisis exploratorio de la tabla",
        "Duplicados", "Valores atípicos", "Tratamiento de nulos e imputación", "Proyecciones",
        "Comparativa con la tabla anterior", "Decisiones pendientes y recomendaciones", "Anexos"], start=1):
        par = w.doc.add_paragraph()
        texto_con_negrita(par, f"**{n}.**  {t}", 11.5)
        par.paragraph_format.space_after = Pt(5)
    w.p("")
    w.callout("Cómo leer este informe", [
        "**Universo de la proyección:** las entrantes atendidas de las 8 colas de Atención (ATENFIDE) de Yoigo y MásMóvil. Es lo que "
        "alimenta los modelos; son 1,25 millones de filas, el 7 % de la tabla.",
        "**Tabla completa:** todas las filas desde el 01/01/2026, de todas las marcas, canales y direcciones.",
        "**Muestra:** 1 de cada 28 conversaciones (elegidas por hash de `conversation_id`) para las distribuciones; las cifras absolutas "
        "que salen de ella se marcan como estimadas.",
        "Los percentiles son aproximados (`APPROX_QUANTILES` de BigQuery); los conteos son exactos.",
    ])


def resumen(w: Informe, d):
    K, m = d["kpis"], d["muestra"]
    esq, dia = d["esquema"], d["diario"]
    dt, du = d["dup_tabla"], d["dup_universo"]
    at = d["atipicos"].loc["AHT"]
    lim = d["limpieza"]
    xl = d["excel"]
    w.h1("1. Resumen ejecutivo", salto=False)
    w.p("Este informe recoge el análisis exploratorio de la nueva base origen de las proyecciones de Atención y todo lo que se ha "
        "hecho con ella: la detección de duplicados y de valores atípicos, las reglas de tratamiento de nulos y la puesta en marcha "
        "de los modelos de proyección.")
    sobrantes_t = int(dt["filas"] - dt["claves"])
    dup_dias = dia[dia["filas_u"] > dia["claves_u"]]
    patron = r"redial|answer|question|promoter|detractor|survey|overflow|estimated_waiting"
    n_evento = int(esq[(esq["pct_nulos"] > 50) & esq["columna"].str.contains(patron)].shape[0])
    cero_rell = lim["antes"].get("redial_customer_operations_72h_kpi_eval", 0)
    mod = xl["modelos"] if xl else None
    err_ll = err_aht = None
    if mod is not None:
        el = mod[(mod["Elegido"].astype(str) == "sí") & mod["Error intervalo %"].notna()]
        err_ll = float(el[el["Indicador"] == "Llamadas"]["Error intervalo %"].iloc[0])
        err_aht = float(el[el["Indicador"] == "AHT"]["Error intervalo %"].iloc[0])
    w.callout("Lo más importante", [
        f"**La tabla:** {es(d['filas'])} filas y {len(esq)} columnas del {fecha(dia['dia'].min())} al {fecha(dia['dia'].max())}, sin "
        f"ningún día vacío. El 99 % es voz y el 79 % entrantes. Hay {es(100 * K['abandonadas'] / K['tramos'], 1)} % de tramos "
        "abandonados, algo que la tabla anterior no traía.",
        f"**Nulos:** el {es(100 * esq['nulos'].sum() / (d['filas'] * len(esq)), 1)} % de las celdas está vacío; hay "
        f"{int((esq['pct_nulos'] > 50).sum())} columnas con más de la mitad de nulos y {int((esq['nulos'] == d['filas']).sum())} "
        f"totalmente vacías. {es(n_evento)} de esas {int((esq['pct_nulos'] > 50).sum())} son de rellamadas, encuestas o desbordes, que solo "
        "existen cuando ocurre el evento.",
        f"**Duplicados:** {es(sobrantes_t)} filas sobrantes por tramo en la tabla ({es(100 * sobrantes_t / dt['filas'], 2)} %). En el "
        f"universo de la proyección son {es(du['claves'])} y están en solo {len(dup_dias)} días "
        f"({', '.join(f'{x:%d/%m}' for x in dup_dias['dia'])}), cargados dos veces: su volumen real es la mitad del que aparece.",
        f"**Atípicos:** en el universo de la proyección el AHT máximo es {es(at['maximo'])} s ({es(at['maximo'] / 3600, 1)} h) y solo "
        f"{int(at['h2'])} tramos pasan de 2 horas: excluirlos cambia el AHT medio un "
        f"{es(100 * (at['media_sin_2h'] - at['media']) / at['media'], 2)} %. Los tiempos de cientos de horas que se ven en toda la "
        "tabla quedan fuera de ese universo.",
        *([f"**Tendencia:** las llamadas del universo bajan de unas {es(d['tendencia']['mensual']['llamadas'].iloc[0])} al día en enero a unas "
           f"{es(d['tendencia']['mensual']['llamadas'].min())} en verano, con un cambio de nivel probable el "
           f"{d['tendencia']['cambio_llamadas']['fecha']:%d/%m}; el AHT sube desde septiembre. En los dos cambios de hora, la conversión a hora de "
           "España es correcta (el perfil en UTC se desplaza una hora y el de España no)."] if "tendencia" in d else []),
        f"**Nulos y tratamiento:** hoy no hay ningún tramo sin tiempos en el universo, así que las reglas de AHT y TMO no se "
        f"disparan. La rellamada a 72 h (`redial_customer_operations_72h_kpi_eval`) tiene {es(cero_rell)} nulos: son llamadas no "
        "evaluadas y se dejan fuera de la tasa.",
        (f"**Proyección:** el backtest de las últimas 4 semanas da un error por intervalo del {es(err_ll, 1)} % en llamadas y del "
         f"{es(err_aht, 1)} % en AHT. La prueba de la media vida confirma que el valor actual (56 días) es razonable."
         if err_ll else "**Proyección:** el Excel de proyección no estaba disponible al generar el informe."),
    ])
    w.h2("Cifras clave")
    w.tabla(["Indicador", "Valor", "Nota"], [
        ["Filas / columnas", f"{es(d['filas'])} / {len(esq)}", "Desde el 01/01/2026"],
        ["Tramos de la tabla atendidos", f"{es(K['atendidas'])}", f"{es(100 * K['atendidas'] / K['tramos'], 1)} % de los tramos"],
        ["Tramos abandonados", f"{es(K['abandonadas'])}", f"{es(100 * K['abandonadas'] / K['tramos'], 1)} % de los tramos"],
        ["Nivel de servicio 20 s / 30 s / 180 s",
         f"{es(100 * K['nivel_servicio_20'] / K['tramos'], 1)} / {es(100 * K['nivel_servicio_30'] / K['tramos'], 1)} / "
         f"{es(100 * K['nivel_servicio_180'] / K['tramos'], 1)} %", "Sobre el total de tramos"],
        ["Tramos transferidos", f"{es(K['transferidas'])}", f"{es(100 * K['transferidas'] / K['tramos'], 1)} %"],
        ["Rellamada a 24 h (departamento)", f"{es(K['rellamada_dpto_24h'])}", f"{es(100 * K['rellamada_dpto_24h'] / K['tramos'], 1)} %"],
        ["Encuesta pedida / respondida", f"{es(100 * K['encuesta_pedida'] / K['tramos'], 1)} % / {es(100 * K['encuesta_respondida'] / K['tramos'], 1)} %",
         "Sobre el total de tramos"],
        ["AHT del universo (mediana / media / p99)", f"{es(at['mediana'])} / {es(at['media'])} / {es(at['p99'])} s",
         "Atendidas de las 8 colas"],
        ["Filas repetidas por tramo (tabla / universo)", f"{es(sobrantes_t)} / {es(du['claves'])}", "Clave conversación + paso"],
    ], [6.2, 5.3, 5.5], ["l", "r", "l"], titulo="Resumen de cifras clave (tabla completa salvo que se indique el universo).")
    w.h2("Decisiones que quedan abiertas")
    w.lista([
        "**Qué columnas suman el AHT y el TMO.** Decidido el 30/11/2026: TMO = timbre + espera + conversación + postllamada y AHT = espera + "
        "conversación + postllamada (sin timbre).",
        "**Conectar la limpieza a la consulta de la proyección** y con qué criterio de duplicados: solo exactos (379 filas) o una fila por "
        "tramo (3.584 filas).",
        "**Confirmar qué fila es la buena** en los pares duplicados (la que trae la rellamada a 72 h evaluada).",
    ], numerada=True)


def alcance(w: Informe, d):
    w.h1("2. Alcance, fuentes y herramientas")
    w.h2("2.1 Qué se ha hecho")
    w.p("El trabajo ha pasado por cuatro etapas, de la más exploratoria a la más operativa:")
    w.lista([
        "**Notebook de averías (Python).** Un primer análisis exploratorio de la consulta de averías (Genesys + Schaman + nómina).",
        "**Aplicación web ASP.NET MVC** (`C:\\Proyecto\\AnalisisExploratorio`): analiza cualquier consulta de SQL Server o BigQuery y "
        "descarga el informe en Word. Todas las conexiones están en una carpeta de servicios, en C#, con vistas Razor.",
        "**Paquete de proyecciones de SOLARIS:** se estudió archivo por archivo, se puso en marcha en `C:\\Prediccion` y se creó `main.py` "
        "como punto de entrada.",
        "**Nueva base origen** `genesys_cloud_agent_kpi`: EDA, duplicados, atípicos, reglas de nulos y limpieza, que son el contenido de "
        "este informe.",
    ])
    w.h2("2.2 Fuente de datos")
    w.tabla(["Elemento", "Detalle"], [
        ["Tabla", "`mm-datamart-kd.ATC.genesys_cloud_agent_kpi` (un tramo de agente por fila)"],
        ["Conexión", "ODBC, DSN `BQCOL` (driver Simba de BigQuery); `pypyodbc` en lugar de `pyodbc` en Python 3.15"],
        ["Periodo", f"Desde el 01/01/2026 hasta el {fecha(d['diario']['dia'].max())}"],
        ["Universo de la proyección", "direction = INBOUND, attended_call_kpi = 1, agent_brand en (YOIGO, MASMOVIL) y las 8 colas ATENFIDE "
                                      "de Yoigo y MásMóvil (comercial, fidelización, general y generalsh)"],
        ["AHT", "espera (hold) + conversación + postllamada, sin timbre"],
        ["TMO", "timbre + espera (hold) + conversación + postllamada"],
        ["Motivo 2 (tipología)", "No viene en la tabla: se toma de `Insights-YGMM` por el id externo"],
        ["Zona horaria", "`start_time` va en UTC y se pasa a Europe/Madrid; `day` se saca de la fecha UTC del inicio, así que las consultas "
                         "de la proyección toman el día de España de `start_time`"],
    ], [4.2, 12.8], ["l", "l"], titulo="Fuente y definiciones.")
    w.h2("2.3 Archivos del proyecto")
    w.tabla(["Archivo", "Para qué sirve"], [
        ["`main.py`", "Punto de entrada: comprueba librerías, proyecta, enseña el resumen y puede lanzar el EDA"],
        ["`eda.py`", "EDA de la tabla: conteos en BigQuery y distribuciones sobre una muestra por conversación"],
        ["`atipicos_duplicados.py`", "Percentiles, extremos, días atípicos y duplicados con las 140 columnas"],
        ["`limpieza.py`", "Duplicados exactos y por tramo; reglas de nulos; consulta limpia en SQL"],
        ["`informe_graficas.py`, `informe_word.py`", "Generan las gráficas y este documento"],
        ["`Herramientas/proyecciones/`", "Script de modelos y consulta de los reales (del paquete)"],
        ["`App_Data/proyecciones/`", "CSV de reales y Excel de proyección"],
        ["`RESUMEN_PROYECTO.md`", "Resumen cronológico de todo lo hecho"],
    ], [5.2, 11.8], ["l", "l"], titulo="Archivos principales de `C:\\Prediccion`.")


def eda(w: Informe, d, g):
    K, m, esq = d["kpis"], d["muestra"], d["esquema"]
    n = m["n"]
    dia = d["diario"]
    w.h1("3. Análisis exploratorio de la tabla")
    w.p(f"Esta sección describe la tabla completa desde el {fecha(dia['dia'].min())}. Los conteos y los nulos de cada columna se calculan en "
        f"BigQuery sobre todas las filas; las distribuciones usan una muestra de {es(m['filas'])} filas (1 de cada {n} conversaciones).")

    # 3.1 estructura y nulos
    w.h2("3.1 Estructura y nulos")
    tipos = esq["tipo"].value_counts()
    vacias = esq[esq["nulos"] == d["filas"]]["columna"].tolist()
    w.p(f"La tabla tiene **{len(esq)} columnas**: " + ", ".join(f"{es(v)} {k}" for k, v in tipos.items()) + ". "
        f"El **{es(100 * esq['nulos'].sum() / (d['filas'] * len(esq)), 2)} %** de las celdas está vacío. Hay {int((esq['nulos'] == 0).sum())} "
        f"columnas sin ningún nulo y {int((esq['pct_nulos'] > 50).sum())} con más de la mitad de nulos. "
        f"Las {len(vacias)} totalmente vacías son " + " y ".join(f"`{c}`" for c in vacias) + ".")
    patron = r"redial|answer|question|promoter|detractor|survey|overflow|estimated_waiting"
    n_evento = int(esq[(esq["pct_nulos"] > 50) & esq["columna"].str.contains(patron)].shape[0])
    otras = esq[(esq["pct_nulos"] > 50) & ~esq["columna"].str.contains(patron)]["columna"].tolist()
    w.p(f"De las {int((esq['pct_nulos'] > 50).sum())} columnas con más de la mitad de nulos, {n_evento} son de rellamada (`redial_*_next_*`), "
        "de encuesta (`answer_*`, `question_*`, `promoter`, `detractor`) o de desborde (`agency_overflow_origin`, `overflow_reason`). "
        "Parecen corresponder a eventos que no ocurren en la mayoría de los tramos, por lo que su nulo suele tener significado y no es un "
        f"fallo de carga. Las otras {len(otras)} son: " + ", ".join(f"`{c}`" for c in otras[:12]) + (" y más." if len(otras) > 12 else "."))
    w.figura(g["nulos"], "Las 20 columnas con más nulos (% sobre todas las filas).")
    top = esq.sort_values("pct_nulos", ascending=False).head(14)
    w.tabla(["Columna", "Tipo", "% nulos", "Valores distintos"],
            [[r["columna"], r["tipo"], es(r["pct_nulos"], 2) + " %", es(r["distintos"])] for _, r in top.iterrows()],
            [9.0, 2.6, 2.4, 3.0], ["l", "l", "r", "r"], titulo="Las 14 columnas con más nulos.")

    # 3.2 cobertura
    w.h2("3.2 Cobertura en el tiempo y volumen diario")
    w.p(f"Hay datos todos los días entre el {fecha(dia['dia'].min())} y el {fecha(dia['dia'].max())} ({len(dia)} días). Las entrantes "
        f"atendidas del universo de la proyección se mueven entre {es(dia['claves_u'].min())} y {es(dia['claves_u'].max())} al día, con "
        "una caída clara en fin de semana y en festivos.")
    w.figura(g["volumen"], "Entrantes atendidas por día en el universo de la proyección. La línea clara es el dato diario; la oscura, la media "
                           "de 7 días. Los puntos rojos son los dos días cargados dos veces, con sus filas y sus tramos reales; los círculos "
                           "huecos, festivos.")
    da = d["dias_atipicos"]
    w.p(f"De los {len(dia)} días, **{len(da)}** quedan a más del 15 % de lo habitual para su día de la semana (la mediana de las 4 semanas "
        "anteriores). Los de por debajo suelen ser festivos o cargas a medias; los de por encima del 15 % se deben a picos reales y, en "
        "dos casos (28/06 y 04/07), a duplicados.")
    filas = [[pd.Timestamp(r["día"]).strftime("%d/%m/%Y"), r["día semana"], es(r["atendidas"]), es(r["habitual (mediana 4 semanas)"]),
              es(r["ratio"], 2), r["tipo"]] for _, r in da.iterrows()]
    w.tabla(["Día", "Día de la semana", "Atendidas", "Habitual", "Ratio", "Tipo"], filas, [2.7, 3.2, 2.6, 2.6, 2.0, 3.9],
            ["l", "l", "r", "r", "r", "l"], tam=8, titulo="Días fuera de lo habitual en el universo de la proyección.")

    # 3.3 composición
    w.h2("3.3 Composición de la tabla")
    comp = d["composicion"]
    w.p("Yoigo y MásMóvil suman tres de cada cuatro filas. Las llamadas de voz son el 99 % del total y las entrantes el 79 %; el resto "
        "son salientes, correos y callbacks.")
    w.figura(g["composicion"], "Composición por marca del agente, departamento, servicio y motivo de desconexión (% de las filas).")
    filas = []
    for col, etiqueta in (("direction", "Dirección"), ("channel", "Canal")):
        for _, r in comp[col].iterrows():
            filas.append([etiqueta, r["valor"], es(r["n"]), es(100 * r["n"] / d["filas"], 2) + " %"])
    w.tabla(["Variable", "Valor", "Filas", "%"], filas, [3.4, 5.2, 4.4, 4.0], ["l", "l", "r", "r"], titulo="Dirección y canal.")

    # 3.4 indicadores
    w.h2("3.4 Indicadores de la tabla")
    w.p("Estos son los totales de los indicadores sobre todos los tramos. Los porcentajes de rellamada, desborde y encuesta son sobre el "
        "total de tramos, no sobre las llamadas con ese evento posible.")
    nombres = {"atendidas": "Atendidos", "abandonadas": "Abandonados", "transferidas": "Transferidos",
               "nivel_servicio_20": "Nivel de servicio 20 s", "nivel_servicio_30": "Nivel de servicio 30 s",
               "nivel_servicio_180": "Nivel de servicio 180 s", "desbordadas": "Desbordados", "encuesta_pedida": "Encuesta pedida",
               "encuesta_respondida": "Encuesta respondida (respuesta 1)", "rellamada_dpto_24h": "Rellamada a 24 h, departamento",
               "rellamada_servicio_24h": "Rellamada a 24 h, servicio", "rellamada_dpto_72h": "Rellamada a 72 h, departamento"}
    w.tabla(["Indicador", "Tramos", "% del total"],
            [[nombres[k], es(K[k]), es(100 * K[k] / K["tramos"], 2) + " %"] for k in nombres],
            [8.4, 4.4, 4.2], ["l", "r", "r"], titulo=f"Indicadores sobre los {es(K['tramos'])} tramos.")

    # 3.5 tiempos
    w.h2("3.5 Tiempos de la llamada")
    t = m["tiempos"]
    w.p("El AHT se calcula como espera (hold) + conversación + postllamada, sin el timbre (el TMO es el AHT más el timbre); la espera en cola "
        "(`waiting_time`) no se suma. La conversación explica casi todo el AHT: la espera es 0 en la gran mayoría de los tramos y la "
        "postllamada se queda en torno a 10 s. El timbre, que solo entra en el TMO, es de 1 s de mediana.")
    nom = {"ringing_time": "Timbre", "hold_time": "Espera (hold)", "talk_time": "Conversación", "after_call_time": "Postllamada", "aht": "AHT"}
    w.tabla(["Componente", "Media", "Mediana", "p95", "p99", "Máximo", "% en cero"],
            [[nom[i], es(r["mean"], 1), es(r["50%"]), es(r["95%"]), es(r["99%"]), es(r["max"]),
              es(100 * m["ceros"][i], 1) + " %"] for i, r in t.iterrows()],
            [3.6, 2.2, 2.2, 2.2, 2.2, 2.6, 2.0], ["l", "r", "r", "r", "r", "r", "r"],
            titulo="Tiempos de los tramos atendidos, en segundos (muestra, toda la tabla).")
    w.figura(g["tiempos"], "AHT del universo de la proyección: distribución en la muestra (recortada en el p99) y escalera de percentiles "
                           "calculada en BigQuery sobre todas las filas.")
    mh = m["maximos_horas"]
    w.p(f"En la tabla completa aparecen tiempos extremos: el mayor de postllamada llega a {es(mh['after_call_time'], 1)} h, el de conversación a "
        f"{es(mh['talk_time'], 1)} h, el de espera a {es(mh['hold_time'], 1)} h y el de timbre a {es(mh['ringing_time'], 1)} h. Son datos "
        "erróneos, no llamadas reales (ver la sección de atípicos).")
    ac = m["aht_canal"]
    w.tabla(["Canal", "Dirección", "Tramos (muestra)", "AHT medio (s)", "Mediana (s)"],
            [[r["channel"], r["direction"], es(r["tramos"]), es(r["aht"], 1), es(r["mediana"])] for _, r in ac.iterrows()],
            [3.2, 3.2, 3.8, 3.6, 3.2], ["l", "l", "r", "r", "r"], titulo="AHT por canal y dirección (tramos atendidos de la muestra).")
    ea = m["espera_abandonados"]
    w.p(f"En los tramos abandonados, la espera en cola tiene una mediana de {es(ea['50%'])} s y un percentil 90 de {es(ea['90%'])} s. "
        f"En los atendidos, `waiting_time` viene vacío en el {es(100 * m['espera_nula_atendidos'], 1)} % de los tramos.")

    # 3.6 día y semana
    w.h2("3.6 Cómo se comporta el día y la semana")
    w.p("Las cifras de esta sección son estimadas a partir de la muestra (multiplicadas por el factor de muestreo) y usan las entrantes de "
        "toda la tabla, en hora de España.")
    dw = m["dow"]
    w.tabla(["Día", "Atendidas por día (est.)", "AHT medio (s)", "% abandono"],
            [[r["dia"].capitalize(), es(r["atendidas_dia"]), es(r["aht"], 1), es(r["abandono"], 1) + " %"] for _, r in dw.iterrows()],
            [4.0, 5.0, 4.0, 4.0], ["l", "r", "r", "r"], titulo="Por día de la semana.")
    w.figura(g["mapa"], "Llamadas atendidas estimadas por día de la semana y hora de inicio, en todo el periodo.")
    w.figura(g["hora"], "Atendidas y porcentaje de abandono por hora. El abandono de las 7 h parte de un volumen muy pequeño.")
    h = m["hora"]
    pico = h["atendidas"].idxmax()
    w.p(f"El pico de llamadas atendidas es a las {pico} h. El abandono es más alto en la franja de tarde (18 a 20 h), con un "
        f"{es(h.loc[19, 'abandono'], 1)} % a las 19 h, y más bajo a primera hora y a media tarde.")

    # 3.7 servicios
    w.h2("3.7 Servicios, abandono, nivel de servicio y rellamada")
    sv = m["servicios"].head(12)
    w.p("El abandono y el AHT cambian mucho entre servicios. `CVM / RETEN` pierde casi la mitad de las llamadas que entran, y los tres "
        "servicios de ATENFIDE rondan el 17 % de abandono con un AHT de unos 750 s.")
    w.figura(g["servicios"], "Los 10 servicios con más llamadas atendidas: % de abandono y AHT medio (entrantes, muestra).")
    w.tabla(["Servicio", "Atendidas (est.)", "AHT (s)", "Transf. %", "Rellamada 24 h %", "Nivel 20 s %", "Abandono %"],
            [[i, es(r["atendidas"] * n), es(r["aht"]), es(100 * r["transf"], 1), es(100 * r["rellamada"], 1),
              es(100 * r["nivel20"], 1), es(r["abandono"], 1)] for i, r in sv.iterrows()],
            [4.2, 2.6, 1.8, 1.9, 2.4, 2.1, 2.0], ["l", "r", "r", "r", "r", "r", "r"], tam=8,
            titulo="Los 12 servicios con más llamadas (departamento / servicio).")
    mc = m["marca"]
    w.tabla(["Marca del agente", "Atendidas (est.)", "AHT medio (s)", "Transferencia %"],
            [[i, es(r["atendidas"] * n), es(r["aht"], 1), es(100 * r["transf"], 1)] for i, r in mc.iterrows()],
            [5.0, 4.0, 4.0, 4.0], ["l", "r", "r", "r"], titulo="Por marca del agente (entrantes atendidas).")

    # 3.8 encuesta
    w.h2("3.8 Encuesta de satisfacción")
    e = m["encuesta"]
    nps = 100 * (e["promotores"] - e["detractores"]) / e["respondida"]
    w.p(f"La encuesta se pide en el {es(100 * K['encuesta_pedida'] / K['tramos'], 1)} % de los tramos, pero solo la responde un "
        f"{es(100 * e['respondida'] / max(e['pedida'], 1), 1)} % de las pedidas (en la muestra). Entre quienes responden, los promotores son el "
        f"{es(100 * e['promotores'] / e['respondida'], 1)} % y los detractores el {es(100 * e['detractores'] / e['respondida'], 1)} %: un NPS "
        f"aproximado de {es(nps, 1)}. Con una respuesta tan baja, hay un sesgo posible: contesta quien tiene una opinión marcada.")
    w.figura(g["encuesta"], "Distribución de la respuesta 1 de la encuesta (% de las respuestas).")

    # 3.9 calidad
    w.h2("3.9 Calidad de los datos (muestra)")
    c = m["calidad"]
    w.tabla(["Comprobación", "Resultado"], [
        ["Filas totalmente repetidas en la muestra", es(c["repetidas_completas"])],
        ["Tramos con fin anterior al inicio", es(c["fin_antes_inicio"])],
        ["Tramos sin hora de fin", f"{es(c['sin_fin'])} ({es(100 * c['sin_fin'] / m['filas'], 2)} %)"],
        ["Inicio en un día distinto de `day`, en hora de España", f"{es(c['desfase_es'])} ({es(100 * c['desfase_es'] / m['filas'], 2)} %)"],
        ["Inicio en un día distinto de `day`, en UTC", f"{es(c['desfase_utc'])}"],
        ["Atendidos y abandonados a la vez", es(c["atendido_y_abandonado"])],
        ["Ni atendidos ni abandonados", es(c["ni_uno_ni_otro"])],
    ], [11.0, 6.0], ["l", "r"], titulo="Comprobaciones de coherencia.")
    w.p("`day` coincide siempre con la fecha UTC del inicio del tramo. Por eso unos cientos de tramos cercanos a la medianoche (de las 22:00 "
        "a las 24:00 UTC) cambian de día al pasar a hora de España. Las horas de este informe ya están convertidas a Europe/Madrid.")
    if "tendencia" in d:
        tendencia_seccion(w, d, g)


def tendencia_seccion(w: Informe, d, g):
    t = d["tendencia"]
    m, c = t["mensual"], t["cambio_llamadas"]
    w.h2("3.10 Tendencia y estacionalidad semanal")
    w.p("Se descompone la serie diaria del universo de la proyección con STL robusto: tendencia, efecto del día de la semana y resto. Se "
        "excluyen del ajuste el 28/06 y el 04/07 (cargados dos veces) y el último día, que llega a medias. La ventana de la tendencia es de "
        "unos dos meses, para que no siga las oscilaciones de cada mes.")
    filas = [[str(p), es(r["llamadas"]), "" if pd.isna(r["llamadas_cambio_pct"]) else es(r["llamadas_cambio_pct"], 1) + " %",
              es(r["aht"], 1), "" if pd.isna(r["aht_cambio_pct"]) else es(r["aht_cambio_pct"], 1) + " %"] for p, r in m.iterrows()]
    w.tabla(["Mes", "Llamadas por día", "Cambio", "AHT medio (s)", "Cambio"], filas, [3.0, 4.0, 3.0, 3.8, 3.2], ["l", "r", "r", "r", "r"],
            titulo="Nivel mensual de la tendencia (sin el efecto del día de la semana).")
    w.figura(g["tendencia"], "Llamadas y AHT por día con su tendencia. La línea discontinua marca el cambio de nivel más probable de las llamadas.")
    ll0, mn = float(m["llamadas"].iloc[0]), m["llamadas"].idxmin()
    ult_completo = m.index[-2] if len(m) > 1 else m.index[-1]
    aht_base = float(m["aht"].iloc[:9].mean())
    dias_peso = (t["llamadas"].index.max() - c["fecha"]).days
    w.lista([
        f"**Llamadas:** bajan de unas {es(ll0)} al día en enero a {es(m.loc[mn, 'llamadas'])} en {mn} ({es(100 * (m.loc[mn, 'llamadas'] / ll0 - 1), 1)} %), "
        f"se recuperan en agosto y septiembre y se quedan en unas {es(m.loc[ult_completo, 'llamadas'])} en {ult_completo}. En los últimos 90 días la "
        f"pendiente es de {es(t['pendiente_llamadas_30d'], 1)} % cada 30 días.",
        f"**Cambio de nivel:** el más probable cae el {c['fecha']:%d/%m/%Y}, de {es(c['antes'])} a {es(c['despues'])} llamadas al día "
        f"({es(c['cambio_pct'], 1)} %). Es una estimación con un único punto de corte, no una prueba; sirve para saber que el volumen de "
        "enero y febrero no es comparable con el resto.",
        f"**AHT:** estable alrededor de {es(aht_base)} s hasta septiembre, y sube a {es(m.loc[ult_completo, 'aht'], 1)} s en {ult_completo}. En los últimos "
        f"90 días crece un {es(t['pendiente_aht_30d'], 1)} % cada 30 días. Noviembre solo tiene tres días y el final de la serie es menos fiable.",
        f"**Para los modelos:** con la media vida de 56 días, un dato anterior al cambio de nivel (hace {dias_peso} días) pesa un "
        f"{es(100 * 0.5 ** (dias_peso / 56), 0)} %. Eso encaja con el cambio de nivel: lo anterior influye poco.",
    ])
    f = t["festivos"]
    entre = f[f["dia"].dt.dayofweek < 5]
    w.figura(g["semanal"], "Izquierda: peso de cada día de la semana en las llamadas (1 = el día medio). Derecha: efecto de cada festivo nacional "
                           "frente a lo esperado para ese día.")
    s = t["semanal"]
    w.p(f"De lunes a viernes las llamadas están entre {es(s.iloc[:5].min(), 2)} y {es(s.iloc[:5].max(), 2)} veces el día medio; el sábado, {es(s.iloc[5], 2)} y el domingo, "
        f"{es(s.iloc[6], 2)}. Los {len(entre)} festivos nacionales que caen entre semana reducen las llamadas entre un "
        f"{es(100 * (1 - entre['efecto'].max()), 0)} y un {es(100 * (1 - entre['efecto'].min()), 0)} % frente a lo esperado; los demás festivos "
        "(autonómicos y puentes) no se han medido.")

    w.h2("3.11 Cambio de hora")
    h = t["horas"]
    w.p("`start_time` viene en UTC y se pasa a hora de España. Si esa conversión es correcta, en los cambios de hora (29/03 y 25/10 de 2026) el "
        "perfil horario en UTC debe desplazarse una hora mientras que el de España se queda quieto, porque la operación abre a la misma hora "
        "local. Se compararon las dos semanas laborables anteriores y posteriores a cada cambio.")
    filas = []
    for nombre, r in h.items():
        for zona, etiqueta in (("utc", "UTC"), ("es", "España")):
            a, b = r[zona]["ind_antes"], r[zona]["ind_despues"]
            filas.append([f"{nombre.capitalize()} ({r['fecha']:%d/%m})", etiqueta, f"{a['apertura']} → {b['apertura']}", f"{a['pico']} → {b['pico']}",
                          f"{a['cierre']} → {b['cierre']}"])
    w.tabla(["Cambio de hora", "Zona", "Apertura (5 %)", "Pico", "Cierre (95 %)"], filas, [4.4, 2.4, 3.4, 3.4, 3.4], ["l", "l", "c", "c", "c"],
            titulo="Hora de apertura, pico y cierre antes y después (hora entera; apertura y cierre = cuando se acumula el 5 % y el 95 % del día).")
    w.figura(g["cambio_hora"], "Perfil horario de los días laborables, dos semanas antes y dos después de cada cambio de hora.")
    w.p("**Conclusión:** en los dos cambios el perfil en UTC se desplaza una hora (en marzo, hacia antes; en octubre, hacia después) y el de "
        "España mantiene la apertura a las 9 y el pico a las 10. **La conversión a Europe/Madrid es correcta.** Hay diferencias pequeñas en la forma "
        "del perfil (por ejemplo, en marzo el cierre pasa de las 20 a las 21 h); parecen diferencias de volumen en la tarde y no un "
        "desplazamiento de una hora, aunque no se ha comprobado su causa. Las horas del informe y de los intervalos de la proyección no "
        "están desplazadas.")


def duplicados(w: Informe, d, g):
    dt, de, du, dia = d["dup_tabla"], d["dup_exactos_tabla"], d["dup_universo"], d["diario"]
    w.h1("4. Duplicados")
    w.p("Un tramo es una fila única por `conversation_id` y `agent_step_order`. Dos filas con esa misma clave son un duplicado: cuentan dos "
        "veces la llamada y su tiempo. Se midió en la tabla completa y en el universo de la proyección.")
    sob_t = int(dt["filas"] - dt["claves"])
    sob_u = int(du["filas"] - du["claves"] / 1) if False else int(du["filas"] - du["claves"])
    w.tabla(["Medida", "Tabla completa", "Universo de la proyección"], [
        ["Filas", es(dt["filas"]), es(dia["filas_u"].sum())],
        ["Tramos distintos", es(dt["claves"]), es(dia["claves_u"].sum())],
        ["Filas repetidas sobrantes", f"{es(sob_t)} ({es(100 * sob_t / dt['filas'], 2)} %)",
         f"{es(dia['filas_u'].sum() - dia['claves_u'].sum())} ({es(100 * (dia['filas_u'].sum() - dia['claves_u'].sum()) / dia['filas_u'].sum(), 2)} %)"],
        ["Conversaciones distintas", es(dt["conversaciones"]), "—"],
        ["Grupos de tramos idénticos en conversación, segmento, paso, inicio, fin y conversación",
         f"{es(de['grupos'])} ({es(de['filas_en_grupos'])} filas; el mayor se repite {es(de['maximo'])} veces)", "—"],
    ], [7.4, 5.0, 4.6], ["l", "r", "r"], titulo="Duplicados por tramo.")
    w.p("En la tabla completa los duplicados son un problema general, con grupos que se repiten decenas de veces. En el universo de la "
        "proyección son muchos menos y tienen una explicación concreta.")

    w.h2("4.1 Dónde están en el universo de la proyección")
    dd = dia[dia["filas_u"] > dia["claves_u"]]
    w.p(f"Los duplicados están en **{len(dd)} días completos**: " + " y ".join(f"el {x:%d/%m}" for x in dd["dia"]) + ". En esos días cada "
        "tramo aparece exactamente dos veces; en el resto del año no hay ninguno.")
    w.tabla(["Día", "Filas", "Tramos distintos", "Sobrantes", "% del día"],
            [[f"{r['dia']:%d/%m/%Y}", es(r["filas_u"]), es(r["claves_u"]), es(r["filas_u"] - r["claves_u"]),
              es(100 * (r["filas_u"] - r["claves_u"]) / r["filas_u"], 1) + " %"] for _, r in dd.iterrows()],
            [3.4, 3.2, 3.6, 3.4, 3.4], ["l", "r", "r", "r", "r"], titulo="Días con duplicados.")
    w.figura(g["duplicados"], "Izquierda: filas frente a tramos distintos en los días alrededor de los duplicados. Derecha: de los pares repetidos, "
                              "cuántos son idénticos en las 140 columnas y cuántos difieren.")
    w.callout("Consecuencia", [
        "Esos dos días aparecían con 2,2 y 2,4 veces el volumen habitual para su día de la semana. Sin duplicados quedan en 1,1 y 1,2 veces: "
        "**no fueron picos reales, fueron una carga doble**.",
        "En AHT y TMO el efecto es casi nulo, porque la copia repite el mismo valor.",
        "En llamadas, junio y julio aparecen inflados un 1,1 % y un 1,9 %. Son meses antiguos para un modelo que pesa más lo reciente.",
    ])

    w.h2("4.2 ¿Son copias exactas?")
    ident, dif = du["identicas"], du["claves"] - du["identicas"]
    w.p(f"No del todo. De los **{es(du['claves'])} pares** repetidos, **{es(ident)} ({es(100 * ident / du['claves'], 1)} %)** son idénticos en "
        f"las {len(d['esquema'])} columnas y **{es(dif)} ({es(100 * dif / du['claves'], 1)} %)** difieren en alguna. Las columnas en las que "
        "difieren son siempre las de la rellamada a 72 h; las otras columnas, incluidas todas las que usa la proyección, son idénticas.")
    filas = [[c, es(n)] for c, n in sorted(du["difieren"].items(), key=lambda x: -x[1])]
    w.tabla(["Columna en la que difieren los pares", "Pares en los que cambia"], filas, [11.0, 6.0], ["l", "r"],
            titulo="Columnas en las que difieren las filas repetidas.")
    w.p("En los 3.205 pares que difieren, una de las dos filas trae `redial_customer_operations_72h_kpi_eval` vacío y la otra con valor; "
        "nunca hay dos con valor. Parece que una fila es la versión sin evaluar y la otra la evaluada, aunque esta interpretación no está "
        "confirmada. Los ejemplos de abajo son pares reales:")
    ej = d["ejemplos_dup"].head(6)
    w.tabla(["Día", "Conversación", "Paso", "kpi_eval", "Conversación siguiente"],
            [[str(r["dia"])[:10], corto(r["conversation_id"], 12), int(r["paso"]),
              "vacío" if pd.isna(r["redial_customer_operations_72h_kpi_eval"]) else es(r["redial_customer_operations_72h_kpi_eval"]),
              "—" if pd.isna(r["redial_customer_operations_72h_next_conversation_id"]) else corto(r["redial_customer_operations_72h_next_conversation_id"], 12)]
             for _, r in ej.iterrows()],
            [2.6, 4.4, 1.4, 2.6, 6.0], ["l", "l", "r", "r", "l"], titulo="Ejemplos de pares repetidos (cada conversación aparece dos veces).")

    w.h2("4.3 Cómo se tratan")
    w.p("Hay dos niveles de limpieza, ambos en `limpieza.py`:")
    w.lista([
        "**Duplicados exactos:** quita las filas iguales en las 140 columnas. En el universo son 379 filas. Es seguro, pero casi no resuelve el "
        "problema: los 3.205 pares restantes siguen contados dos veces.",
        "**Una fila por tramo:** se queda con una fila por conversación y paso. Con el criterio propuesto, conserva la fila con la rellamada a "
        "72 h evaluada. Quita las 3.584 filas sobrantes. Para llamadas, AHT y TMO da igual cuál se conserve; para la rellamada, no.",
    ])
    w.p("La consulta para quedarse con una fila por tramo (al final de la subconsulta `reales` de la consulta de la proyección):"
        ).paragraph_format.keep_with_next = True
    w.codigo("QUALIFY ROW_NUMBER() OVER (PARTITION BY conversation_id, agent_step_order\n"
             "                           ORDER BY redial_customer_operations_72h_kpi_eval IS NULL, start_time) = 1")
    w.p("Y la consulta para ver los duplicados del universo, con las dos copias juntas:").paragraph_format.keep_with_next = True
    w.codigo("""WITH base AS (
  SELECT * FROM `mm-datamart-kd.ATC.genesys_cloud_agent_kpi`
  WHERE day >= DATE '2026-01-01' AND direction = 'INBOUND' AND attended_call_kpi = 1
    AND agent_brand IN ('YOIGO', 'MASMOVIL') AND agent_queue_name IN ( ...las 8 colas de Atención... )
)
SELECT day, conversation_id, agent_step_order,
  COUNT(*) OVER (PARTITION BY conversation_id, agent_step_order) AS veces_repetido,
  ROW_NUMBER() OVER (PARTITION BY conversation_id, agent_step_order
                     ORDER BY redial_customer_operations_72h_kpi_eval IS NULL, start_time) AS orden,
  agent_queue_name, DATETIME(start_time, 'Europe/Madrid') AS inicio_es, talk_time, after_call_time,
  redial_customer_operations_72h_kpi_eval, redial_customer_operations_72h_next_conversation_id
FROM base
QUALIFY COUNT(*) OVER (PARTITION BY conversation_id, agent_step_order) > 1
ORDER BY day, conversation_id, agent_step_order, orden""")
    w.p("**Limitación:** la comparación columna a columna se midió solo en el universo de la proyección. Sobre toda la tabla, BigQuery "
        "agotó el tiempo de espera, así que se desconoce en qué columnas difieren los duplicados fuera de ese universo.")


def atipicos(w: Informe, d, g):
    at, mes = d["atipicos"], d["atipicos_mes"]
    ex, da = d["extremos"], d["dias_atipicos"]
    m = d["muestra"]
    w.h1("5. Valores atípicos")
    w.p("Se estudian los tiempos de los tramos atendidos del universo de la proyección: timbre, espera, conversación, postllamada y AHT "
        "(espera + conversación + postllamada, sin el timbre). Los percentiles son aproximados; los conteos, exactos.")
    nom = {"Timbre": "Timbre", "Espera (hold)": "Espera", "Conversación": "Conversación", "Postllamada": "Postllamada", "AHT": "AHT"}
    w.tabla(["Métrica", "Media", "Q1", "Mediana", "Q3", "p95", "p99", "p99,9", "Máximo"],
            [[nom[i], es(r["media"], 1), es(r["q1"]), es(r["mediana"]), es(r["q3"]), es(r["p95"]), es(r["p99"]), es(r["p999"]), es(r["maximo"])]
             for i, r in at.iterrows()],
            [3.0, 1.8, 1.6, 1.9, 1.7, 1.8, 1.9, 1.9, 1.9], ["l"] + ["r"] * 8, tam=8,
            titulo=f"Percentiles de los tiempos, en segundos ({es(at.iloc[0]['n'])} tramos atendidos del universo).")
    w.tabla(["Métrica", "Valla IQR (s)", "Sobre la valla", "> 1 hora", "> 2 horas", "> 4 horas"],
            [[nom[i], es(r["valla"]), f"{es(r['sobre_valla'])} ({es(100 * r['sobre_valla'] / r['n'], 2)} %)", es(r["h1"]), es(r["h2"]), es(r["h4"])]
             for i, r in at.iterrows()],
            [3.0, 2.6, 4.2, 2.4, 2.4, 2.4], ["l", "r", "r", "r", "r", "r"], tam=8,
            titulo="Tramos fuera de rango. La valla es Q3 + 1,5 × (Q3 − Q1).")
    aht_ = at.loc["AHT"]
    w.p(f"La regla del rango intercuartílico marca como atípico el {es(100 * aht_['sobre_valla'] / aht_['n'], 1)} % de los AHT. No es un "
        "error: el AHT tiene una cola larga natural, de conversaciones largas pero reales. Lo que importa para la proyección son los "
        "valores imposibles, y en este universo son muy pocos.")
    a = at.loc["AHT"]
    w.h2("5.1 Efecto en el AHT medio")
    w.tabla(["Tratamiento", "AHT medio (s)", "Cambio"], [
        ["Sin tratar", es(a["media"], 1), "—"],
        [f"Excluyendo los {int(a['h2'])} tramos de más de 2 horas", es(a["media_sin_2h"], 1), es(100 * (a["media_sin_2h"] - a["media"]) / a["media"], 2) + " %"],
        [f"Recortando en el p99 ({es(a['p99'])} s)", es(a["media_recortada"], 1), es(100 * (a["media_recortada"] - a["media"]) / a["media"], 2) + " %"],
    ], [8.6, 4.2, 4.2], ["l", "r", "r"], titulo="Efecto de excluir o recortar los extremos sobre el AHT medio del universo.")
    w.callout("Corrección importante", [
        f"En el EDA de la tabla completa aparecen tramos de hasta {es(m['maximos_horas']['after_call_time'], 1)} horas de postllamada. "
        f"**Esos tramos no están en el universo de la proyección:** el máximo del universo es de {es(a['maximo'] / 3600, 1)} horas.",
        "Para esta proyección, el riesgo de los extremos es pequeño. Habría que revisar de dónde vienen los tiempos de cientos de horas "
        "(no se ha localizado su origen) si se usa otro universo.",
    ], color="2A78D6")
    w.figura(g["atipicos"], "Izquierda: los 200 tramos más largos del universo, por fecha. Derecha: tramos de más de 2 horas por mes.")
    w.h2("5.2 Los tramos más extremos")
    w.p("Los 10 tramos más largos del universo, todos de la conversación (no de la postllamada ni de la espera). Están repartidos entre "
        f"{ex.head(200)['agent_id'].nunique()} agentes distintos y 7 colas, así que no apuntan a un agente ni a una cola concretos.")
    w.tabla(["Día", "Marca", "Cola", "Conversación (s)", "AHT"],
            [[str(r["dia"])[:10], r["marca"], nombre_cola(r["cola"]), es(r["conversacion"]), f"{es(r['aht'] / 3600, 1)} h"]
             for _, r in ex.head(10).iterrows()],
            [2.6, 2.6, 6.8, 2.8, 2.2], ["l", "l", "l", "r", "r"], tam=8, titulo="Los 10 tramos más largos del universo de la proyección.")
    w.h2("5.3 Días atípicos")

    def ratio(fecha_):
        f = da[pd.to_datetime(da["día"]) == fecha_]
        return es(f["ratio"].iloc[0], 2) if len(f) else "—"
    w.p(f"De los {len(d['diario'])} días, {len(da)} están a más del 15 % de lo habitual (ver la tabla del apartado 3.2). Los más claros por "
        f"debajo son festivos: el 03/04 (Viernes Santo, {ratio('2026-04-03')} de lo habitual), el 01/05 ({ratio('2026-05-01')}) y el 12/10 "
        f"({ratio('2026-10-12')}). Los dos mayores por encima, el 28/06 ({ratio('2026-06-28')}) y el 04/07 ({ratio('2026-07-04')}), son los "
        "días duplicados.")


def nulos(w: Informe, d):
    lim = d["limpieza"]
    a, de = lim["antes"], lim["despues"]
    w.h1("6. Tratamiento de nulos e imputación")
    w.p("Los nulos no se tratan todos igual: depende de la variable. Estas son las reglas definidas y aplicadas en `limpieza.py`.")
    w.tabla(["Variable", "Regla"], [
        ["AHT y TMO", "Si el indicador no tiene dato, se suman las columnas que lo calculan (cada una con `COALESCE(…, 0)`)."],
        ["Si tampoco hay datos en esas columnas", "Se imputa con el promedio de los 28 días anteriores de la misma cola. Si esa cola no tiene "
                                                  "datos en esa ventana, con el promedio de todas las colas. Solo cuentan valores reales."],
        ["Rellamada (`redial_attended_*_kpi`)", "Si hubo llamada (`attended_call_kpi = 1`) y el dato es nulo, se pone 0."],
        ["Rellamada a 72 h evaluada (`redial_customer_operations_72h_kpi_eval`)", "El nulo significa «no evaluada»: se deja nulo y la llamada "
                                                                                   "queda fuera de la tasa de 72 h (numerador y denominador)."],
        ["Columnas `*_next_conversation_id` y `*_next_start_time`", "No se tocan: el nulo significa que no hubo llamada siguiente."],
    ], [6.2, 10.8], ["l", "l"], titulo="Reglas de tratamiento de nulos.")
    w.callout("El orden", [
        "**1) Duplicados, 2) tiempos, 3) rellamada.** Los duplicados van primero: el criterio por tramo se queda con la copia que trae evaluada "
        "la rellamada a 72 h (`redial_customer_operations_72h_kpi_eval` informado).",
    ])
    w.h2("6.1 Qué pasa hoy con los datos")
    w.p("Resultado medido en BigQuery sobre el universo de la proyección, comparando antes y después de la limpieza (solo duplicados exactos):")
    filas = [
        ["Filas", es(a["filas"]), es(de["filas"])],
        ["Tramos distintos", es(a["tramos"]), es(de["tramos"])],
        ["AHT sin ninguna columna componente", es(a["aht_sin_componentes"]), es(de["aht_nulos"])],
        ["TMO sin ninguna columna componente", es(a["tmo_sin_componentes"]), es(de["tmo_nulos"])],
    ]
    for c in ig.limpieza.COLUMNAS_REDIAL:
        if a.get(c):
            filas.append([f"`{c}` nulo en llamadas atendidas", es(a[c]), es(de[c])])
    ev = ig.limpieza.EVALUADA
    if a.get(ev) is not None and de.get(ev) is not None:
        filas.append([f"`{ev}` nulo (no evaluadas, se dejan)", es(a[ev]), es(de[ev])])
    w.tabla(["Medida", "Antes", "Después"], filas, [9.4, 3.8, 3.8], ["l", "r", "r"], titulo="Efecto de la limpieza en el universo de la proyección.")
    w.lista([
        "**Tiempos:** no hay ni un tramo sin timbre, espera, conversación y postllamada, así que las reglas de la suma y de la imputación no "
        "se disparan hoy. El AHT y el TMO no cambian.",
        f"**Rellamada:** de las 21 columnas, solo `redial_customer_operations_72h_kpi_eval` tiene nulos: {es(a.get('redial_customer_operations_72h_kpi_eval', 0))} "
        f"({es(100 * a.get('redial_customer_operations_72h_kpi_eval', 0) / a['filas'], 1)} % de las filas), repartidos entre todos los meses y colas. "
        "Son llamadas no evaluadas: se dejan nulas y quedan fuera de la tasa de 72 h (decidido el 30/11/2026).",
        "**Efecto en el indicador:** la rellamada a 72 h se calcula solo sobre las llamadas evaluadas, entre las que ronda el 22 %. Si los nulos "
        "se pusieran a 0, la tasa global bajaría sin que hubiera menos rellamadas.",
    ])
    w.h2("6.2 Definición del AHT y del TMO")
    w.p("El fragmento de SQL aportado definía `AHT` como conversación + postllamada y `Time` como las cuatro columnas, y el paquete de "
        "proyecciones, el AHT como las cuatro y el TMO sin el timbre. Decidido el 30/11/2026: **TMO = timbre + espera + conversación + "
        "postllamada** y **AHT = espera + conversación + postllamada**, sin timbre. Lo usan la consulta de la proyección y `limpieza.py` "
        "(constante `COMPONENTES`). Las cifras anteriores a esa fecha se calcularon con la definición del paquete; como el timbre es de 1 s de "
        "mediana, la diferencia es de un segundo.")


def proyecciones(w: Informe, d, g):
    xl = d["excel"]
    w.h1("7. Proyecciones")
    if not xl:
        w.p("El Excel de proyección no estaba disponible al generar el informe.")
        return
    res = dict(zip(xl["resumen"]["Clave"], xl["resumen"]["Valor"]))
    w.p("La proyección usa el script `proyectar_atencion.py` del paquete de SOLARIS. Hace un backtest con las últimas 4 semanas apartadas, "
        "compara tres modelos y se queda con el que menos se equivoca por intervalo de 15 minutos. Después proyecta los próximos 14 días.")
    w.h2("7.1 Datos y modelos")
    w.tabla(["Elemento", "Valor"], [[k, str(res[k])] for k in ("Generado", "Datos reales desde", "Datos reales hasta", "Proyección desde",
                                                               "Proyección hasta", "Intervalos", "Días descartados", "Modelo llamadas",
                                                               "Modelo AHT", "Modelo TMO", "Modelo tipologías") if k in res],
            [5.0, 12.0], ["l", "l"], titulo="Resumen de la última proyección (Excel del paquete).")
    w.p("Los tres modelos que compiten:")
    w.lista([
        "**Regresión lineal (Ridge)** para AHT y TMO, y **Poisson** para llamadas, sobre día de la semana, intervalo, día × hora, festivo y tendencia.",
        "**Gradient boosting** (árboles), que recoge interacciones que la lineal no tiene.",
        "**Media estacional de 4 semanas**: el mismo día de la semana y el mismo intervalo. Es la referencia ingenua; si un modelo no le gana, "
        "no merece la pena.",
    ])
    w.p("Todos pesan más lo reciente (media vida de 56 días). El TMO se fuerza al mismo modelo que el AHT: con modelos distintos salían "
        "cruzados, algo imposible porque el TMO es el AHT más el timbre.")
    mod = xl["modelos"].copy()
    mod_i = mod[mod["Error intervalo %"].notna()]
    w.tabla(["Indicador", "Modelo", "Error intervalo %", "Error diario %", "Elegido"],
            [[r["Indicador"], r["Modelo"], es(r["Error intervalo %"], 2), es(r["Error diario %"], 2), "sí" if str(r["Elegido"]) == "sí" else ""]
             for _, r in mod_i.iterrows()],
            [2.6, 6.4, 3.0, 2.8, 2.2], ["l", "l", "r", "r", "c"], titulo="Backtest de las últimas 4 semanas: error ponderado por llamadas.")
    w.figura(g["backtest"], "Error del backtest por indicador y modelo.", ancho=14.0)
    tip = mod[mod["Error intervalo %"].isna()]
    if len(tip):
        w.p("**Tipologías:** regresión logística multinomial sobre las 12 tipologías que más pesan más «Otras». " +
            "; ".join(f"{r['Modelo']}: log-loss {es(r['Log-loss'], 4)}" for _, r in tip.iterrows() if pd.notna(r.get("Log-loss"))) +
            ". La logística empata con la proporción histórica: la mezcla de tipologías por franja es muy estable.")

    w.h2("7.2 La proyección de los próximos días")
    dia = xl["diario"].copy()
    pro = dia[dia["Tipo"] != "Real"]
    w.figura(g["proyeccion"], "Últimos 60 días reales y proyección, con la banda (percentiles 10 y 90 del error del backtest).", ancho=14.0)
    w.tabla(["Fecha", "Llamadas", "Banda llamadas", "AHT (s)", "Banda AHT (s)", "TMO (s)"],
            [[str(r["Fecha"])[:10], es(r["Llamadas"]), f"{es(r['Llamadas_bajo'])} – {es(r['Llamadas_alto'])}", es(r["AHT"]),
              f"{es(r['AHT_bajo'])} – {es(r['AHT_alto'])}", es(r["TMO"])] for _, r in pro.iterrows()],
            [2.6, 2.4, 3.8, 2.0, 3.6, 2.6], ["l", "r", "r", "r", "r", "r"], tam=8, titulo="Proyección diaria.")

    w.h2("7.3 Parámetros del modelo y prueba de la media vida")
    w.tabla(["Constante", "Valor", "Qué controla"], [
        ["`SEMANAS_BACKTEST`", "4", "Semanas finales apartadas para medir el error de cada modelo"],
        ["`MEDIA_VIDA_DIAS`", "56", "Cada 56 días el peso de un dato baja a la mitad"],
        ["`SEMANAS_TIPOLOGIA`", "16", "Semanas recientes para la regresión logística de tipologías"],
        ["`TOP_TIPOLOGIAS`", "12", "Tipologías que se modelan por separado; el resto va a «Otras»"],
        ["`MINIMO_LLAMADAS_INTERVALO`", "20", "Mínimo de llamadas en 8 semanas para que un intervalo entre en la proyección"],
    ], [5.2, 1.6, 10.2], ["l", "c", "l"], titulo="Constantes del script de proyección.")
    w.p("Son decisiones del autor, no valores calculados. Para comprobar la media vida se midió el error en 3 ventanas de 4 semanas (las 4 "
        "últimas, las 4 anteriores y las 4 de antes), con el mismo corte para todos los valores, y se promedió.")
    w.figura(g["media_vida"], "Error por intervalo según la media vida (promedio de 3 ventanas). La banda gris marca el valor actual, 56 días.",
             ancho=12.0)
    mv = ig.MEDIA_VIDA
    filas = []
    for ind in ("AHT", "Llamadas"):
        for modelo, vals in mv[ind].items():
            filas.append([f"{ind}, {modelo.lower()}"] + [es(v, 2) for v in vals])
    w.tabla(["Indicador y modelo"] + mv["x"], filas, [5.0, 1.9, 1.9, 1.9, 1.9, 1.9, 2.5], ["l"] + ["r"] * 6, tam=8,
            titulo="Error por intervalo (%) según la media vida, en días.")
    w.p("**Conclusión:** el 56 se mantiene. En AHT, los valores de 56 a 180 días empatan (9,46 a 9,49 %). En llamadas, olvidar poco rinde algo "
        "mejor (14,42 % sin olvido frente a 14,73 % con 56 días), pero por unos 0,3 puntos, menos que la incertidumbre de medir con unos "
        "10 meses de datos y 3 ventanas. Esa diferencia no cambia la elección de modelos.")
    w.p("También se probó entrenar solo con los datos desde junio o desde agosto (backtest de las 4 últimas semanas). Entrenar solo desde agosto "
        "empeora las llamadas (gradient boosting: 18,65 % de error por intervalo frente a 14,96 % con todos los datos; error diario 13,4 % frente a 6,4 %) "
        "y no mejora el AHT. Con unas 9 semanas el modelo no ve suficientes ciclos semanales. Se deja el entrenamiento con todos los datos; solo las "
        "tipologías se entrenan con los días que tienen Motivo 2 (el script descarta los días con más de un 30 % sin tipología, que es todo lo anterior "
        "al 04/08).")
    if "tendencia" in d:
        supuestos(w, d)


def supuestos(w: Informe, d):
    dsp = d["tendencia"]["dispersion"]
    w.h2("7.4 ¿Hace falta normalidad u homocedasticidad?")
    w.p("No para obtener las proyecciones. Ninguno de los modelos del script necesita que los datos ni los errores sigan una distribución normal. "
        "Lo que sí cambia según el modelo es qué supuestos se rompen y qué consecuencia tienen:")
    w.tabla(["Modelo", "¿Normalidad?", "¿Varianza constante?", "Qué importa de verdad"], [
        ["Regresión lineal Ridge (AHT, TMO)", "No para predecir; solo para intervalos clásicos",
         "Se compensa: cada intervalo pesa por sus llamadas, y la media de un intervalo con más llamadas es más estable",
         "Que el patrón sea estable en el tiempo y que no haya fuga del futuro al entrenar"],
        ["Regresión Poisson (llamadas)", "No: supone una cuenta, no una campana",
         f"Supone varianza = media. Aquí es {es(dsp['indice'], 1)} veces la media: hay sobredispersión",
         "La predicción puntual sigue siendo válida; lo que se distorsionaría son los errores típicos y las bandas teóricas"],
        ["Gradient boosting", "No", "No supone nada sobre la varianza", "Tener datos suficientes de cada combinación de día e intervalo"],
        ["Regresión logística (tipologías)", "No (la respuesta es una categoría)", "No aplica",
         "Que cada clase tenga datos; ya se descartan los días sin tipología"],
        ["Bandas de confianza del script", "No: son los percentiles 10 y 90 del error del backtest",
         "No: salen del error real, de modo que reflejan la varianza que hay", "Que el backtest sea representativo de lo que viene"],
    ], [3.6, 3.9, 5.0, 4.5], ["l", "l", "l", "l"], tam=8, titulo="Supuestos por modelo.")
    w.p(f"**Lo medido.** La varianza de las llamadas por intervalo (mismo día de la semana e intervalo, últimas 12 semanas, sin festivos ni días "
        f"duplicados) es {es(dsp['indice'], 2)} veces su media; la mediana por grupo es {es(dsp['mediana'], 2)} ({dsp['grupos']} grupos). Con "
        "Poisson sería 1. Esto no estropea la predicción puntual, pero significa que las bandas teóricas de un modelo Poisson serían demasiado "
        "estrechas. Como el script usa las bandas empíricas del backtest, no le afecta.")
    w.p("**Lo que sí conviene vigilar:** que los errores no estén correlacionados entre días seguidos (en una serie temporal lo suelen estar, por "
        "lo que no se debe validar mezclando fechas: el backtest ya aparta las últimas semanas en orden temporal), que no haya cambios de nivel "
        "bruscos sin tratar (ver 3.10) y que el AHT no cambie de definición.")


def comparativa(w: Informe, d):
    w.h1("8. Comparativa con la tabla anterior")
    w.p("Antes de pasar a `genesys_cloud_agent_kpi`, el EDA se hizo sobre `mo-customer-ops-reporting.CALLS_CHATS."
        "ALL_LLAMADAS_EJECUTIVO_BRUTOS_RELLAMADA`. Son tablas distintas, con distinta población y distinto filtro, por lo que sus cifras no "
        "deben cuadrar entre sí. Las cifras de la tabla anterior son de la ejecución del 04/11/2026.")
    K, esq, dt, de = d["kpis"], d["esquema"], d["dup_tabla"], d["dup_exactos_tabla"]
    w.tabla(["Aspecto", "Tabla anterior", "Tabla nueva (genesys_cloud_agent_kpi)"], [
        ["Filas desde el 01/01/2026", "12.634.724", es(d["filas"])],
        ["Columnas", "126", str(len(esq))],
        ["Nulos sobre todas las celdas", "50,83 %", es(100 * esq["nulos"].sum() / (d["filas"] * len(esq)), 2) + " %"],
        ["Columnas totalmente vacías", "0", str(int((esq["nulos"] == d["filas"]).sum()))],
        ["Columnas con más de la mitad de nulos", "70", str(int((esq["pct_nulos"] > 50).sum()))],
        ["Abandonos", "No trae (solo atendidas)", f"{es(K['abandonadas'])} ({es(100 * K['abandonadas'] / K['tramos'], 1)} %)"],
        ["Canal", "Solo llamadas", "Voz, correo y callback"],
        ["AHT", "Columna `aht`", "No trae: se calcula con la suma de los cuatro tiempos"],
        ["Tipología (Motivo 2)", "`ORB_..._interactionBusinessScope`", "No trae: se toma de `Insights-YGMM`"],
        ["Hora del tramo", "`start_time_m` en hora de España", "`start_time` en UTC"],
        ["Filas repetidas por tramo", "360 (0,00 %)", f"{es(dt['filas'] - dt['claves'])} ({es(100 * (dt['filas'] - dt['claves']) / dt['filas'], 2)} %)"],
        ["Grupos de tramos idénticos", "4", es(de["grupos"])],
        ["Servicio a estudiar", "—", "Niveles de servicio, desbordes, encuesta y rellamada a 1, 24, 48 y 72 horas"],
    ], [5.2, 5.4, 6.4], ["l", "l", "l"], titulo="Comparativa de las dos tablas.")
    w.p("La nueva tabla es mejor para proyectar (trae abandonos y nivel de servicio) pero exige más limpieza: tiene muchos más duplicados "
        "y los tiempos de la tabla completa incluyen valores imposibles. Según el propio paquete de proyecciones, en octubre se comprobó tramo a "
        "tramo que las llamadas, el AHT y la hora coinciden entre ambas tablas.")


def ultimo_dia_texto(d) -> str:
    da = d["dias_atipicos"]
    ult = d["diario"]["dia"].max()
    f = da[pd.to_datetime(da["día"]) == ult]
    base = "Vigilar el último día cargado: llega incompleto y el script de proyección descarta los días por debajo del 85 % de lo habitual."
    if len(f):
        return f"{base} Al generar los datos, el {ult:%d/%m} tenía el {es(100 * f['ratio'].iloc[0], 0)} % de lo habitual."
    return base


def pendientes(w: Informe, d):
    w.h1("9. Decisiones pendientes y recomendaciones")
    w.h2("9.1 Decisiones")
    w.tabla(["#", "Decisión", "Opciones", "Recomendación"], [
        ["1", "Columnas que suman AHT y TMO", "Decidido el 30/11/2026", "TMO = las 4 columnas; AHT = las 3 sin timbre"],
        ["2", "Conectar la limpieza a la consulta de la proyección", "Solo exactos (379 filas) o una fila por tramo (3.584)",
         "Una fila por tramo: es lo que corrige los días cargados dos veces"],
        ["3", "Qué fila de cada par duplicado se conserva", "La evaluada (kpi_eval con valor) u otro criterio",
         "La evaluada, tras confirmarlo con quien conoce la carga"],
        ["4", "Rellamada nula", "Decidido el 30/11/2026", "`redial_attended_*_kpi`: nulo = 0; a 72 h evaluada: nulo = no evaluada, fuera de la tasa"],
    ], [0.8, 4.4, 6.0, 5.8], ["c", "l", "l", "l"], tam=8, titulo="Decisiones abiertas.")
    w.h2("9.2 Pendientes técnicos")
    w.lista([
        "Subir la proyección a una tabla de BigQuery y programar el script cada día (pendientes del paquete original).",
        "Reautorizar el DSN `BQCOL` con la cuenta de Edge para poder analizar la consulta de averías (Schaman).",
        "Hecho (30/11/2026): `day` usa la fecha UTC del inicio, así que las consultas de la proyección toman el día de España de `start_time`.",
        "Medir los duplicados columna a columna sobre toda la tabla (BigQuery agotó el tiempo de espera).",
        "Localizar el origen de los tiempos de cientos de horas que aparecen fuera del universo de la proyección.",
        "Guardar `eda.py`, `resultados/eda/` y el notebook de averías antes de volver a copiar el paquete encima de `C:\\Prediccion`: al copiarlo "
        "se reemplazó la carpeta y se perdieron.",
    ])
    w.h2("9.3 Recomendaciones")
    w.lista([
        "Aplicar el deduplicado por tramo en la consulta de la proyección antes de reentrenar: las cifras de 28/06 y 04/07 se corrigen y el "
        "volumen de junio y julio baja un 1-2 %.",
        "No recortar los tiempos de las llamadas para esta proyección: el efecto en el AHT es del −0,01 % al excluir los tramos de más de 2 horas.",
        "Dejar `MEDIA_VIDA_DIAS = 56` y repetir la prueba cuando haya más de un año de histórico.",
        ultimo_dia_texto(d),
    ])


def anexos(w: Informe, d):
    w.h1("10. Anexos")
    w.h2("Anexo A. Definiciones")
    w.tabla(["Término", "Definición"], [
        ["Tramo", "Una fila de la tabla: un tramo de agente dentro de una conversación (`conversation_id` + `agent_step_order`)"],
        ["Atendida / abandonada", "`attended_call_kpi = 1` / `abandoned_call_kpi = 1`"],
        ["AHT", "Espera (hold) + conversación + postllamada, sin timbre, en segundos"],
        ["TMO", "Timbre + espera (hold) + conversación + postllamada, en segundos"],
        ["Universo de la proyección", "Entrantes atendidas de las 8 colas ATENFIDE de Yoigo y MásMóvil"],
        ["Intervalo", "Tramo de 15 minutos, en hora de España"],
        ["Backtest", "Entrenar con todo menos las últimas 4 semanas y medir el error en esas semanas"],
        ["Error por intervalo", "Suma de |proyectado − real| dividida por la suma de lo real, ponderada por llamadas en AHT y TMO"],
        ["Valla IQR", "Q3 + 1,5 × (Q3 − Q1): lo que la regla del rango intercuartílico considera atípico"],
        ["Rellamada a N horas", "Una llamada posterior del mismo cliente en el mismo ámbito (departamento, servicio o subservicio) dentro de N horas"],
    ], [4.2, 12.8], ["l", "l"], titulo="Definiciones.")
    w.h2("Anexo B. Cómo ejecutar")
    w.codigo("python codigo/main.py                      # proyecta con el CSV del paquete\n"
             "python codigo/main.py --bigquery           # descarga reales nuevos y proyecta\n"
             "python codigo/main.py --eda                # proyecta y hace el EDA\n"
             "python codigo/main.py --solo-eda           # solo el EDA\n"
             "python codigo/atipicos_duplicados.py       # atípicos y duplicados\n"
             "python codigo/limpieza.py --por-clave      # informe de la limpieza (una fila por tramo)\n"
             "python codigo/informe_word.py              # regenera este informe")
    w.h2("Anexo C. Limitaciones")
    w.lista([
        "Los percentiles son aproximados (`APPROX_QUANTILES`); los conteos son exactos.",
        "Las distribuciones y las cifras por día, hora y servicio salen de una muestra de 1 de cada 28 conversaciones; las absolutas son estimadas.",
        "La comparación columna a columna de los duplicados solo se hizo en el universo de la proyección.",
        "El backtest usa unos 10 meses de datos; las diferencias menores de un punto entre modelos no son concluyentes.",
        "La imputación con el promedio de días anteriores se probó con datos de ejemplo en pandas; en BigQuery la consulta se ejecuta sin errores, "
        "pero hoy no hay nada que imputar, así que no está verificada con datos reales.",
        "La tabla de la comparativa con la tabla anterior usa las cifras de la ejecución del 04/11/2026.",
    ])


def main():
    sin_consulta = "--sin-consulta" in sys.argv
    r = ig.preparar_todo(recargar=not sin_consulta)
    d, g = r["datos"], r["graficas"]
    w = Informe()
    portada(w, d)
    contenido(w)
    resumen(w, d)
    alcance(w, d)
    eda(w, d, g)
    duplicados(w, d, g)
    atipicos(w, d, g)
    nulos(w, d)
    proyecciones(w, d, g)
    comparativa(w, d)
    pendientes(w, d)
    anexos(w, d)
    ig.CARPETA.mkdir(exist_ok=True)
    w.doc.save(SALIDA)
    # Anexo D: los resultados completos de eda.py y atipicos_duplicados.py, para que todo el EDA quede en este único archivo
    import anexo_eda
    anexo_eda.anadir_anexo(SALIDA)
    print(f"Informe: {SALIDA}")


if __name__ == "__main__":
    main()
