# Predicción de Atención: llamadas, AHT, TMO y rellamada

Proyecto de análisis y predicción con los datos de las llamadas de Atención de Yoigo y MásMóvil
(tabla `mm-datamart-kd.ATC.genesys_cloud_agent_kpi` de BigQuery, 8 colas de Atención, desde el 01/01/2026).

Responde a dos preguntas:

1. **¿Cuántas llamadas habrá y cuánto durarán?** Proyección por intervalo de 15 minutos y por día de **llamadas, AHT y TMO**.
2. **¿Quién volverá a llamar?** Predicción de la **rellamada a 24 h y a 72 h**, por llamada (probabilidad) y en total (cuántos volverán).

Para cada indicador se prueban varios modelos con validación en orden temporal y se elige el que mejor ajusta, comparándolo siempre con una
referencia sencilla (la media de las últimas 4 semanas) y con intervalos de confianza y pruebas pareadas.

---

## 1. Puesta en marcha

Requisitos: Python 3.10 o superior (se probó con 3.15 en Windows 11).

```bash
python -m pip install -r requirements.txt
```

**Datos.** Los datos reales no vienen en este paquete (son de clientes y de la empresa). Hay dos formas de trabajar:

- **Con BigQuery:** hace falta el DSN ODBC `BQCOL` (Simba ODBC Driver for Google BigQuery) con permiso `SELECT` sobre la tabla. La configuración
  está en `conexiones/CONEXIONES.md`. El primer intento de conexión suele fallar; los scripts reintentan solos. Nunca se lanzan dos
  consultas a la vez (el driver aborta).
- **Con las cachés:** si ya existen `App_Data/proyecciones/reales_atencion_15min.csv` y `resultados/rellamada/*.pkl`, los scripts los usan y no
  consultan BigQuery.

## 2. Cómo se ejecuta cada parte

Todo desde la carpeta del proyecto.

| Qué | Orden | Qué produce |
|---|---|---|
| Proyección de llamadas, AHT, TMO y tipologías | `python codigo/main.py` (con `--bigquery` para descargar datos nuevos) | `App_Data/proyecciones/proyecciones_atencion.xlsx` |
| **Análisis exploratorio completo, en un solo archivo** | `python codigo/eda.py`, `python codigo/atipicos_duplicados.py`, `python codigo/tendencia.py` y, al final, `python codigo/informe_word.py` | `informe/Informe_EDA_genesys_cloud_agent_kpi.docx` (ver abajo) |
| Limpieza (módulo y consultas SQL limpias) | `python codigo/limpieza.py --help` | consultas y recuentos |
| **Rellamada 24 h y 72 h** (por llamada y total semanal) | `python codigo/rellamada.py` | `resultados/rellamada/rellamada_resultados.xlsx` y gráficas |
| Rellamada con motivo y resolución (Insights-YGMM) | `python codigo/rellamada.py --insights` | `resultados/rellamada/rellamada_insights.xlsx` |
| **No solución** (`answer_2 = 2`): por llamada, por cola y día y con Insights-YGMM | `python codigo/nosolucion.py` (`--sin-insights`, `--recargar`) | `resultados/nosolucion/nosolucion_resultados.xlsx` y gráficas |
| No solución: serie temporal y tasa por agente (modelo jerárquico) | `python codigo/nosolucion_extra.py` | `resultados/nosolucion/nosolucion_extra.xlsx` |
| **XGBoost y red neuronal en llamadas, AHT y TMO** | `python codigo/modelos_atencion.py` | `resultados/modelos_atencion/modelos_atencion.xlsx` |
| **Comparar con los datos reales** (llamadas, AHT, TMO, rellamada y no solución, por día y por intervalo) | `python codigo/comparar_reales.py` (`--sin-consulta` usa los reales ya guardados) | `resultados/comparacion/comparacion_proyeccion_vs_real.xlsx` |
| **Visual real / proyección inicial / vigente** (HTML por día e intervalo) | `python codigo/visual_comparacion.py` | `resultados/comparacion/visual_comparacion.html` |
| **Prueba con un mes completo** (entrena hasta el día anterior, proyecta el mes y compara con lo real) | `python codigo/backtest_mes.py [--mes 2026-10]` | `resultados/comparacion/backtest_2026-10.xlsx` y `visual_backtest_2026-10.html` |
| **Festivos y elección del modelo** (prueba con 35 orígenes semanales) | `python codigo/probar_festivos.py` y `python codigo/analizar_festivos.py` (reglas: `evaluar_reglas_modelo.py` y `analizar_reglas_modelo.py`) | `resultados/comparacion/festivos_errores.pkl`, `reglas_resultado.xlsx` |
| **Rellamada y no solución por 15 min** (reales y proyección con los tres modelos) | `python codigo/kpis_calidad.py` (descarga) y luego `python codigo/backtest_mes.py` | `resultados/comparacion/real_calidad_15min.pkl`; se ven en la visual y en la hoja `Calidad_diaria` del Excel |
| **Los cinco modelos en los seis indicadores** (media, lineal/logística, gradient boosting, XGBoost y MLP; 28 semanas de prueba) | `python codigo/comparar_modelos.py` y luego `--analizar` | `resultados/comparacion/modelos_resultado.xlsx`; se ve en la visual de octubre |
| **Proyección con días especiales** (Black Friday, Nochebuena, Navidad, Nochevieja, Reyes… con el efecto de las **3 temporadas anteriores**, al menos 2 en el mismo tipo de día; para diciembre de 2026, 2023 a 2025) | `python codigo/dias_especiales.py` (descarga 2021 a 2025), `--validar`, y `python codigo/proyeccion_diciembre.py` | `resultados/comparacion/proyeccion_diciembre.xlsx` y `visual_diciembre.html` |
| **Mes siguiente (diciembre) en la visual de dos hojas**: cinco modelos × tres ventanas (todo, 90 y 30 días) + días especiales; la otra hoja es el comparativo de octubre | `python codigo/proyeccion_mes_siguiente.py [--mes 2026-12] [--actualizar]` | `resultados/comparacion/visual_mes_siguiente_2026-12.html` y `mes_siguiente_2026-12.xlsx` (junto a `visual_backtest_2026-10.html`) |
| **Gráfica de histórico y proyección** (60 días reales + proyección vigente con banda) | `python codigo/visual_proyeccion.py` | `resultados/comparacion/visual_proyeccion.html` |

**El análisis exploratorio está en un solo archivo:** `informe/Informe_EDA_genesys_cloud_agent_kpi.docx`. El cuerpo es el informe
(estructura, nulos, volumen, tiempos, día y semana, servicios, encuesta, tendencia, cambio de hora, duplicados, atípicos e imputación) y el
**Anexo D** guarda, completos, el resumen de `eda.py` y sus gráficas, el informe de `atipicos_duplicados.py` y sus tablas (días atípicos,
tramos extremos y ejemplos de duplicados). `eda.py`, `atipicos_duplicados.py` y `tendencia.py` siguen dejando sus ficheros en
`resultados/eda/`, `resultados/atipicos/` y `resultados/tendencia/`; `informe_word.py` (o `--sin-consulta` con `informe/datos.pkl`) los
mete en el Word (el anexo lo añade `codigo/anexo_eda.py`, que solo usa la librería estándar) y después esos ficheros sueltos se pueden
borrar. Si se regenera el Word sin ellos, el anexo D dice qué falta y qué script lo produce.

Opciones útiles de `rellamada.py`: `--recargar` (vuelve a descargar), `--muestra 4` (1 de cada N conversaciones; `1` usa todas),
`--solo-nivel1`, `--solo-nivel2` (guardan en `rellamada_resultados_parcial.xlsx` para no pisar el completo).

## 3. Estructura

```
LEEME.md, requirements.txt      lo primero que se lee y lo que se instala
codigo/                    todos los scripts (se ejecutan desde la raíz: python codigo/xxx.py)
  main.py                  punto de entrada de la proyección y el EDA
  limpieza.py              reglas de limpieza (duplicados, nulos de TMO/AHT y rellamada, huecos de llamadas)
  eda.py, atipicos_duplicados.py, tendencia.py     análisis exploratorio, atípicos y tendencia
  anexo_eda.py             mete los resultados sueltos del EDA en el Word (anexo D); lo llama informe_word.py
  rellamada.py             predicción de la rellamada (5 modelos, 2 niveles, 24 h y 72 h) y cruce con Insights-YGMM
  nosolucion.py            predicción de la no solución (answer_2 = 2): por llamada, por cola y día y con Insights-YGMM
  nosolucion_extra.py      no solución: suavizado exponencial y nivel local de Kalman, y tasa por agente con modelo jerárquico beta-binomial
  modelos_atencion.py      XGBoost y red neuronal frente a los modelos de la proyección (llamadas, AHT, TMO)
  estadistica.py           intervalos de confianza (bootstrap por bloques) y pruebas pareadas
  informe_graficas.py, informe_word.py, informe_proyecto.py     gráficas e informes en Word
  graficas_informe.py, informe_academico.py     gráficas corregidas e informe académico (antecedentes, problema, hipótesis, marco teórico y metodológico, cronograma, fuentes)
resultados/                lo que deja cada script, una carpeta por tema (comparacion, modelos_atencion, nosolucion, rellamada;
                           eda/ solo guarda la caché de la muestra). Los resultados del EDA están en el Word del EDA (informe/)
informe/                   los tres informes en Word (EDA, proyecto y académico), las gráficas de los dos últimos
                           (graficas_academico/, graficas_proyecto/) y datos.pkl (caché para rehacer los informes sin BigQuery)
documentos/                LEEME-PROYECCIONES.md (guía original del paquete) y RESUMEN_PROYECTO.md (resumen cronológico)
conexiones/                cómo configurar el DSN BQCOL (sin contraseñas ni tokens)
Herramientas/proyecciones/ proyectar_atencion.py y las consultas SQL de la proyección (formato del paquete del portal)
App_Data/proyecciones/     datos de entrada en caché y Excel de la proyección (lo lee la web)
web/                       parte .NET que enseña la proyección en el portal (no hace falta para el análisis)
_archivo/                  solo las dos proyecciones antiguas que compara visual_comparacion.py (la inicial del 05/11 y la de antes de
                           festivos del 12/11); no se borran
```

Peso: las cachés `*.pkl` de `resultados/` ocupan unos 1,1 GB y llevan datos de clientes (sección 7). Se regeneran con `--recargar`
desde BigQuery, así que no hace falta copiarlas al compartir la carpeta.

## 4. Método

**Limpieza** (`limpieza.py`). Solo se eliminan las filas idénticas en las 140 columnas; si difiere una, ya no son lo mismo. AHT y TMO se
calculan sumando sus componentes y, si no hay ninguno, con el promedio de los días anteriores de la misma cola. Una rellamada nula en una
llamada atendida es 0; en la de 72 h, un nulo significa "no evaluada" y se excluye. Los huecos de volumen se imputan con el promedio de 4
semanas solo si hay evidencia de llamadas en otros campos (abandonadas); si no, valen 0.

**Validación.** Siempre en orden temporal: se entrena con lo anterior y se prueba en las 4 últimas semanas completas (en llamadas, AHT y TMO,
en tres orígenes consecutivos). Los días a medio cargar y los días en que la rellamada aún no ha podido producirse (1 día para 24 h, 3 para
72 h) se descartan. Todas las variables del historial del cliente y del agente se calculan solo con lo ocurrido antes de la llamada.

**Modelos.** Media de las últimas 4 semanas (referencia), regresión lineal (Ridge, y Poisson para conteos) o logística, gradient boosting,
XGBoost y una red neuronal MLP. Con las mismas variables, los mismos datos y las mismas medidas, para que la comparación sea justa.

**Medidas.** Probabilidad de rellamada: AUC, log-loss y calibración. Llamadas, AHT y TMO: error relativo por intervalo (ponderado por
llamadas en AHT y TMO) y por día.

**Estadística** (`estadistica.py`). Intervalos de confianza al 95 % por *bootstrap por bloques* (se remuestrean días u orígenes enteros, porque
las llamadas de un día no son independientes) y comparaciones **pareadas** con la referencia: diferencia con su intervalo, p bootstrap, p de
Wilcoxon por bloque y corrección de Holm entre modelos. "Sí" significa que el intervalo de la diferencia no contiene el 0 y el p de Holm es
menor que 0,05.

## 5. Resultados principales

Cifras de la última ejecución (04/11/2026); los intervalos son del 95 %.

**Rellamada por llamada** (AUC, en las 4 últimas semanas):

| Modelo | RELL 24 h | RELL 72 h |
|---|---|---|
| Media 4 semanas (referencia) | 0,544 | 0,539 |
| Regresión logística | 0,664 | 0,649 |
| **Gradient boosting** | **0,679** [0,669; 0,689] | **0,668** [0,659; 0,676] |
| XGBoost | 0,675 | 0,667 |
| Red neuronal (MLP) | 0,671 | 0,660 |

Todos superan a la referencia de forma significativa. Entre los modelos, el gradient boosting es mejor que la regresión logística y que la
red, y que XGBoost en 24 h (+0,004, p de Holm 0,016); en 72 h no se distingue de XGBoost.

**Rellamada con motivo y resolución** (Insights-YGMM, solo desde el 05/08/2026): el AUC sube a **0,730** (24 h) y **0,723** (72 h). La mejora
frente a no usar Insights es de +0,059 [0,054; 0,062] y +0,062 [0,058; 0,066]. Son variables conocidas después de la llamada, útiles para
puntuar el riesgo una vez terminada, no para proyectar volúmenes futuros.

**No solución** (`answer_2 = 2` entre las respuestas 1 y 2 de la encuesta; el 19,3 % de las 384.000 respuestas): por llamada el AUC es de
**0,646** [0,637; 0,654] (gradient boosting y XGBoost empatan; la logística es peor), moderado. El agente aporta aquí (su tasa pasada de no solución). Con
la resolución y el sentimiento de Insights-YGMM el AUC sube a **0,907**, pero es el acuerdo entre dos medidas del mismo hecho, no un pronóstico. La tasa por cola
y día se proyecta con la regresión logística, el modelo de menor error (4,0 % semanal frente a 4,3 % de la media; diferencia no significativa); gradient boosting y XGBoost son significativamente peores, y el suavizado exponencial y el nivel local de Kalman no la mejoran de forma significativa. **Por agente** (el Excel), la tasa cruda es más ruido que señal (peor que usar la tasa de la cola); la tasa **suavizada** con un modelo jerárquico beta-binomial es la mejor, con intervalos fiables (80 % y 95 % de cobertura real de 78 % y 93 %). Las diferencias reales entre agentes tienen una desviación de unos 4 puntos.

**Cuántos volverán por semana** (error semanal del total): 2,3 % a 3 % con cualquier modelo. Ninguno mejora de forma significativa a la media de
4 semanas, y por cola y día los árboles son significativamente peores que ella. Con tan pocas semanas de prueba, lo prudente es la media de
4 semanas o el gradient boosting sin diferencia demostrable.

**Llamadas, AHT y TMO** (error por intervalo, media de 3 orígenes): la **regresión lineal** (Ridge; Poisson en llamadas) es la mejor o está
empatada con la mejor. En AHT y TMO es significativamente mejor que XGBoost y que la red neuronal. En llamadas ningún modelo supera de forma
significativa a la media estacional (error de unos 15 % a 16 % por intervalo, cerca del ruido propio del conteo).

## 6. Límites y puntos abiertos

- Solo hay 10 meses de historia y un único periodo de prueba; Insights-YGMM guarda solo unos 3 meses.
- La mejora con Insights usa variables de después de la llamada.
- Las comparaciones del total semanal se basan en pocas semanas (7 orígenes): los intervalos son anchos.
- Decidido: los duplicados que solo difieren en la rellamada se conservan todos (indican algo distinto); el modelo de cada total semanal es el de menor error del backtest (la diferencia con la media de 4 semanas no es significativa); y, desde el 30/11/2026, **TMO = timbre + espera + conversación + postllamada** y **AHT = lo mismo sin el timbre** (las cifras de este documento, del 04/11, usan la definición anterior, al revés; la diferencia es de ~1 s). Pendiente: comprobar que Insights no se alimenta de la encuesta.
- Si los reales no llegan hasta ayer (por ejemplo, al proyectar con el CSV guardado), la proyección lo avisa en pantalla y en la fila «Datos desactualizados» de la hoja Resumen. Para actualizarlos: `python codigo/main.py --bigquery`.
- Falta información que probablemente explica el resto de la rellamada: incidencias, averías o facturas del cliente.

## 7. Confidencialidad

Los datos son de clientes y de la empresa. No incluyas en repositorios públicos ni en entregas: las cachés (`*.pkl`, `*.csv` de `App_Data`), las
tablas de resultados con nombres de colas o identificadores, ni el DSN con su token. Antes de presentar el trabajo fuera de la empresa,
confirma el permiso y anonimiza nombres de tablas, colas y marcas.
