namespace WebApplication2.Models
{
    /// <summary>
    /// Proyecciones de Atención (03/11/2026): lo que deja en el Excel <c>Herramientas/proyecciones/proyectar_atencion.py</c>
    /// (AHT, TMO, llamadas y tipologías por intervalo de 15 minutos, con los reales de la Transferencia piloto). La web solo lo lee.
    /// </summary>
    public sealed record DiaProyeccion(DateTime Fecha, bool Real, double Llamadas, double Aht, double Tmo,
        double? LlamadasBajo, double? LlamadasAlto, double? AhtBajo, double? AhtAlto, double? TmoBajo, double? TmoAlto);

    public sealed record IntervaloProyeccion(DateTime Fecha, string Intervalo, double Llamadas, double LlamadasBajo, double LlamadasAlto,
        double Aht, double AhtBajo, double AhtAlto, double Tmo, double TmoBajo, double TmoAlto,
        string TipologiaPrincipal, double ProporcionPrincipal);

    public sealed record TipologiaProyeccion(DateTime Fecha, string Intervalo, string Tipologia, double Proporcion, double Llamadas);

    /// <summary>El día real medio de las 8 últimas semanas, por día de la semana (1 = lunes) e intervalo.</summary>
    public sealed record PerfilProyeccion(int DiaSemana, string Intervalo, double LlamadasMedia, double Aht, double Tmo);

    public sealed record ModeloProyeccion(string Indicador, string Modelo, double? ErrorIntervalo, double? ErrorDiario,
        double? LogLoss, double? Acierto, bool Elegido);

    public sealed class DatosProyeccion
    {
        public IReadOnlyDictionary<string, string> Resumen { get; init; } = new Dictionary<string, string>();
        public IReadOnlyList<DiaProyeccion> Diario { get; init; } = Array.Empty<DiaProyeccion>();
        public IReadOnlyList<IntervaloProyeccion> Intervalos { get; init; } = Array.Empty<IntervaloProyeccion>();
        public IReadOnlyList<TipologiaProyeccion> Tipologias { get; init; } = Array.Empty<TipologiaProyeccion>();
        public IReadOnlyList<PerfilProyeccion> Perfil { get; init; } = Array.Empty<PerfilProyeccion>();
        public IReadOnlyList<ModeloProyeccion> Modelos { get; init; } = Array.Empty<ModeloProyeccion>();
        public DateTime Leido { get; init; }
        public DateTime Fichero { get; init; }

        public IEnumerable<DiaProyeccion> Proyectados => Diario.Where(d => !d.Real);
        public IEnumerable<DiaProyeccion> Reales => Diario.Where(d => d.Real);
    }

    /// <summary>La hoja de Proyecciones de Yoigo con datos: el día elegido y lo que se pinta de él.</summary>
    public sealed class ProyeccionAtencionVista
    {
        public DatosProyeccion Datos { get; init; } = new();
        public DateTime Dia { get; init; }
        /// <summary>«hora» (por defecto) o «15»: cómo se agrupan las tipologías del día.</summary>
        public string Granularidad { get; init; } = "hora";
        public IReadOnlyList<IntervaloProyeccion> IntervalosDia { get; init; } = Array.Empty<IntervaloProyeccion>();
        public IReadOnlyList<PerfilProyeccion> PerfilDia { get; init; } = Array.Empty<PerfilProyeccion>();
        /// <summary>Las tipologías en columnas, de la que más pesa en el día a la que menos («Otras» al final).</summary>
        public IReadOnlyList<string> Columnas { get; init; } = Array.Empty<string>();
        /// <summary>Filas de la tabla de tipologías: franja, llamadas y la proporción de cada columna.</summary>
        public IReadOnlyList<(string Franja, double Llamadas, IReadOnlyDictionary<string, double> Proporcion)> FilasTipologia { get; init; }
            = Array.Empty<(string, double, IReadOnlyDictionary<string, double>)>();
        public DiaProyeccion? DiaElegido { get; init; }
    }
}
