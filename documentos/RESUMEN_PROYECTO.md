# Resumen de todo lo hecho hasta ahora

Documento de referencia, al 04/11/2026. Recoge, en orden, lo que se ha construido, lo que se ha descubierto en los datos, las decisiones tomadas y lo que queda abierto. Los números salen de las ejecuciones hechas durante el trabajo; donde un dato no se pudo comprobar, se dice.

## 1. Objetivo

Analizar la base de BigQuery de llamadas de Atención y preparar la proyección de AHT, TMO y llamadas. El trabajo ha pasado por cuatro etapas:

1. Un análisis exploratorio (EDA) inicial de una consulta de averías.
2. Una aplicación web ASP.NET MVC que analiza cualquier consulta y descarga el informe en Word.
3. El paquete de proyecciones de SOLARIS, ejecutado y estudiado en Python.
4. La puesta a punto de la **nueva base origen** `mm-datamart-kd.ATC.genesys_cloud_agent_kpi`: EDA, duplicados, atípicos, nulos y limpieza.

## 2. Cronología

### 2.1 Notebook de averías (Python)
- Se creó `EDA_Averias.ipynb` con la consulta de averías del usuario (Genesys + Schaman + nómina): gráficas, duplicados y nulos.
- Problemas resueltos: faltaba `matplotlib`; `pyodbc` no se instala en Python 3.15 (se usó `pypyodbc`); un error 403 de permisos en `mm-operaciones-bigquery`, que se esquivó pasando a la conexión ODBC del DSN `BQCOL`.
- **Ese notebook ya no está en `C:\Prediccion`**: la carpeta se reemplazó al copiar el paquete de proyecciones.

### 2.2 Aplicación ASP.NET MVC `AnalisisExploratorio` (`C:\Proyecto\AnalisisExploratorio`)
Se pidió "todo en C#, vistas con Razor, nada de Python, una carpeta de servicios con todas las conexiones". Resultado:
- **Servicios:** `ServicioSqlServer` (Microsoft.Data.SqlClient), `ServicioBigQuery` (ODBC, DSN `BQCOL`), `CargadorTabla`, `ServicioAnalisis` (trabajos en segundo plano con reintentos), `MotorExploratorio` (nulos, duplicados, atípicos, correlaciones, serie temporal, hallazgos automáticos), `GraficasPng` y `ExportadorWord` (OpenXml).
- **Seguridad:** el validador de consultas solo admite `SELECT`/`WITH` o el nombre de una tabla.
- **Web:** estilo SOLARIS · GAIA (claro/oscuro, móvil), en el puerto propio 5300 (los 5198, 5199 y 5290 no se tocan).
- **Informe en Word** con portada, resumen, nulos, duplicados, numéricas, texto, tiempo y correlaciones. Verificado con 28 páginas sobre 140 columnas reales.
- **Fallos corregidos:** acceso denegado al `.exe` (se arranca con `dotnet ...dll`); un error de Razor; el eje invertido de una gráfica; y el botón "Descargar en Word", que enlazaba con el id del informe en vez del del análisis y devolvía al inicio (ahora `ServicioAnalisis.Obtener` acepta los dos).
- **Pendiente de permisos:** la consulta de averías falla con "Access Denied" sobre `mm-operaciones-bigquery:FRONT.MC - SCHAMAN KPI`. La cuenta con que está autorizado el DSN no tiene acceso; hay que reautorizarlo con la cuenta de Edge que sí lo tiene.
- **Exponer la app en la IP de red** (10.148.216.222) no se hizo: el sistema de permisos bloqueó abrir el servicio a la red. Queda como acción manual.

### 2.3 Análisis de `genesys_cloud_agent_kpi` con la web
- Primera corrida: 300.000 filas (tope por defecto). Segunda: 1.000.000 (el máximo de la app); ambas "cortadas", la tabla es mayor.
- Con 1M filas: 107 de 140 columnas con nulos, 48,64 % de celdas nulas, 2.806 filas repetidas sobrantes, 75 hallazgos (35 de atención). Informe Word guardado en `C:\Proyecto\AnalisisExploratorio\Informes\`.

### 2.4 Preguntas de método
- **¿Cuántos meses de histórico para una predicción a corto plazo?** Entre 12 y 24; 24 es lo más seguro si no cambió la operación. Se entregó una consulta con los últimos dos años (la columna de fecha es `day`).
- **Clases en Python, imputación, duplicados:** respuestas conceptuales y aplicadas a los datos reales.

### 2.5 Paquete `SOLARIS-proyecciones-atencion` (02/11 y 04/11)
Se explicó archivo por archivo. Es un sistema que proyecta llamadas, AHT, TMO y tipologías por intervalo de 15 minutos y por día:
- **Python:** `proyectar_atencion.py` (backtest de 3 modelos, elige el mejor por error de intervalo, proyecta 14 días, escribe el Excel).
- **SQL:** `reales_atencion_15min.sql`.
- **Web .NET:** lector de `.xlsx` sin paquetes, servicio, controlador, vistas y CSS.
- **Conexión:** DSN `BQCOL` (`.reg` sin token) y `CONEXIONES.md`.
- La versión del 04/11 cambió la fuente a `mm-datamart-kd.ATC.genesys_cloud_agent_kpi` y toma el Motivo 2 de `Insights-YGMM`.

### 2.6 Puesta en marcha en `C:\Prediccion`
- `pip` no estaba en el PATH: se usa `python -m pip`. Para el ODBC en Python 3.15 se usa `pypyodbc`.
- La proyección corre con `--sin-consulta` (CSV del paquete). Resultado de la corrida del 04/11: Ridge para AHT y TMO, gradient boosting para llamadas en la primera versión del paquete; en la nueva, Ridge para los tres.
- **`codigo/main.py`**: punto de entrada único. Comprueba librerías, sustituye `pyodbc` por `pypyodbc` al arrancar (sin tocar los scripts del paquete), proyecta, enseña el resumen y puede lanzar el EDA.
- **Constantes del modelo** explicadas (backtest de 4 semanas, media vida de 56 días, 16 semanas de tipologías, 12 tipologías, mínimo de 20 llamadas por intervalo).
- **Prueba de `MEDIA_VIDA_DIAS`** con tres ventanas de 4 semanas: el 56 actual es razonable; ningún valor mejora de forma clara (ver sección 4.4).

### 2.7 EDA de la base origen
- Primero sobre la tabla anterior `CALLS_CHATS.ALL_LLAMADAS_EJECUTIVO_BRUTOS_RELLAMADA` (12,6 M de filas).
- Después reescrito para **`mm-datamart-kd.ATC.genesys_cloud_agent_kpi`**: la tabla trae canal, abandono, niveles de servicio, encuestas, desbordes y rellamadas, y no trae ni AHT ni tipología.

### 2.8 Duplicados, atípicos, nulos y limpieza
- `codigo/atipicos_duplicados.py`: percentiles, conteos, tramos extremos, días atípicos y duplicados con las 140 columnas.
- `codigo/limpieza.py`: duplicados exactos y por tramo; nulos por variable (ver sección 5).
- Consulta de BigQuery para ver los duplicados.

## 3. Archivos del proyecto (`C:\Prediccion`)

| Archivo | Para qué |
|---|---|
| `codigo/main.py` | Punto de entrada. `python codigo/main.py [--bigquery] [--eda] [--solo-eda] [--dias N] [--solo-resumen] [--abrir]` |
| `codigo/eda.py` | EDA de `genesys_cloud_agent_kpi` (BigQuery para conteos y nulos; muestra por conversación para distribuciones). Salida en `resultados/eda/` |
| `codigo/atipicos_duplicados.py` | Atípicos y duplicados. Salida en `resultados/atipicos/` |
| `codigo/limpieza.py` | Duplicados y nulos: funciones para pandas, SQL limpio e informe |
| `codigo/tendencia.py` | Tendencia (STL) y efecto semanal de llamadas y AHT, cambio de nivel, festivos, sobredispersión y comprobación del cambio de hora. Salida en `resultados/tendencia/`; también la llama `codigo/eda.py` (sección 10) |
| `codigo/informe_word.py` | Genera el informe en Word (`informe/Informe_EDA_genesys_cloud_agent_kpi.docx`); `--sin-consulta` reutiliza los datos guardados |
| `codigo/informe_graficas.py` | Consulta BigQuery, lee la muestra y el Excel y dibuja las 13 gráficas del informe (`informe/graficas/`) |
| `Herramientas/proyecciones/proyectar_atencion.py` | Modelos, backtest y Excel de proyección (del paquete) |
| `Herramientas/proyecciones/reales_atencion_15min.sql` | Consulta de los reales (del paquete) |
| `App_Data/proyecciones/` | CSV de reales y Excel de proyección |
| `web/` | Piezas .NET de la web SOLARIS (necesitan el proyecto completo para correr) |
| `conexiones/` | DSN `BQCOL` sin token y guía |
| `RESUMEN_PROYECTO.md` | Este documento |

## 4. Resultados

### 4.1 La tabla `genesys_cloud_agent_kpi` (desde 01/01/2026)

| Aspecto | Valor |
|---|---|
| Filas / columnas | 16.950.053 / 140 (datos del 01/01 al 04/11, sin días vacíos) |
| Entrantes / salientes | 78,7 % / 21,3 % |
| Canal | Voz 99,1 %; correo 0,8 %; callback 0,08 % |
| Marcas del agente | Yoigo 41,8 %; MásMóvil 35,8 %; Pepephone 9,9 % |
| Tramos abandonados | 15,7 % (la tabla anterior solo tenía atendidas) |
| Nulos | 47,3 % de las celdas; 2 columnas vacías; 69 con más de la mitad de nulos |
| Nivel de servicio 20 s / 30 s / 180 s | 42,2 % / 43,7 % / 57,2 % de los tramos |
| Encuesta | Pedida en el 39,4 % de los tramos; respondida (respuesta 1) en el 1,1 % |
| Rellamada a 24 h (departamento) | 11,0 % de los tramos |

Comportamiento (muestra de 1 de cada 28 conversaciones):
- **Semana:** el lunes es el día más cargado (unas 48.000 atendidas) y el domingo el más flojo (unas 10.800). El abandono baja del 21 % del lunes al 13 % del sábado.
- **Hora:** pico de las 10 a las 13 h. El abandono supera el 24 % entre las 18 y las 20 h.
- **Servicios con más abandono:** `CVM / RETEN` 47,5 %; `ATENFIDE / GENERAL` 18,7 %.
- **Hora del tramo:** `day` se saca de la fecha UTC del inicio; 791 tramos (0,13 %) cambian de día al pasar a hora de España. Las horas del informe ya están convertidas.

### 4.2 Duplicados

| | Tabla completa desde 2026 | Universo de la proyección |
|---|---|---|
| Filas repetidas sobrantes por tramo | 235.251 (1,39 %) | 3.584 (0,29 %) |
| Grupos idénticos en tramo, segmento, inicio, fin y conversación | 217.287 (el mayor, 52 repeticiones) | 3.584 pares |

En el **universo de la proyección** (entrantes atendidas de las 8 colas de Atención, Yoigo y MásMóvil):
- Los duplicados están en **dos días completos**: el 28/06 y el 04/07. En esos días cada tramo aparece dos veces. Sin ellos, el 28/06 queda en 1.335 llamadas y el 04/07 en 2.249 (1,1 y 1,2 veces lo habitual, no 2,2 y 2,4).
- De los 3.584 pares, **379 son idénticos en las 140 columnas** y **3.205 difieren solo en las columnas de rellamada a 72 h**. En cada par, una fila trae `redial_customer_operations_72h_kpi_eval` vacío y la otra con valor; nunca dos con valor.
- Criterio propuesto (a confirmar): quedarse con la fila con ese campo informado.
- En la tabla anterior (`ALL_LLAMADAS_EJECUTIVO_BRUTOS_RELLAMADA`) solo había 360 filas repetidas por clave.

### 4.3 Valores atípicos (universo de la proyección)
- AHT: mediana 567 s, media 701 s, p99 2.691 s, máximo 8.835 s (2,5 h). Solo **10 tramos pasan de 2 horas**.
- Excluir los de más de 2 horas cambia el AHT medio un −0,01 %; recortar en el p99, un −0,86 %.
- Los tramos de hasta 254 horas de postllamada que aparecen en el EDA de la tabla completa **no están en este universo**.
- 34 de 308 días caen fuera de ±15 % de lo habitual para su día de la semana: casi todos festivos, cargas a medias o los dos días duplicados.

### 4.4 Proyección y ajuste
- Backtest de las últimas 4 semanas: error por intervalo del 15 % en llamadas y del 8,5 % en AHT y TMO.
- Prueba de la media vida (promedio de 3 ventanas, error por intervalo):

| Media vida (días) | 14 | 28 | 56 (actual) | 90 | 180 | sin olvido |
|---|---|---|---|---|---|---|
| AHT, regresión lineal | 10,01 | 9,61 | 9,49 | 9,46 | 9,46 | 9,48 |
| Llamadas, gradient boosting | 15,84 | 14,85 | 14,73 | 14,80 | 14,67 | 14,42 |

Conclusión: el 56 se mantiene; las diferencias son menores que la incertidumbre de medir con unos 10 meses y 3 ventanas.

## 5. Reglas de tratamiento de nulos (las del usuario)

| Variable | Regla |
|---|---|
| AHT y TMO | Si no hay dato, se suman sus columnas componentes (cada una con `COALESCE(…, 0)`) |
| Si tampoco hay datos en las componentes | Se imputa con el promedio de los 28 días anteriores de la misma cola (si la cola no tiene datos, el promedio de todas) |
| Rellamada (`redial_attended_*_kpi`) | Si hubo llamada (`attended_call_kpi = 1`) y el KPI es nulo, se pone 0. Las columnas `*_next_conversation_id` y `*_next_start_time` no se tocan |
| Rellamada a 72 h evaluada (`redial_customer_operations_72h_kpi_eval`) | Decidido el 30/11/2026: el nulo es «no evaluada» y se deja nulo; la llamada queda fuera de la tasa de 72 h, como en los modelos. Antes se ponía a 0 |

- **Orden:** duplicados, luego tiempos, luego rellamada (si se rellenara antes, las dos copias de un par serían iguales y no se podría elegir la evaluada).
- **Efecto hoy en el universo:** no hay ni un tramo sin componentes de tiempo, así que las dos primeras reglas no se disparan. De las 21 columnas de rellamada, solo `redial_customer_operations_72h_kpi_eval` tiene nulos: 152.444 (12 %), repartidos entre todos los meses y colas y sin conversación siguiente asociada. Con la regla de entonces pasaban a 0 y bajaban la tasa global de rellamada a 72 h (entre los que tienen dato es del 22 %); desde el 30/11/2026 se dejan nulos (no evaluadas) y quedan fuera de la tasa.
- **Duplicados exactos:** quita 379 filas; quedan 3.205 repetidas por tramo (se quitan con `--por-clave`).

## 6. Cómo ejecutar (desde `C:\Prediccion`)

```bash
python codigo/main.py                      # proyecta con el CSV del paquete
python codigo/main.py --bigquery           # descarga reales nuevos y proyecta
python codigo/main.py --eda                # proyecta y hace el EDA
python codigo/main.py --solo-eda           # solo el EDA
python codigo/atipicos_duplicados.py       # atípicos y duplicados
python codigo/limpieza.py --por-clave      # informe de la limpieza (una fila por tramo)
python codigo/informe_word.py              # regenera el informe en Word
```

## 7. Decisiones abiertas y pendientes

1. **Decidido (30/11/2026): qué columnas suman AHT y TMO.** TMO = timbre + espera + conversación + postllamada; AHT = espera + conversación + postllamada, sin timbre (al revés que la definición anterior del paquete). Lo usan las consultas (`reales_atencion_15min.sql` y las de comparación) y `codigo/limpieza.py` (`COMPONENTES`, que además tenía las claves en mayúscula y fallaba con `KeyError`). Las cifras de este documento anteriores a esa fecha usan la definición anterior (diferencia de ~1 s, el timbre).
2. **Conectar la limpieza a la consulta de la proyección** (`reales_atencion_15min.sql`) y con qué criterio: solo duplicados exactos (379 filas) o una fila por tramo (3.584).
3. **Decidido (06/11/2026):** los duplicados que solo difieren en la rellamada se conservan todos, porque indican algo distinto; no se quita ninguna.
4. **Decidido (30/11/2026): definición del TMO**, con timbre (ver el punto 1).
5. **Subir la proyección a una tabla de BigQuery** y **programar el script cada día** (pendientes del paquete original).
6. **Reautorizar el DSN `BQCOL`** con la cuenta de Edge para poder analizar la consulta de averías (Schaman).
7. **Hecho (30/11/2026): zona horaria de `day`.** Usa la fecha UTC del inicio; las consultas que van por día e intervalo (proyección, evidencia, comparación, `kpis_calidad.py` y `dias_especiales.py`) toman ahora la fecha de `start_time` en hora de España. Las series diarias por cola de `rellamada.py` y `nosolucion.py` siguen con `day`.
8. Medición de duplicados columna a columna sobre **toda la tabla**: BigQuery agotó el tiempo de espera; solo está medido en el universo de la proyección.

## 8. Advertencias

- **La carpeta `C:\Prediccion` se reemplazó** al copiar el paquete del 04/11: se perdieron entonces `codigo/eda.py` (se recreó), `resultados/eda/` y el notebook de averías. Conviene guardar esos archivos antes de volver a copiar el paquete encima.
- El driver ODBC de BigQuery falla a menudo en el primer intento; los scripts reintentan 3 veces. No se deben lanzar dos consultas ODBC a la vez en el mismo proceso.
- Los percentiles de los informes son aproximados (`APPROX_QUANTILES`); los conteos son exactos.

## 9. Segunda fase (05/11/2026): rellamada, Insights, XGBoost/red neuronal y estadística

Detalle completo, con tablas, intervalos de confianza y gráficas, en `informe/Informe_proyecto_prediccion_atencion.docx` (17 páginas). Uso de cada script en `LEEME.md`.

| Archivo | Qué hace |
|---|---|
| `codigo/rellamada.py` | Rellamada a 24 h (`redial_attended_service_24h_kpi`) y 72 h (`redial_customer_operations_72h_kpi_eval`, nulo = no evaluada). Nivel 1: probabilidad por llamada. Nivel 2: tasa por cola y día a 28 días. Cinco modelos: media 4 semanas, logística, gradient boosting, XGBoost, MLP |
| `rellamada.py --insights` | Cruza con `Insights-YGMM` (motivos, resolución, sentimiento) desde el 05/08 |
| `codigo/modelos_atencion.py` | XGBoost y MLP en llamadas, AHT y TMO con el mismo backtest (3 orígenes) |
| `codigo/estadistica.py` | IC 95 % por bootstrap de bloques, pruebas pareadas, Wilcoxon y Holm |
| `requirements.txt`, `LEEME.md` | Dependencias y guía |
| `codigo/informe_proyecto.py` | Informe Word del proyecto completo |

Resultados (04/11/2026):

- **Llamadas, AHT, TMO:** la regresión lineal actual (Ridge; Poisson en llamadas) es la mejor o empata (error por intervalo 15,3 % / 9,4 % / 9,4 %). XGBoost y MLP no mejoran; en AHT y TMO son significativamente peores que la lineal.
- **Rellamada por llamada:** AUC del gradient boosting 0,679 (24 h) y 0,668 (72 h) frente a 0,544 de la media; el historial corto del cliente aporta casi todo. Gradient boosting mejor que XGBoost en 24 h (+0,004, p Holm 0,016), igual en 72 h.
- **Con Insights:** AUC 0,730 y 0,723 (+0,06, significativo). El 10 % de mayor riesgo rellama 29,7 % a 24 h (media 10,5 %). Con `Soluciono = 0` la rellamada casi se duplica (18,0 % frente a 8,9 % a 24 h). Son variables de después de la llamada.
- **Total semanal de rellamada:** error 2 % a 3 %; ningún modelo supera de forma significativa a la media de 4 semanas y por cola y día los árboles son peores. Decisión (06/11/2026): se elige el modelo con menos error en el total semanal (gradient boosting); su ventaja sobre la media de 4 semanas no es significativa.
- **"No solución":** sin definir; candidata `Soluciono = 0` de Insights-YGMM.

### No solución (06/11/2026)

`codigo/nosolucion.py`: `answer_2 = 2` / (`answer_2` = 1 + `answer_2` = 2), entrantes (fórmula del Excel; `answer_2` no viene en salientes). 384.000 respuestas (30,7 % de las llamadas), no solución 19,3 %. Por llamada: AUC 0,646 (media 0,521); XGBoost = gradient boosting; el agente aporta. Con Insights: AUC 0,907 (acuerdo entre medidas, no pronóstico). Tasa por cola y día: modelo de menor error, regresión logística (4,0 % semanal frente a 4,3 % de la media; no significativo); los árboles son significativamente peores. El informe Word incluye el capítulo 8 (`codigo/informe_proyecto.py`; si el anterior está abierto en Word se guarda como `..._con_no_solucion.docx`).

### No solución: serie temporal y agentes (06/11/2026)

`codigo/nosolucion_extra.py`. Serie: suavizado exponencial (vida media 7 d) y nivel local de Kalman no mejoran de forma significativa a la media de 4 semanas (total semanal 5,3 % y 5,5 % frente a 4,3 %). Agentes: la tasa cruda es peor que la de la cola; la suavizada beta-binomial es la mejor (Δ log-verosimilitud −0,0028 [−0,0037; −0,0019]), con cobertura 78 % / 93 % para intervalos nominales del 80 % / 95 % (la binomial con tasa cruda, 69 % / 84 %). Diferencias reales entre agentes: desviación de unos 4 puntos (sobre el 19 %); con unas 350 respuestas, el ruido de la tasa cruda es de unos 2 puntos. Recomendación: en el KPI por agente, mostrar la tasa suavizada con su intervalo.
