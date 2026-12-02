"""
Días especiales de la temporada de Navidad (Black Friday, Cyber Monday, puente de diciembre, Nochebuena, Navidad, Nochevieja, Reyes…): cuánto cambian las
llamadas, el AHT y el TMO respecto a un día normal de la misma semana, medido en las temporadas de años anteriores, y cómo se reparte ese día por intervalo.

Historia: la misma tabla (genesys_cloud_agent_kpi) guarda a Yoigo y MásMóvil en el departamento ATC desde 2021 hasta marzo de 2025 y en ATENFIDE desde abril de 2025
(las 8 colas de la proyección son una parte de ATENFIDE). Para las temporadas anteriores a 2025 no existen esas 8 colas, así que se usa como referencia el conjunto
ATC + ATENFIDE de las dos marcas y se mira SOLO el efecto relativo (llamadas del día / llamadas de un día normal de ese día de la semana), que no depende del tamaño.
La temporada Y va del 20/10 de Y al 10/01 de Y+1. Días normales de una temporada: del 27/10 al 21/11 y del 09/12 al 19/12, sin los días especiales.

Solo cuentan las 3 últimas temporadas anteriores a la que se proyecta (para diciembre de 2026: 2023, 2024 y 2025; ver ANIOS_RECIENTES). Se descargan
también 2021 y 2022 porque la validación de 2023 las necesita.
El efecto depende del día de la semana en que cae la fecha (Nochebuena en domingo no es Nochebuena en jueves), así que para una fecha se usan, de esas 3, los años en que
cayó en el mismo tipo de día (entre semana o fin de semana). Si hay menos de dos, se usan las 3 y se marca como confianza baja.

Uso (desde C:\\Prediccion):   python codigo/dias_especiales.py            descarga la historia (resultados/comparacion/hist_navidad.pkl)
                              python codigo/dias_especiales.py --validar  prueba el método con las temporadas ya ocurridas
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "codigo"))
sys.path.insert(0, str(RAIZ / "Herramientas" / "proyecciones"))
CARPETA = RAIZ / "resultados" / "comparacion"
PKL = CARPETA / "hist_navidad.pkl"
TEMPORADAS = [2021, 2022, 2023, 2024, 2025]  # temporada Y = del 20/10 de Y al 10/01 de Y+1
NOMBRES_FIJOS = {"12-06": "Día de la Constitución", "12-07": "Día antes de la Inmaculada (puente)", "12-08": "Inmaculada Concepción", "12-09": "Día después de la Inmaculada",
                 "12-20": "20 de diciembre", "12-21": "21 de diciembre", "12-22": "Lotería de Navidad (22/12)", "12-23": "Víspera de Nochebuena", "12-24": "Nochebuena",
                 "12-25": "Navidad", "12-26": "San Esteban", "12-27": "27 de diciembre", "12-28": "Inocentes", "12-29": "29 de diciembre", "12-30": "30 de diciembre",
                 "12-31": "Nochevieja", "01-01": "Año Nuevo", "01-02": "2 de enero", "01-03": "3 de enero", "01-04": "4 de enero", "01-05": "Víspera de Reyes",
                 "01-06": "Reyes", "01-07": "7 de enero", "01-08": "8 de enero"}
NOMBRES_BF = {0: "Black Friday", 1: "Sábado de Black Friday", 2: "Domingo de Black Friday", 3: "Cyber Monday"}


def descargar():
    import main as principal
    principal.usar_pypyodbc()
    import limpieza
    import rellamada as r
    colas8 = limpieza.filtro_universo().split("agent_queue_name IN (")[-1].rstrip(")")
    trozos = []
    for y in TEMPORADAS:
        sql = f"""
SELECT DATE(start_time, 'Europe/Madrid') AS Fecha,  -- el día de España, como el intervalo (day es la fecha UTC del inicio)
  FORMAT_TIME('%H:%M', TIME(EXTRACT(HOUR FROM DATETIME(start_time, 'Europe/Madrid')), DIV(EXTRACT(MINUTE FROM DATETIME(start_time, 'Europe/Madrid')), 15) * 15, 0)) AS Intervalo,
  agent_queue_name IN ({colas8}) AS q8,
  COUNT(*) AS ll,
  -- AHT = espera + conversación + postllamada (sin timbre); TMO = timbre + espera + conversación + postllamada
  SUM(COALESCE(hold_time, 0) + COALESCE(talk_time, 0) + COALESCE(after_call_time, 0)) AS sa,
  SUM(COALESCE(ringing_time, 0) + COALESCE(hold_time, 0) + COALESCE(talk_time, 0) + COALESCE(after_call_time, 0)) AS st
FROM `mm-datamart-kd.ATC.genesys_cloud_agent_kpi`
WHERE direction = 'INBOUND' AND attended_call_kpi = 1 AND agent_brand IN ('YOIGO', 'MASMOVIL') AND agent_department IN ('ATC', 'ATENFIDE')
  AND day BETWEEN DATE '{y}-10-19' AND DATE '{y + 1}-01-10'
  AND DATE(start_time, 'Europe/Madrid') BETWEEN DATE '{y}-10-20' AND DATE '{y + 1}-01-10'
GROUP BY 1, 2, 3
"""
        d = r.consultar(sql, f"temporada {y}")
        d["temporada"] = y
        trozos.append(d)
    h = pd.concat(trozos, ignore_index=True)
    h["Fecha"] = pd.to_datetime(h["Fecha"])
    for c in ("ll", "sa", "st"):
        h[c] = pd.to_numeric(h[c])
    h["q8"] = h["q8"].astype(bool)
    CARPETA.mkdir(parents=True, exist_ok=True)
    h.to_pickle(PKL)
    return h


def cargar():
    return pd.read_pickle(PKL)


# ---------------------------------------------------------------- calendario
def black_friday(y):
    """Viernes siguiente al cuarto jueves de noviembre."""
    jueves = [pd.Timestamp(f"{y}-11-{d:02d}") for d in range(1, 31) if pd.Timestamp(f"{y}-11-{d:02d}").dayofweek == 3]
    return jueves[3] + pd.Timedelta(days=1)


def clave_y_nombre(fecha, temporada):
    """Clave del día especial (la misma en todos los años) y su nombre, o (None, None) si es un día normal. temporada: año en que empieza (la de ene = año − 1)."""
    f = pd.Timestamp(fecha)
    k = (f - black_friday(temporada)).days
    if 0 <= k <= 3:
        return f"BF+{k}", NOMBRES_BF[k]
    md = f.strftime("%m-%d")
    if md in NOMBRES_FIJOS:
        return md, NOMBRES_FIJOS[md]
    return None, None


def tipo_dia(dow):
    return "entre semana" if dow < 5 else "fin de semana"


# ---------------------------------------------------------------- efecto por temporada
def efectos(h=None, grupo="dep"):
    """Una fila por día de cada temporada: llamadas, razón de llamadas y de AHT/TMO frente a un día normal de su día de la semana. grupo: 'dep' (ATC + ATENFIDE) o 'q8'."""
    h = cargar() if h is None else h
    filas = []
    for y in TEMPORADAS:
        t = h[h["temporada"] == y]
        if grupo == "q8":
            t = t[t["q8"]]
            if t.empty:
                continue
        dia = t.groupby("Fecha")[["ll", "sa", "st"]].sum()
        dia["dow"] = dia.index.dayofweek
        especial = {f for f in dia.index if clave_y_nombre(f, y)[0] is not None} | {pd.Timestamp(f"{y}-11-01"), pd.Timestamp(f"{y}-11-02")}
        normal = dia[(((dia.index >= f"{y}-10-27") & (dia.index <= f"{y}-11-21")) | ((dia.index >= f"{y}-12-09") & (dia.index <= f"{y}-12-19"))) & ~dia.index.isin(list(especial))]
        base = normal.groupby("dow")["ll"].median()
        base_lab = float(base.loc[0:4].mean())  # nivel de un día entre semana normal de esa temporada
        bsum = normal.groupby("dow")[["sa", "st", "ll"]].sum()
        base_aht, base_tmo = bsum["sa"] / bsum["ll"], bsum["st"] / bsum["ll"]
        for f, r in dia.iterrows():
            k, n = clave_y_nombre(f, y)
            filas.append({"temporada": y, "Fecha": f, "clave": k, "nombre": n, "dow": int(r["dow"]), "tipo": tipo_dia(int(r["dow"])), "ll": r["ll"], "base": base[r["dow"]],
                          "base_lab": base_lab, "ratio": r["ll"] / base[r["dow"]], "nivel": r["ll"] / base_lab,
                          "aht_ratio": (r["sa"] / r["ll"]) / base_aht[r["dow"]], "tmo_ratio": (r["st"] / r["ll"]) / base_tmo[r["dow"]]})
    return pd.DataFrame(filas)


# Festivos nacionales de la temporada: en ellos las llamadas se parecen a las de un domingo sea cual sea el día de la semana, así que se mide el nivel frente a un día
# entre semana normal ("nivel") en vez de frente a un día normal del mismo día de la semana ("ratio").
FESTIVOS = {"12-06", "12-08", "12-25", "01-01", "01-06"}

# Diciembre se predice con los diciembres de los 2 o 3 años anteriores (decisión del 02/12/2026): el efecto de cada día especial sale solo de las
# ANIOS_RECIENTES últimas temporadas anteriores a la que se proyecta. Si al menos MINIMO_ANIOS cayeron en el mismo tipo de día (entre semana o fin
# de semana) se usan esas; si no, todas las recientes y la confianza es baja. Las temporadas más antiguas (2021 y 2022 para la de 2026) no entran.
ANIOS_RECIENTES = 3
MINIMO_ANIOS = 2


def historico(E, clave, temporada, hasta_temporada=None):
    """Filas de E de ese día especial en las ANIOS_RECIENTES temporadas anteriores a `hasta_temporada` (o a `temporada`, la que se proyecta)."""
    limite = hasta_temporada if hasta_temporada else temporada
    c = E[(E["clave"] == clave) & (E["temporada"] < limite)]
    recientes = sorted(c["temporada"].unique())[-ANIOS_RECIENTES:]
    return c[c["temporada"].isin(recientes)]


def multiplicador(E, fecha, temporada, hasta_temporada=None):
    """
    Multiplicadores de llamadas, AHT y TMO de un día especial a partir de las ANIOS_RECIENTES temporadas anteriores (a hasta_temporada si se da;
    si no, a la temporada que se proyecta). Devuelve dict con m_ll, m_aht, m_tmo, años usados, razones por año y confianza ('alta' si al menos
    MINIMO_ANIOS años con el mismo tipo de día).
    """
    clave, nombre = clave_y_nombre(fecha, temporada)
    if clave is None:
        return None
    f = pd.Timestamp(fecha)
    t = tipo_dia(f.dayofweek)
    c = historico(E, clave, temporada, hasta_temporada)
    mismos = c[c["tipo"] == t]
    usados = mismos if len(mismos) >= MINIMO_ANIOS else c
    if usados.empty:
        return {"clave": clave, "nombre": nombre, "metodo": "ratio", "m_ll": 1.0, "m_aht": 1.0, "m_tmo": 1.0, "anios": [], "ratios": [], "confianza": "sin histórico"}
    if clave in FESTIVOS and t == "entre semana":
        # festivo entre semana: nivel frente a un día entre semana normal, con los años en que también cayó entre semana (si hubiera caído en fin de semana no se vería el efecto del festivo)
        usados = c[c["tipo"] == "entre semana"] if (c["tipo"] == "entre semana").any() else c
        return {"clave": clave, "nombre": nombre, "metodo": "nivel", "m_ll": float(usados["nivel"].median()), "m_aht": float(usados["aht_ratio"].median()),
                "m_tmo": float(usados["tmo_ratio"].median()), "anios": usados["temporada"].tolist(), "ratios": [round(x, 2) for x in usados["nivel"]],
                "dias": [d.strftime("%d/%m/%Y") for d in usados["Fecha"]], "tipos": usados["tipo"].tolist(), "confianza": "alta" if len(usados) >= MINIMO_ANIOS else "baja"}
    if clave in FESTIVOS:
        # festivo que cae en fin de semana: se parece a un fin de semana normal; si hay años en que también cayó en fin de semana, se usan sus razones; si no, ×1
        u = c[c["tipo"] == "fin de semana"]
        if u.empty:
            return {"clave": clave, "nombre": nombre, "metodo": "ratio", "m_ll": 1.0, "m_aht": float(c["aht_ratio"].median()) if len(c) else 1.0,
                    "m_tmo": float(c["tmo_ratio"].median()) if len(c) else 1.0, "anios": [], "ratios": [], "dias": [], "tipos": [], "confianza": "baja (cae en fin de semana; sin histórico igual)"}
        return {"clave": clave, "nombre": nombre, "metodo": "ratio", "m_ll": float(u["ratio"].median()), "m_aht": float(u["aht_ratio"].median()), "m_tmo": float(u["tmo_ratio"].median()),
                "anios": u["temporada"].tolist(), "ratios": [round(x, 2) for x in u["ratio"]], "dias": [d.strftime("%d/%m/%Y") for d in u["Fecha"]], "tipos": u["tipo"].tolist(), "confianza": "baja"}
    return {"clave": clave, "nombre": nombre, "metodo": "ratio", "m_ll": float(usados["ratio"].median()), "m_aht": float(usados["aht_ratio"].median()), "m_tmo": float(usados["tmo_ratio"].median()),
            "anios": usados["temporada"].tolist(), "ratios": [round(x, 2) for x in usados["ratio"]], "dias": [d.strftime("%d/%m/%Y") for d in usados["Fecha"]],
            "tipos": usados["tipo"].tolist(), "confianza": "alta" if len(mismos) >= MINIMO_ANIOS else "baja"}


def forma_intervalos(h, E, fecha, temporada, intervalos, hasta_temporada=None):
    """Factor por intervalo (parte del día en ese tramo en el día especial / en un día normal de su día de la semana), mediana de los años usados. 1 si no hay histórico."""
    clave, _ = clave_y_nombre(fecha, temporada)
    f = pd.Timestamp(fecha)
    t = tipo_dia(f.dayofweek)
    c = historico(E, clave, temporada, hasta_temporada)  # las mismas temporadas que el multiplicador
    mismos = c[c["tipo"] == t]
    usados = mismos if len(mismos) >= MINIMO_ANIOS else c
    factores = []
    for _, u in usados.iterrows():
        y = int(u["temporada"])
        s = h[h["temporada"] == y]
        dia = s.groupby("Fecha")["ll"].sum()
        esp = {x for x in dia.index if clave_y_nombre(x, y)[0] is not None} | {pd.Timestamp(f"{y}-11-01"), pd.Timestamp(f"{y}-11-02")}
        normales = [x for x in dia.index if x.dayofweek == u["dow"] and x not in esp and (pd.Timestamp(f"{y}-10-27") <= x <= pd.Timestamp(f"{y}-11-21") or pd.Timestamp(f"{y}-12-09") <= x <= pd.Timestamp(f"{y}-12-19"))]
        sn = s[s["Fecha"].isin(normales)].groupby("Intervalo")["ll"].sum()
        sn = sn / sn.sum()
        se = s[s["Fecha"] == u["Fecha"]].groupby("Intervalo")["ll"].sum()
        se = se / se.sum()
        fac = (se / sn).reindex(intervalos)
        factores.append(fac)
    if not factores:
        return pd.Series(1.0, index=intervalos)
    fac = pd.concat(factores, axis=1).median(axis=1)
    fac = fac.rolling(3, center=True, min_periods=1).mean().fillna(1.0).clip(0.25, 4.0)  # se suaviza con los tramos vecinos para quitar ruido
    return fac


# ---------------------------------------------------------------- validación con temporadas ya ocurridas
def validar():
    h = cargar()
    E = efectos(h)
    filas = []
    for y in (2023, 2024, 2025):
        for _, r in E[(E["temporada"] == y) & E["clave"].notna()].iterrows():
            m = multiplicador(E, r["Fecha"], y, hasta_temporada=y)
            if m is None or (not m["anios"] and m["m_ll"] == 1.0 and r["clave"] not in FESTIVOS):
                continue
            previos = E[(E["clave"] == r["clave"]) & (E["temporada"] < y)]
            # todo se mide en llamadas del día frente al nivel real de esa temporada, para que solo cuente el multiplicador
            real = r["ll"]
            pred_regla = (m["m_ll"] * r["base_lab"]) if m["metodo"] == "nivel" else (m["m_ll"] * r["base"])
            filas.append({"temporada": y, "clave": r["clave"], "nombre": r["nombre"], "fecha": r["Fecha"], "metodo": m["metodo"], "confianza": m["confianza"], "real": real,
                          "regla propuesta": pred_regla, "histórico, mismo día de la semana (sin la regla del festivo)": float(previos[previos["tipo"] == r["tipo"]]["ratio"].median() if (previos["tipo"] == r["tipo"]).sum() >= 2 else previos["ratio"].median()) * r["base"],
                          "histórico, nivel frente a un día entre semana": float(previos["nivel"].median()) * r["base_lab"], "día normal": r["base"]})
    V = pd.DataFrame(filas)
    for c in ("regla propuesta", "histórico, mismo día de la semana (sin la regla del festivo)", "histórico, nivel frente a un día entre semana", "día normal"):
        V["err " + c] = (V[c] - V["real"]).abs() / V["real"]
    return E, V


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--validar", action="store_true")
    a = ap.parse_args()
    if a.validar:
        E, V = validar()
        pd.set_option("display.width", 250); pd.set_option("display.max_rows", 300)
        cols = [c for c in V.columns if c.startswith("err ")]
        print(f"Días especiales comprobados: {len(V)} (temporadas 2023, 2024 y 2025; el histórico es solo de años anteriores)")
        print((100 * V[cols].mean()).round(1).rename(lambda s: s.replace("err ", "")).to_string())
        clave = V["clave"].isin(["12-24", "12-25", "12-31", "01-01", "01-06", "12-08", "BF+0", "BF+3"])
        print("\nSolo los días con más efecto (24, 25, 31/12, 1 y 6/1, 8/12 y Black Friday):")
        print((100 * V[clave][cols].mean()).round(1).rename(lambda s: s.replace("err ", "")).to_string())
        print("\nPor día (error % del multiplicador):")
        print((100 * V.groupby("clave")[cols].mean()).round(0).to_string())
        V.to_excel(CARPETA / "dias_especiales_validacion.xlsx", index=False)
    else:
        h = descargar()
        print(h.groupby("temporada")["Fecha"].agg(["min", "max", "nunique"]))
