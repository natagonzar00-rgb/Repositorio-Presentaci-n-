"""
Punto de entrada del proyecto de proyecciones de Atención (fuente: mm-datamart-kd.ATC.genesys_cloud_agent_kpi).

Desde aquí se corre todo, sin acordarse de rutas:
  1. Comprueba que están instaladas las librerías.
  2. Proyección: lanza Herramientas/proyecciones/proyectar_atencion.py (backtest, modelos, proyección y Excel) y enseña el resumen,
     los modelos elegidos y los próximos días.
  3. EDA: lanza eda.py (análisis exploratorio de la tabla origen, con gráficas en resultados/eda/).

Uso (desde C:\\Prediccion):
  python codigo/main.py                      proyecta con el CSV que ya hay (sin BigQuery), 14 días
  python codigo/main.py --bigquery           descarga los reales de BigQuery (DSN BQCOL) y proyecta
  python codigo/main.py --eda                proyecta y, después, hace el análisis exploratorio
  python codigo/main.py --solo-eda           solo el análisis exploratorio
  python codigo/main.py --dias 7             otro horizonte
  python codigo/main.py --solo-resumen       no proyecta: enseña lo que tiene el Excel actual
  python codigo/main.py --abrir              al terminar, abre el Excel
  python codigo/main.py --salida ruta.xlsx   guarda el Excel en otra ruta
Opciones del EDA (con --eda o --solo-eda): --desde 2026-01-01, --muestra 10, --recargar
"""
import argparse
import importlib.util
import os
import runpy
import sys
import warnings
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]  # carpeta del proyecto (el código vive en codigo/)
SCRIPT = RAIZ / "Herramientas" / "proyecciones" / "proyectar_atencion.py"
EDA = RAIZ / "codigo" / "eda.py"
CSV = RAIZ / "App_Data" / "proyecciones" / "reales_atencion_15min.csv"
EXCEL = RAIZ / "App_Data" / "proyecciones" / "proyecciones_atencion.xlsx"

# módulo que se importa -> paquete que se instala
LIBRERIAS = {"pandas": "pandas", "numpy": "numpy", "sklearn": "scikit-learn", "openpyxl": "openpyxl", "holidays": "holidays"}


def hay(modulo: str) -> bool:
    return importlib.util.find_spec(modulo) is not None


def comprobar_librerias(bigquery: bool, eda: bool) -> bool:
    faltan = [pip for mod, pip in LIBRERIAS.items() if not hay(mod)]
    if eda and not hay("matplotlib"):
        faltan.append("matplotlib")
    if bigquery and not hay("pyodbc") and not hay("pypyodbc"):
        faltan.append("pypyodbc")  # pyodbc no se instala en Python 3.15
    if faltan:
        print("Faltan librerías. Instálalas con:")
        print(f"  {Path(sys.executable).name} -m pip install {' '.join(faltan)}")
        return False
    return True


def usar_pypyodbc():
    """Los scripts hacen `import pyodbc`. Si no está (Python 3.15), pypyodbc, que es puro Python, hace el mismo papel."""
    if not hay("pyodbc") and hay("pypyodbc"):
        import pypyodbc
        pypyodbc.lowercase = False  # por defecto pypyodbc pasa los nombres de columna a minúsculas ('Fecha' -> 'fecha')
        sys.modules["pyodbc"] = pypyodbc


def ejecutar(script: Path, argumentos: list[str]) -> int:
    sys.argv = [str(script)] + argumentos
    sys.path.insert(0, str(script.parent))
    # los avisos de pandas por dt.dayofweek (en desuso) no afectan al resultado y tapan la salida
    warnings.filterwarnings("ignore", category=UserWarning)
    warnings.filterwarnings("ignore", message=".*dayofweek.*")
    try:
        runpy.run_path(str(script), run_name="__main__")
    except SystemExit as salida:
        return int(salida.code or 0)
    except Exception as error:
        print(f"\n{script.name} falló: {error}")
        return 1
    return 0


def proyectar(args) -> int:
    if not SCRIPT.exists():
        print(f"No encuentro {SCRIPT}")
        return 1
    if not args.bigquery and not CSV.exists():
        print(f"No hay CSV de reales en {CSV}.\nUsa  python codigo/main.py --bigquery  para descargarlos de BigQuery.")
        return 1
    argumentos = ["--dias", str(args.dias)]
    if args.ventana_dias:
        argumentos += ["--ventana-dias", str(args.ventana_dias)]
    if args.elegir_por_error:
        argumentos.append("--elegir-por-error")
    if not args.bigquery:
        argumentos.append("--sin-consulta")
    if args.salida:
        argumentos += ["--salida", args.salida]
    codigo = ejecutar(SCRIPT, argumentos)
    if codigo and args.bigquery:
        print("Si el problema es BigQuery (DSN BQCOL, permisos, VPN), prueba sin él:  python codigo/main.py")
    return codigo


def analisis_exploratorio(args) -> int:
    if not EDA.exists():
        print(f"No encuentro {EDA}")
        return 1
    argumentos = ["--desde", args.desde, "--muestra", str(args.muestra)]
    if args.recargar:
        argumentos.append("--recargar")
    print("\nEDA de mm-datamart-kd.ATC.genesys_cloud_agent_kpi (necesita BigQuery; tarda unos minutos la primera vez)...")
    return ejecutar(EDA, argumentos)


def resumen(excel: Path) -> int:
    import pandas as pd
    if not excel.exists():
        print(f"Todavía no hay Excel en {excel}. Ejecuta  python codigo/main.py")
        return 1
    hojas = pd.read_excel(excel, sheet_name=None)
    linea = "=" * 78
    print(f"\n{linea}\nRESUMEN  ({excel})\n{linea}")
    for _, f in hojas["Resumen"].iterrows():
        print(f"  {f['Clave']:<22} {f['Valor']}")

    print(f"\n{linea}\nMODELOS (backtest de las últimas semanas)\n{linea}")
    print(hojas["Modelos"].astype(object).fillna("").to_string(index=False))

    diario = hojas["Diario"]
    proy = diario[diario["Tipo"] == "Proyección"][["Fecha", "Llamadas", "AHT", "TMO"]].round(1)
    print(f"\n{linea}\nPROYECCIÓN DIARIA\n{linea}")
    print(proy.to_string(index=False))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Proyecciones de Atención: AHT, TMO, llamadas y tipologías, y EDA de la tabla origen")
    ap.add_argument("--bigquery", action="store_true", help="descarga los reales de BigQuery (DSN BQCOL) en vez de usar el CSV")
    ap.add_argument("--dias", type=int, default=14, help="días a proyectar (14 por defecto)")
    ap.add_argument("--salida", default="", help="ruta del Excel de salida")
    ap.add_argument("--ventana-dias", type=int, default=0, help="entrena solo con los últimos N días (0 = todo el histórico, lo recomendado)")
    ap.add_argument("--elegir-por-error", action="store_true", help="elige el modelo de cada indicador por el error de las 4 últimas semanas (regla antigua)")
    ap.add_argument("--solo-resumen", action="store_true", help="no proyecta: enseña el Excel que ya existe")
    ap.add_argument("--abrir", action="store_true", help="abre el Excel al terminar")
    ap.add_argument("--eda", action="store_true", help="después de proyectar, hace el análisis exploratorio")
    ap.add_argument("--solo-eda", action="store_true", help="solo el análisis exploratorio")
    ap.add_argument("--desde", default="2026-01-01", help="EDA: primer día a analizar (aaaa-mm-dd)")
    ap.add_argument("--muestra", type=int, default=0, help="EDA: 1 de cada N conversaciones (0 = automática)")
    ap.add_argument("--recargar", action="store_true", help="EDA: vuelve a bajar la muestra aunque esté guardada")
    args = ap.parse_args()

    quiere_eda = args.eda or args.solo_eda
    if args.solo_eda:
        if not comprobar_librerias(True, True):
            return 1
        usar_pypyodbc()
        return analisis_exploratorio(args)

    excel = Path(args.salida) if args.salida else EXCEL
    if not args.solo_resumen:
        if not comprobar_librerias(args.bigquery, quiere_eda):
            return 1
        usar_pypyodbc()
        codigo = proyectar(args)
        if codigo:
            return codigo
    elif not (hay("pandas") and hay("openpyxl")):
        print("Faltan pandas y openpyxl:  python -m pip install pandas openpyxl")
        return 1

    codigo = resumen(excel)
    if codigo == 0 and args.abrir and hasattr(os, "startfile"):
        os.startfile(excel)
    if quiere_eda:
        usar_pypyodbc()
        codigo = analisis_exploratorio(args) or codigo
    return codigo


if __name__ == "__main__":
    sys.exit(main())
