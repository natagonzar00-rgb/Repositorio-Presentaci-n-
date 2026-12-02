"""
Análisis exploratorio (EDA) de la base origen:
  mm-datamart-kd.ATC.genesys_cloud_agent_kpi  (por el DSN ODBC BQCOL)

Un tramo de agente por fila (una conversación puede tener varios): canal, dirección, agente, cola, tiempos, abandono,
niveles de servicio, desbordes, encuesta y rellamadas a 1, 24, 48 y 72 horas.

Cómo trabaja (la tabla es grande, tiene 140 columnas y el ODBC va lento):
  - Lo que se puede contar en BigQuery (filas, días, nulos y valores distintos de CADA columna, duplicados, composición,
    indicadores) se calcula allí, sobre todo el periodo, y solo baja el resultado.
  - Las distribuciones (tiempos, horas, servicios, encuesta) se hacen sobre una MUESTRA: 1 de cada N conversaciones elegidas por
    hash de conversation_id, así los tramos de una misma conversación se quedan juntos y la muestra es repetible. Por defecto N se
    calcula para bajar unas 600.000 filas.

Deja en resultados/eda/: eda_resumen.txt con todo lo que ve en pantalla y varios PNG con las gráficas.

Uso (desde C:\\Prediccion):
  python eda.py                        desde 2026-01-01, muestra automática
  python eda.py --desde 2026-09-01     otro inicio
  python eda.py --muestra 10           1 de cada 10 conversaciones (0 = automática)
  python eda.py --salida otra_carpeta
  python eda.py --recargar             vuelve a bajar la muestra (por defecto la reutiliza)
"""
import argparse
import re
import sys
import time
import warnings
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

try:
    import pyodbc
except ImportError:  # pyodbc no se instala en Python 3.15: pypyodbc (puro Python) hace lo mismo
    import pypyodbc as pyodbc

warnings.filterwarnings("ignore")

RAIZ = Path(__file__).resolve().parents[1]  # carpeta del proyecto (el código vive en codigo/)
TABLA = "`mm-datamart-kd.ATC.genesys_cloud_agent_kpi`"
DATASET = "`mm-datamart-kd.ATC`"
NOMBRE_TABLA = "genesys_cloud_agent_kpi"
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
COLOR = "#f16e00"
TIEMPOS = ["ringing_time", "hold_time", "talk_time", "after_call_time"]
OBJETIVO_MUESTRA = 600_000

# columnas que se bajan en la muestra (el resto se estudia con los conteos de BigQuery)
COLUMNAS_MUESTRA = [
    "day", "conversation_id", "channel", "direction", "disconnect_type", "start_time", "end_time",
    "agent_brand", "agent_department", "agent_service", "agent_subservice", "agent_queue_name", "agent_sector", "agent_agency",
    "agent_id", "agent_step_order", "talk_time", "waiting_time", "hold_time", "after_call_time", "ringing_time",
    "attended_call_kpi", "abandoned_call_kpi", "transfer_kpi", "service_level_kpi_20", "service_level_kpi_30",
    "service_level_kpi_180", "overflow_kpi", "redial_attended_department_24h_kpi", "redial_attended_service_24h_kpi",
    "redial_attended_subservice_24h_kpi", "survey_requested", "answer_1", "promoter", "detractor", "segment_ds", "billing_type_ds",
]


# ---------------------------------------------------------------- utilidades

class Salida:
    def __init__(self, ruta: Path):
        self.f = open(ruta, "w", encoding="utf-8")

    def __call__(self, texto: str = ""):
        print(texto, flush=True)
        self.f.write(texto + "\n")

    def titulo(self, t: str):
        self(f"\n{'=' * 90}\n{t}\n{'=' * 90}")


def conectar():
    for intento in range(1, 4):
        try:
            return pyodbc.connect("DSN=BQCOL;", autocommit=True, timeout=300)
        except Exception as ex:  # el primer intento contra BigQuery falla a menudo
            print(f"Conexión: intento {intento} fallido: {str(ex)[:200]}")
            if intento == 3:
                raise
            time.sleep(3)


def consulta(con, sql: str, etiqueta: str) -> pd.DataFrame:
    """Una consulta cada vez (el driver Simba aborta con dos a la vez) y con reintentos."""
    for intento in range(1, 4):
        try:
            t = time.time()
            cur = con.cursor()
            cur.execute(sql)
            columnas = [d[0] for d in cur.description]
            df = pd.DataFrame([list(f) for f in cur.fetchall()], columns=columnas)
            for c in df.columns:  # decimales y enteros llegan como objetos (las fechas se dejan como están)
                if df[c].dtype == object and not df[c].dropna().map(lambda v: hasattr(v, "year")).any():
                    try:
                        df[c] = pd.to_numeric(df[c])
                    except (ValueError, TypeError):
                        pass
            print(f"  [{etiqueta}] {len(df):,} filas en {time.time() - t:.0f} s", flush=True)
            return df
        except Exception as ex:
            print(f"  [{etiqueta}] intento {intento} fallido: {str(ex)[:200]}")
            if intento == 3:
                raise
            time.sleep(3)


def num(serie: pd.Series) -> pd.Series:
    """Booleanos y enteros que llegan como objetos (con None) a número, con NaN en los nulos."""
    return serie.map(lambda v: np.nan if v is None or v is pd.NA or (isinstance(v, float) and np.isnan(v)) else float(v))


def pct(x, total) -> str:
    return f"{100 * x / total:.2f} %" if total else "—"


def n0(x) -> str:
    return f"{int(round(x)):,}".replace(",", ".")


# ---------------------------------------------------------------- análisis en BigQuery

def estructura_y_nulos(con, desde, s, carpeta) -> int:
    s.titulo("1. ESTRUCTURA, NULOS Y VALORES DISTINTOS (BigQuery, todo el periodo)")
    esquema = None
    try:
        esquema = consulta(con, f"SELECT column_name, data_type FROM {DATASET}.INFORMATION_SCHEMA.COLUMNS "
                                f"WHERE table_name = '{NOMBRE_TABLA}' ORDER BY ordinal_position", "esquema")
    except Exception:
        s("(No se pudo leer el esquema; se sigue sin los tipos.)")
    if esquema is None or esquema.empty:
        cols = consulta(con, f"SELECT * FROM {TABLA} LIMIT 1", "columnas")
        esquema = pd.DataFrame({"column_name": cols.columns, "data_type": ""})
    esquema.columns = ["columna", "tipo"]
    nombres = list(esquema["columna"])

    exprs = ["COUNT(*) AS _filas"]
    for i, c in enumerate(nombres):
        exprs.append(f"COUNTIF(`{c}` IS NULL) AS n{i}")
        exprs.append(f"APPROX_COUNT_DISTINCT(`{c}`) AS d{i}")
    r = consulta(con, f"SELECT {', '.join(exprs)} FROM {TABLA} WHERE day >= DATE '{desde}'", "nulos y distintos").iloc[0]
    total = int(r["_filas"])
    esquema["nulos"] = [int(r[f"n{i}"]) for i in range(len(nombres))]
    esquema["% nulos"] = 100 * esquema["nulos"] / total
    esquema["distintos"] = [int(r[f"d{i}"]) for i in range(len(nombres))]

    s(f"Filas desde {desde}: {n0(total)}   |   Columnas: {len(nombres)}")
    s(f"Nulos sobre todas las celdas: {100 * esquema['nulos'].sum() / (total * len(nombres)):.2f} %")
    vacias = esquema[esquema["nulos"] == total]
    constantes = esquema[(esquema["distintos"] <= 1) & (esquema["nulos"] < total)]
    s(f"Columnas totalmente vacías ({len(vacias)}): " + (", ".join(vacias["columna"]) or "ninguna"))
    s(f"Columnas con un solo valor ({len(constantes)}): " + (", ".join(constantes["columna"]) or "ninguna"))
    s(f"Columnas con más de la mitad de nulos: {int((esquema['% nulos'] > 50).sum())}  |  sin ningún nulo: {int((esquema['nulos'] == 0).sum())}")
    s("\nLas 25 columnas con más nulos:")
    s(esquema.sort_values("% nulos", ascending=False).head(25)
      .assign(**{"% nulos": lambda d: d["% nulos"].round(2)})[["columna", "tipo", "% nulos", "distintos"]].to_string(index=False))
    s("\nTipos de dato:")
    s(esquema["tipo"].value_counts().to_string())

    top = esquema.sort_values("% nulos", ascending=False).head(30).iloc[::-1]
    fig, ax = plt.subplots(figsize=(9, 8))
    ax.barh(top["columna"], top["% nulos"], color=COLOR)
    ax.set_xlabel("% de nulos")
    ax.set_title("Las 30 columnas con más nulos")
    fig.tight_layout()
    fig.savefig(carpeta / "01_nulos_por_columna.png", dpi=130)
    plt.close(fig)
    return total


def cobertura(con, desde, s, carpeta):
    s.titulo("2. COBERTURA EN EL TIEMPO Y VOLUMEN DIARIO (BigQuery)")
    d = consulta(con, f"""
        SELECT day AS dia, COUNT(*) AS tramos,
               COUNTIF(direction = 'INBOUND') AS entrantes,
               COUNTIF(direction = 'INBOUND' AND attended_call_kpi = 1) AS atendidas,
               COUNTIF(direction = 'INBOUND' AND abandoned_call_kpi = 1) AS abandonadas
        FROM {TABLA} WHERE day >= DATE '{desde}' GROUP BY 1 ORDER BY 1""", "volumen diario")
    d["dia"] = pd.to_datetime(d["dia"])
    rango = pd.date_range(d["dia"].min(), d["dia"].max(), freq="D")
    faltan = rango.difference(d["dia"])
    s(f"Del {d['dia'].min().date()} al {d['dia'].max().date()}: {len(d)} días con datos de {len(rango)} naturales.")
    s("Días sin ningún dato: " + (", ".join(x.strftime("%d/%m") for x in faltan) if len(faltan) else "ninguno"))
    s("\nTramos por día (todas las direcciones):")
    s(d["tramos"].describe().round(1).to_string())
    s("\nEntrantes atendidas por día:")
    s(d["atendidas"].describe().round(1).to_string())
    s(f"\nÚltimo día con datos: {d['dia'].max().date()} con {n0(d['atendidas'].iloc[-1])} entrantes atendidas.")

    # días cargados a medias: por debajo del 85 % de la mediana de su día de la semana en las 4 semanas anteriores
    u = d.set_index("dia")["atendidas"]
    raros = []
    for dia, v in u.items():
        previos = [u.get(dia - pd.Timedelta(weeks=k)) for k in range(1, 5)]
        previos = [p for p in previos if p is not None and p > 0]
        if len(previos) >= 3 and v < 0.85 * float(np.median(previos)):
            raros.append((dia, v, float(np.median(previos))))
    s(f"\nDías por debajo del 85 % de lo habitual para su día de la semana ({len(raros)}):")
    for dia, v, m in raros[-15:]:
        s(f"  {dia.date()} ({DIAS[dia.dayofweek]}): {n0(v)} frente a {n0(m)} habituales")

    fig, ax = plt.subplots(figsize=(12, 4.5))
    ax.plot(d["dia"], d["atendidas"], color=COLOR, lw=1.6, label="Entrantes atendidas")
    ax.plot(d["dia"], d["abandonadas"], color="#c0392b", lw=1.2, label="Entrantes abandonadas")
    ax.set_title("Entrantes por día")
    ax.legend()
    ax.grid(alpha=.25)
    fig.tight_layout()
    fig.savefig(carpeta / "02_volumen_diario.png", dpi=130)
    plt.close(fig)


def composicion(con, desde, s):
    s.titulo("3. COMPOSICIÓN DE LA TABLA (BigQuery)")
    for col, limite in [("direction", 10), ("channel", 10), ("disconnect_type", 8), ("agent_brand", 10), ("brand_ds", 10),
                        ("agent_sector", 8), ("agent_department", 12), ("agent_service", 12), ("agent_subservice", 12),
                        ("agent_agency", 12), ("billing_type_ds", 6), ("segment_ds", 8), ("data_source_ds", 8),
                        ("survey_type", 8), ("agent_queue_name", 15)]:
        t = consulta(con, f"SELECT COALESCE(CAST(`{col}` AS STRING), '(nulo)') AS valor, COUNT(*) AS n FROM {TABLA} "
                          f"WHERE day >= DATE '{desde}' GROUP BY 1 ORDER BY 2 DESC LIMIT {limite}", col)
        s(f"\n{col}  (top {limite}):")
        s(t.assign(**{"%": (100 * t["n"] / t["n"].sum()).round(2)}).to_string(index=False))

    k = consulta(con, f"""
        SELECT COUNT(*) AS tramos,
               COUNTIF(attended_call_kpi = 1) AS atendidas, COUNTIF(abandoned_call_kpi = 1) AS abandonadas,
               COUNTIF(transfer_kpi = 1) AS transferidas,
               COUNTIF(service_level_kpi_20 = 1) AS nivel_servicio_20, COUNTIF(service_level_kpi_30 = 1) AS nivel_servicio_30,
               COUNTIF(service_level_kpi_180 = 1) AS nivel_servicio_180,
               COUNTIF(overflow_kpi = 1) AS desbordadas, COUNTIF(agency_overflow_kpi = 1) AS desbordadas_agencia,
               COUNTIF(from_agency_overflow_kpi = 1) AS vienen_de_desborde, COUNTIF(is_broken_ivr_route) AS ivr_roto,
               COUNTIF(survey_requested) AS encuesta_pedida, COUNTIF(answer_1 IS NOT NULL) AS encuesta_respondida,
               COUNTIF(redial_attended_department_24h_kpi = 1) AS rellamada_dpto_24h,
               COUNTIF(redial_attended_service_24h_kpi = 1) AS rellamada_servicio_24h,
               COUNTIF(redial_attended_subservice_24h_kpi = 1) AS rellamada_subservicio_24h,
               COUNTIF(redial_attended_department_72h_kpi = 1) AS rellamada_dpto_72h
        FROM {TABLA} WHERE day >= DATE '{desde}'""", "indicadores").iloc[0]
    s("\nIndicadores de la tabla completa (sobre el total de tramos):")
    for c in k.index[1:]:
        s(f"  {c:<26} {n0(k[c]):>12}  ({pct(k[c], k['tramos'])})")


def duplicados(con, desde, s):
    s.titulo("4. DUPLICADOS (BigQuery)")
    r = consulta(con, f"""
        SELECT COUNT(*) AS filas,
               COUNT(DISTINCT CONCAT(IFNULL(conversation_id, ''), '|', IFNULL(CAST(agent_step_order AS STRING), ''), '|',
                                     IFNULL(agent_segment_id, ''))) AS claves,
               COUNT(DISTINCT conversation_id) AS conversaciones,
               COUNTIF(conversation_id IS NULL) AS sin_conversacion
        FROM {TABLA} WHERE day >= DATE '{desde}'""", "duplicados por clave").iloc[0]
    s(f"Filas: {n0(r['filas'])}   |   Conversaciones distintas: {n0(r['conversaciones'])}   |   Sin conversation_id: {n0(r['sin_conversacion'])}")
    s(f"Clave conversation_id + agent_step_order + agent_segment_id: {n0(r['claves'])} distintas -> {n0(r['filas'] - r['claves'])} filas "
      f"repetidas sobrantes ({pct(r['filas'] - r['claves'], r['filas'])}).")
    s(f"Tramos por conversación: {r['filas'] / r['conversaciones']:.2f} de media.")
    g = consulta(con, f"""
        SELECT COUNT(*) AS grupos, SUM(n) AS filas_en_grupos, MAX(n) AS maximo FROM (
          SELECT COUNT(*) AS n FROM {TABLA} WHERE day >= DATE '{desde}'
          GROUP BY conversation_id, agent_segment_id, agent_step_order, start_time, end_time, talk_time HAVING COUNT(*) > 1)""",
                 "duplicados exactos").iloc[0]
    s(f"Tramos idénticos en conversación, segmento, paso, inicio, fin y tiempo de conversación: {n0(g['grupos'] or 0)} grupos "
      f"({n0(g['filas_en_grupos'] or 0)} filas, el mayor con {n0(g['maximo'] or 0)} repeticiones).")


def muestra(con, desde, n, total, s, carpeta, recargar):
    if n <= 0:
        n = max(1, round(total / OBJETIVO_MUESTRA))
    s.titulo(f"5. MUESTRA (1 de cada {n} conversaciones)")
    cache = carpeta / f"muestra_{desde}_{n}.pkl"  # bajarla por ODBC tarda minutos: se guarda para las siguientes veces
    if cache.exists() and not recargar:
        df = pd.read_pickle(cache)
        s(f"(Muestra leída de {cache.name}; usa --recargar para volver a bajarla.)")
    else:
        cols = ", ".join(f"DATETIME(`{c}`, 'Europe/Madrid') AS {c}" if c in ("start_time", "end_time") else f"`{c}`"
                         for c in COLUMNAS_MUESTRA)
        # start_time_utc: el valor tal cual, para comprobar contra «day» en qué zona horaria viene
        df = consulta(con, f"SELECT {cols}, CAST(start_time AS DATETIME) AS start_time_utc FROM {TABLA} WHERE day >= DATE '{desde}' "
                           f"AND MOD(ABS(FARM_FINGERPRINT(conversation_id)), {n}) = 0", "muestra")
        df.to_pickle(cache)
    df["day"] = pd.to_datetime(df["day"])
    for c in ("start_time", "end_time", "start_time_utc"):
        df[c] = pd.to_datetime(df[c])
    s(f"Filas de la muestra: {n0(len(df))}  (≈ {n0(len(df) * n)} en la tabla completa).")
    return df, n


# ---------------------------------------------------------------- análisis de la muestra

def preparar(df):
    df = df.copy()
    for c in TIEMPOS + ["waiting_time", "attended_call_kpi", "abandoned_call_kpi", "transfer_kpi", "service_level_kpi_20",
                        "service_level_kpi_30", "service_level_kpi_180", "overflow_kpi", "redial_attended_department_24h_kpi",
                        "redial_attended_service_24h_kpi", "redial_attended_subservice_24h_kpi", "answer_1"]:
        df[c] = num(df[c])
    for c in ("survey_requested", "promoter", "detractor"):
        df[c] = num(df[c])
    df["aht"] = df[["hold_time", "talk_time", "after_call_time"]].sum(axis=1, min_count=1)  # AHT = espera en llamada + conversación + postllamada (sin timbre)
    return df


def numericas(df, s, carpeta):
    s.titulo("6. TIEMPOS DE LA LLAMADA (muestra, tramos atendidos)")
    a = df[df["attended_call_kpi"] == 1]
    cols = TIEMPOS + ["aht"]
    s("AHT calculado = espera (hold) + conversación + postllamada, sin el timbre (el TMO es el AHT más el timbre). "
      "La espera en cola (waiting_time) no se suma.")
    s("\nSegundos (descriptivos):")
    s(a[cols].describe(percentiles=[.05, .25, .5, .75, .95, .99]).round(1).to_string())
    s("\nNulos: " + ", ".join(f"{c} {pct(a[c].isna().sum(), len(a))}" for c in cols))
    s("Valores en cero: " + ", ".join(f"{c} {pct((a[c] == 0).sum(), len(a))}" for c in cols))
    s("Valores negativos: " + ", ".join(f"{c} {int((a[c] < 0).sum())}" for c in cols))

    s("\nAtípicos del AHT (regla del rango intercuartílico, 1,5 × IQR):")
    q1, q3 = a["aht"].quantile([.25, .75])
    tope = q3 + 1.5 * (q3 - q1)
    ext = a["aht"] > tope
    s(f"  Q1 {q1:.0f} s, Q3 {q3:.0f} s -> tope {tope:.0f} s: {n0(ext.sum())} tramos por encima ({pct(ext.sum(), len(a))}); "
      f"el mayor dura {a['aht'].max() / 3600:.1f} h.")
    s(f"  Con más de 1 hora: {n0((a['aht'] > 3600).sum())} tramos; con más de 2 horas: {n0((a['aht'] > 7200).sum())}.")
    s(f"  Correlación del AHT con la conversación: {a['aht'].corr(a['talk_time']):.3f}; con la postllamada: "
      f"{a['aht'].corr(a['after_call_time']):.3f}; con la espera (hold): {a['aht'].corr(a['hold_time']):.3f}.")
    for c in TIEMPOS:
        mayor = a[c].idxmax()
        s(f"  Máximo de {c}: {a.loc[mayor, c] / 3600:.1f} h (conversación {a.loc[mayor, 'conversation_id']}).")

    s("\nAHT medio por canal y dirección (atendidos):")
    g = a.groupby(["channel", "direction"]).agg(tramos=("aht", "size"), AHT=("aht", "mean"), mediana=("aht", "median"))
    s(g.round(1).to_string())

    ab = df[df["abandoned_call_kpi"] == 1]
    s(f"\nTramos abandonados en la muestra: {n0(len(ab))}. Espera en cola (waiting_time) de los abandonados:")
    s(ab["waiting_time"].describe(percentiles=[.5, .9, .99]).round(1).to_string())
    at = df[df["attended_call_kpi"] == 1]["waiting_time"]
    s(f"waiting_time de los atendidos: {pct(at.isna().sum(), len(at))} nulos; mediana {at.median():.0f} s; p90 {at.quantile(.9):.0f} s.")

    fig, ejes = plt.subplots(1, 2, figsize=(12, 4.2))
    p99 = a["aht"].quantile(.99)
    ejes[0].hist(a["aht"].clip(upper=p99), bins=70, color=COLOR)
    ejes[0].axvline(a["aht"].median(), color="#121826", ls="--", label=f"mediana {a['aht'].median():.0f} s")
    ejes[0].set_title(f"AHT (recortado en el p99 = {p99:.0f} s)")
    ejes[0].legend()
    ejes[1].boxplot([a[c].clip(upper=a[c].quantile(.99)).dropna() for c in cols],
                    tick_labels=["timbre", "espera", "conversación", "postllamada", "AHT"], showfliers=False)
    ejes[1].set_title("Tiempos por componente (sin atípicos)")
    for e in ejes:
        e.grid(alpha=.25)
    fig.tight_layout()
    fig.savefig(carpeta / "03_distribucion_aht.png", dpi=130)
    plt.close(fig)


def calendario(df, n, s, carpeta):
    s.titulo("7. CÓMO SE COMPORTA EL DÍA Y LA SEMANA (muestra, entrantes, hora de España)")
    e = df[df["direction"] == "INBOUND"].copy()
    e["dow"] = e["day"].dt.dayofweek
    e["hora"] = e["start_time"].dt.hour
    a = e[e["attended_call_kpi"] == 1]

    dias_naturales = a.groupby("day").size() * n
    por_dow = dias_naturales.groupby(lambda d: d.dayofweek).mean()
    aht_dow = a.groupby("dow")["aht"].mean()
    ab_dow = e.groupby("dow")["abandoned_call_kpi"].sum() / e.groupby("dow").apply(lambda g: g["attended_call_kpi"].sum() + g["abandoned_call_kpi"].sum())
    s("Por día de la semana (atendidas por día, estimadas; AHT medio; % de abandono sobre atendidas + abandonadas):")
    s(pd.DataFrame({"día": [DIAS[i] for i in por_dow.index], "atendidas/día": por_dow.round(0).astype(int).values,
                    "AHT medio (s)": aht_dow.reindex(por_dow.index).round(1).values,
                    "% abandono": (100 * ab_dow.reindex(por_dow.index)).round(2).values}).to_string(index=False))

    por_hora = e.groupby("hora").agg(atendidas=("attended_call_kpi", "sum"), abandonadas=("abandoned_call_kpi", "sum"))
    por_hora["% abandono"] = (100 * por_hora["abandonadas"] / (por_hora["atendidas"] + por_hora["abandonadas"]).replace(0, np.nan)).round(2)
    por_hora["AHT"] = a.groupby("hora")["aht"].mean().round(1)
    por_hora[["atendidas", "abandonadas"]] = (por_hora[["atendidas", "abandonadas"]] * n).round(0).astype(int)
    s("\nPor hora (llamadas estimadas en total):")
    s(por_hora.to_string())

    mapa = a.pivot_table(index="dow", columns="hora", values="aht", aggfunc="size", fill_value=0)
    fig, ejes = plt.subplots(1, 3, figsize=(18, 4.4))
    im = ejes[0].imshow(mapa.values * n, aspect="auto", cmap="Oranges")
    ejes[0].set_xticks(range(len(mapa.columns)))
    ejes[0].set_xticklabels(mapa.columns)
    ejes[0].set_yticks(range(len(mapa.index)))
    ejes[0].set_yticklabels([DIAS[i] for i in mapa.index])
    ejes[0].set_title("Atendidas estimadas por día de la semana y hora")
    fig.colorbar(im, ax=ejes[0])
    ejes[1].bar(por_hora.index, por_hora["AHT"], color=COLOR)
    ejes[1].set_title("AHT medio por hora (s)")
    ejes[2].bar(por_hora.index, por_hora["% abandono"], color="#c0392b")
    ejes[2].set_title("% de abandono por hora")
    for x in ejes[1:]:
        x.grid(alpha=.25)
    fig.tight_layout()
    fig.savefig(carpeta / "04_dia_y_semana.png", dpi=130)
    plt.close(fig)


def servicios(df, s, carpeta):
    s.titulo("8. SERVICIOS, ABANDONO, NIVEL DE SERVICIO Y RELLAMADA (muestra, entrantes)")
    e = df[df["direction"] == "INBOUND"].copy()
    e["servicio"] = e["agent_department"].fillna("(nulo)") + " / " + e["agent_service"].fillna("(nulo)")
    a = e[e["attended_call_kpi"] == 1]
    g = a.groupby("servicio").agg(atendidas=("aht", "size"), AHT=("aht", "mean"), transf=("transfer_kpi", "mean"),
                                  rellamada_24h=("redial_attended_service_24h_kpi", "mean"),
                                  nivel_20=("service_level_kpi_20", "mean"), nivel_30=("service_level_kpi_30", "mean"),
                                  nivel_180=("service_level_kpi_180", "mean"))
    g["abandonadas"] = e.groupby("servicio")["abandoned_call_kpi"].sum()
    g["% abandono"] = 100 * g["abandonadas"] / (g["atendidas"] + g["abandonadas"])
    g = g.sort_values("atendidas", ascending=False)
    s(f"Servicios distintos (departamento / servicio): {len(g)}")
    vista = g.head(20).copy()
    for c in ["transf", "rellamada_24h", "nivel_20", "nivel_30", "nivel_180"]:
        vista[c] = (100 * vista[c]).round(2)
    vista["AHT"] = vista["AHT"].round(1)
    vista["% abandono"] = vista["% abandono"].round(2)
    s("\nLos 20 con más atendidas (transf, rellamada_24h y niveles de servicio en %):")
    s(vista.to_string())

    s("\nPor marca del agente (entrantes atendidas):")
    m = a.groupby("agent_brand").agg(atendidas=("aht", "size"), AHT=("aht", "mean"), transf=("transfer_kpi", "mean"))
    s(m.sort_values("atendidas", ascending=False).head(10).assign(AHT=lambda d: d["AHT"].round(1),
                                                                  transf=lambda d: (100 * d["transf"]).round(2)).to_string())

    s("\nEncuesta de satisfacción (muestra, todos los tramos):")
    pedida = df["survey_requested"].sum()
    resp = df[df["answer_1"].notna()]
    s(f"  Encuesta pedida en {n0(pedida)} tramos; con respuesta 1: {n0(len(resp))} ({pct(len(resp), max(pedida, 1))} de las pedidas).")
    if len(resp):
        s("  Respuesta 1 (valor -> tramos):")
        s("    " + ", ".join(f"{int(k)}: {n0(v)}" for k, v in resp["answer_1"].value_counts().sort_index().items()))
        prom, detr = resp["promoter"].sum(), resp["detractor"].sum()
        s(f"  Promotores {pct(prom, len(resp))}, detractores {pct(detr, len(resp))} -> NPS aproximado {100 * (prom - detr) / len(resp):.1f}.")

    top = g.head(15).iloc[::-1]
    fig, ejes = plt.subplots(1, 2, figsize=(15, 6), sharey=True)
    ejes[0].barh(top.index, top["atendidas"], color=COLOR)
    ejes[0].set_title("Atendidas (muestra)")
    ejes[1].barh(top.index, top["AHT"], color="#535c6d")
    ejes[1].set_title("AHT medio (s)")
    for x in ejes:
        x.grid(alpha=.25)
    fig.tight_layout()
    fig.savefig(carpeta / "05_servicios.png", dpi=130)
    plt.close(fig)


def calidad_muestra(df, s):
    s.titulo("9. CALIDAD DE LOS DATOS DE LA MUESTRA")
    s(f"Filas totalmente repetidas en la muestra: {n0(df.drop(columns=['aht']).duplicated().sum())}")
    s(f"Tramos con fin anterior al inicio: {n0((df['end_time'] < df['start_time']).sum())}")
    sin_fin = df["end_time"].isna().sum()
    s(f"Tramos sin hora de fin: {n0(sin_fin)} ({pct(sin_fin, len(df))})")
    des_local = (df["start_time"].dt.normalize() - df["day"]).dt.days != 0
    des_utc = (df["start_time_utc"].dt.normalize() - df["day"]).dt.days != 0
    s(f"Inicio en un día distinto de 'day': {n0(des_local.sum())} ({pct(des_local.sum(), len(df))}) en hora de España; "
      f"{n0(des_utc.sum())} ({pct(des_utc.sum(), len(df))}) con el valor tal cual (UTC).")
    if des_utc.sum() < des_local.sum():
        s("  -> 'day' se saca de la fecha UTC del inicio: los tramos de las 22:00 a las 24:00 UTC caen en otro día en hora de España.\n"
          "     Las horas de la sección 7 ya están convertidas a hora de España (Europe/Madrid).")
    else:
        s("  -> 'day' coincide con la fecha en hora de España.")
    s("\nValores de los indicadores (deberían ser 0/1):")
    for c in ["attended_call_kpi", "abandoned_call_kpi", "transfer_kpi", "overflow_kpi", "service_level_kpi_20"]:
        s(f"  {c}: " + ", ".join(f"{k}={n0(v)}" for k, v in df[c].value_counts(dropna=False).items()))
    both = df[(df["attended_call_kpi"] == 1) & (df["abandoned_call_kpi"] == 1)]
    none = df[(df["attended_call_kpi"] != 1) & (df["abandoned_call_kpi"] != 1)]
    s(f"\nTramos atendidos y abandonados a la vez: {n0(len(both))}")
    s(f"Tramos ni atendidos ni abandonados: {n0(len(none))} ({pct(len(none), len(df))})")
    if len(none):
        s("  Por dirección: " + ", ".join(f"{k}={n0(v)}" for k, v in none["direction"].value_counts(dropna=False).items()))
    s("Niveles de servicio incoherentes (cumple 20 s pero no 30 s): "
      f"{n0(((df['service_level_kpi_20'] == 1) & (df['service_level_kpi_30'] == 0)).sum())}")
    s(f"Atendidos sin tiempo de conversación: {n0(((df['attended_call_kpi'] == 1) & (df['talk_time'].fillna(0) == 0)).sum())}")


def tendencia_y_hora(con, s, carpeta):
    """Tendencia y estacionalidad semanal de las llamadas y del AHT, y comprobación del cambio de hora (ver tendencia.py)."""
    s.titulo("10. TENDENCIA, ESTACIONALIDAD SEMANAL Y CAMBIO DE HORA (universo de la proyección)")
    try:
        import tendencia
    except Exception as ex:  # statsmodels es opcional para el resto del EDA
        s(f"(No se pudo cargar tendencia.py: {ex}. Instala statsmodels con  python -m pip install statsmodels)")
        return
    r = tendencia.analizar(con, carpeta)
    for linea in tendencia.resumen_texto(r, r["horas"]):
        s(linea)
    s("\nGráficas: " + ", ".join(Path(p).name for p in r["graficas"].values()))


# ---------------------------------------------------------------- principal

def main():
    ap = argparse.ArgumentParser(description="EDA de mm-datamart-kd.ATC.genesys_cloud_agent_kpi")
    ap.add_argument("--desde", default="2026-01-01", help="primer día a analizar (aaaa-mm-dd)")
    ap.add_argument("--muestra", type=int, default=0, help="1 de cada N conversaciones para las distribuciones (0 = automática)")
    ap.add_argument("--salida", default=str(RAIZ / "resultados" / "eda"))
    ap.add_argument("--recargar", action="store_true", help="vuelve a bajar la muestra aunque ya esté guardada")
    a = ap.parse_args()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.desde):
        sys.exit("--desde tiene que ser aaaa-mm-dd")
    carpeta = Path(a.salida)
    carpeta.mkdir(parents=True, exist_ok=True)
    s = Salida(carpeta / "eda_resumen.txt")
    s(f"EDA de {TABLA}\nDesde {a.desde}. Generado {time.strftime('%Y-%m-%d %H:%M')}.")

    con = conectar()
    total = estructura_y_nulos(con, a.desde, s, carpeta)
    cobertura(con, a.desde, s, carpeta)
    composicion(con, a.desde, s)
    duplicados(con, a.desde, s)
    df, n = muestra(con, a.desde, a.muestra, total, s, carpeta, a.recargar)
    con.close()
    df = preparar(df)
    numericas(df, s, carpeta)
    calendario(df, n, s, carpeta)
    servicios(df, s, carpeta)
    calidad_muestra(df, s)
    con = conectar()
    tendencia_y_hora(con, s, carpeta)
    con.close()
    s(f"\nListo. Resumen y gráficas en {carpeta}")


if __name__ == "__main__":
    main()
