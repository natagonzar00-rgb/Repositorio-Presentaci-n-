using System.Globalization;
using System.IO.Compression;
using System.Xml;
using System.Xml.Linq;

namespace WebApplication2.Services
{
    /// <summary>Una celda leída: el texto tal cual, el número si lo es y si su formato es de fecha.</summary>
    public sealed record CeldaXlsx(string Texto, double? Numero, bool EsFecha);

    /// <summary>Una fila de la hoja: su número (1, 2…) y sus celdas por columna (A = 1).</summary>
    public sealed record FilaXlsx(int Numero, IReadOnlyDictionary<int, CeldaXlsx> Celdas);

    /// <summary>
    /// Lee una sola hoja de un .xlsx sin librerías, igual que <see cref="DocxInforme"/> escribe Word a mano: un .xlsx es un zip
    /// con XML, sin paquetes nuevos. Vino de GAIA Formación (06/10/2026, retirada con Clanes el 23/10) y hoy lo usan las
    /// Proyecciones (03/11/2026). Solo se abre la hoja pedida.
    /// </summary>
    public static class LectorXlsx
    {
        private static readonly XNamespace S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main";
        private static readonly XNamespace R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
        private static readonly XNamespace Rel = "http://schemas.openxmlformats.org/package/2006/relationships";

        /// <summary>Formatos de número de Excel que ya vienen definidos y son de fecha u hora.</summary>
        private static readonly HashSet<int> FechasIncorporadas = new() { 14, 15, 16, 17, 18, 19, 20, 21, 22, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 45, 46, 47, 50, 51, 52, 53, 54, 55, 56, 57, 58 };

        public static List<FilaXlsx> Leer(Stream flujo, string hoja)
        {
            using var zip = new ZipArchive(flujo, ZipArchiveMode.Read, leaveOpen: true);
            var libro = Cargar(zip, "xl/workbook.xml") ?? throw new InvalidDataException("El fichero no es un libro de Excel (.xlsx).");
            var nodo = libro.Root?.Element(S + "sheets")?.Elements(S + "sheet")
                .FirstOrDefault(e => string.Equals(((string?)e.Attribute("name"))?.Trim(), hoja, StringComparison.OrdinalIgnoreCase))
                ?? throw new InvalidDataException($"El Excel no tiene la hoja «{hoja}».");
            var id = (string?)nodo.Attribute(R + "id");
            var destino = Cargar(zip, "xl/_rels/workbook.xml.rels")?.Root?.Elements(Rel + "Relationship")
                .FirstOrDefault(e => (string?)e.Attribute("Id") == id)?.Attribute("Target")?.Value
                ?? throw new InvalidDataException($"No se encuentra la hoja «{hoja}» dentro del Excel.");
            var ruta = destino.StartsWith('/') ? destino.TrimStart('/') : "xl/" + destino.Replace("../", "");

            var compartidas = TextosCompartidos(zip);
            var fechas = EstilosDeFecha(zip);
            var entrada = zip.GetEntry(ruta) ?? throw new InvalidDataException($"No se encuentra la hoja «{hoja}» dentro del Excel.");

            var filas = new List<FilaXlsx>();
            using var lector = XmlReader.Create(entrada.Open(), new XmlReaderSettings { IgnoreWhitespace = false, DtdProcessing = DtdProcessing.Prohibit });
            int numeroFila = 0;
            Dictionary<int, CeldaXlsx>? actual = null;
            // XNode.ReadFrom ya deja el lector en el nodo siguiente: tras leer una celda no se llama a Read (se saltaría la próxima).
            lector.Read();
            while (!lector.EOF)
            {
                if (lector.NodeType != XmlNodeType.Element || lector.NamespaceURI != S.NamespaceName)
                {
                    lector.Read();
                    continue;
                }
                if (lector.LocalName == "row")
                {
                    numeroFila = int.TryParse(lector.GetAttribute("r"), out var n) ? n : numeroFila + 1;
                    actual = new Dictionary<int, CeldaXlsx>();
                    filas.Add(new FilaXlsx(numeroFila, actual));
                    if (lector.IsEmptyElement) actual = null;
                    lector.Read();
                }
                else if (lector.LocalName != "c" || actual is null)
                {
                    lector.Read();
                }
                else
                {
                    var referencia = lector.GetAttribute("r");
                    var columna = referencia is null ? actual.Keys.DefaultIfEmpty(0).Max() + 1 : Columna(referencia);
                    var tipo = lector.GetAttribute("t") ?? "n";
                    var estilo = int.TryParse(lector.GetAttribute("s"), out var s) ? s : 0;
                    var celda = (XElement)XNode.ReadFrom(lector);
                    var valor = (string?)celda.Element(S + "v") ?? "";
                    CeldaXlsx? leida = tipo switch
                    {
                        "s" => int.TryParse(valor, out var i) && i >= 0 && i < compartidas.Count ? new(compartidas[i], null, false) : null,
                        "inlineStr" => new(string.Concat(celda.Descendants(S + "t").Select(t => t.Value)), null, false),
                        "str" or "e" => new(valor, null, false),
                        "b" => new(valor == "1" ? "VERDADERO" : "FALSO", null, false),
                        "d" => new(valor, null, true),
                        _ => double.TryParse(valor, NumberStyles.Float, CultureInfo.InvariantCulture, out var d)
                            ? new(valor, d, fechas.Contains(estilo)) : null,
                    };
                    if (leida is not null) actual[columna] = leida;
                }
            }
            return filas;
        }

        private static XDocument? Cargar(ZipArchive zip, string ruta)
        {
            var e = zip.GetEntry(ruta);
            if (e is null) return null;
            using var s = e.Open();
            return XDocument.Load(s);
        }

        /// <summary>La tabla de textos compartidos (cada &lt;si&gt; puede venir en varios trozos con formato).</summary>
        private static List<string> TextosCompartidos(ZipArchive zip)
            => Cargar(zip, "xl/sharedStrings.xml")?.Root?.Elements(S + "si")
                   .Select(si => string.Concat(si.Elements(S + "t").Concat(si.Elements(S + "r").Elements(S + "t")).Select(t => t.Value)))
                   .ToList() ?? new();

        /// <summary>Los índices de estilo de celda (cellXfs) cuyo formato de número es de fecha.</summary>
        private static HashSet<int> EstilosDeFecha(ZipArchive zip)
        {
            var raiz = Cargar(zip, "xl/styles.xml")?.Root;
            var resultado = new HashSet<int>();
            if (raiz is null) return resultado;
            var propios = raiz.Element(S + "numFmts")?.Elements(S + "numFmt")
                .Where(f => int.TryParse((string?)f.Attribute("numFmtId"), out _))
                .ToDictionary(f => int.Parse((string)f.Attribute("numFmtId")!), f => (string?)f.Attribute("formatCode") ?? "") ?? new();
            var i = 0;
            foreach (var xf in raiz.Element(S + "cellXfs")?.Elements(S + "xf") ?? Enumerable.Empty<XElement>())
            {
                var formato = int.TryParse((string?)xf.Attribute("numFmtId"), out var f) ? f : 0;
                if (FechasIncorporadas.Contains(formato) || (propios.TryGetValue(formato, out var codigo) && EsCodigoDeFecha(codigo)))
                    resultado.Add(i);
                i++;
            }
            return resultado;
        }

        /// <summary>Un formato propio es de fecha si, sin lo que va entre comillas o corchetes, lleva día o año.</summary>
        private static bool EsCodigoDeFecha(string codigo)
        {
            var limpio = System.Text.RegularExpressions.Regex.Replace(codigo, "\"[^\"]*\"|\\[[^\\]]*\\]|\\\\.", "");
            return limpio.IndexOfAny(new[] { 'd', 'D', 'y', 'Y' }) >= 0;
        }

        /// <summary>«B12» → 2.</summary>
        private static int Columna(string referencia)
        {
            var n = 0;
            foreach (var c in referencia)
            {
                if (!char.IsLetter(c)) break;
                n = n * 26 + (char.ToUpperInvariant(c) - 'A' + 1);
            }
            return n;
        }
    }
}
