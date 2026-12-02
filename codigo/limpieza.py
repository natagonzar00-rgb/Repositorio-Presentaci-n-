"""
Limpieza de mm-datamart-kd.ATC.genesys_cloud_agent_kpi: duplicados y nulos.

ORDEN: 1) duplicados  ->  2) tiempos (AHT, TMO)  ->  3) rellamada.
  Los duplicados van primero porque el criterio por tramo se queda con la fila que trae redial_customer_operations_72h_kpi_eval
  informado (la evaluada).

DUPLICADOS
  - eliminar_duplicados_exactos: quita las filas iguales en las 140 columnas

NULOS, según la variable
  - AHT / TMO: si el indicador no tiene dato, se suman sus columnas componentes (cada una con COALESCE a 0), igual que la consulta
    de la proyección (TMO = timbre + espera + conversación + postllamada; AHT = lo mismo sin el timbre). Si TAMBIÉN todas las
    componentes son nulas, se imputa con el promedio de los días anteriores del mismo grupo.
  - Rellamada (redial_attended_*_kpi): si hubo llamada (attended_call_kpi = 1) y el dato es nulo, se pone 0.
  - Rellamada a 72 h evaluada (redial_customer_operations_72h_kpi_eval): el nulo significa «no evaluada» y se deja nulo, para que
    esa llamada quede fuera de la tasa (numerador y denominador), como hacen los modelos (rellamada.py, kpis_calidad.py). Decidido el
    30/11/2026; antes se ponía a 0, lo que bajaba la tasa de 72 h (el 12 % de las llamadas no está evaluado).
  - Las columnas *_next_conversation_id y *_next_start_time NO se tocan: ahí el nulo significa «no hubo siguiente».

Se puede usar de tres formas:
  - En pandas:     df_limpio, informe = limpieza.limpiar(df)
  - En BigQuery:   sql = limpieza.consulta_limpia(filtro)      (devuelve el SELECT; no ejecuta nada)
  - Como informe:  python limpieza.py                           cuenta en BigQuery lo que se quita y lo que se rellena

Uso (desde C:\\Prediccion):
  python limpieza.py                         universo de la proyección, desde 2026-01-01
  python limpieza.py --alcance todo          toda la tabla (más lento)
  python limpieza.py --desde 2026-06-01      otro inicio
  python limpieza.py --por-clave             además de los exactos, una fila por tramo
  python limpieza.py --ventana 14            días anteriores para el promedio (28 por defecto)
  python limpieza.py --sql                   imprime la consulta limpia
"""
import argparse
import re
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]  # carpeta del proyecto (el código vive en codigo/)
SQL_PROYECTO = RAIZ / "Herramientas" / "proyecciones" / "reales_atencion_15min.sql"
TABLA = "`mm-datamart-kd.ATC.genesys_cloud_agent_kpi`"
CLAVE = ["conversation_id", "agent_step_order"]  # un tramo de agente dentro de una conversación
EVALUADA = "redial_customer_operations_72h_kpi_eval"

# Columnas que suman cada indicador (definición decidida el 30/11/2026, la misma que la consulta de la proyección, reales_atencion_15min.sql):
#   TMO = timbre + espera + conversación + postllamada;   AHT = espera + conversación + postllamada (sin timbre).
# Las claves van en minúscula: son el nombre de la columna que se crea (aht, tmo) y el que buscan la imputación y el informe.
# Si el AHT o el TMO se definen de otra forma, solo hay que cambiar esta lista.
COMPONENTES = {
    "aht": ["hold_time", "talk_time", "after_call_time"],
    "tmo": ["ringing_time", "hold_time", "talk_time", "after_call_time"],
}

# Los KPI de rellamada: nulo con llamada -> 0. La de 72 h evaluada (EVALUADA) no está: su nulo es «no evaluada» y se deja nulo.
COLUMNAS_REDIAL = [f"redial_attended_{ambito}_{h}_kpi"
                   for ambito, horas in (("department", ("1h", "24h", "48h", "72h")),
                                         ("department_agency", ("1h", "24h", "48h")),
                                         ("service", ("1h", "24h", "48h", "72h")),
                                         ("service_agency", ("1h", "24h", "48h")),
                                         ("subservice", ("1h", "24h", "48h")),
                                         ("subservice_agency", ("1h", "24h", "48h")))
                   for h in horas]


# ---------------------------------------------------------------- duplicados (pandas)

def eliminar_duplicados_exactos(df: pd.DataFrame, columnas: list[str] | None = None) -> tuple[pd.DataFrame, dict]:
    """
    Quita las filas iguales en todas las columnas (o solo en `columnas`, si se indican) y conserva la primera.
    Los nulos cuentan como iguales entre sí. Devuelve el DataFrame limpio y un informe con lo que se quitó.
    """
    antes = len(df)
    limpio = df.drop_duplicates(subset=columnas, keep="first")
    quitadas = antes - len(limpio)
    informe = {
        "filas_antes": antes,
        "filas_despues": len(limpio),
        "filas_quitadas": quitadas,
        "porcentaje_quitado": round(100 * quitadas / antes, 4) if antes else 0.0,
        "columnas_comparadas": len(columnas) if columnas else df.shape[1],
    }
    return limpio.reset_index(drop=True), informe


def eliminar_duplicados_por_clave(df: pd.DataFrame, evaluada: str = EVALUADA, orden: str = "start_time") -> tuple[pd.DataFrame, dict]:
    """
    Una fila por tramo (conversation_id + agent_step_order), aunque las copias difieran en alguna columna.
    Entre las copias se queda con la que trae `evaluada` informada y, a igualdad, la de `orden` más temprano.
    Es un criterio a confirmar (ver atipicos_duplicados.py); para llamadas, AHT y TMO da igual cuál se conserve.
    """
    antes = len(df)
    sin_evaluar = df[evaluada].isna() if evaluada in df.columns else pd.Series(False, index=df.index)
    ordenado = df.assign(_sin_evaluar=sin_evaluar)
    por = ["_sin_evaluar"] + ([orden] if orden in df.columns else [])
    limpio = ordenado.sort_values(por, kind="stable").drop_duplicates(subset=CLAVE, keep="first").drop(columns="_sin_evaluar")
    quitadas = antes - len(limpio)
    informe = {"filas_antes": antes, "filas_despues": len(limpio), "filas_quitadas": quitadas,
               "porcentaje_quitado": round(100 * quitadas / antes, 4) if antes else 0.0}
    return limpio.sort_index().reset_index(drop=True), informe


# ---------------------------------------------------------------- nulos (pandas)

def calcular_tiempos(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """
    Crea (o completa) las columnas `aht` y `tmo`: si el indicador no tiene dato, se suman sus columnas componentes, cada una con
    COALESCE a 0. Si todas las componentes son nulas, el indicador se queda nulo (para imputarlo después con los días anteriores).
    """
    df = df.copy()
    informe = {}
    for nombre, cols in COMPONENTES.items():
        presentes = [c for c in cols if c in df.columns]
        if not presentes:
            continue
        sin_datos = df[presentes].isna().all(axis=1)
        suma = df[presentes].fillna(0).sum(axis=1).where(~sin_datos)
        antes_nulos = int(df[nombre].isna().sum()) if nombre in df.columns else len(df)
        df[nombre] = df[nombre].fillna(suma) if nombre in df.columns else suma
        informe[nombre] = {"nulos_antes": antes_nulos, "rellenados_con_la_suma": antes_nulos - int(df[nombre].isna().sum()),
                           "siguen_nulos": int(df[nombre].isna().sum())}
    return df, informe


def imputar_promedio_dias_anteriores(df: pd.DataFrame, columnas: list[str] | None = None, agrupar_por: list[str] | None = None,
                                     ventana_dias: int = 28, col_dia: str = "day") -> tuple[pd.DataFrame, dict]:
    """
    Rellena los nulos que quedan en `columnas` (por defecto aht y tmo) con el promedio de los `ventana_dias` días anteriores del
    mismo grupo (por defecto, la misma cola; el propio día no cuenta). Solo se usan valores reales, nunca otros imputados.
    Si el grupo no tiene datos en esa ventana, se usa el promedio de los mismos días de todos los grupos.
    """
    df = df.copy()
    columnas = columnas or [c for c in ("aht", "tmo") if c in df.columns]
    agrupar_por = ["agent_queue_name"] if agrupar_por is None else agrupar_por
    agrupar_por = [c for c in agrupar_por if c in df.columns]
    dia = pd.to_datetime(df[col_dia]).dt.normalize()
    informe = {}
    for col in columnas:
        pendientes = df[col].isna()
        n_antes = int(pendientes.sum())
        reales = df[col].notna()
        for grupo in (agrupar_por, []):  # primero el grupo; si no hay datos, todos
            if not df[col].isna().any():
                break
            claves = grupo
            base = pd.DataFrame({"dia": dia[reales], "v": df.loc[reales, col]})
            for k in claves:
                base[k] = df.loc[reales, k]
            diario = base.groupby(claves + ["dia"]).agg(s=("v", "sum"), n=("v", "count")).reset_index()
            falta = df[col].isna()
            consulta = pd.DataFrame({"dia": dia[falta]})
            for k in claves:
                consulta[k] = df.loc[falta, k]
            consulta = consulta.drop_duplicates()
            medias = []
            for _, g in consulta.groupby(claves) if claves else [(None, consulta)]:
                fila_grupo = {k: g[k].iloc[0] for k in claves}
                d = diario
                for k, v in fila_grupo.items():
                    d = d[d[k] == v]
                d = d.groupby("dia").agg(s=("s", "sum"), n=("n", "sum"))
                if d.empty:
                    continue
                completo = d.reindex(pd.date_range(d.index.min(), max(d.index.max(), g["dia"].max()), freq="D"), fill_value=0)
                s = completo["s"].rolling(ventana_dias, min_periods=1).sum().shift(1)
                n = completo["n"].rolling(ventana_dias, min_periods=1).sum().shift(1)
                media = (s / n.replace(0, np.nan)).rename("media")
                for dd in g["dia"].unique():
                    m = media.get(dd, np.nan)
                    if pd.notna(m):
                        medias.append({**fila_grupo, "dia": dd, "media": m})
            if medias:
                tabla = pd.DataFrame(medias)
                unido = pd.DataFrame({"dia": dia[falta]}).join(df.loc[falta, claves]).merge(tabla, on=claves + ["dia"], how="left")
                unido.index = df.index[falta]
                df.loc[falta, col] = df.loc[falta, col].fillna(unido["media"])
        informe[col] = {"nulos_antes": n_antes, "imputados": n_antes - int(df[col].isna().sum()), "siguen_nulos": int(df[col].isna().sum())}
    return df, informe


def rellamada_nula_a_cero(df: pd.DataFrame, col_llamada: str = "attended_call_kpi") -> tuple[pd.DataFrame, dict]:
    """
    Si hubo llamada (col_llamada = 1) y el KPI de rellamada es nulo, se pone 0. Sin llamada, el nulo se deja.
    La rellamada a 72 h evaluada (EVALUADA) no se toca: su nulo es «no evaluada». El informe dice cuántas hay en `no_evaluadas_72h`.
    """
    df = df.copy()
    hubo_llamada = df[col_llamada] == 1
    informe = {}
    for c in COLUMNAS_REDIAL:
        if c not in df.columns:
            continue
        a_cero = hubo_llamada & df[c].isna()
        if a_cero.any():
            df.loc[a_cero, c] = 0
        informe[c] = int(a_cero.sum())
    if EVALUADA in df.columns:
        informe["no_evaluadas_72h"] = int((hubo_llamada & df[EVALUADA].isna()).sum())
    return df, informe


def imputar_huecos_llamadas(completa: pd.DataFrame, evidencia: pd.DataFrame, semanas: int = 4) -> tuple[pd.DataFrame, dict]:
    """
    Huecos del volumen: intervalos de la malla día × intervalo sin ninguna llamada atendida (Llamadas nulo).
      - Si ese día e intervalo hay evidencia de que hubo llamadas en otros campos (`evidencia`, ver evidencia_llamadas_15min.sql),
        se imputa con el promedio de las `semanas` semanas anteriores, mismo día de la semana e intervalo (un intervalo sin
        llamadas en una de esas semanas cuenta como 0). Con las llamadas se imputan también Suma_AHT y Suma_TMO, con el AHT y el
        TMO medios de esas semanas, para que el intervalo no entre al modelo con un AHT de 0.
      - Si no hay evidencia, no hubo llamadas: 0.
    `completa` trae Fecha, Intervalo, Llamadas, Suma_AHT y Suma_TMO (nulos en los huecos); `evidencia`, Fecha, Intervalo y Evidencia.
    """
    c = completa.copy()
    ev = evidencia[["Fecha", "Intervalo", "Evidencia"]].copy()
    ev["Fecha"] = pd.to_datetime(ev["Fecha"])
    c = c.merge(ev, on=["Fecha", "Intervalo"], how="left")
    c["Evidencia"] = c["Evidencia"].fillna(0)
    hueco = c["Llamadas"].isna()
    imputar = hueco & (c["Evidencia"] > 0)

    real = c.set_index(["Fecha", "Intervalo"])[["Llamadas", "Suma_AHT", "Suma_TMO"]].fillna(0)
    imputados = []
    for pos in c.index[imputar]:
        f, i = c.at[pos, "Fecha"], c.at[pos, "Intervalo"]
        previos = [(f - pd.Timedelta(weeks=k), i) for k in range(1, semanas + 1)]
        previos = [p for p in previos if p in real.index]  # solo semanas que existen en la malla
        if not previos:
            continue
        v = real.loc[previos]
        llamadas = float(v["Llamadas"].mean())
        total = float(v["Llamadas"].sum())
        c.at[pos, "Llamadas"] = llamadas
        c.at[pos, "Suma_AHT"] = llamadas * (float(v["Suma_AHT"].sum()) / total) if total else 0.0
        c.at[pos, "Suma_TMO"] = llamadas * (float(v["Suma_TMO"].sum()) / total) if total else 0.0
        imputados.append((f, i, llamadas))
    c[["Llamadas", "Suma_AHT", "Suma_TMO"]] = c[["Llamadas", "Suma_AHT", "Suma_TMO"]].fillna(0)  # sin evidencia: no hubo llamadas

    hora = c["Intervalo"].str[:2].astype(int)
    nucleo = hora.between(10, 19) & (c["Fecha"].dt.dayofweek < 5)
    informe = {
        "huecos": int(hueco.sum()),
        "con_evidencia": int(imputar.sum()),
        "llamadas_imputadas": round(sum(x[2] for x in imputados), 1),
        "a_cero": int((hueco & ~imputar).sum()),
        "a_cero_en_horario_nucleo": [(f"{f:%Y-%m-%d}", i) for f, i in c.loc[hueco & ~imputar & nucleo, ["Fecha", "Intervalo"]].itertuples(index=False)],
        "imputados": [(f"{f:%Y-%m-%d}", i, round(v, 1)) for f, i, v in imputados],
    }
    return c.drop(columns="Evidencia"), informe


def limpiar(df: pd.DataFrame, por_clave: bool = False, ventana_dias: int = 28,
            agrupar_por: list[str] | None = None) -> tuple[pd.DataFrame, dict]:
    """Todo, en su orden: duplicados, tiempos (suma e imputación) y rellamada. Devuelve el DataFrame y un informe por paso."""
    informe = {}
    df, informe["duplicados_exactos"] = eliminar_duplicados_exactos(df)
    if por_clave:
        df, informe["duplicados_por_clave"] = eliminar_duplicados_por_clave(df)
    df, informe["tiempos_suma"] = calcular_tiempos(df)
    df, informe["tiempos_imputacion"] = imputar_promedio_dias_anteriores(df, ventana_dias=ventana_dias, agrupar_por=agrupar_por)
    df, informe["rellamada_a_cero"] = rellamada_nula_a_cero(df)
    return df, informe


# ---------------------------------------------------------------- BigQuery

def filtro_universo() -> str:
    """Entrantes atendidas de las 8 colas de Atención de Yoigo y MásMóvil (las colas se leen de reales_atencion_15min.sql)."""
    colas = ", ".join(f"'{c}'" for c in re.findall(r"'(Q_VZ_[A-Z0-9_]+)'", SQL_PROYECTO.read_text(encoding="utf-8")))
    return ("direction = 'INBOUND' AND attended_call_kpi = 1 AND agent_brand IN ('YOIGO', 'MASMOVIL') "
            f"AND agent_queue_name IN ({colas})")


def consulta_sin_duplicados_exactos(filtro: str = "TRUE") -> str:
    """SELECT con las filas únicas en las 140 columnas (DISTINCT * trata los nulos como iguales). Sirve como subconsulta."""
    return f"SELECT DISTINCT *\nFROM {TABLA}\nWHERE {filtro}"


def _suma(cols: list[str]) -> str:
    return " + ".join(f"COALESCE({c}, 0)" for c in cols)


def consulta_limpia(filtro: str = "TRUE", por_clave: bool = False, ventana_dias: int = 28) -> str:
    """
    El SELECT completo con todas las reglas: filas únicas, `aht` y `tmo` (suma de componentes y, si no hay ninguna, promedio de
    los días anteriores de la misma cola) y la rellamada con 0 cuando hubo llamada. Devuelve las 140 columnas más `aht` y `tmo`.
    """
    previo = "unicas"
    ctes = [f"unicas AS (\n  {consulta_sin_duplicados_exactos(filtro).replace(chr(10), chr(10) + '  ')}\n)"]
    if por_clave:
        ctes.append(f"por_tramo AS (\n  SELECT * FROM unicas\n  QUALIFY ROW_NUMBER() OVER (PARTITION BY conversation_id, agent_step_order\n"
                    f"                             ORDER BY {EVALUADA} IS NULL, start_time) = 1\n)")
        previo = "por_tramo"
    sumas = []
    for nombre, cols in COMPONENTES.items():
        sumas.append(f"IF(COALESCE({', '.join(cols)}) IS NULL, NULL, {_suma(cols)}) AS {nombre}_suma")
    ctes.append(f"tiempos AS (\n  SELECT *,\n    " + ",\n    ".join(sumas) + f"\n  FROM {previo}\n)")
    imput = [f"COALESCE({n}_suma, AVG({n}_suma) OVER (PARTITION BY agent_queue_name ORDER BY UNIX_DATE(day)\n"
             f"      RANGE BETWEEN {ventana_dias} PRECEDING AND 1 PRECEDING)) AS {n}" for n in COMPONENTES]
    redial = [f"IF(attended_call_kpi = 1, COALESCE({c}, 0), {c}) AS {c}" for c in COLUMNAS_REDIAL]
    excepto = ", ".join([f"{n}_suma" for n in COMPONENTES] + COLUMNAS_REDIAL)
    final = ("SELECT * EXCEPT (" + excepto + "),\n  " + ",\n  ".join(imput) + ",\n  " + ",\n  ".join(redial) + "\nFROM tiempos")
    return "WITH " + ",\n".join(ctes) + "\n" + final


def _ejecutar(sql: str):
    try:
        import pyodbc
    except ImportError:  # pyodbc no se instala en Python 3.15: pypyodbc hace lo mismo
        import pypyodbc as pyodbc
    for intento in range(1, 4):
        try:
            con = pyodbc.connect("DSN=BQCOL;", autocommit=True, timeout=300)
            cur = con.cursor()
            cur.execute(sql)
            cols = [d[0] for d in cur.description]
            fila = cur.fetchone()
            con.close()
            return dict(zip(cols, fila))
        except Exception as ex:  # el primer intento contra BigQuery falla a menudo
            print(f"Intento {intento} fallido: {str(ex)[:200]}")
            if intento == 3:
                raise
            time.sleep(3)


def informe_bigquery(desde: str, alcance: str, por_clave: bool, ventana: int) -> dict:
    """Cuenta en BigQuery lo que quita y lo que rellena la limpieza, comparando antes y después."""
    filtro = f"day >= DATE '{desde}'" + (f" AND {filtro_universo()}" if alcance == "universo" else "")
    # los KPI que pasan de nulo a 0 y, aparte, la de 72 h evaluada, que se deja nula (no evaluadas): sale igual antes y después
    nulos_redial_antes = ", ".join(f"COUNTIF(attended_call_kpi = 1 AND {c} IS NULL) AS {c}" for c in COLUMNAS_REDIAL + [EVALUADA])
    antes = _ejecutar(f"""
        SELECT COUNT(*) AS filas,
          COUNT(DISTINCT CONCAT(conversation_id, '|', CAST(agent_step_order AS STRING))) AS tramos,
          COUNTIF(COALESCE({', '.join(COMPONENTES['aht'])}) IS NULL) AS aht_sin_componentes,
          COUNTIF(COALESCE({', '.join(COMPONENTES['tmo'])}) IS NULL) AS tmo_sin_componentes,
          {nulos_redial_antes}
        FROM {TABLA} WHERE {filtro}""")
    limpia = consulta_limpia(filtro, por_clave, ventana)
    nulos_redial_despues = ", ".join(f"COUNTIF(attended_call_kpi = 1 AND {c} IS NULL) AS {c}" for c in COLUMNAS_REDIAL + [EVALUADA])
    despues = _ejecutar(f"""
        SELECT COUNT(*) AS filas, COUNT(DISTINCT CONCAT(conversation_id, '|', CAST(agent_step_order AS STRING))) AS tramos,
          COUNTIF(aht IS NULL) AS aht_nulos, COUNTIF(tmo IS NULL) AS tmo_nulos, {nulos_redial_despues}
        FROM ({limpia})""")
    return {"antes": antes, "despues": despues}


def main():
    ap = argparse.ArgumentParser(description="Informe de la limpieza de duplicados y nulos de genesys_cloud_agent_kpi")
    ap.add_argument("--desde", default="2026-01-01", help="primer día (aaaa-mm-dd)")
    ap.add_argument("--alcance", choices=["universo", "todo"], default="universo")
    ap.add_argument("--por-clave", action="store_true", help="además de los exactos, una fila por tramo")
    ap.add_argument("--ventana", type=int, default=28, help="días anteriores para el promedio de la imputación")
    ap.add_argument("--sql", action="store_true", help="imprime la consulta limpia")
    a = ap.parse_args()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.desde):
        sys.exit("--desde tiene que ser aaaa-mm-dd")

    r = informe_bigquery(a.desde, a.alcance, a.por_clave, a.ventana)
    antes, despues = r["antes"], r["despues"]
    n = lambda x: f"{int(x):,}".replace(",", ".")
    print(f"\nLimpieza ({a.alcance}, desde {a.desde}" + (", una fila por tramo" if a.por_clave else ", solo duplicados exactos") + ")")
    print("\nDUPLICADOS")
    print(f"  Filas antes: {n(antes['filas'])}   después: {n(despues['filas'])}   quitadas: {n(antes['filas'] - despues['filas'])}")
    print(f"  Tramos distintos: {n(antes['tramos'])}   filas repetidas por tramo que siguen: {n(despues['filas'] - despues['tramos'])}")
    if despues["filas"] > despues["tramos"]:
        print("  -> Siguen habiendo tramos contados dos veces: difieren en alguna columna (p. ej. redial_customer_operations_72h_*)."
              "\n     Para quitarlos también, usa --por-clave.")
    print("\nTIEMPOS")
    print(f"  AHT sin ninguna columna componente (se imputa con el promedio de {a.ventana} días anteriores): {n(antes['aht_sin_componentes'])}")
    print(f"  TMO sin ninguna columna componente:                                                         {n(antes['tmo_sin_componentes'])}")
    print(f"  AHT nulo tras la limpieza: {n(despues['aht_nulos'])}   TMO nulo tras la limpieza: {n(despues['tmo_nulos'])}")
    print("\nRELLAMADA (llamadas atendidas con el KPI nulo -> 0)")
    hay = False
    for c in COLUMNAS_REDIAL:
        if antes[c]:
            hay = True
            print(f"  {c}: {n(antes[c])} nulos -> {n(despues[c])}")
    if not hay:
        print("  Ningún KPI de rellamada tiene nulos en llamadas atendidas.")
    print(f"\nRELLAMADA A 72 H EVALUADA ({EVALUADA}): {n(antes[EVALUADA])} llamadas atendidas sin evaluar."
          f"\n  Se dejan nulas (después: {n(despues[EVALUADA])}): no cuentan en la tasa de 72 h.")
    if a.sql:
        filtro = f"day >= DATE '{a.desde}'" + (f" AND {filtro_universo()}" if a.alcance == "universo" else "")
        print("\n" + consulta_limpia(filtro, a.por_clave, a.ventana))


if __name__ == "__main__":
    main()
