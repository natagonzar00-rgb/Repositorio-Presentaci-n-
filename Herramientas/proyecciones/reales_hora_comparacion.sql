-- Reales por día y hora (hora de España) de las 8 colas de Atención (Yoigo y MásMóvil, entrantes atendidas), para comparar con las proyecciones.
-- Ojo con los días recientes: la rellamada a 24 h solo está madura si ya pasó 1 día y la de 72 h, 3 días; el último día puede estar incompleto.
WITH base AS (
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
    -- day es la fecha UTC del inicio: se filtra con un día de margen (para leer solo esas particiones) y el corte real va por el día de España.
    -- Para ver otro periodo, cambia las dos fechas: la de day (un día antes) y la del día de España.
    AND day >= DATE '2026-11-03'
    AND day <= DATE_SUB(CURRENT_DATE('Europe/Madrid'), INTERVAL 1 DAY)
    AND DATE(start_time, 'Europe/Madrid') BETWEEN DATE '2026-11-04'                    -- primer día a ver
                                             AND DATE_SUB(CURRENT_DATE('Europe/Madrid'), INTERVAL 1 DAY)
)
SELECT
  DATE(start_time, 'Europe/Madrid') AS Fecha,
  FORMAT_DATE('%A', DATE(start_time, 'Europe/Madrid')) AS Dia_semana,
  EXTRACT(HOUR FROM DATETIME(start_time, 'Europe/Madrid')) AS Hora,
  COUNT(*) AS Llamadas,
  -- AHT = espera + conversación + postllamada (sin timbre); TMO = timbre + espera + conversación + postllamada (segundos, media por llamada)
  ROUND(AVG(COALESCE(hold_time, 0) + COALESCE(talk_time, 0) + COALESCE(after_call_time, 0)), 2) AS AHT,
  ROUND(AVG(COALESCE(ringing_time, 0) + COALESCE(hold_time, 0) + COALESCE(talk_time, 0) + COALESCE(after_call_time, 0)), 2) AS TMO,
  SUM(COALESCE(redial_attended_service_24h_kpi, 0)) AS Rell_24h,
  ROUND(SAFE_DIVIDE(SUM(COALESCE(redial_attended_service_24h_kpi, 0)), COUNT(*)), 4) AS Tasa_rell_24h,
  COUNTIF(redial_customer_operations_72h_kpi_eval IS NOT NULL) AS Evaluadas_72h,
  SUM(COALESCE(redial_customer_operations_72h_kpi_eval, 0)) AS Rell_72h,
  ROUND(SAFE_DIVIDE(SUM(COALESCE(redial_customer_operations_72h_kpi_eval, 0)),
                    COUNTIF(redial_customer_operations_72h_kpi_eval IS NOT NULL)), 4) AS Tasa_rell_72h,
  COUNTIF(answer_2 IN (1, 2)) AS Respuestas,
  COUNTIF(answer_2 = 2) AS No_solucion,
  ROUND(SAFE_DIVIDE(COUNTIF(answer_2 = 2), COUNTIF(answer_2 IN (1, 2))), 4) AS Tasa_no_solucion
FROM base
GROUP BY Fecha, Dia_semana, Hora
ORDER BY Fecha, Hora
