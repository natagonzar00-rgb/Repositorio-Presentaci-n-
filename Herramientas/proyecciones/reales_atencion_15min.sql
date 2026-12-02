-- Proyecciones: los reales de Atención por día, intervalo de 15 minutos y Motivo 2, la base del modelo.
-- Desde el 04/11/2026 la fuente es mm-datamart-kd.ATC.genesys_cloud_agent_kpi (antes, CALLS_CHATS.ALL_LLAMADAS_EJECUTIVO_BRUTOS_RELLAMADA).
-- Comprobado en octubre tramo a tramo (conversation_id + agent_step_order): las mismas llamadas, el mismo AHT y la misma hora.
-- Lo que cambia de una a otra:
--   - no trae la columna AHT ni la del TMO: se calculan con sus componentes (definición decidida el 30/11/2026):
--       TMO = timbre + espera + conversación + postllamada;  AHT = espera + conversación + postllamada (sin timbre);
--   - start_time va en UTC (la vieja tenía start_time_m en hora de España): se pasa a Europe/Madrid. day es la fecha UTC del inicio,
--     así que la Fecha se saca de la hora de España, igual que el Intervalo (si no, lo de las 00:00-02:00 caía en el día anterior);
--   - la marca es agent_brand (la vieja, agent_brand_norm), con los mismos valores;
--   - no trae el Motivo 2 de DataOrb: se toma de Insights-YGMM por el id externo (conversation_id + '_' + agent_step_order).
--     En octubre daba lo mismo que la tabla vieja en todos los tramos con motivo.
WITH reales AS (
  SELECT
    DATE(start_time, 'Europe/Madrid') AS dia_es,
    DATETIME(start_time, 'Europe/Madrid') AS hora_es,
    CONCAT(conversation_id, '_', CAST(agent_step_order AS STRING)) AS externo,
    COALESCE(hold_time, 0) + COALESCE(talk_time, 0) + COALESCE(after_call_time, 0) AS aht,
    COALESCE(ringing_time, 0) + COALESCE(hold_time, 0) + COALESCE(talk_time, 0) + COALESCE(after_call_time, 0) AS tmo,
    transfer_kpi
  FROM (
  -- Duplicados: se quitan las filas iguales en las 140 columnas (DISTINCT * compara todas y trata los nulos como iguales).
  SELECT DISTINCT *
  FROM `mm-datamart-kd.ATC.genesys_cloud_agent_kpi`
  WHERE direction = 'INBOUND'
    AND attended_call_kpi = 1
    AND agent_brand IN ('YOIGO', 'MASMOVIL')
    AND agent_queue_name IN (
      'Q_VZ_MASMOVIL_JAZZBOG_RES_ATENFIDE_COMERCIAL_COMERCIAL', 'Q_VZ_MASMOVIL_JAZZBOG_RES_ATENFIDE_FIDELIZACION_FIDELIZACION',
      'Q_VZ_MASMOVIL_JAZZBOG_RES_ATENFIDE_GENERAL_GENERAL', 'Q_VZ_MASMOVIL_JAZZBOG_RES_ATENFIDE_GENERAL_GENERALSH',
      'Q_VZ_YOIGO_JAZZBOG_RES_ATENFIDE_COMERCIAL_COMERCIAL', 'Q_VZ_YOIGO_JAZZBOG_RES_ATENFIDE_FIDELIZACION_FIDELIZACION',
      'Q_VZ_YOIGO_JAZZBOG_RES_ATENFIDE_GENERAL_GENERAL', 'Q_VZ_YOIGO_JAZZBOG_RES_ATENFIDE_GENERAL_GENERALSH')
    -- day (fecha UTC) con un día de margen, para que BigQuery solo lea esas particiones; el corte real va por el día de España
    AND day >= DATE '2025-12-31'
    AND day <= DATE_SUB(CURRENT_DATE('Europe/Madrid'), INTERVAL 1 DAY)
    AND DATE(start_time, 'Europe/Madrid') BETWEEN DATE '2026-01-01' AND DATE_SUB(CURRENT_DATE('Europe/Madrid'), INTERVAL 1 DAY)
  )
),
motivos AS (
  SELECT externalConversationId AS externo, ANY_VALUE(Zoom_Motivo_2) AS motivo_2
  FROM `mo-vendor-management-reporting.JZZBOGOTA.Insights-YGMM`
  WHERE DATE(Fecha_Tiempo) >= DATE '2025-12-31'
  GROUP BY 1
)
SELECT
  r.dia_es AS Fecha,
  FORMAT_TIME('%H:%M', TIME(EXTRACT(HOUR FROM r.hora_es), DIV(EXTRACT(MINUTE FROM r.hora_es), 15) * 15, 0)) AS Intervalo,
  COALESCE(m.motivo_2, '(sin tipología)') AS Motivo_2,
  COUNT(*) AS Llamadas,
  SUM(r.aht) AS Suma_AHT,
  SUM(r.tmo) AS Suma_TMO,
  SUM(r.transfer_kpi) AS Transferencias
FROM reales r
LEFT JOIN motivos m USING (externo)
GROUP BY 1, 2, 3
