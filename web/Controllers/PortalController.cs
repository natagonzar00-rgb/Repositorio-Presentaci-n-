using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using WebApplication2.Models;
using WebApplication2.Services;

namespace WebApplication2.Controllers
{
    [Authorize]
    public class PortalController : Controller
    {
        /// <summary>Menú de Yoigo · MásMóvil: Atención, Técnico, Técnico Reales, Retención y Recontacto (WhatsApp).</summary>
        [HttpGet]
        public IActionResult Index()
        {
            return View(Vertical.Todas);
        }

        /// <summary>Menú de Orange: Orange Técnico, Orange Masivo, Casos Siebel y BO Tiendas.</summary>
        [HttpGet]
        public IActionResult Orange()
        {
            return View();
        }

        /// <summary>Menú de Jazztel (09/10/2026): GAIA BO.</summary>
        [HttpGet]
        public IActionResult Jazztel()
        {
            return View();
        }

        /// <summary>Hoja de Proyecciones de una marca (03/11/2026), todavía «Próximamente». Clave: ygmm, orange o jazztel.</summary>
        [HttpGet]
        public IActionResult Proyecciones([FromServices] ProyeccionesAtencion proyecciones, string? marca, DateTime? dia = null, string? gran = null)
        {
            // Yoigo ya tiene datos (03/11/2026): AHT, TMO y tipologías de Atención por 15 minutos, del Excel de
            // Herramientas/proyecciones/proyectar_atencion.py. Sin el fichero, la hoja sigue en «Próximamente».
            if (string.Equals(marca, "ygmm", StringComparison.OrdinalIgnoreCase) && proyecciones.Obtener() is { } datos && datos.Proyectados.Any())
                ViewData["ProyAtencion"] = ProyeccionesAtencion.Vista(datos, dia, gran);
            return marca?.ToLowerInvariant() switch
            {
                "orange" => View(("Orange", "orange", "Orange")),
                "jazztel" => View(("Jazztel", "jazztel", "Jazztel")),
                "ygmm" => View(("Yoigo y MásMóvil", "ygmm", "Index")),
                _ => RedirectToAction("Index", "Account"),
            };
        }

        /// <summary>Botones de actualizar: vacía la caché de un informe o de todos y los recarga en segundo plano.</summary>
        [HttpPost]
        [ValidateAntiForgeryToken]
        public IActionResult Actualizar([FromServices] ActualizacionDatos actualizacion, [FromServices] AccesosService accesos, string? informe = null)
        {
            // «Todos» solo lo lanza el propietario (Cesar, 30/09/2026: «a solamente mi usuario déjale actualizar todo»); cada
            // informe suelto, quien tenga ese módulo. Una clave que no es de ningún informe se rechaza (01/10/2026): antes
            // Lanzar la tomaba por «todos» y un administrador total se saltaba la regla del propietario.
            if (!string.IsNullOrEmpty(informe) && !ActualizacionDatos.Informes.Contains(informe))
                return BadRequest(new { lanzada = false, estado = actualizacion.Estado(m => accesos.Puede(User, m)) });

            bool permitido = string.IsNullOrEmpty(informe)
                ? accesos.EsPropietario(User.FindFirst(AccesosService.ClaimUsuario)?.Value)
                : accesos.Puede(User, informe);
            if (!permitido) return StatusCode(403, new { lanzada = false, estado = actualizacion.Estado(m => accesos.Puede(User, m)) });

            // Sin «informe», todos; con él, solo ese (una clave de ActualizacionDatos.Informes).
            bool lanzada = actualizacion.Lanzar(informe);
            return Json(new { lanzada, estado = actualizacion.Estado(m => accesos.Puede(User, m)) });
        }

        [HttpGet]
        public IActionResult EstadoDatos([FromServices] ActualizacionDatos actualizacion, [FromServices] AccesosService accesos) =>
            Json(actualizacion.Estado(m => accesos.Puede(User, m)));
    }
}
