"""Conteos de la base restringidos a lo que se analiza: llamadas INBOUND del 01/01 al 30/11/2026 (fecha de España).

Solo lectura (SELECT) por el DSN BQCOL. Salida: resultados/eda/conteos_inbound_2026.json
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from eda import TABLA, conectar, consulta  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
SALIDA = RAIZ / "resultados" / "eda" / "conteos_inbound_2026.json"
DESDE, HASTA = "2026-01-01", "2026-11-30"
PERIODO = (f"day BETWEEN DATE_SUB(DATE '{DESDE}', INTERVAL 1 DAY) AND DATE_ADD(DATE '{HASTA}', INTERVAL 1 DAY) "
           f"AND DATE(start_time, 'Europe/Madrid') BETWEEN DATE '{DESDE}' AND DATE '{HASTA}'")
COLAS = ", ".join(f"'Q_VZ_{m}_JAZZBOG_RES_ATENFIDE_{c}'" for m in ["MASMOVIL", "YOIGO"]
                  for c in ["COMERCIAL_COMERCIAL", "FIDELIZACION_FIDELIZACION", "GENERAL_GENERAL", "GENERAL_GENERALSH"])
UNIVERSO = f"direction = 'INBOUND' AND attended_call_kpi = 1 AND agent_brand IN ('YOIGO', 'MASMOVIL') AND agent_queue_name IN ({COLAS})"


def main():
    con = conectar()
    out = {"desde": DESDE, "hasta": HASTA}
    k = consulta(con, f"""
        SELECT COUNT(*) AS filas, COUNT(DISTINCT DATE(start_time, 'Europe/Madrid')) AS dias,
               COUNT(DISTINCT conversation_id) AS conversaciones,
               COUNTIF(channel = 'voice') AS voz, COUNTIF(channel = 'email') AS correo, COUNTIF(channel = 'callback') AS callback,
               COUNTIF(attended_call_kpi = 1) AS atendidas, COUNTIF(abandoned_call_kpi = 1) AS abandonadas,
               COUNTIF(service_level_kpi_20 = 1) AS nivel_servicio_20, COUNTIF(service_level_kpi_180 = 1) AS nivel_servicio_180,
               COUNTIF(survey_requested) AS encuesta_pedida, COUNTIF(answer_1 IS NOT NULL) AS encuesta_respondida,
               COUNTIF(redial_attended_department_24h_kpi = 1) AS rellamada_dpto_24h,
               COUNTIF(transfer_kpi = 1) AS transferidas, COUNTIF(overflow_kpi = 1) AS desbordadas
        FROM {TABLA} WHERE direction = 'INBOUND' AND {PERIODO}""", "inbound").iloc[0]
    out["inbound"] = {c: int(k[c]) for c in k.index}
    c = consulta(con, f"SELECT channel, COUNT(*) AS n FROM {TABLA} WHERE direction = 'INBOUND' AND {PERIODO} GROUP BY 1 ORDER BY 2 DESC", "canales")
    out["canales"] = {str(a): int(b) for a, b in zip(c["channel"], c["n"])}
    u = consulta(con, f"""
        SELECT (SELECT COUNT(*) FROM {TABLA} WHERE {UNIVERSO} AND {PERIODO}) AS universo,
               (SELECT COUNT(*) FROM (SELECT DISTINCT * FROM {TABLA} WHERE {UNIVERSO} AND {PERIODO})) AS sin_duplicados""",
                 "universo").iloc[0]
    out["universo"] = int(u["universo"])
    out["sin_duplicados"] = int(u["sin_duplicados"])
    t = consulta(con, f"""
        SELECT {", ".join(f"AVG(COALESCE({x}, 0)) AS {x}_media, APPROX_QUANTILES(COALESCE({x}, 0), 100)[OFFSET(50)] AS {x}_mediana, "
                          f"APPROX_QUANTILES(COALESCE({x}, 0), 100)[OFFSET(99)] AS {x}_p99"
                          for x in ["ringing_time", "hold_time", "talk_time", "after_call_time"])},
               AVG(COALESCE(hold_time,0)+COALESCE(talk_time,0)+COALESCE(after_call_time,0)) AS aht_media,
               APPROX_QUANTILES(COALESCE(hold_time,0)+COALESCE(talk_time,0)+COALESCE(after_call_time,0), 100)[OFFSET(50)] AS aht_mediana,
               APPROX_QUANTILES(COALESCE(hold_time,0)+COALESCE(talk_time,0)+COALESCE(after_call_time,0), 100)[OFFSET(99)] AS aht_p99
        FROM (SELECT DISTINCT * FROM {TABLA} WHERE {UNIVERSO} AND {PERIODO})""", "tiempos").iloc[0]
    out["tiempos"] = {c: float(t[c]) for c in t.index}
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
