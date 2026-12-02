"""Proyecciones de Atención (03/11/2026): entra como claude.pruebas (solo localhost) y mira la tarjeta del menú de Yoigo y la hoja
de Proyecciones con el Excel de Herramientas/proyecciones/proyectar_atencion.py. La contraseña se lee de appsettings.Local.json y
nunca se imprime. Uso: python Herramientas/prueba_proyecciones.py [http://localhost:5159]"""
import http.cookiejar, json, re, sys, urllib.parse, urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:5159"
assert "localhost" in BASE or "127.0.0.1" in BASE, "solo contra localhost"
cfg = json.load(open(r"C:\Users\cesarfernandova.jcol\Downloads\WebApplication2\appsettings.Local.json", encoding="utf-8-sig"))["Gaia"]["CuentaPruebas"]
abridor = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def get(ruta):
    r = abridor.open(BASE + ruta, timeout=120)
    return r.status, r.read().decode("utf-8")


def token(html):
    return re.search(r'name="__RequestVerificationToken"[^>]*value="([^"]+)"', html).group(1)


_, h = get("/Account/Login")
abridor.open(BASE + "/Account/Login", urllib.parse.urlencode(
    {"usuario": cfg["Usuario"], "contrasena": cfg["Contrasena"], "__RequestVerificationToken": token(h)}).encode(), timeout=60)

st, h = get("/Portal")
m = re.search(r'class="proy-dato-real">(.*?)</p>', h, re.S)
print("Menú Yoigo", st, "| tarjeta:", re.sub(r"\s+", " ", re.sub("<[^>]+>", " ", m.group(1))).strip() if m else "SIN DATO")

for q in ["", "&ind=tmo", "&gran=15", "&dia=2026-11-08"]:
    st, h = get("/Portal/Proyecciones?marca=ygmm" + q)
    datos = [re.sub(r"\s+", " ", re.sub("<[^>]+>", " ", x)).strip() for x in re.findall(r'<article class="pa-dato[^"]*"[^>]*>(.*?)</article>', h, re.S)]
    filas = len(re.findall(r'<td class="num pa-calor', h))
    print(f"Hoja{q or ' (por defecto)'}: {st}, tarjetas {len(datos)}, celdas de tipología {filas}, puntos {h.count('pa-punto')}")
    for d in datos[:3]:
        print("   ", d)

for marca in ["orange", "jazztel"]:
    st, h = get(f"/Portal/Proyecciones?marca={marca}")
    print(marca, st, "Próximamente" in h, "pa-dato" not in h)
