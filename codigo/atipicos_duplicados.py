"""
Valores atípicos y duplicados de mm-datamart-kd.ATC.genesys_cloud_agent_kpi (por el DSN ODBC BQCOL).

Todo se calcula en BigQuery y solo baja el resultado, así que no hace falta descargar la tabla.

ATÍPICOS (tramos atendidos; timbre, espera, conversación, postllamada y AHT = espera + conversación + postllamada, sin timbre):
  - percentiles, regla del rango intercuartílico (1,5 x IQR) y cuántos tramos pasan de 1, 2, 4 y 24 horas;
  - cuánto cambia la media del AHT si se excluyen o se recortan;
  - qué componente explica los extremos, en qué meses se concentran y los tramos más extremos (conversación, agente, cola);
  - días con un volumen fuera de lo habitual para su día de la semana.
DUPLICADOS (clave conversation_id + agent_step_order):
  - cuántos hay por mes, cuántos son idénticos en las 140 columnas y en qué columnas difieren los demás;
  - ejemplos concretos para revisarlos a mano.

Deja en resultados/atipicos/: atipicos_duplicados.txt (todo lo que ve en pantalla), atipicos_extremos.csv,
duplicados_ejemplos.csv, dias_atipicos.csv y atipicos_duplicados.png.

Uso (desde C:\\Prediccion):
  python atipicos_duplicados.py                       universo de la proyección, desde 2026-01-01
  python atipicos_duplicados.py --alcance todo        toda la tabla (más lento)
  python atipicos_duplicados.py --desde 2026-09-01    otro inicio
  python atipicos_duplicados.py --top 500             más tramos extremos en el CSV
"""
import argparse
import datetime as dt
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
SQL_PROYECTO = RAIZ / "Herramientas" / "proyecciones" / "reales_atencion_15min.sql"
TABLA = "`mm-datamart-kd.ATC.genesys_cloud_agent_kpi`"
DATASET = "`mm-datamart-kd.ATC`"
NOMBRE_TABLA = "genesys_cloud_agent_kpi"
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
COLOR = "#f16e00"

METRICAS = {  # nombre -> expresión SQL (los nulos cuentan como 0, igual que la consulta de la proyección)
    "timbre": "COALESCE(ringing_time, 0)",
    "espera (hold)": "COALESCE(hold_time, 0)",
    "conversación": "COALESCE(talk_time, 0)",
    "postllamada": "COALESCE(after_call_time, 0)",
    "AHT": "COALESCE(hold_time, 0) + COALESCE(talk_time, 0) + COALESCE(after_call_time, 0)",  # sin timbre (el TMO lo lleva)
}
AHT = METRICAS["AHT"]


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


def consulta(con, sql: str, etiqueta: str, intentos: int = 3):
    """Una consulta cada vez (el driver Simba aborta con dos a la vez) y con reintentos. Devuelve None si no se pudo."""
    for intento in range(1, intentos + 1):
        try:
            t = time.time()
            cur = con.cursor()
            cur.execute(sql)
            columnas = [d[0] for d in cur.description]
            df = pd.DataFrame([list(f) for f in cur.fetchall()], columns=columnas)
            for c in df.columns:
                if df[c].dtype == object and not df[c].dropna().map(lambda v: hasattr(v, "year")).any():
                    try:
                        df[c] = pd.to_numeric(df[c])
                    except (ValueError, TypeError):
                        pass
            print(f"  [{etiqueta}] {len(df):,} filas en {time.time() - t:.0f} s", flush=True)
            return df
        except Exception as ex:
            print(f"  [{etiqueta}] intento {intento} fallido: {str(ex)[:160]}", flush=True)
            if intento < intentos:
                time.sleep(3)
    return None


def n0(x) -> str:
    return f"{int(round(float(x))):,}".replace(",", ".")


def pct(x, total) -> str:
    return f"{100 * float(x) / float(total):.2f} %" if total else "—"


def horas(seg) -> str:
    return f"{float(seg) / 3600:.1f} h"


def colas_del_proyecto() -> list[str]:
    """Las 8 colas de Atención de reales_atencion_15min.sql (así no se repiten aquí)."""
    return re.findall(r"'(Q_VZ_[A-Z0-9_]+)'", SQL_PROYECTO.read_text(encoding="utf-8"))


def meses(desde: str):
    """Trozos mensuales (inicio, fin exclusivo) desde «desde» hasta hoy: así ninguna consulta se hace demasiado larga."""
    d = dt.date.fromisoformat(desde).replace(day=1)
    hoy = dt.date.today()
    while d <= hoy:
        sig = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        yield d, sig
        d = sig


# ---------------------------------------------------------------- atípicos

def atipicos(con, base, desde, s, carpeta, top):
    s.titulo("ATÍPICOS: TIEMPOS DE LOS TRAMOS ATENDIDOS (BigQuery)")
    filtro = f"{base} AND attended_call_kpi = 1"
    filas = []
    for nombre, expr in METRICAS.items():
        q = consulta(con, f"""
            SELECT n, media, a[OFFSET(250)] AS q1, a[OFFSET(500)] AS mediana, a[OFFSET(750)] AS q3, a[OFFSET(950)] AS p95,
                   a[OFFSET(990)] AS p99, a[OFFSET(999)] AS p999, a[OFFSET(1000)] AS maximo
            FROM (SELECT COUNT(*) AS n, AVG({expr}) AS media, APPROX_QUANTILES({expr}, 1000) AS a
                  FROM {TABLA} WHERE {filtro})""", f"percentiles {nombre}")
        if q is None:
            continue
        r0 = q.iloc[0]
        q1, mediana, q3, p95, p99, p999, maximo = (float(r0[k]) for k in ("q1", "mediana", "q3", "p95", "p99", "p999", "maximo"))
        valla = q3 + 1.5 * (q3 - q1)
        c = consulta(con, f"""
            SELECT COUNTIF({expr} > {valla}) AS sobre_iqr, COUNTIF({expr} > {p99}) AS sobre_p99,
                   COUNTIF({expr} > 3600) AS h1, COUNTIF({expr} > 7200) AS h2, COUNTIF({expr} > 14400) AS h4,
                   COUNTIF({expr} > 86400) AS h24, COUNTIF({expr} = 0) AS ceros,
                   AVG(IF({expr} <= 7200, {expr}, NULL)) AS media_sin_2h, AVG(LEAST({expr}, {p99})) AS media_recortada
            FROM {TABLA} WHERE {filtro}""", f"conteos {nombre}")
        if c is None:
            continue
        c = c.iloc[0]
        filas.append({"métrica": nombre, "tramos": int(q.iloc[0]["n"]), "media": float(q.iloc[0]["media"]), "q1": q1,
                      "mediana": mediana, "q3": q3, "p95": p95, "p99": p99, "p99,9": p999, "máximo": maximo, "valla IQR": valla,
                      "> valla": int(c["sobre_iqr"]), "> p99": int(c["sobre_p99"]), "> 1 h": int(c["h1"]), "> 2 h": int(c["h2"]),
                      "> 4 h": int(c["h4"]), "> 24 h": int(c["h24"]), "ceros": int(c["ceros"]),
                      "media sin >2h": float(c["media_sin_2h"]), "media recortada p99": float(c["media_recortada"])})
    if not filas:
        s("No se pudo calcular ningún percentil.")
        return None
    t = pd.DataFrame(filas).set_index("métrica")
    s("\nSegundos. Percentiles aproximados (BigQuery) y recuentos:")
    s(t[["tramos", "media", "q1", "mediana", "q3", "p95", "p99", "p99,9", "máximo"]].round(1).to_string())
    s("\nTramos fuera de rango:")
    sal = t[["valla IQR", "> valla", "> p99", "> 1 h", "> 2 h", "> 4 h", "> 24 h", "ceros"]].copy()
    sal["valla IQR"] = sal["valla IQR"].round(0)
    s(sal.to_string())
    s("\n% de tramos por encima de la valla del rango intercuartílico (1,5 x IQR): "
      + ", ".join(f"{k} {pct(r['> valla'], r['tramos'])}" for k, r in t.iterrows()))
    if "AHT" in t.index:
        r = t.loc["AHT"]
        s(f"\nEfecto en el AHT medio ({r['media']:.1f} s):")
        s(f"  excluyendo los tramos de más de 2 horas ({n0(r['> 2 h'])} tramos): {r['media sin >2h']:.1f} s "
          f"({100 * (r['media sin >2h'] - r['media']) / r['media']:+.2f} %)")
        s(f"  recortando en el p99 ({r['p99']:.0f} s): {r['media recortada p99']:.1f} s "
          f"({100 * (r['media recortada p99'] - r['media']) / r['media']:+.2f} %)")

    # qué componente explica los extremos
    d = consulta(con, f"""
        SELECT COUNTIF(a = m AND a >= GREATEST(r, h, t)) AS postllamada, COUNTIF(t = m AND t > a) AS conversacion,
               COUNTIF(h = m AND h > GREATEST(a, t)) AS espera, COUNTIF(r = m AND r > GREATEST(a, h, t)) AS timbre, COUNT(*) AS total
        FROM (SELECT COALESCE(ringing_time, 0) AS r, COALESCE(hold_time, 0) AS h, COALESCE(talk_time, 0) AS t,
                     COALESCE(after_call_time, 0) AS a,
                     GREATEST(COALESCE(ringing_time, 0), COALESCE(hold_time, 0), COALESCE(talk_time, 0), COALESCE(after_call_time, 0)) AS m
              FROM {TABLA} WHERE {filtro} AND ({AHT}) > 7200)""", "componente de los extremos")
    if d is not None and int(d.iloc[0]["total"]):
        r = d.iloc[0]
        s(f"\nDe los {n0(r['total'])} tramos de más de 2 horas, el componente más largo es: "
          f"postllamada {n0(r['postllamada'])}, conversación {n0(r['conversacion'])}, espera {n0(r['espera'])}, timbre {n0(r['timbre'])}.")

    m = consulta(con, f"""
        SELECT FORMAT_DATE('%Y-%m', day) AS mes, COUNT(*) AS tramos, COUNTIF(({AHT}) > 7200) AS mas_de_2h,
               COUNTIF(({AHT}) > 86400) AS mas_de_24h
        FROM {TABLA} WHERE {filtro} GROUP BY 1 ORDER BY 1""", "extremos por mes")
    if m is not None:
        m["% >2 h"] = (100 * m["mas_de_2h"] / m["tramos"]).round(3)
        s("\nTramos de más de 2 y de 24 horas por mes:")
        s(m.to_string(index=False))

    e = consulta(con, f"""
        SELECT day AS dia, conversation_id, agent_step_order AS paso, channel AS canal, direction AS direccion,
               agent_brand AS marca, agent_queue_name AS cola, agent_id,
               CAST(DATETIME(start_time, 'Europe/Madrid') AS STRING) AS inicio_es,
               ringing_time AS timbre, hold_time AS espera, talk_time AS conversacion, after_call_time AS postllamada,
               ({AHT}) AS aht, disconnect_type AS desconexion
        FROM {TABLA} WHERE {filtro} ORDER BY aht DESC LIMIT {top}""", f"los {top} más extremos")
    if e is not None:
        e.to_csv(carpeta / "atipicos_extremos.csv", index=False, encoding="utf-8-sig")
        vista = e.head(15).copy()
        vista["aht"] = (vista["aht"] / 3600).round(1).astype(str) + " h"
        s("\nLos 15 tramos más extremos (todos en atipicos_extremos.csv):")
        s(vista[["dia", "conversation_id", "marca", "cola", "timbre", "espera", "conversacion", "postllamada", "aht"]].to_string(index=False))
        s(f"Agentes distintos entre los {top} más extremos: {e['agent_id'].nunique()}; colas distintas: {e['cola'].nunique()}.")
        top_ag = e["agent_id"].value_counts().head(5)
        s("Agentes que más se repiten: " + ", ".join(f"{k[:8]}… ({v})" for k, v in top_ag.items()))
    return t, m


def dias_atipicos(con, base, desde, s, carpeta):
    s.titulo("ATÍPICOS: VOLUMEN DIARIO (BigQuery)")
    d = consulta(con, f"""
        SELECT day AS dia, COUNT(*) AS atendidas
        FROM {TABLA} WHERE {base} AND attended_call_kpi = 1 GROUP BY 1 ORDER BY 1""", "volumen diario")
    if d is None:
        return
    d["dia"] = pd.to_datetime(d["dia"])
    u = d.set_index("dia")["atendidas"]
    filas = []
    for dia, v in u.items():
        previos = [u.get(dia - pd.Timedelta(weeks=k)) for k in range(1, 5)]
        previos = [p for p in previos if p is not None and p > 0]
        if len(previos) >= 3:
            hab = float(np.median(previos))
            ratio = v / hab
            if ratio < 0.85 or ratio > 1.15:
                filas.append({"día": dia.date(), "día semana": DIAS[dia.dayofweek], "atendidas": int(v),
                              "habitual (mediana 4 semanas)": int(hab), "ratio": round(ratio, 2),
                              "tipo": "por debajo" if ratio < 1 else "por encima"})
    t = pd.DataFrame(filas)
    s(f"Días a más del 15 % de lo habitual para su día de la semana (mediana de las 4 semanas anteriores): {len(t)} de {len(u)}")
    if len(t):
        t.to_csv(carpeta / "dias_atipicos.csv", index=False, encoding="utf-8-sig")
        s(t.to_string(index=False))
        s("\nLos días por debajo suelen ser festivos o cargas a medias; los de por encima, picos reales o duplicados.")
    else:
        s("Ninguno.")


# ---------------------------------------------------------------- duplicados

def duplicados(con, base, desde, s, carpeta):
    s.titulo("DUPLICADOS (BigQuery): clave conversation_id + agent_step_order")
    m = consulta(con, f"""
        SELECT FORMAT_DATE('%Y-%m', day) AS mes, COUNT(*) AS filas,
               COUNT(DISTINCT CONCAT(conversation_id, '|', CAST(agent_step_order AS STRING))) AS claves
        FROM {TABLA} WHERE {base} GROUP BY 1 ORDER BY 1""", "duplicados por mes")
    if m is None:
        return None
    m["sobrantes"] = m["filas"] - m["claves"]
    m["% sobrantes"] = (100 * m["sobrantes"] / m["filas"]).round(3)
    tot = m[["filas", "claves", "sobrantes"]].sum()
    s(f"Filas: {n0(tot['filas'])}   |   Tramos distintos: {n0(tot['claves'])}   |   Filas sobrantes: {n0(tot['sobrantes'])} "
      f"({pct(tot['sobrantes'], tot['filas'])})")
    s("\nPor mes (una clave puede cruzar meses, por eso el total mensual no tiene por qué coincidir con el global):")
    s(m.to_string(index=False))

    d = consulta(con, f"""
        SELECT day AS dia, COUNT(*) AS filas,
               COUNT(DISTINCT CONCAT(conversation_id, '|', CAST(agent_step_order AS STRING))) AS tramos_distintos
        FROM {TABLA} WHERE {base} GROUP BY 1
        HAVING COUNT(*) > COUNT(DISTINCT CONCAT(conversation_id, '|', CAST(agent_step_order AS STRING))) ORDER BY 1""",
                 "días con duplicados")
    if d is not None and len(d):
        d["sobrantes"] = d["filas"] - d["tramos_distintos"]
        d["% del día"] = (100 * d["sobrantes"] / d["filas"]).round(1)
        s(f"\nDías con duplicados ({len(d)}):")
        s(d.to_string(index=False))
        if (d["% del día"] > 45).all():
            s("  -> En esos días casi todos los tramos están duplicados (cerca del 50 % de las filas): son días cargados dos veces.")

    # columnas en las que difieren las filas de una misma clave (por meses, para que ninguna consulta se alargue)
    esq = consulta(con, f"SELECT column_name FROM {DATASET}.INFORMATION_SCHEMA.COLUMNS WHERE table_name = '{NOMBRE_TABLA}' "
                        f"ORDER BY ordinal_position", "esquema")
    cols = list(esq["column_name"])
    claves = identicas = filas = 0
    dif = {c: 0 for c in cols}
    fallos = []
    for ini, fin in meses(desde):
        if int(m[m["mes"] == ini.strftime("%Y-%m")]["sobrantes"].sum()) == 0:
            continue
        rango = f"day >= DATE '{ini}' AND day < DATE '{fin}'"
        distintos = ", ".join(f"COUNT(DISTINCT IFNULL(CAST(t.`{c}` AS STRING), '<nulo>')) AS c{i}" for i, c in enumerate(cols))
        r = consulta(con, f"""
            WITH dup AS (SELECT conversation_id, agent_step_order FROM {TABLA}
                         WHERE {base} AND {rango} GROUP BY 1, 2 HAVING COUNT(*) > 1)
            SELECT COUNT(*) AS claves, SUM(n) AS filas, COUNTIF(fd = 1) AS identicas,
                   {", ".join(f"COUNTIF(c{i} > 1) AS x{i}" for i in range(len(cols)))}
            FROM (SELECT t.conversation_id, t.agent_step_order, COUNT(*) AS n, COUNT(DISTINCT TO_JSON_STRING(t)) AS fd, {distintos}
                  FROM {TABLA} t JOIN dup USING (conversation_id, agent_step_order)
                  WHERE {base} AND {rango} GROUP BY 1, 2)""", f"columnas que difieren {ini:%Y-%m}", intentos=2)
        if r is None:
            fallos.append(f"{ini:%Y-%m}")
            continue
        r = r.iloc[0]
        claves += int(r["claves"])
        filas += int(r["filas"])
        identicas += int(r["identicas"])
        for i, c in enumerate(cols):
            dif[c] += int(r[f"x{i}"])
    if claves:
        s(f"\nClaves repetidas analizadas: {n0(claves)} ({n0(filas)} filas).")
        s(f"  Idénticas en las {len(cols)} columnas: {n0(identicas)} ({pct(identicas, claves)}).")
        s(f"  Con alguna diferencia: {n0(claves - identicas)} ({pct(claves - identicas, claves)}).")
        diff = sorted(((c, n) for c, n in dif.items() if n), key=lambda x: -x[1])
        s("\nColumnas en las que difieren las filas repetidas (columna: nº de claves en las que cambia):")
        for c, n in diff:
            s(f"   {c}: {n0(n)}")
        if not diff:
            s("   ninguna")
    if fallos:
        s(f"\n(No se pudo comparar columna a columna en: {', '.join(fallos)}; BigQuery agotó el tiempo de espera.)")

    # ejemplos para revisar a mano
    ej = consulta(con, f"""
        WITH dup AS (SELECT conversation_id, agent_step_order FROM {TABLA} WHERE {base}
                     GROUP BY 1, 2 HAVING COUNT(*) > 1 ORDER BY MIN(day) DESC LIMIT 60)
        SELECT t.day AS dia, t.conversation_id, t.agent_step_order AS paso, t.agent_segment_id, t.agent_queue_name AS cola,
               CAST(DATETIME(t.start_time, 'Europe/Madrid') AS STRING) AS inicio_es, t.talk_time, t.after_call_time,
               t.redial_customer_operations_72h_kpi_eval, t.redial_customer_operations_72h_next_conversation_id,
               CAST(t.redial_customer_operations_72h_next_start_time AS STRING) AS redial_72h_next_start_time
        FROM {TABLA} t JOIN dup USING (conversation_id, agent_step_order) WHERE {base}
        ORDER BY t.conversation_id, t.agent_step_order, t.start_time""", "ejemplos de duplicados")
    if ej is not None:
        ej.to_csv(carpeta / "duplicados_ejemplos.csv", index=False, encoding="utf-8-sig")
        s(f"\nEjemplos de claves repetidas ({len(ej)} filas) guardados en duplicados_ejemplos.csv. Las 6 primeras:")
        s(ej.head(6).to_string(index=False))

    s("\nPara quedarse con una fila por tramo en la consulta de la proyección (añadir al final de la CTE «reales»):")
    s("  QUALIFY ROW_NUMBER() OVER (PARTITION BY conversation_id, agent_step_order\n"
      "                             ORDER BY redial_customer_operations_72h_kpi_eval IS NULL, start_time) = 1")
    s("  (Se queda con la fila que trae la rellamada a 72 h ya evaluada. En las comprobaciones hechas, cada par tenía una fila con ese\n"
      "   campo vacío y otra con valor, y nunca dos con valor. Es una interpretación a confirmar; para llamadas, AHT y TMO da igual.)")
    return m


# ---------------------------------------------------------------- gráficas

def grafica(t, mt, md, carpeta):
    fig, ejes = plt.subplots(1, 3, figsize=(18, 4.6))
    if t is not None:
        niveles = ["mediana", "p95", "p99", "p99,9", "máximo"]
        x = np.arange(len(t))
        ancho = 0.16
        for i, nivel in enumerate(niveles):
            ejes[0].bar(x + (i - 2) * ancho, t[nivel].clip(lower=1), ancho, label=nivel)
        ejes[0].set_xticks(x)
        ejes[0].set_xticklabels(t.index, rotation=15)
        ejes[0].set_yscale("log")
        ejes[0].set_ylabel("segundos (escala logarítmica)")
        ejes[0].set_title("Percentiles de cada tiempo")
        ejes[0].legend(fontsize=8)
    if mt is not None:
        ejes[1].bar(mt["mes"], mt["mas_de_2h"], color=COLOR)
        ejes[1].set_title("Tramos de más de 2 horas por mes")
        ejes[1].tick_params(axis="x", rotation=45)
    if md is not None:
        ejes[2].bar(md["mes"], md["sobrantes"], color="#c0392b")
        ejes[2].set_title("Filas duplicadas sobrantes por mes")
        ejes[2].tick_params(axis="x", rotation=45)
    for e in ejes:
        e.grid(alpha=.25)
    fig.tight_layout()
    fig.savefig(carpeta / "atipicos_duplicados.png", dpi=130)
    plt.close(fig)


# ---------------------------------------------------------------- principal

def main():
    ap = argparse.ArgumentParser(description="Atípicos y duplicados de mm-datamart-kd.ATC.genesys_cloud_agent_kpi")
    ap.add_argument("--desde", default="2026-01-01", help="primer día a analizar (aaaa-mm-dd)")
    ap.add_argument("--alcance", choices=["universo", "todo"], default="universo",
                    help="universo = entrantes atendidas de las 8 colas de Atención de Yoigo y MásMóvil (lo que proyecta el modelo); "
                         "todo = toda la tabla")
    ap.add_argument("--top", type=int, default=200, help="cuántos tramos extremos guardar en el CSV")
    ap.add_argument("--salida", default=str(RAIZ / "resultados" / "atipicos"))
    a = ap.parse_args()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.desde):
        sys.exit("--desde tiene que ser aaaa-mm-dd")
    carpeta = Path(a.salida)
    carpeta.mkdir(parents=True, exist_ok=True)
    s = Salida(carpeta / "atipicos_duplicados.txt")

    base = f"day >= DATE '{a.desde}'"
    if a.alcance == "universo":
        colas = ", ".join(f"'{c}'" for c in colas_del_proyecto())
        base += (" AND direction = 'INBOUND' AND attended_call_kpi = 1 AND agent_brand IN ('YOIGO', 'MASMOVIL')"
                 f" AND agent_queue_name IN ({colas})")
    s(f"Atípicos y duplicados de {TABLA}\nAlcance: {a.alcance}"
      + (" (entrantes atendidas de las 8 colas de Atención, Yoigo y MásMóvil)" if a.alcance == "universo" else " (toda la tabla)")
      + f". Desde {a.desde}. Generado {time.strftime('%Y-%m-%d %H:%M')}.")

    con = conectar()
    res = atipicos(con, base, a.desde, s, carpeta, a.top)
    dias_atipicos(con, base, a.desde, s, carpeta)
    md = duplicados(con, base, a.desde, s, carpeta)
    con.close()
    grafica(res[0] if res else None, res[1] if res else None, md, carpeta)
    s(f"\nListo. Resultados en {carpeta}")


if __name__ == "__main__":
    main()
