using System.Globalization;
using WebApplication2.Models;

namespace WebApplication2.Services
{
    /// <summary>
    /// Lee el Excel de las proyecciones de Atención (03/11/2026). Lo escribe <c>Herramientas/proyecciones/proyectar_atencion.py</c>
    /// con los reales de <c>mm-datamart-kd.ATC.genesys_cloud_agent_kpi</c> (desde el 04/11/2026; antes,
    /// <c>CALLS_CHATS.ALL_LLAMADAS_EJECUTIVO_BRUTOS_RELLAMADA</c>), las 8 colas de Atención, y los modelos fijados en el script. Mientras no esté en una tabla de BigQuery, la web lo lee de disco
    /// (<c>Proyecciones:Atencion</c>, por defecto <c>App_Data/proyecciones/proyecciones_atencion.xlsx</c>) y lo vuelve a leer
    /// cuando cambia la fecha del fichero. Sin fichero, la hoja sigue en «Próximamente».
    /// </summary>
    public sealed class ProyeccionesAtencion
    {
        private readonly string _ruta;
        private readonly ILogger<ProyeccionesAtencion> _logger;
        private readonly object _candado = new();
        private DatosProyeccion? _datos;
        private DateTime _mirado = DateTime.MinValue;

        public ProyeccionesAtencion(IConfiguration configuracion, IWebHostEnvironment entorno, ILogger<ProyeccionesAtencion> logger)
        {
            string ruta = configuracion["Proyecciones:Atencion"] ?? Path.Combine("App_Data", "proyecciones", "proyecciones_atencion.xlsx");
            _ruta = Path.IsPathRooted(ruta) ? ruta : Path.Combine(entorno.ContentRootPath, ruta);
            _logger = logger;
        }

        public DatosProyeccion? Obtener()
        {
            lock (_candado)
            {
                if (DateTime.Now - _mirado < TimeSpan.FromSeconds(5)) return _datos;
                _mirado = DateTime.Now;
                if (!File.Exists(_ruta)) return _datos = null;
                var fecha = File.GetLastWriteTime(_ruta);
                if (_datos is not null && _datos.Fichero == fecha) return _datos;
                try
                {
                    _datos = Leer(fecha);
                    _logger.LogInformation("Proyecciones de Atención: {Dias} días, {Intervalos} intervalos y {Tipologias} filas de tipologías leídos de {Ruta}.",
                        _datos.Diario.Count, _datos.Intervalos.Count, _datos.Tipologias.Count, _ruta);
                }
                catch (Exception ex)
                {
                    // El script lo escribe en un temporal y lo sustituye: si se lee a medias, se queda lo que había.
                    _logger.LogWarning(ex, "Proyecciones de Atención: no se pudo leer {Ruta}.", _ruta);
                }
                return _datos;
            }
        }

        private DatosProyeccion Leer(DateTime fecha)
        {
            using var flujo = new FileStream(_ruta, FileMode.Open, FileAccess.Read, FileShare.ReadWrite);
            var memoria = new MemoryStream();
            flujo.CopyTo(memoria);

            List<Dictionary<string, CeldaXlsx>> Hoja(string nombre)
            {
                memoria.Position = 0;
                var filas = LectorXlsx.Leer(memoria, nombre);
                if (filas.Count == 0) return new();
                var cabecera = filas[0].Celdas.ToDictionary(c => c.Key, c => c.Value.Texto.Trim());
                return filas.Skip(1).Select(f => f.Celdas
                        .Where(c => cabecera.ContainsKey(c.Key))
                        .ToDictionary(c => cabecera[c.Key], c => c.Value, StringComparer.OrdinalIgnoreCase))
                    .ToList();
            }

            static string T(Dictionary<string, CeldaXlsx> f, string c) => f.TryGetValue(c, out var v) ? v.Texto.Trim() : "";
            static double? N(Dictionary<string, CeldaXlsx> f, string c) => f.TryGetValue(c, out var v) ? v.Numero : null;
            static double D(Dictionary<string, CeldaXlsx> f, string c) => N(f, c) ?? 0;
            static DateTime F(Dictionary<string, CeldaXlsx> f) =>
                DateTime.TryParseExact(T(f, "Fecha"), "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out var d) ? d : DateTime.MinValue;

            var resumen = Hoja("Resumen").Where(f => T(f, "Clave").Length > 0)
                .ToDictionary(f => T(f, "Clave"), f => T(f, "Valor"), StringComparer.OrdinalIgnoreCase);

            var diario = Hoja("Diario").Select(f => new DiaProyeccion(F(f), T(f, "Tipo") == "Real", D(f, "Llamadas"), D(f, "AHT"), D(f, "TMO"),
                    N(f, "Llamadas_bajo"), N(f, "Llamadas_alto"), N(f, "AHT_bajo"), N(f, "AHT_alto"), N(f, "TMO_bajo"), N(f, "TMO_alto")))
                .Where(d => d.Fecha > DateTime.MinValue).OrderBy(d => d.Fecha).ToList();

            var intervalos = Hoja("Intervalos").Select(f => new IntervaloProyeccion(F(f), T(f, "Intervalo"),
                    D(f, "Llamadas"), D(f, "Llamadas_bajo"), D(f, "Llamadas_alto"), D(f, "AHT"), D(f, "AHT_bajo"), D(f, "AHT_alto"),
                    D(f, "TMO"), D(f, "TMO_bajo"), D(f, "TMO_alto"), T(f, "Tipologia_principal"), D(f, "Proporcion_principal")))
                .Where(i => i.Fecha > DateTime.MinValue).OrderBy(i => i.Fecha).ThenBy(i => i.Intervalo, StringComparer.Ordinal).ToList();

            var tipologias = Hoja("Tipologias").Select(f => new TipologiaProyeccion(F(f), T(f, "Intervalo"), T(f, "Tipologia"),
                    D(f, "Proporcion"), D(f, "Llamadas")))
                .Where(t => t.Fecha > DateTime.MinValue).ToList();

            var perfil = Hoja("Perfil").Select(f => new PerfilProyeccion((int)D(f, "Dia_semana"), T(f, "Intervalo"),
                D(f, "Llamadas_media"), D(f, "AHT"), D(f, "TMO"))).ToList();

            var modelos = Hoja("Modelos").Select(f =>
            {
                double? acierto = f.FirstOrDefault(c => c.Key.StartsWith("Acierto", StringComparison.OrdinalIgnoreCase)).Value?.Numero;
                return new ModeloProyeccion(T(f, "Indicador"), T(f, "Modelo"), N(f, "Error intervalo %"), N(f, "Error diario %"),
                    N(f, "Log-loss"), acierto, T(f, "Elegido").Length > 0);
            }).Where(m => m.Modelo.Length > 0).ToList();

            return new DatosProyeccion
            {
                Resumen = resumen, Diario = diario, Intervalos = intervalos, Tipologias = tipologias, Perfil = perfil, Modelos = modelos,
                Leido = DateTime.Now, Fichero = fecha,
            };
        }

        /// <summary>Lo que pinta la hoja para un día proyectado (si no es de la proyección, el primero).</summary>
        public static ProyeccionAtencionVista Vista(DatosProyeccion datos, DateTime? dia, string? granularidad)
        {
            var dias = datos.Proyectados.Select(d => d.Fecha).ToList();
            DateTime elegido = dia is { } d0 && dias.Contains(d0.Date) ? d0.Date : dias.FirstOrDefault();
            string gran = granularidad == "15" ? "15" : "hora";

            var intervalos = datos.Intervalos.Where(i => i.Fecha == elegido).ToList();
            int diaSemana = (int)elegido.DayOfWeek == 0 ? 7 : (int)elegido.DayOfWeek;
            var perfil = datos.Perfil.Where(p => p.DiaSemana == diaSemana).OrderBy(p => p.Intervalo, StringComparer.Ordinal).ToList();

            var tip = datos.Tipologias.Where(t => t.Fecha == elegido).ToList();
            var columnas = tip.GroupBy(t => t.Tipologia).OrderBy(g => g.Key == "Otras" ? 1 : 0).ThenByDescending(g => g.Sum(t => t.Llamadas))
                .Select(g => g.Key).ToList();
            string Franja(string intervalo) => gran == "15" ? intervalo : intervalo[..2] + ":00";
            var filas = tip.GroupBy(t => Franja(t.Intervalo)).OrderBy(g => g.Key, StringComparer.Ordinal).Select(g =>
            {
                double llamadas = g.Sum(t => t.Llamadas);
                IReadOnlyDictionary<string, double> prop = g.GroupBy(t => t.Tipologia)
                    .ToDictionary(x => x.Key, x => llamadas > 0 ? x.Sum(t => t.Llamadas) / llamadas : x.Average(t => t.Proporcion));
                return (g.Key, llamadas, prop);
            }).ToList();

            return new ProyeccionAtencionVista
            {
                Datos = datos, Dia = elegido, Granularidad = gran, IntervalosDia = intervalos, PerfilDia = perfil,
                Columnas = columnas, FilasTipologia = filas, DiaElegido = datos.Proyectados.FirstOrDefault(x => x.Fecha == elegido),
            };
        }
    }
}
