"""
Datos y gráficas del informe en Word (informe_word.py las usa).

Trae de BigQuery los números del análisis exploratorio, los duplicados y los atípicos de mm-datamart-kd.ATC.genesys_cloud_agent_kpi,
los combina con la muestra que dejó eda.py y con el Excel de la proyección, y dibuja las gráficas en informe/graficas/.
Los datos se guardan en informe/datos.pkl para poder rehacer el Word sin volver a consultar (python informe_word.py --sin-consulta).

Gráficas con la paleta de referencia (azul, naranja y aguamarina como series 1-3), un solo eje por gráfica, marcas finas,
rejilla recesiva y etiquetas directas en lugar de números sobre cada punto.
"""
import pickle
import re
import warnings
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import matplotlib.ticker as mt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap

import eda
import limpieza
import tendencia

warnings.filterwarnings("ignore")

RAIZ = Path(__file__).resolve().parents[1]  # carpeta del proyecto (el código vive en codigo/)
CARPETA = RAIZ / "informe"
GRAF = CARPETA / "graficas"
DATOS = CARPETA / "datos.pkl"
EXCEL = RAIZ / "App_Data" / "proyecciones" / "proyecciones_atencion.xlsx"
ATIPICOS = RAIZ / "resultados" / "atipicos"
TABLA = eda.TABLA
DESDE = "2026-01-01"

AZUL, NARANJA, AQUA, ROJO = "#2a78d6", "#eb6834", "#1baf7a", "#e34948"
AZUL_CLARO, GRIS = "#9ec5f4", "#898781"
TINTA, TINTA2, REJA, EJE = "#0b0b0b", "#52514e", "#e1e0d9", "#c3c2b7"
RAMPA_AZUL = LinearSegmentedColormap.from_list("azul", ["#cde2fb", "#86b6ef", "#3987e5", "#256abf", "#184f95", "#0d366b"])
DIAS = eda.DIAS

plt.rcParams.update({
    "font.family": ["Segoe UI", "DejaVu Sans"], "font.size": 9, "text.color": TINTA, "axes.labelcolor": TINTA2,
    "axes.edgecolor": EJE, "axes.spines.top": False, "axes.spines.right": False, "axes.linewidth": 0.8,
    "xtick.color": TINTA2, "ytick.color": TINTA2, "axes.grid": False, "grid.color": REJA, "grid.linewidth": 0.7,
    "figure.facecolor": "white", "axes.facecolor": "white", "savefig.facecolor": "white", "legend.frameon": False,
})


# ---------------------------------------------------------------- formato es-ES

def es(x, dec: int = 0) -> str:
    return f"{float(x):,.{dec}f}".replace(",", "§").replace(".", ",").replace("§", ".")


def miles(v, _=None) -> str:
    return es(v)


def guardar(fig, nombre: str) -> str:
    GRAF.mkdir(parents=True, exist_ok=True)
    ruta = GRAF / nombre
    fig.savefig(ruta, dpi=200, bbox_inches="tight", pad_inches=0.08)
    plt.close(fig)
    return str(ruta)


def rejilla(ax, eje="y"):
    ax.grid(axis=eje)
    ax.set_axisbelow(True)


# ---------------------------------------------------------------- datos de BigQuery

def consultar_todo(con) -> dict:
    U = limpieza.filtro_universo()
    d = {}

    # estructura y nulos
    esq = eda.consulta(con, f"SELECT column_name, data_type FROM {eda.DATASET}.INFORMATION_SCHEMA.COLUMNS "
                            f"WHERE table_name = '{eda.NOMBRE_TABLA}' ORDER BY ordinal_position", "esquema")
    esq.columns = ["columna", "tipo"]
    nombres = list(esq["columna"])
    exprs = ["COUNT(*) AS _filas"]
    for i, c in enumerate(nombres):
        exprs.append(f"COUNTIF(`{c}` IS NULL) AS n{i}")
        exprs.append(f"APPROX_COUNT_DISTINCT(`{c}`) AS d{i}")
    r = eda.consulta(con, f"SELECT {', '.join(exprs)} FROM {TABLA} WHERE day >= DATE '{DESDE}'", "nulos").iloc[0]
    d["filas"] = int(r["_filas"])
    esq["nulos"] = [int(r[f"n{i}"]) for i in range(len(nombres))]
    esq["pct_nulos"] = 100 * esq["nulos"] / d["filas"]
    esq["distintos"] = [int(r[f"d{i}"]) for i in range(len(nombres))]
    d["esquema"] = esq

    # volumen diario del universo y duplicados por día
    d["diario"] = eda.consulta(con, f"""
        SELECT day AS dia, COUNT(*) AS tramos, COUNTIF(direction = 'INBOUND') AS entrantes,
               COUNTIF(direction = 'INBOUND' AND attended_call_kpi = 1) AS atendidas,
               COUNTIF(direction = 'INBOUND' AND abandoned_call_kpi = 1) AS abandonadas,
               COUNTIF({U}) AS filas_u,
               COUNT(DISTINCT IF({U}, CONCAT(conversation_id, '|', CAST(agent_step_order AS STRING)), NULL)) AS claves_u
        FROM {TABLA} WHERE day >= DATE '{DESDE}' GROUP BY 1 ORDER BY 1""", "volumen diario")
    d["diario"]["dia"] = pd.to_datetime(d["diario"]["dia"])

    # composición
    comp = {}
    for col in ["direction", "channel", "agent_brand", "agent_department", "agent_service", "disconnect_type"]:
        comp[col] = eda.consulta(con, f"SELECT COALESCE(CAST(`{col}` AS STRING), '(nulo)') AS valor, COUNT(*) AS n FROM {TABLA} "
                                      f"WHERE day >= DATE '{DESDE}' GROUP BY 1 ORDER BY 2 DESC LIMIT 8", col)
    d["composicion"] = comp

    d["kpis"] = eda.consulta(con, f"""
        SELECT COUNT(*) AS tramos, COUNTIF(attended_call_kpi = 1) AS atendidas, COUNTIF(abandoned_call_kpi = 1) AS abandonadas,
               COUNTIF(transfer_kpi = 1) AS transferidas, COUNTIF(service_level_kpi_20 = 1) AS nivel_servicio_20,
               COUNTIF(service_level_kpi_30 = 1) AS nivel_servicio_30, COUNTIF(service_level_kpi_180 = 1) AS nivel_servicio_180,
               COUNTIF(overflow_kpi = 1) AS desbordadas, COUNTIF(survey_requested) AS encuesta_pedida,
               COUNTIF(answer_1 IS NOT NULL) AS encuesta_respondida,
               COUNTIF(redial_attended_department_24h_kpi = 1) AS rellamada_dpto_24h,
               COUNTIF(redial_attended_service_24h_kpi = 1) AS rellamada_servicio_24h,
               COUNTIF(redial_attended_department_72h_kpi = 1) AS rellamada_dpto_72h
        FROM {TABLA} WHERE day >= DATE '{DESDE}'""", "indicadores").iloc[0]

    # duplicados de toda la tabla
    d["dup_tabla"] = eda.consulta(con, f"""
        SELECT COUNT(*) AS filas,
               COUNT(DISTINCT CONCAT(IFNULL(conversation_id, ''), '|', IFNULL(CAST(agent_step_order AS STRING), ''), '|',
                                     IFNULL(agent_segment_id, ''))) AS claves,
               COUNT(DISTINCT conversation_id) AS conversaciones
        FROM {TABLA} WHERE day >= DATE '{DESDE}'""", "duplicados de la tabla").iloc[0]
    g = eda.consulta(con, f"""
        SELECT COUNT(*) AS grupos, SUM(n) AS filas_en_grupos, MAX(n) AS maximo FROM (
          SELECT COUNT(*) AS n FROM {TABLA} WHERE day >= DATE '{DESDE}'
          GROUP BY conversation_id, agent_segment_id, agent_step_order, start_time, end_time, talk_time HAVING COUNT(*) > 1)""",
                     "duplicados exactos de la tabla").iloc[0]
    d["dup_exactos_tabla"] = g

    # duplicados del universo: columnas que difieren, mes a mes (solo los meses con duplicados)
    cols = nombres
    base = f"day >= DATE '{DESDE}' AND {U}"
    claves = identicas = filas = 0
    dif = {c: 0 for c in cols}
    meses_dup = d["diario"].assign(mes=d["diario"]["dia"].dt.to_period("M")).groupby("mes").apply(
        lambda g_: int((g_["filas_u"] - g_["claves_u"]).sum()))
    for mes, sobrantes in meses_dup.items():
        if sobrantes == 0:
            continue
        ini, fin = mes.start_time.date(), (mes + 1).start_time.date()
        rango = f"day >= DATE '{ini}' AND day < DATE '{fin}'"
        distintos = ", ".join(f"COUNT(DISTINCT IFNULL(CAST(t.`{c}` AS STRING), '<nulo>')) AS c{i}" for i, c in enumerate(cols))
        r = eda.consulta(con, f"""
            WITH dup AS (SELECT conversation_id, agent_step_order FROM {TABLA}
                         WHERE {base} AND {rango} GROUP BY 1, 2 HAVING COUNT(*) > 1)
            SELECT COUNT(*) AS claves, SUM(n) AS filas, COUNTIF(fd = 1) AS identicas,
                   {", ".join(f"COUNTIF(c{i} > 1) AS x{i}" for i in range(len(cols)))}
            FROM (SELECT t.conversation_id, t.agent_step_order, COUNT(*) AS n, COUNT(DISTINCT TO_JSON_STRING(t)) AS fd, {distintos}
                  FROM {TABLA} t JOIN dup USING (conversation_id, agent_step_order)
                  WHERE {base} AND {rango} GROUP BY 1, 2)""", f"columnas que difieren {mes}").iloc[0]
        claves += int(r["claves"])
        filas += int(r["filas"])
        identicas += int(r["identicas"])
        for i, c in enumerate(cols):
            dif[c] += int(r[f"x{i}"])
    d["dup_universo"] = {"claves": claves, "filas": filas, "identicas": identicas,
                         "difieren": {c: n for c, n in dif.items() if n}}

    # atípicos del universo: percentiles y conteos por métrica, y por mes
    f_att = f"{base} AND attended_call_kpi = 1"
    filas_met = []
    for nombre, expr in eda.__dict__.get("METRICAS", {}).items() or []:
        pass
    METRICAS = {"Timbre": "COALESCE(ringing_time, 0)", "Espera (hold)": "COALESCE(hold_time, 0)",
                "Conversación": "COALESCE(talk_time, 0)", "Postllamada": "COALESCE(after_call_time, 0)",
                "AHT": ("COALESCE(hold_time, 0) + COALESCE(talk_time, 0) + COALESCE(after_call_time, 0)")}  # sin timbre
    for nombre, expr in METRICAS.items():
        q = eda.consulta(con, f"""
            SELECT n, media, a[OFFSET(250)] AS q1, a[OFFSET(500)] AS mediana, a[OFFSET(750)] AS q3, a[OFFSET(950)] AS p95,
                   a[OFFSET(990)] AS p99, a[OFFSET(999)] AS p999, a[OFFSET(1000)] AS maximo
            FROM (SELECT COUNT(*) AS n, AVG({expr}) AS media, APPROX_QUANTILES({expr}, 1000) AS a
                  FROM {TABLA} WHERE {f_att})""", f"percentiles {nombre}").iloc[0]
        valla = float(q["q3"]) + 1.5 * (float(q["q3"]) - float(q["q1"]))
        c = eda.consulta(con, f"""
            SELECT COUNTIF({expr} > {valla}) AS sobre_valla, COUNTIF({expr} > 3600) AS h1, COUNTIF({expr} > 7200) AS h2,
                   COUNTIF({expr} > 14400) AS h4, AVG(IF({expr} <= 7200, {expr}, NULL)) AS media_sin_2h,
                   AVG(LEAST({expr}, {float(q['p99'])})) AS media_recortada
            FROM {TABLA} WHERE {f_att}""", f"conteos {nombre}").iloc[0]
        filas_met.append({"metrica": nombre, **{k: float(q[k]) for k in q.index}, "valla": valla,
                          **{k: float(c[k]) for k in c.index}})
    d["atipicos"] = pd.DataFrame(filas_met).set_index("metrica")
    d["atipicos_mes"] = eda.consulta(con, f"""
        SELECT FORMAT_DATE('%Y-%m', day) AS mes, COUNT(*) AS tramos,
               COUNTIF((COALESCE(hold_time, 0) + COALESCE(talk_time, 0) + COALESCE(after_call_time, 0)) > 7200) AS mas_de_2h
        FROM {TABLA} WHERE {f_att} GROUP BY 1 ORDER BY 1""", "atípicos por mes")

    # nulos por regla de la limpieza
    d["limpieza"] = limpieza.informe_bigquery(DESDE, "universo", False, 28)
    return d


# ---------------------------------------------------------------- datos de la muestra y del Excel

def leer_muestra() -> tuple[pd.DataFrame, int]:
    cands = sorted((RAIZ / "resultados" / "eda").glob("muestra_*.pkl"))
    if not cands:
        raise SystemExit("No hay muestra del EDA. Ejecuta primero  python eda.py")
    ruta = cands[-1]
    n = int(re.search(r"_(\d+)\.pkl$", ruta.name).group(1))
    df = pd.read_pickle(ruta)
    df["day"] = pd.to_datetime(df["day"])
    for c in ("start_time", "end_time", "start_time_utc"):
        df[c] = pd.to_datetime(df[c])
    return eda.preparar(df), n


def tablas_muestra(df: pd.DataFrame, n: int) -> dict:
    t = {"n": n, "filas": len(df)}
    a = df[df["attended_call_kpi"] == 1]
    ent = df[df["direction"] == "INBOUND"].copy()
    ent["dow"] = ent["day"].dt.dayofweek
    ent["hora"] = ent["start_time"].dt.hour
    ent_a = ent[ent["attended_call_kpi"] == 1]

    comp = eda.TIEMPOS + ["aht"]
    t["tiempos"] = a[comp].describe(percentiles=[.5, .95, .99]).T[["mean", "50%", "95%", "99%", "max"]]
    t["maximos_horas"] = {c: float(a[c].max()) / 3600 for c in eda.TIEMPOS}
    t["aht_canal"] = a.groupby(["channel", "direction"]).agg(tramos=("aht", "size"), aht=("aht", "mean"), mediana=("aht", "median")).reset_index()
    t["ceros"] = {c: float((a[c] == 0).mean()) for c in comp}
    ab = df[df["abandoned_call_kpi"] == 1]["waiting_time"]
    t["espera_abandonados"] = ab.describe(percentiles=[.5, .9, .99])
    t["espera_nula_atendidos"] = float(a["waiting_time"].isna().mean())

    por_dia = (ent_a.groupby("day").size() * n).groupby(lambda x: x.dayofweek).mean()
    ab_dow = ent.groupby("dow")["abandoned_call_kpi"].sum() / ent.groupby("dow")["attended_call_kpi"].sum().add(
        ent.groupby("dow")["abandoned_call_kpi"].sum())
    t["dow"] = pd.DataFrame({"dia": [DIAS[i] for i in por_dia.index], "atendidas_dia": por_dia.values,
                             "aht": ent_a.groupby("dow")["aht"].mean().reindex(por_dia.index).values,
                             "abandono": (100 * ab_dow.reindex(por_dia.index)).values})
    ph = ent.groupby("hora").agg(atendidas=("attended_call_kpi", "sum"), abandonadas=("abandoned_call_kpi", "sum"))
    ph["abandono"] = 100 * ph["abandonadas"] / (ph["atendidas"] + ph["abandonadas"]).replace(0, np.nan)
    ph["aht"] = ent_a.groupby("hora")["aht"].mean()
    ph[["atendidas", "abandonadas"]] = ph[["atendidas", "abandonadas"]] * n
    t["hora"] = ph
    t["mapa"] = ent_a.pivot_table(index="dow", columns="hora", values="aht", aggfunc="size", fill_value=0) * n

    ent["servicio"] = ent["agent_department"].fillna("(nulo)") + " / " + ent["agent_service"].fillna("(nulo)")
    ea = ent[ent["attended_call_kpi"] == 1]
    g = ea.groupby("servicio").agg(atendidas=("aht", "size"), aht=("aht", "mean"), transf=("transfer_kpi", "mean"),
                                   rellamada=("redial_attended_service_24h_kpi", "mean"), nivel20=("service_level_kpi_20", "mean"))
    g["abandonadas"] = ent.groupby("servicio")["abandoned_call_kpi"].sum()
    g["abandono"] = 100 * g["abandonadas"] / (g["atendidas"] + g["abandonadas"])
    t["servicios"] = g.sort_values("atendidas", ascending=False)
    t["marca"] = ea.groupby("agent_brand").agg(atendidas=("aht", "size"), aht=("aht", "mean"), transf=("transfer_kpi", "mean")
                                              ).sort_values("atendidas", ascending=False).head(8)

    resp = df[df["answer_1"].notna()]
    t["encuesta"] = {"pedida": float(df["survey_requested"].sum()), "respondida": len(resp),
                     "valores": resp["answer_1"].value_counts().sort_index(),
                     "promotores": float(resp["promoter"].sum()), "detractores": float(resp["detractor"].sum())}

    des_local = (df["start_time"].dt.normalize() - df["day"]).dt.days != 0
    des_utc = (df["start_time_utc"].dt.normalize() - df["day"]).dt.days != 0
    t["calidad"] = {"repetidas_completas": int(df.drop(columns=["aht"]).duplicated().sum()),
                    "fin_antes_inicio": int((df["end_time"] < df["start_time"]).sum()),
                    "sin_fin": int(df["end_time"].isna().sum()), "desfase_es": int(des_local.sum()), "desfase_utc": int(des_utc.sum()),
                    "atendido_y_abandonado": int(((df["attended_call_kpi"] == 1) & (df["abandoned_call_kpi"] == 1)).sum()),
                    "ni_uno_ni_otro": int(((df["attended_call_kpi"] != 1) & (df["abandoned_call_kpi"] != 1)).sum())}
    colas = re.findall(r"'(Q_VZ_[A-Z0-9_]+)'", limpieza.SQL_PROYECTO.read_text(encoding="utf-8"))
    u = a[(a["direction"] == "INBOUND") & a["agent_brand"].isin(["YOIGO", "MASMOVIL"]) & a["agent_queue_name"].isin(colas)]
    t["aht_muestra"] = u["aht"].clip(upper=u["aht"].quantile(.99))  # el universo de la proyección, en la muestra
    return t


def leer_excel() -> dict:
    if not EXCEL.exists():
        return {}
    h = pd.read_excel(EXCEL, sheet_name=None)
    return {"resumen": h["Resumen"], "diario": h["Diario"], "modelos": h["Modelos"]}


# ---------------------------------------------------------------- gráficas

def g_volumen(d) -> str:
    fig, ax = plt.subplots(figsize=(7.0, 3.5))
    x, y = d["dia"], d["claves_u"]
    ax.plot(x, y, color=AZUL_CLARO, lw=0.9, label="Diario")
    ax.plot(x, y.rolling(7, min_periods=7).mean(), color=AZUL, lw=2.0, label="Media de 7 días")
    dup = d[d["filas_u"] > d["claves_u"]]
    ax.scatter(dup["dia"], dup["filas_u"], s=26, color=ROJO, zorder=3, label="Día cargado dos veces (filas)")
    for k, (_, r) in enumerate(dup.iterrows()):
        xt = r["dia"] + pd.Timedelta(days=-38 if k == 0 else 34)
        ax.annotate(f"{r['dia']:%d/%m}: {es(r['filas_u'])} filas\n{es(r['claves_u'])} tramos reales", xy=(r["dia"], r["filas_u"]),
                    xytext=(xt, 6900), fontsize=7.5, color=ROJO, ha="center", va="center",
                    arrowprops=dict(arrowstyle="-", color=ROJO, lw=0.8, shrinkA=2, shrinkB=3))
    festivos = {"2026-04-03": ("Viernes Santo", "right"), "2026-05-01": ("1 de mayo", "left"), "2026-10-12": ("12 de octubre", "center")}
    for dia, (txt, ha) in festivos.items():
        fila = d[d["dia"] == dia]
        if len(fila):
            v = float(fila["claves_u"].iloc[0])
            ax.scatter([fila["dia"].iloc[0]], [v], s=22, facecolors="white", edgecolors=GRIS, linewidths=1.1, zorder=3)
            ax.annotate(txt, xy=(fila["dia"].iloc[0], v), xytext=(fila["dia"].iloc[0], 420), fontsize=7.5, color=TINTA2,
                        ha=ha, va="center", arrowprops=dict(arrowstyle="-", color=GRIS, lw=0.7, shrinkA=2, shrinkB=3))
    ax.set_ylim(0, 7600)
    ax.yaxis.set_major_formatter(mt.FuncFormatter(miles))
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    rejilla(ax)
    ax.set_ylabel("Entrantes atendidas por día")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.1), ncol=3, fontsize=8)
    return guardar(fig, "01_volumen_diario.png")


def g_nulos(esq) -> str:
    top = esq.sort_values("pct_nulos", ascending=False).head(20).iloc[::-1]
    fig, ax = plt.subplots(figsize=(7.0, 4.9))
    ax.barh(top["columna"], top["pct_nulos"], color=AZUL, height=0.62)
    for y, v in enumerate(top["pct_nulos"]):
        ax.text(v + 1, y, f"{es(v, 1)} %", va="center", fontsize=7.5, color=TINTA2)
    ax.axvline(50, color=GRIS, lw=0.8, ls="--")
    ax.text(50.8, -0.9, "50 %", fontsize=7.5, color=GRIS, va="center")
    ax.set_xlim(0, 112)
    ax.set_xlabel("% de nulos")
    ax.tick_params(axis="y", labelsize=7.5)
    rejilla(ax, "x")
    return guardar(fig, "02_nulos.png")


def g_composicion(comp, total) -> str:
    fig, ejes = plt.subplots(2, 2, figsize=(7.0, 4.6))
    paneles = [("agent_brand", "Marca del agente", 6), ("agent_department", "Departamento", 6),
               ("agent_service", "Servicio", 6), ("disconnect_type", "Motivo de desconexión", 5)]
    for ax, (col, titulo, k) in zip(ejes.ravel(), paneles):
        t = comp[col][comp[col]["valor"] != "(nulo)"].head(k).iloc[::-1]
        p = 100 * t["n"] / total
        ax.barh(t["valor"], p, color=AZUL, height=0.6)
        for y, v in enumerate(p):
            ax.text(v + max(p) * 0.02, y, f"{es(v, 1)} %", va="center", fontsize=7.5, color=TINTA2)
        ax.set_xlim(0, max(p) * 1.25)
        ax.set_title(titulo, fontsize=9, loc="left", color=TINTA)
        ax.tick_params(axis="y", labelsize=7.5)
        ax.set_xticks([])
        ax.spines["bottom"].set_visible(False)
    fig.tight_layout(h_pad=1.2)
    return guardar(fig, "03_composicion.png")


def g_tiempos(t, atip) -> str:
    fig, ejes = plt.subplots(1, 2, figsize=(7.0, 3.1), gridspec_kw={"width_ratios": [1.25, 1]})
    s = t["aht_muestra"]
    ejes[0].hist(s, bins=60, color=AZUL, edgecolor="white", linewidth=0.3)
    med, p95 = s.median(), s.quantile(.95)
    for v, txt, col in ((med, f"mediana {es(med)} s", TINTA), (p95, f"p95 {es(p95)} s", NARANJA)):
        ejes[0].axvline(v, color=col, lw=1.2)
        ejes[0].text(v + 25, ejes[0].get_ylim()[1] * (0.93 if col == TINTA else 0.80), txt, fontsize=7.5, color=col)
    ejes[0].set_xlabel("AHT del tramo (s, recortado en el p99)")
    ejes[0].yaxis.set_major_formatter(mt.FuncFormatter(miles))
    ejes[0].set_title("Distribución del AHT", fontsize=9, loc="left")
    rejilla(ejes[0])
    a = atip.loc["AHT"]
    niv = [("Mediana", a["mediana"]), ("p95", a["p95"]), ("p99", a["p99"]), ("p99,9", a["p999"]), ("Máximo", a["maximo"])]
    ejes[1].barh([n for n, _ in niv][::-1], [v for _, v in niv][::-1], color=AZUL, height=0.6)
    for y, (_, v) in enumerate(niv[::-1]):
        ejes[1].text(v + a["maximo"] * 0.02, y, f"{es(v)} s", va="center", fontsize=7.5, color=TINTA2)
    ejes[1].set_xlim(0, a["maximo"] * 1.22)
    ejes[1].set_xticks([])
    ejes[1].spines["bottom"].set_visible(False)
    ejes[1].set_title("Escalera de percentiles (universo)", fontsize=9, loc="left")
    fig.tight_layout(w_pad=1.5)
    return guardar(fig, "04_tiempos.png")


def g_mapa(t) -> str:
    m = t["mapa"].reindex(columns=range(7, 24), fill_value=0)
    fig, ax = plt.subplots(figsize=(7.0, 2.9))
    im = ax.imshow(m.values, aspect="auto", cmap=RAMPA_AZUL)
    ax.set_xticks(range(len(m.columns)))
    ax.set_xticklabels([f"{h}" for h in m.columns])
    ax.set_yticks(range(len(m.index)))
    ax.set_yticklabels([DIAS[i].capitalize() for i in m.index])
    ax.set_xlabel("Hora de inicio (hora de España)")
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0)
    cb = fig.colorbar(im, ax=ax, fraction=0.025, pad=0.02)
    cb.ax.yaxis.set_major_formatter(mt.FuncFormatter(miles))
    cb.outline.set_visible(False)
    cb.set_label("Llamadas atendidas (estimadas)", fontsize=8)
    return guardar(fig, "05_mapa_semana_hora.png")


def g_hora(t) -> str:
    h = t["hora"].reindex(range(7, 24))
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(7.0, 3.9), sharex=True, gridspec_kw={"height_ratios": [1.1, 1]})
    a1.bar(h.index, h["atendidas"], color=AZUL, width=0.72)
    a1.yaxis.set_major_formatter(mt.FuncFormatter(miles))
    a1.set_ylabel("Atendidas")
    rejilla(a1)
    a2.plot(h.index, h["abandono"], color=NARANJA, lw=1.8, marker="o", ms=4)
    for i in h["abandono"].nlargest(3).index:
        a2.annotate(f"{es(h.loc[i, 'abandono'], 1)} %", (i, h.loc[i, "abandono"]), xytext=(0, 6), textcoords="offset points",
                    ha="center", fontsize=7.5, color=NARANJA)
    a2.set_ylim(0, h["abandono"].max() * 1.25)
    a2.set_ylabel("% de abandono")
    a2.set_xlabel("Hora de inicio (hora de España)")
    a2.set_xticks(range(7, 24))
    rejilla(a2)
    fig.tight_layout(h_pad=0.8)
    return guardar(fig, "06_hora.png")


def g_servicios(t) -> str:
    g = t["servicios"][t["servicios"]["atendidas"] >= 800 / 28 * 28 / 28].head(10)
    g = g.sort_values("abandono")
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(7.0, 3.6), sharey=True)
    a1.barh(g.index, g["abandono"], color=NARANJA, height=0.6)
    for y, v in enumerate(g["abandono"]):
        a1.text(v + 0.8, y, f"{es(v, 1)} %", va="center", fontsize=7.5, color=TINTA2)
    a1.set_xlim(0, g["abandono"].max() * 1.22)
    a1.set_title("% de abandono", fontsize=9, loc="left")
    a2.barh(g.index, g["aht"], color=AZUL, height=0.6)
    for y, v in enumerate(g["aht"]):
        a2.text(v + 10, y, f"{es(v)} s", va="center", fontsize=7.5, color=TINTA2)
    a2.set_xlim(0, g["aht"].max() * 1.22)
    a2.set_title("AHT medio", fontsize=9, loc="left")
    for ax in (a1, a2):
        ax.set_xticks([])
        ax.spines["bottom"].set_visible(False)
    a1.tick_params(axis="y", labelsize=7.5)
    fig.tight_layout(w_pad=1.0)
    return guardar(fig, "07_servicios.png")


def g_encuesta(t) -> str:
    v = t["encuesta"]["valores"]
    p = 100 * v / v.sum()
    colores = [NARANJA if k <= 6 else GRIS if k <= 8 else AZUL for k in p.index]
    fig, ax = plt.subplots(figsize=(7.0, 2.7))
    ax.bar([int(k) for k in p.index], p.values, color=colores, width=0.7)
    for k, val in zip(p.index, p.values):
        ax.text(int(k), val + 1, f"{es(val, 1)} %", ha="center", fontsize=7.5, color=TINTA2)
    ax.set_xticks([int(k) for k in p.index])
    ax.set_xlabel("Respuesta 1")
    ax.set_ylabel("% de las respuestas")
    ax.set_ylim(0, p.max() * 1.15)
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(color=NARANJA, label="Detractores (0-6)"), Patch(color=GRIS, label="Pasivos (7-8)"),
                       Patch(color=AZUL, label="Promotores (9-10)")], loc="upper left", fontsize=8)
    rejilla(ax)
    return guardar(fig, "08_encuesta.png")


def g_atipicos(extremos, mes) -> str:
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(7.0, 3.1), gridspec_kw={"width_ratios": [1.3, 1]})
    extremos = extremos.copy()
    extremos["dia"] = pd.to_datetime(extremos["dia"])
    a1.scatter(extremos["dia"], extremos["aht"] / 3600, s=12, color=AZUL, alpha=0.75, linewidths=0)
    top = extremos.iloc[0]
    a1.annotate(f"{es(top['aht'] / 3600, 1)} h", (top["dia"], top["aht"] / 3600), xytext=(-6, 2), textcoords="offset points",
                fontsize=7.5, color=TINTA2, ha="right")
    a1.axhline(2, color=NARANJA, lw=1)
    a1.text(extremos["dia"].min(), 2.03, "2 horas", fontsize=7.5, color=NARANJA, va="bottom")
    a1.set_ylabel("Duración del tramo (h)")
    a1.set_title(f"Los {len(extremos)} tramos más largos", fontsize=9, loc="left")
    a1.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
    a1.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    rejilla(a1)
    a2.bar(mes["mes"].str[5:], mes["mas_de_2h"], color=AZUL, width=0.7)
    for i, v in enumerate(mes["mas_de_2h"]):
        a2.text(i, v + 0.08, str(int(v)), ha="center", fontsize=7.5, color=TINTA2)
    a2.set_title("Tramos de más de 2 h por mes", fontsize=9, loc="left")
    a2.set_ylim(0, max(mes["mas_de_2h"].max() * 1.3, 1))
    a2.set_yticks([])
    a2.spines["left"].set_visible(False)
    fig.tight_layout(w_pad=1.5)
    return guardar(fig, "09_atipicos.png")


def g_duplicados(d, dup) -> str:
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(7.0, 3.1), gridspec_kw={"width_ratios": [1.7, 1]})
    v = d[(d["dia"] >= "2026-06-26") & (d["dia"] <= "2026-07-06")]
    x = np.arange(len(v))
    a1.bar(x - 0.2, v["filas_u"], width=0.4, color=AZUL, label="Filas")
    a1.bar(x + 0.2, v["claves_u"], width=0.4, color=NARANJA, label="Tramos distintos")
    a1.set_xticks(x)
    a1.set_xticklabels([f"{r:%d/%m}" for r in v["dia"]], rotation=45, ha="right", fontsize=7.5)
    a1.yaxis.set_major_formatter(mt.FuncFormatter(miles))
    a1.set_ylim(0, v["filas_u"].max() * 1.3)
    a1.legend(fontsize=8, loc="upper left", ncol=2)
    a1.set_title("Entrantes atendidas por día", fontsize=9, loc="left")
    rejilla(a1)
    idem, dif = dup["identicas"], dup["claves"] - dup["identicas"]
    a2.barh([""], [idem], color=AZUL, height=0.5)
    a2.barh([""], [dif], left=[idem], color=NARANJA, height=0.5)
    a2.text(idem / 2, 0.52, f"Idénticos\n{es(idem)}", ha="center", va="bottom", fontsize=7.5, color=TINTA2)
    a2.text(idem + dif / 2, -0.52, f"Difieren en la rellamada\n{es(dif)}", ha="center", va="top", fontsize=7.5, color=TINTA2)
    a2.set_xlim(0, dup["claves"])
    a2.set_ylim(-1.1, 1.1)
    a2.set_xticks([])
    a2.set_yticks([])
    a2.spines[:].set_visible(False)
    a2.set_title(f"Los {es(dup['claves'])} pares repetidos", fontsize=9, loc="left")
    fig.tight_layout(w_pad=1.2)
    return guardar(fig, "10_duplicados.png")


def g_proyeccion(x) -> str:
    dia = x["diario"].copy()
    dia["Fecha"] = pd.to_datetime(dia["Fecha"])
    real = dia[dia["Tipo"] == "Real"].tail(60)
    pro = dia[dia["Tipo"] != "Real"]
    fig, ejes = plt.subplots(2, 1, figsize=(7.0, 4.4), sharex=True)
    for ax, col, etiqueta in ((ejes[0], "Llamadas", "Llamadas por día"), (ejes[1], "AHT", "AHT (s)")):
        ax.plot(real["Fecha"], real[col], color=AZUL, lw=1.4, label="Real")
        ax.fill_between(pro["Fecha"], pro[f"{col}_bajo"], pro[f"{col}_alto"], color=NARANJA, alpha=0.18, linewidth=0)
        ax.plot(pro["Fecha"], pro[col], color=NARANJA, lw=1.6, ls=(0, (4, 2)), label="Proyección")
        ax.axvline(pro["Fecha"].min(), color=GRIS, lw=0.8)
        ax.set_ylabel(etiqueta)
        ax.yaxis.set_major_formatter(mt.FuncFormatter(miles))
        rejilla(ax)
    ejes[0].text(pro["Fecha"].min(), ejes[0].get_ylim()[1], " hoy", fontsize=7.5, color=GRIS, va="top")
    ejes[0].legend(loc="lower left", bbox_to_anchor=(0, 1.0), fontsize=8, ncol=2)
    ejes[1].xaxis.set_major_formatter(mdates.DateFormatter("%d/%m"))
    fig.tight_layout(h_pad=0.8)
    return guardar(fig, "11_proyeccion.png")


def g_backtest(x) -> str:
    m = x["modelos"]
    m = m[m["Error intervalo %"].notna()].copy()
    colores = {"Regresión lineal (Ridge)": AZUL, "Gradient boosting": NARANJA, "Media estacional (4 semanas)": AQUA}
    fig, ejes = plt.subplots(1, 2, figsize=(7.0, 3.1), sharey=False)
    for ax, col, titulo in ((ejes[0], "Error intervalo %", "Error por intervalo de 15 min"), (ejes[1], "Error diario %", "Error diario")):
        tope = float(m[col].max())
        ax.set_ylim(0, tope * 1.28)
        for i, ind in enumerate(["Llamadas", "AHT", "TMO"]):
            for j, (modelo, c) in enumerate(colores.items()):
                f = m[(m["Indicador"] == ind) & (m["Modelo"] == modelo)]
                if f.empty:
                    continue
                v = float(f[col].iloc[0])
                ax.bar(i + (j - 1) * 0.26, v, width=0.24, color=c, label=modelo if i == 0 else None)
                ax.text(i + (j - 1) * 0.26, v + 0.25, es(v, 1), ha="center", fontsize=7, color=TINTA2)
                if str(f["Elegido"].iloc[0]) == "sí":
                    ax.text(i + (j - 1) * 0.26, v + tope * 0.1, "elegido", ha="center", fontsize=6.5, color=c)
        ax.set_xticks(range(3))
        ax.set_xticklabels(["Llamadas", "AHT", "TMO"])
        ax.set_title(titulo, fontsize=9, loc="left")
        ax.set_yticks([])
        ax.spines["left"].set_visible(False)
    h, l = ejes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="lower center", ncol=3, fontsize=8, bbox_to_anchor=(0.5, -0.04))
    fig.tight_layout(w_pad=1.2, rect=(0, 0.04, 1, 1))
    return guardar(fig, "12_backtest.png")


MEDIA_VIDA = {  # prueba del 04/11/2026: promedio de 3 ventanas de 4 semanas, error por intervalo (%)
    "x": ["14", "28", "56", "90", "180", "sin olvido"],
    "AHT": {"Regresión lineal": [10.01, 9.61, 9.49, 9.46, 9.46, 9.48], "Gradient boosting": [10.08, 10.30, 10.39, 10.53, 10.25, 9.82]},
    "Llamadas": {"Regresión lineal": [15.37, 15.15, 15.45, 15.80, 16.23, 16.84], "Gradient boosting": [15.84, 14.85, 14.73, 14.80, 14.67, 14.42]},
}


def g_media_vida() -> str:
    fig, ejes = plt.subplots(1, 2, figsize=(7.0, 2.9))
    for ax, ind in zip(ejes, ("AHT", "Llamadas")):
        for (modelo, vals), c in zip(MEDIA_VIDA[ind].items(), (AZUL, NARANJA)):
            ax.plot(MEDIA_VIDA["x"], vals, color=c, lw=1.6, marker="o", ms=4, label=modelo)
            ax.text(5.08, vals[-1], es(vals[-1], 2), fontsize=7.5, color=c, va="center")
        ax.axvspan(1.6, 2.4, color=EJE, alpha=0.35, linewidth=0)
        ax.set_title(f"{ind}: error por intervalo (%)", fontsize=9, loc="left")
        ax.set_xlabel("Media vida (días)")
        ax.set_xlim(-0.3, 5.9)
        rejilla(ax)
    ejes[0].legend(fontsize=7.5, loc="upper right")
    fig.tight_layout(w_pad=1.5)
    return guardar(fig, "13_media_vida.png")


# ---------------------------------------------------------------- principal

def preparar_todo(recargar: bool = True) -> dict:
    CARPETA.mkdir(exist_ok=True)
    if DATOS.exists() and not recargar:
        datos = pickle.loads(DATOS.read_bytes())
        df, n = leer_muestra()  # la muestra es local: se recalcula sin consultar BigQuery
        datos["muestra"] = tablas_muestra(df, n)
        datos["excel"] = leer_excel()
    else:
        con = eda.conectar()
        datos = consultar_todo(con)
        con.close()
        df, n = leer_muestra()
        datos["muestra"] = tablas_muestra(df, n)
        datos["excel"] = leer_excel()
        datos["extremos"] = pd.read_csv(ATIPICOS / "atipicos_extremos.csv")
        datos["dias_atipicos"] = pd.read_csv(ATIPICOS / "dias_atipicos.csv")
        datos["ejemplos_dup"] = pd.read_csv(ATIPICOS / "duplicados_ejemplos.csv")
        DATOS.write_bytes(pickle.dumps(datos))
    # tendencia y cambio de hora: la serie sale del CSV de la proyección; el perfil horario, de BigQuery (se reutiliza si ya está)
    previa = datos.get("tendencia")
    if recargar or previa is None or previa.get("horas") is None:
        con = eda.conectar()
        datos["tendencia"] = tendencia.analizar(con, GRAF)
        con.close()
    else:
        t = tendencia.analizar(None, GRAF)
        t["horas"] = previa["horas"]
        t["graficas"]["cambio_hora"] = tendencia.g_cambio_hora(previa["horas"], GRAF)
        datos["tendencia"] = t
    DATOS.write_bytes(pickle.dumps(datos))
    m = datos["muestra"]
    graficas = {
        "volumen": g_volumen(datos["diario"]),
        "nulos": g_nulos(datos["esquema"]),
        "composicion": g_composicion(datos["composicion"], datos["filas"]),
        "tiempos": g_tiempos(m, datos["atipicos"]),
        "mapa": g_mapa(m),
        "hora": g_hora(m),
        "servicios": g_servicios(m),
        "encuesta": g_encuesta(m),
        "atipicos": g_atipicos(datos["extremos"].head(200), datos["atipicos_mes"]),
        "duplicados": g_duplicados(datos["diario"], datos["dup_universo"]),
        "media_vida": g_media_vida(),
        **datos["tendencia"]["graficas"],
    }
    if datos["excel"]:
        graficas["proyeccion"] = g_proyeccion(datos["excel"])
        graficas["backtest"] = g_backtest(datos["excel"])
    return {"datos": datos, "graficas": graficas}


if __name__ == "__main__":
    import sys
    r = preparar_todo(recargar="--sin-consulta" not in sys.argv)
    print("Gráficas:", ", ".join(Path(p).name for p in r["graficas"].values()))
