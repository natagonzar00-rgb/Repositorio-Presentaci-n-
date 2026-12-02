-- Evidencia de llamadas por día e intervalo de 15 minutos, para decidir qué hacer con los huecos del volumen.
-- Un hueco es un intervalo sin ninguna entrante atendida en el universo de la proyección. Si en ese mismo día e intervalo las
-- mismas 8 colas de Atención tienen otras filas que indican que SÍ hubo llamadas (abandonadas entrantes), el hueco se imputa con el
-- promedio de las semanas anteriores; si no hay ninguna, no hubo llamadas y el valor es 0 (ver limpieza.imputar_huecos_llamadas).
-- Se mira solo la actividad de las mismas colas: las demás colas de la tabla trabajan casi siempre, incluso en festivos, y no
-- sirven de evidencia.
-- La Fecha es el día de España (como en reales_atencion_15min.sql): day es la fecha UTC del inicio.
SELECT
  DATE(start_time, 'Europe/Madrid') AS Fecha,
  FORMAT_TIME('%H:%M', TIME(EXTRACT(HOUR FROM DATETIME(start_time, 'Europe/Madrid')),
                            DIV(EXTRACT(MINUTE FROM DATETIME(start_time, 'Europe/Madrid')), 15) * 15, 0)) AS Intervalo,
  COUNT(*) AS Evidencia
FROM `mm-datamart-kd.ATC.genesys_cloud_agent_kpi`
WHERE direction = 'INBOUND'
  AND abandoned_call_kpi = 1
  AND agent_brand IN ('YOIGO', 'MASMOVIL')
  AND agent_queue_name IN (
    'Q_VZ_MASMOVIL_JAZZBOG_RES_ATENFIDE_COMERCIAL_COMERCIAL', 'Q_VZ_MASMOVIL_JAZZBOG_RES_ATENFIDE_FIDELIZACION_FIDELIZACION',
    'Q_VZ_MASMOVIL_JAZZBOG_RES_ATENFIDE_GENERAL_GENERAL', 'Q_VZ_MASMOVIL_JAZZBOG_RES_ATENFIDE_GENERAL_GENERALSH',
    'Q_VZ_YOIGO_JAZZBOG_RES_ATENFIDE_COMERCIAL_COMERCIAL', 'Q_VZ_YOIGO_JAZZBOG_RES_ATENFIDE_FIDELIZACION_FIDELIZACION',
    'Q_VZ_YOIGO_JAZZBOG_RES_ATENFIDE_GENERAL_GENERAL', 'Q_VZ_YOIGO_JAZZBOG_RES_ATENFIDE_GENERAL_GENERALSH')
  AND day >= DATE '2025-12-31'  -- un día de margen (day es UTC); el corte real va por el día de España
  AND day <= DATE_SUB(CURRENT_DATE('Europe/Madrid'), INTERVAL 1 DAY)
  AND DATE(start_time, 'Europe/Madrid') BETWEEN DATE '2026-01-01' AND DATE_SUB(CURRENT_DATE('Europe/Madrid'), INTERVAL 1 DAY)
GROUP BY 1, 2
