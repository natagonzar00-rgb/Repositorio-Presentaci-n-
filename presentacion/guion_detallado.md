# Guion detallado: Predicción de Atención

Versión completa para preparar la exposición, con todo lo que se dice, lo que se hace en pantalla, las cifras de cada diapositiva y las preguntas que te pueden hacer. Para el ensayo cronometrado de 20 minutos usa el guion corto (`guion_presentacion_20min.md`); este es para estudiar.

**Cómo leerlo.** Lo que va en cursiva entre comillas es lo que dices en voz alta. Lo que va entre corchetes es lo que haces en pantalla. «Cifras que debes saber» son las que te pueden pedir aunque no las digas. «Si te preguntan aquí» son las preguntas típicas de esa diapositiva, con la respuesta.

**Ritmo.** Leído completo dura unos 25 minutos. Las frases marcadas con **(opcional)** se pueden saltar para quedarse en 20.

## Mapa de la presentación

| # | Diapositiva | Tiempo | Acumulado | Idea que debe quedar |
| --- | --- | --- | --- | --- |
| 1 | Título | 0:20 | 0:20 | De qué trata el proyecto |
| 2 | Introducción | 0:30 | 0:50 | El modelo acierta la forma del día |
| 3 | Objetivos | 0:50 | 1:40 | Proyectar y elegir con evidencia |
| 4 | Análisis exploratorio | 1:50 | 3:30 | La demanda es muy regular |
| 5 | Tratamiento de datos | 1:30 | 5:00 | De 14,4 M de tramos a 1,35 M de llamadas limpias |
| 6 | Hipótesis | 1:45 | 6:45 | Cinco hipótesis: tres se aceptan, dos se rechazan |
| 7 | Supuestos probados | 1:30 | 8:15 | Ningún supuesto clásico se cumple, y cada uno cambió el método |
| 8 | Modelos y variables | 2:00 | 10:15 | Cinco modelos con las mismas condiciones |
| 9 | Validación y significancia | 3:45 | 14:00 | La regresión gana, y no por azar |
| 10 | Noviembre | 2:30 | 16:30 | Volumen casi exacto, AHT sobrestimado |
| 11 | Diciembre | 2:00 | 18:30 | 109.462 llamadas y caídas en festivos |
| 12 | Conclusiones | 1:30 | 20:00 | La información limita más que el algoritmo |

**El hilo en una frase:** *proyectamos llamadas, AHT y TMO cada 15 minutos; comparamos cinco modelos con pruebas formales; la regresión lineal gana y no por azar; en noviembre acertó el volumen con un 0,2 % de diferencia; y para mejorar hacen falta datos nuevos, no un algoritmo más complejo.*

## Bloque 1. Contexto y datos (0:00 a 5:00)

### 1. Título (0:20)

**Para qué sirve:** presentarte y decir el tema en una frase.

*«Buenos días. Les presento el proyecto de analítica predictiva sobre el servicio de Atención de Yoigo y MásMóvil. La pregunta es sencilla: cuántas llamadas van a entrar y cuánto van a durar, cada 15 minutos, para poder planificar cuántas personas hacen falta en cada momento.»*

[Deja la portada mientras saludas; pasa a la siguiente al terminar la frase.]

**Si te preguntan aquí:**
- *¿Por qué cada 15 minutos?* Es la unidad con la que planificación arma los turnos: el dimensionamiento de agentes (Erlang C) se calcula por intervalo, no por día.

### 2. Introducción (0:30)

**Para qué sirve:** enseñar el resultado antes del método, para enganchar.

*«Esta curva es un día real, el lunes 30 de noviembre. La línea continua es lo que pasó; la discontinua es lo que el modelo proyectó un mes antes, sin haber visto noviembre. Se parecen mucho: sube a las 9, tiene el pico a media mañana y baja por la noche. En estos minutos les cuento cómo llegamos a esa línea discontinua y cuánto podemos fiarnos de ella.»*

[Señala las cuatro cifras de abajo una a una:] *«Analizamos 1.348.326 llamadas, comparamos 5 modelos, el error diario en noviembre fue del 5,4 % y para diciembre esperamos 109.462 llamadas.»*

**Cifras que debes saber:** 1.348.326 llamadas del universo de Atención (01/01 al 30/11/2026); 5 modelos; 5,4 % de error diario en noviembre (regresión); 109.462 llamadas en diciembre.

### 3. Objetivos (0:50)

**Para qué sirve:** dejar claro qué se mide y qué se quiere lograr.

*«El objetivo general es proyectar, por intervalo de 15 minutos y por día, tres indicadores de Atención: las llamadas, el AHT y el TMO, eligiendo el modelo con evidencia estadística y no por intuición, para planificar el personal.»*

[Señala los tres indicadores:] *«Las llamadas son las entrantes atendidas en cada intervalo. El AHT, el tiempo medio de gestión, es espera más conversación más postllamada, en segundos. El TMO es el AHT más el tiempo de timbre.»*

[Señala las tres tarjetas en orden:] *«Hay tres objetivos específicos. Uno: conocer y depurar la base, es decir, qué es la tabla, cómo se comporta y cómo se tratan nulos, duplicados y atípicos. Dos: comparar cinco modelos, de la media de 4 semanas a una red neuronal, con validación temporal y pruebas de significancia. Tres: validar con el noviembre real y proyectar diciembre, incluidos los días especiales. La presentación sigue exactamente ese orden.»*

**Si te preguntan aquí:**
- *¿Por qué AHT y TMO y no solo llamadas?* Porque la carga de trabajo es llamadas × duración. Con el mismo volumen, un AHT un 10 % más alto exige más o menos un 10 % más de agentes.
- *¿Qué diferencia hay entre AHT y TMO en la práctica?* El timbre es casi nada (1,1 s de media), así que AHT y TMO se mueven casi igual; por eso sus errores son prácticamente iguales.

### 4. Análisis exploratorio (1:50)

**Para qué sirve:** mostrar que conoces la base y que la demanda tiene un patrón claro, que es lo que el modelo va a aprender.

*«Primero, qué es la base. La tabla genesys_cloud_agent_kpi, de Genesys Cloud, tiene 140 columnas y guarda un tramo de agente por fila: si una llamada pasa por dos agentes, son dos filas. Analizamos solo las llamadas entrantes, INBOUND, de este año: del 1 de enero al 30 de noviembre de 2026. Todos los conteos son exactos, sacados directamente de BigQuery.»*

[Señala las cuatro tarjetas:] *«Son 14,41 millones de tramos en 334 días, sin ningún día vacío. Corresponden a 12,01 millones de conversaciones, 1,2 tramos por conversación. El 82 % se atiende y el 18 % se abandona. Y el 99,2 % es voz; el resto es correo.»*

[Señala la tabla de duraciones:] *«¿Cuánto dura una llamada? El AHT medio es de 698 segundos, casi 12 minutos, y casi todo es conversación: 688 segundos. El timbre, la espera y la postllamada son casi nada. La mediana, 564 segundos, queda por debajo de la media porque hay llamadas muy largas: el 1 % más largo pasa de 45 minutos. Es una distribución con cola a la derecha.»*

[Señala la columna de la derecha:] *«Y así se reparte la demanda, que es justo lo que el modelo tiene que capturar. De lunes a viernes entra entre 1,2 y 1,3 veces el día medio; el sábado la mitad y el domingo un tercio. El pico del día va de 10 a 13 h. Y un festivo entre semana baja las llamadas entre un 61 y un 81 %, por eso en el modelo un festivo se trata como un domingo.»*

**(opcional)** *«Pasen el ratón por la gráfica de la izquierda para ver qué pasa con los tramos INBOUND: cuántos se atienden, se abandonan o se transfieren.»*

**Cifras que debes saber:**

| Dato | Valor |
| --- | --- |
| Tramos INBOUND | 14.408.097 |
| Días | 334, ninguno vacío |
| Conversaciones | 12,01 M (1,20 tramos por conversación) |
| Atendidos / abandonados | 82,0 % / 18,1 % |
| Voz / correo | 99,2 % / 0,8 % |
| AHT medio / mediana / p99 | 698,5 s / 564 s / 2.706 s |
| Conversación media | 688,3 s |
| Postllamada media | 9,5 s |
| Lunes a viernes | 1,2–1,3 × el día medio |
| Sábado / domingo | 0,5 × / 0,3 × |
| Pico | 10 a 13 h |
| Festivo entre semana | −61 % a −81 % |

**Si te preguntan aquí:**
- *¿Qué es un tramo?* La parte de una conversación que atiende un agente. Una llamada transferida genera dos o más tramos.
- *¿Por qué solo INBOUND?* Porque se planifica la demanda que entra; las salientes las decide la empresa y no hay que predecirlas.
- *¿Por qué solo 2026?* Es el periodo con la estructura de colas actual y el que usan los modelos. Para Navidad sí se usan temporadas anteriores (2021–2025), solo para medir el efecto de cada día especial.
- *¿Por qué la media y no la mediana del AHT?* Porque planificación necesita el tiempo total de trabajo: segundos totales ÷ llamadas. La mediana ignora las llamadas largas, que sí ocupan agentes.

### 5. Tratamiento de datos (1:30)

**Para qué sirve:** demostrar que los datos que entran al modelo están limpios y que cada decisión está justificada.

[Deja que se anime el embudo.] *«Este embudo va de la tabla a la serie que usan los modelos. De los 14,4 millones de tramos INBOUND, 11,8 millones son atendidos. De esos, 1,35 millones son de las 8 colas de Atención de Yoigo y MásMóvil, que es nuestro universo. Quitamos 379 filas duplicadas, idénticas en las 140 columnas, y agregamos por día, intervalo de 15 minutos y motivo. Quedan 74.760 filas que suman 1.348.326 llamadas, la misma cifra de la portada.»*

[Recorre las cuatro tarjetas de imputación:] *«Cada variable se imputa a su manera, según lo que significa el nulo. AHT y TMO: si faltara se sumarían sus componentes, pero en la práctica no hay ningún tramo sin tiempos. Rellamada a 24 horas: si falta con la llamada atendida, es que no hubo rellamada, y se pone a 0. Rellamada a 72 horas: aquí el nulo significa "no evaluada", así que no se pone a 0, se deja fuera de la tasa; son 163.650 llamadas. Y un intervalo sin llamadas se rellena con la media de 4 semanas del mismo día e intervalo si hay evidencia de actividad; si no, con 0.»*

[Señala la fila de limpieza:] *«Los atípicos no se recortan: quitar las llamadas de más de dos horas mueve el AHT solo un 0,01 %, y son llamadas reales que ocuparon a un agente. Y si el último día está a medio cargar, por debajo del 85 % de lo habitual, se quita para no proyectar con un dato incompleto.»*

**Transición:** *«Con los datos limpios, esto es lo que queríamos contrastar.»*

**Cifras que debes saber:** embudo 14.408.097 → 11.807.133 atendidos → 1.348.705 en el universo → 1.348.326 tras quitar 379 duplicados → 74.760 filas agregadas. 131 intervalos vacíos: 12 rellenados con evidencia y 119 a cero. 163.650 llamadas sin evaluar en rellamada 72 h.

**Si te preguntan aquí:**
- *¿Cómo detectaron los duplicados?* `SELECT DISTINCT *` sobre las 140 columnas: solo cuenta como duplicada una fila idéntica en todo.
- *¿Por qué no usaron el método IQR o z-score para atípicos?* Porque aquí un atípico no es un error de medida, es una llamada larga real. Recortarla subestimaría la carga. Y medimos el impacto: 0,01 %.
- *¿Por qué no imputar la rellamada 72 h con 0?* Porque sería afirmar que no hubo rellamada cuando en realidad no se midió; eso bajaría la tasa artificialmente.
- *¿Qué son las 8 colas?* Comercial, Fidelización, General y General SH, cada una para Yoigo y para MásMóvil.

## Bloque 2. Modelos y validación (5:00 a 14:00)

### 6. Hipótesis (1:45)

**Para qué sirve:** anunciar qué se contrasta y el veredicto, para que el público sepa qué buscar en las siguientes diapositivas.

*«El trabajo contrasta cinco hipótesis. Les adelanto el veredicto y en las siguientes diapositivas les enseño cómo se llegó a cada uno: tres se aceptan y dos se rechazan.»*

[Señala la regla de arriba:] *«Primero, la regla que aplicamos a todas: una diferencia solo cuenta como real si su intervalo de confianza del 95 % no contiene el cero y el p corregido por Holm es menor que 0,05. Tienen que cumplirse las dos.»*

[Recorre las cinco hipótesis:]
- *«H1: el historial del cliente y del agente predice la rellamada y la no solución mejor que la media. Se acepta: el AUC sube a 0,66–0,68 en rellamada, frente a 0,54, y a 0,62–0,65 en no solución, frente a 0,52.»*
- *«H2, la central: los modelos no lineales mejoran a la regresión lineal en llamadas, AHT y TMO. Se rechaza. La regresión es la mejor en los tres, y los otros cuatro son peores en 20 a 28 de las 28 semanas, con p de Holm menor que 0,001.»*
- *«H3: la información posterior a la llamada, Insights, mejora la predicción de la rellamada. Se acepta: el AUC sube 0,06, hasta 0,73. Pero ojo, esa información solo existe al cerrar la llamada, así que sirve para puntuar el riesgo de cada llamada, no para proyectar volumen.»*
- *«H4: la tasa de no solución por agente suavizada con un modelo beta-binomial predice mejor que la cruda. Se acepta: mejor log-verosimilitud, y sus intervalos del 80 y 95 % cubren el 78 y el 93 % de los casos, casi lo nominal.»*
- *«H5: el suavizado exponencial y el filtro de Kalman mejoran a la media en la no solución semanal. Se rechaza: se equivocan un 5,3 y 5,5 %, frente a un 4,3 % de la media.»*

**Transición:** *«Para contrastarlas con rigor, primero había que saber qué podía suponer cada modelo.»*

**Si te preguntan aquí:**
- *¿Qué es el AUC?* La probabilidad de que el modelo ponga más riesgo a una llamada que sí tuvo rellamada que a una que no. 0,5 es azar, 1 es perfecto. 0,66–0,73 es un poder discriminante moderado, útil para priorizar.
- *¿Qué es el suavizado beta-binomial?* Un agente con 10 llamadas y 5 sin solución no tiene de verdad un 50 %: el método acerca su tasa a la media del equipo en proporción a lo poco que sabemos de él. Con muchas llamadas, casi no la mueve.
- *¿Por qué las hipótesis van antes que los resultados?* Porque se plantearon antes de modelar; presentarlas primero deja claro que no se ajustaron a lo que salió.
- *¿Por qué rechazar H2 es un buen resultado?* Porque dice que el patrón es tan regular que un modelo sencillo, interpretable y barato de mantener basta.

### 7. Supuestos probados (1:30)

**Para qué sirve:** mostrar que se comprobó formalmente cada supuesto y que cada resultado cambió una decisión del método.

*«Antes de elegir modelos comprobamos cinco supuestos, cada uno con su prueba formal, sobre 327 días: del 1 de enero al 30 de noviembre, sin festivos ni días duplicados. Se prueba sobre los residuos de una descomposición STL, es decir, lo que queda tras quitar la tendencia y el efecto semanal. El nivel de significancia es 0,05.»*

[Pulsa cada supuesto arriba. A la izquierda salen la prueba, su hipótesis nula, el estadístico y el p; a la derecha, la gráfica.]

[Normalidad, histograma:] *«Normalidad: usamos Kolmogorov-Smirnov con la corrección de Lilliefors, porque la media y la varianza se estiman de los propios datos. La hipótesis nula es que los residuos son normales. D = 0,105, p = 0,001: se rechaza. Se ve en la gráfica: las barras azules tienen más días en los extremos que la curva normal. Hay 20 días a más de dos desviaciones cuando una normal daría unos 15, y la curtosis es 8,1 frente a 3. Consecuencia: las bandas se calculan con el error real, no con la normal, y comparamos modelos con bootstrap y Wilcoxon, que no suponen normalidad.»*

[Homocedasticidad, nube de puntos:] *«Homocedasticidad, con Breusch-Pagan sobre 21.432 intervalos. Hipótesis nula: la varianza es la misma en todos los intervalos. p menor que 0,001: se rechaza. Cada punto es un día de la semana con su intervalo de 15 minutos. Cuantas más llamadas tiene, más varía, y la varianza es 2,27 veces la media. Consecuencia: para llamadas usamos regresión de Poisson, que asume justamente una varianza que crece con el nivel.»*

[Cambia a AHT un momento:] *«En AHT pasa lo contrario: varía mucho más donde hay pocas llamadas, porque es un promedio. Por eso el AHT se pondera por el número de llamadas.»*

[Independencia, autocorrelación:] *«Independencia, con Ljung-Box a 7 retardos y Durbin-Watson. Hipótesis nula: el residuo de un día no depende del de los anteriores. Ljung-Box da 162 con p menor que 0,001, y Durbin-Watson da 1,05, lejos del 2 que indicaría independencia. Las barras azules salen de la banda sombreada, que es lo que daría el azar: un día parecido al anterior se repite. Consecuencia: nunca validamos mezclando fechas; siempre en orden temporal, y el bootstrap remuestrea semanas enteras, no días sueltos.»*

[Estacionariedad, serie diaria:] *«Estacionariedad, con dos pruebas que se complementan. Dickey-Fuller aumentada tiene como nula la raíz unitaria, y la rechaza: la serie no deriva sin control. KPSS tiene como nula la estacionariedad, y también la rechaza: el nivel cambia. ¿Dónde? La línea vertical: el 12 de marzo las llamadas bajaron un 14,7 %, de unas 4.050 a 3.450 al día. Consecuencia: el modelo lleva un término de tendencia y da más peso a lo reciente; un dato de hace 56 días pesa la mitad.»*

[Estacionalidad, barras por día; luego pulsa «Hora»:] *«Estacionalidad, con Kruskal-Wallis, que compara grupos sin suponer normalidad. Por día de la semana, H = 219,6; por hora, H = 11.107; los dos con p menor que 0,001. El lunes entran de media 5.323 llamadas y el domingo 1.277, cuatro veces menos. Esto es lo que más explica las llamadas, y por eso el modelo lleva día de la semana, intervalo y su cruce.»*

**(opcional)** [Pulsa AHT en Estacionariedad:] *«En AHT las dos pruebas coinciden: es estacionario.»*

[Cambia el indicador en la fila de abajo: Llamadas, AHT, TMO, Rellamada 24 h, Rellamada 72 h y No solución. Los veredictos de los botones cambian con cada indicador.] *«Y esto se probó en los seis KPIs, no solo en llamadas. El TMO se comporta igual que el AHT. En las tasas de calidad hay tres matices: la rellamada a 72 horas es la única que pasa la prueba de normalidad, con p de 0,19; las dos rellamadas no son estacionarias, porque bajan a lo largo del año, de un 14,2 a un 10,9 % la de 24 horas y de un 27,7 a un 22,6 % la de 72; y en la no solución el efecto del día de la semana es más débil, con p de 0,011. Para las tasas, la heterocedasticidad viene de la base: un intervalo con pocas respuestas a la encuesta da una tasa muy variable, y por eso la logística pondera cada día por su base.»*

**Cifras que debes saber:**

| Supuesto | Prueba | Llamadas | AHT | Qué se hizo |
| --- | --- | --- | --- | --- |
| Normalidad | KS-Lilliefors | D = 0,105; p = 0,001 | D = 0,057; p = 0,021 | Bandas empíricas, Wilcoxon, bootstrap |
| Homocedasticidad | Breusch-Pagan | BP = 113,8; p < 0,001 | BP = 2.114,6; p < 0,001 | Poisson; AHT ponderado |
| Independencia | Ljung-Box (7), Durbin-Watson | Q = 162,1; DW = 1,05 | Q = 271,4; DW = 0,83 | Validación temporal, bootstrap por bloques |
| Estacionariedad | ADF y KPSS | ADF p < 0,001; KPSS p ≤ 0,01 | ADF p < 0,001; KPSS p ≥ 0,10 | Tendencia y pesos por recencia |
| Estacionalidad | Kruskal-Wallis | H día = 219,6; H hora = 11.107 | H día = 84,1 | Día, intervalo y día × hora |

Los otros cuatro KPIs (residuos STL de la serie diaria; heterocedasticidad por intervalo frente a la base):

| Supuesto | TMO | Rellamada 24 h | Rellamada 72 h | No solución |
| --- | --- | --- | --- | --- |
| Normalidad (KS-Lilliefors) | No normal, p = 0,014 | No normal, p = 0,026 | **Normal, p = 0,190** | No normal, p = 0,001 |
| Homocedasticidad (Breusch-Pagan) | Rechazada, p < 0,001 | Rechazada, p < 0,001 | Rechazada, p < 0,001 | Rechazada, p < 0,001 |
| Independencia (Ljung-Box 7; DW) | Q = 271,4; DW = 0,83 | Q = 65,9; DW = 1,38 | Q = 76,4; DW = 1,33 | Q = 101,6; DW = 1,24 |
| Estacionariedad (ADF; KPSS) | Estacionario (ADF p < 0,001; KPSS p ≥ 0,10) | **No estacionario** (ADF p = 0,106; KPSS p ≤ 0,01) | **No estacionario** (ADF p = 0,080; KPSS p ≤ 0,01) | Parcial (ADF p < 0,001; KPSS p = 0,011) |
| Estacionalidad (Kruskal-Wallis, día) | H = 84,1; p < 0,001 | H = 86,8; p < 0,001 | H = 190,4; p < 0,001 | H = 16,5; p = 0,011 |

**Si te preguntan aquí:**
- *¿Por qué Kolmogorov-Smirnov y no Shapiro-Wilk?* Con 327 datos y parámetros estimados, Lilliefors es la versión correcta de KS. Shapiro también rechaza (p < 0,001), así que la conclusión no cambia.
- *¿Por qué Lilliefors y no KS a secas?* KS clásico supone que conoces la media y la varianza de antemano; si las estimas de la muestra, el p sale demasiado alto. Lilliefors corrige eso.
- *¿Por qué sobre los residuos y no sobre las llamadas?* Porque las llamadas tienen un patrón semanal obvio; probar normalidad o independencia sin quitarlo sería probar el patrón, no el error.
- *¿Qué es STL?* Seasonal-Trend decomposition using Loess: separa la serie en tendencia, efecto semanal y resto, de forma robusta a días raros.
- *¿Si ADF y KPSS se contradicen, cuál vale?* No se contradicen: juntas dicen «sin raíz unitaria, pero con un cambio de nivel». Es el caso típico de una serie estacionaria alrededor de una tendencia o con un quiebre.
- *Si la rellamada no es estacionaria, ¿la proyección vale?* Sí: la logística lleva un término de tendencia y pesos por recencia, así que sigue la bajada. Lo que no se hace es suponer un nivel fijo.
- *¿Por qué la rellamada a 72 h sí es normal y la de 24 h no?* La de 72 h acumula tres días de eventos sobre una base grande (las evaluadas), y eso suaviza los picos; aun así su curtosis es 5,6, por eso se mantienen los métodos que no suponen normalidad.
- *¿Por qué no diferenciaron la serie como en ARIMA?* Porque ADF descarta la raíz unitaria; diferenciar quitaría información. El cambio de nivel se recoge con la tendencia y los pesos.
- *Si no hay normalidad, ¿es válida la regresión?* La normalidad solo hace falta para los intervalos clásicos de los coeficientes; no la usamos. Las bandas y las comparaciones salen de errores reales y de pruebas no paramétricas.

### 8. Modelos y variables (2:00)

**Para qué sirve:** que se entienda qué hace cada modelo sin fórmulas.

*«Comparamos cinco modelos, todos con los mismos datos, los mismos pesos por recencia y la misma validación, para que la comparación sea justa. Para cada uno ven qué variables usa y qué hace, paso a paso.»*

[Pulsa «Media 4 semanas»:] *«La referencia es lo que haría un planificador a mano. Para cada día e intervalo busca el mismo día de la semana y el mismo intervalo en las 4 semanas anteriores y los promedia. Descarta las semanas en que ese día fue festivo. Para el AHT no promedia promedios: suma los segundos, Suma_AHT, y los divide entre la suma de llamadas, para que cada llamada pese lo mismo. No tiene nada que ajustar.»*

[Pulsa «Regresión lineal»:] *«La regresión, que es la elegida, convierte cada día e intervalo en unas 190 columnas de ceros y unos: el día de la semana, el intervalo, el cruce día por hora y el festivo, más la tendencia. Para las llamadas usa Poisson: cada columna multiplica el volumen; por ejemplo, el lunes es 1,25 veces el día medio. Para AHT y TMO usa Ridge: cada columna suma segundos, y cada intervalo pesa por sus llamadas. Ridge frena los efectos grandes para que tantas columnas no sobreajusten. Para proyectar, suma los efectos del día e intervalo pedidos.»*

[Pulsa «Gradient boosting»:] *«Los árboles usan casi las mismas variables, más el día del mes, pero aprenden los cruces solos. Empiezan con una predicción plana y añaden 400 árboles pequeños en cadena; cada uno corrige el error que dejaron los anteriores.»*

[Pulsa «XGBoost»:] **(opcional)** *«XGBoost es la misma idea, con árboles más profundos, cada uno con el 80 % de los datos al azar, y una penalización para no sobreajustar.»*

[Pulsa «Red neuronal»:] **(opcional)** *«La red usa las mismas columnas que la regresión y las pasa por dos capas de 64 y 32 neuronas. Entrenamos tres redes con semillas distintas y promediamos, para que el resultado no dependa del azar.»*

[Señala la tabla de la derecha:] *«Y aquí, de dónde sale cada variable en la tabla original: las llamadas son tramos INBOUND atendidos de las 8 colas; Suma_AHT es hold_time más talk_time más after_call_time; el TMO suma también ringing_time; el día y el intervalo salen de start_time en hora de Madrid, redondeado a 15 minutos.»*

**Cifras que debes saber:** unas 190 columnas en la regresión; 65 intervalos de 15 min al día; Poisson α = 0,001; Ridge α = 1; boosting 400 árboles, tasa 0,05, 31 hojas; XGBoost 400 árboles, profundidad 6, submuestreo 0,8; red 64 y 32 neuronas, 3 semillas; peso por recencia con vida media de 56 días.

**Si te preguntan aquí:**
- *¿Por qué Poisson para llamadas?* Las llamadas son conteos, no pueden ser negativas y su varianza crece con el nivel. Poisson modela justo eso, y sus efectos son multiplicativos, como en la realidad: el lunes es un porcentaje más, no un número fijo más.
- *Hay sobredispersión de 2,27: ¿no debería ser binomial negativa?* La sobredispersión afecta a los errores estándar, no a la predicción media, que es lo que usamos. Las bandas salen del error real del backtest, así que ya incorporan esa dispersión extra.
- *¿Por qué Ridge y no mínimos cuadrados a secas?* Con 190 columnas, muchas con pocos datos (los cruces día × hora), los coeficientes saldrían inestables. Ridge los encoge hacia cero y estabiliza.
- *¿Qué es el peso por recencia?* Cada día del pasado pesa la mitad cada 56 días hacia atrás. Así el modelo se adapta a cambios de nivel como el de marzo sin olvidar el patrón semanal.
- *¿Por qué no ARIMA, SARIMA o Prophet?* Con 65 intervalos al día, la estacionalidad es doble (diaria y semanal) y la serie tiene solo 11 meses. SARIMA con periodo 455 (65 × 7) no es práctico, y Prophet hace en esencia lo mismo que nuestra regresión con tendencia y efectos estacionales.
- *¿Y una red recurrente o LSTM?* Necesita mucha más historia para superar a un modelo con estructura explícita; la red sencilla ya pierde contra la regresión.
- *¿Hay sobreajuste?* Se controla de tres formas: Ridge o regularización en todos, la validación siempre sobre semanas no vistas y la comparación con la media de 4 semanas, que no puede sobreajustar.

### 9. Validación y significancia (3:45)

**Para qué sirve:** es la diapositiva clave. Demostrar que la regresión es mejor de verdad y no por casualidad.

*«Esta es la diapositiva central: cómo sabemos que el modelo elegido es mejor de verdad. Son seis pasos; arriba se elige el paso y el indicador.»*

[Paso 1, Error por intervalo:] *«Primero, cómo medimos el error. En cada intervalo de 15 minutos sumamos los errores absolutos y los dividimos entre el total real; en AHT y TMO cada intervalo pesa por sus llamadas. Es la métrica principal porque planificación trabaja con la curva de 15 minutos. En las 28 semanas de prueba, la regresión se equivoca un 15,1 % por intervalo en llamadas y la media de 4 semanas un 16,4 %. Es el menor error de los cinco.»*

[Paso 2, Backtest temporal:] *«Segundo, cómo simulamos el uso real. Nos ponemos en un domingo, entrenamos solo con lo anterior y proyectamos las 4 semanas siguientes, sin ver el futuro. Lo repetimos en 28 domingos seguidos, de abril a octubre. La línea azul gruesa es la regresión: va por debajo de las demás casi todo el periodo y tiene el menor error en 17 de las 28 semanas.»*

[Paso 3, Bootstrap por bloques. Pulsa «Volver a remuestrear» una vez:] *«Tercero, cuánto mejor. Como las semanas no son independientes, remuestreamos semanas enteras, con reposición, miles de veces, y en cada réplica recalculamos la diferencia de error. El 95 % central es el intervalo de confianza. Media de 4 semanas frente a regresión: 1,24 puntos más de error, con intervalo de 0,84 a 1,65. No toca el cero: la diferencia es real. Si vuelvo a remuestrear, cambia un poco, pero nunca llega al cero.»*

[Paso 4, Comparación pareada. Cambia de modelo en las pestañas pequeñas:] *«Cuarto, semana a semana. Todos los modelos se evalúan sobre las mismas semanas, días e intervalos, así que el ruido común se cancela. Barra roja hacia arriba: esa semana el otro modelo se equivocó más que la regresión. La media de 4 semanas es peor en 25 de 28; el gradient boosting, XGBoost y la red, en 22 de 28.»*

[Paso 5, Wilcoxon y Holm:] *«Quinto, si eso puede ser azar. Wilcoxon de rangos con signo comprueba si las 28 diferencias se inclinan hacia un lado más de lo que daría el azar, sin suponer normalidad. Como comparamos cuatro modelos contra la regresión, Holm ajusta los p para no dar por buena una diferencia que salió por casualidad. Los cuatro p ajustados son menores que 0,001.»*

[Paso 6, Banda p10–p90:] *«Y sexto, para planificar damos un rango, no solo una cifra. Con los errores del backtest calculamos los percentiles 10 y 90 del cociente real entre proyectado. En diciembre, un día se mueve normalmente entre un 4 % por debajo y un 9,7 % por encima de lo proyectado en llamadas. En noviembre cayeron dentro de la banda 29 de los 30 días.»*

[Señala el recuadro de abajo:] *«Conclusión: la regresión lineal es el modelo elegido, con el menor error en los tres indicadores: 15,1 % por intervalo en llamadas y 9,4 % en AHT y TMO.»*

**Transición:** *«Ahora, la prueba de fuego: ¿cómo le fue al modelo en noviembre?»*

**Cifras que debes saber (28 semanas de backtest):**

| Modelo | Error llamadas | Error AHT | Semanas peor que la regresión (llamadas / AHT) | IC 95 % de la diferencia en llamadas |
| --- | --- | --- | --- | --- |
| Regresión lineal | 15,12 % | 9,44 % | — | — |
| Media 4 semanas | 16,35 % | 10,21 % | 25 / 28 | +1,24 [0,84; 1,65] |
| Gradient boosting | 16,53 % | 10,17 % | 22 / 20 | +1,42 [0,52; 2,67] |
| XGBoost | 16,44 % | 10,75 % | 22 / 28 | +1,32 [0,51; 2,46] |
| Red neuronal | 16,26 % | 9,85 % | 22 / 22 | +1,14 [0,52; 1,92] |

TMO: regresión 9,45 %. p de Holm: todos < 0,001.

**Rellamada y no solución (tasa diaria, regresión logística):**

| Indicador | Logística | Media 4 semanas | Gradient boosting | XGBoost | Red | Qué dicen las pruebas |
| --- | --- | --- | --- | --- | --- | --- |
| Rellamada 24 h | 7,15 % | 7,26 % | 7,58 % | 11,60 % | 8,18 % | Solo XGBoost es peor (p de Holm < 0,001); empata con el resto (la red tiene un IC sin el 0, pero p de Holm = 0,07) |
| Rellamada 72 h | 5,91 % | 5,59 % | 5,94 % | 14,38 % | 5,68 % | Solo XGBoost es peor (p de Holm < 0,001); la media tiene menos error pero su IC [−0,85; 0,27] contiene el 0 |
| No solución | 9,85 % | 9,16 % | 9,43 % | 13,59 % | 10,35 % | Solo XGBoost es peor (p de Holm = 0,014); la media tiene menos error pero su IC [−1,67; 0,22] contiene el 0 |

[Cambia el indicador a Rellamada 24 h y pasa por los pasos 1, 3 y 5:] *«En las tasas de calidad la historia es distinta. Se proyecta la tasa de cada día y el error se mide en eventos: la tasa proyectada por la base del día frente a los eventos reales. Aquí la logística empata con la media de 4 semanas y con los árboles: los intervalos de confianza contienen el cero. Solo XGBoost es peor con significancia. Es coherente con la lección final: estas tasas tienen poca señal y mucho ruido.»*

**Si te preguntan aquí:**
- *¿Por qué el error está en % y no en RMSE?* Es un WAPE (error absoluto ponderado): se lee directo como «me equivoco un X % del volumen», no explota con intervalos de pocas llamadas como el MAPE y se puede comparar entre indicadores.
- *Si en rellamada y no solución la logística empata con la media, ¿por qué usar la logística?* Porque empatar con significancia no es perder: tiene el menor o casi el menor error, lleva la tendencia (la rellamada baja a lo largo del año) y usa el mismo marco que los volúmenes. Si se quiere lo más simple, la media de 4 semanas es una alternativa igual de buena con estos datos.
- *¿Por qué 28 semanas?* Es el máximo que permite la historia: hacen falta unos 3 meses de entrenamiento mínimo antes del primer origen.
- *¿Por qué no validación cruzada normal (k-fold)?* Porque mezcla fechas: entrenaría con el futuro para predecir el pasado, y con autocorrelación el error saldría optimista.
- *La diferencia es de 1,2 puntos: ¿importa en la práctica?* Es un 8 % menos de error relativo, sostenido semana tras semana, con un modelo más simple. Y la pregunta era si los complejos eran mejores: no lo son.
- *¿Bootstrap y Wilcoxon no dicen lo mismo?* El bootstrap da el tamaño de la diferencia y su incertidumbre; Wilcoxon da la probabilidad de que sea azar. Exigimos las dos.
- *¿Por qué Holm y no Bonferroni?* Los dos controlan el error de equivocarse en alguna de las comparaciones; Holm es igual de seguro y menos conservador.
- *¿La regresión gana solo 17 de 28 semanas: no es poco?* Ganar significa ser el mejor de los cinco esa semana. Frente a cada modelo por separado es peor en muchas menos: la media de 4 semanas pierde 25 de 28 contra ella.

## Bloque 3. Resultados (14:00 a 20:00)

### 10. Noviembre: real frente a proyectado (2:30)

**Para qué sirve:** la prueba fuera de muestra. Mostrar un acierto honesto y un error honesto.

*«Entrenamos el modelo solo con datos hasta el 31 de octubre y le pedimos el mes entero, como si estuviéramos a 1 de noviembre sin saber nada de él. Luego lo comparamos con lo que pasó.»*

[Señala la gráfica día a día:] *«En volumen casi clavó el mes: 114.695 llamadas proyectadas frente a 114.516 reales, un 0,2 % de diferencia. El error medio por día fue del 5,4 % y por intervalo del 15,4 %, igual que en el backtest: el modelo rinde fuera de muestra lo que prometía.»*

[Señala la tabla de error por modelo:] *«Y la regresión vuelve a ser la mejor en llamadas, con el menor error y casi sin sesgo: un 0,2 %, frente al 2,8 % de la media de 4 semanas y el 4,1 % de la red.»*

*«Donde falló fue en el AHT: proyectó 713,5 segundos y fueron 690,4, un 3,3 % de más. El AHT subió en septiembre y octubre y el modelo supuso que seguiría; en noviembre se frenó. Todos los modelos cometieron ese mismo error, entre un 3,4 y un 5,8 % de más, así que no es un fallo del método sino un cambio que no estaba en los datos.»*

[Haz clic en el miércoles 11/11:] *«El peor día fue el miércoles 11: entraron 3.781 llamadas y se proyectaron 4.754. Aquí se abre su detalle cada 15 minutos.»*

[Despliega un intervalo y vuelve arriba; no más de 20 segundos en la tabla.]

[Cambia arriba a Rellamada 24 h, luego a 72 h y a No solución:] *«Y las tasas de calidad, también por día. La rellamada a 24 horas fue un 10,8 % y se proyectó un 10,6 %; la de 72 horas, 21,8 % frente a 21,8 %; y la no solución, 16,9 % frente a 17,0 %. El nivel del mes se acierta; el día a día se mueve más, por eso las bandas son más anchas que en llamadas.»*

**Cifras que debes saber:**

| Noviembre (regresión) | Valor |
| --- | --- |
| Llamadas proyectadas / reales | 114.695 / 114.516 (+0,2 %) |
| Error diario / por intervalo (llamadas) | 5,37 % / 15,38 % |
| AHT proyectado / real | 713,5 s / 690,4 s (+3,3 %) |
| Error diario / por intervalo (AHT) | 7,47 % / 10,83 % |
| Días dentro de la banda p10–p90 | 29 de 30 en llamadas; 30 de 30 en AHT |
| Peor día | miércoles 11/11: 3.781 reales frente a 4.754 |
| Rellamada 24 h: real / proyectada (logística) | 10,82 % / 10,62 %; error diario 6,2 %; 23 de 30 días en la banda |
| Rellamada 72 h: real / proyectada | 21,83 % / 21,77 %; error diario 4,2 %; 25 de 29 días maduros en la banda |
| No solución: real / proyectada | 16,89 % / 16,99 %; error diario 6,3 %; 23 de 30 días en la banda |

**Si te preguntan aquí:**
- *¿Qué pasó el 11 de noviembre?* El modelo no tiene información de eventos puntuales (incidencias, campañas, caídas de sistema). Es justo uno de los próximos pasos: incorporar incidencias.
- *¿El gradient boosting fue mejor en el AHT de noviembre?* En error diario de AHT sí (6,9 % frente a 7,5 %), pero un mes es una sola muestra; en las 28 semanas la regresión es mejor con significancia. Por eso la decisión se toma con el backtest, no con un mes.
- *¿Cómo se corrige el sesgo del AHT?* Reentrenando cada mes (diciembre ya incluye noviembre) y vigilando el sesgo; si persiste, se puede acortar la vida media de los pesos.

### 11. Diciembre: predicción (2:00)

**Para qué sirve:** el entregable. Lo que planificación va a usar.

*«Para diciembre reentrenamos con todo hasta el 30 de noviembre. Se esperan 109.462 llamadas, un 4,4 % menos que en noviembre, con un AHT de unos 690 segundos.»*

[Señala la gráfica:] *«Aquí ven las últimas 4 semanas reales y, a la derecha de la línea, diciembre con su banda p10–p90.»*

[Señala la tabla de días especiales:] *«Lo difícil de diciembre es Navidad, porque en 2026 solo tenemos un diciembre a medias. Por eso los 16 días especiales se corrigen con el efecto medido en las temporadas 2021 a 2025, comparando cada día con el mismo día de la semana. El día más cargado será el lunes 7, víspera del puente de la Inmaculada, con unas 5.600 llamadas. Las caídas fuertes: la Inmaculada el 8, Nochebuena con 1.923 llamadas, menos de la mitad de un jueves normal, y Navidad con 981.»*

[Pulsa Nochebuena en la tabla para mostrar su detalle por intervalo.] *«Y cada día tiene su curva de 15 minutos: Nochebuena tiene el pico a media mañana, se mantiene baja por la tarde y cae a partir de las 20 h.»*

*«Y para las tasas de calidad se espera una rellamada a 24 horas en torno al 10,7 %, a 72 horas en torno al 22,3 % y una no solución en torno al 16,5 %.»* [Cambia el indicador arriba si lo preguntan.]

**Cifras que debes saber:** tasas medias previstas: rellamada 24 h ≈ 10,7 %, rellamada 72 h ≈ 22,3 %, no solución ≈ 16,5 %; bandas diarias: −9 % a +13 %, −5 % a +13 % y −17 % a +9 %. Total 109.462 (−4,4 % frente a noviembre). Días más altos: lunes 7 (5.626), miércoles 9 (5.522), lunes 14 (5.002). Más bajos: Navidad 25 (981), domingo 20 (1.143). Nochebuena: 1.923. Multiplicadores históricos: víspera de la Inmaculada × 1,12; Inmaculada × 0,46; día después × 1,18; Lotería del 22 × 0,88; Nochebuena × 0,42. Banda diaria de llamadas: −4,0 % a +9,7 %.

**Si te preguntan aquí:**
- *¿Cómo se calcula el efecto de un día especial?* Se divide lo que pasó ese día en años anteriores entre lo normal para ese día de la semana en semanas cercanas, y se promedian los años. La columna de confianza dice cuántos años hay y si coinciden.
- *¿Por qué el 7 sube?* Es la víspera del puente: los clientes adelantan gestiones. Pasó en 2021, 2022 y 2023.
- *¿Qué fiabilidad tiene Nochebuena?* Usa 3 temporadas con confianza alta, pero para planificar ese día conviene usar el borde de la banda, no solo la cifra central.
- *¿Por qué no se usan esos años para entrenar el modelo?* La estructura de colas y el volumen cambiaron; esos años solo sirven para medir efectos relativos de cada día, no niveles.

### 12. Conclusiones (1:30)

**Para qué sirve:** cerrar con tres ideas, una lección y los siguientes pasos.

[Recorre las tres cifras de arriba:] *«Tres ideas para quedarse. Una: la regresión lineal es el modelo elegido; tiene el menor error en llamadas, AHT y TMO, y las diferencias no son azar. Dos: en noviembre acertó el volumen con un 0,2 % de diferencia, pero sobrestimó el AHT un 3 %, algo que hay que vigilar. Tres: diciembre trae 109.462 llamadas, con caídas fuertes en Inmaculada, Nochebuena, Navidad y Nochevieja.»*

[Señala la frase del centro:] *«Y una lección: la información limita más que el algoritmo. Un 15 % de error por intervalo está muy cerca del ruido del propio conteo; para bajarlo no hace falta un modelo más complejo, hacen falta datos nuevos.»*

[Señala los límites:] *«Los límites son claros: solo 11 meses de historia, así que Navidad se estima con temporadas anteriores; la tipología de Insights solo es fiable desde agosto; y nos faltan las causas de la rellamada, como incidencias, averías o facturas.»*

[Recorre los cuatro pasos:] *«Los próximos pasos: subir la proyección a una tabla de BigQuery, programarla cada día, reevaluar el modelo cada mes vigilando el sesgo del AHT, e incorporar incidencias, averías y facturas. Muchas gracias. ¿Preguntas?»*

## Banco de preguntas

Ordenadas por tema. Las marcadas con ★ son las más probables.

### Sobre los datos

**★ ¿De dónde salen los datos?**
De la tabla genesys_cloud_agent_kpi en BigQuery, que registra cada tramo de agente de Genesys Cloud. Se consultó solo con lectura (SELECT), por ODBC.

**¿Por qué hay más tramos que conversaciones?**
Porque una conversación transferida pasa por varios agentes: 1,20 tramos por conversación de media.

**¿Cómo saben que no faltan días?**
Se cuentan los días distintos: 334 del 01/01 al 30/11, sin ninguno vacío. Y el último día de cada ejecución se descarta si está por debajo del 85 % de su mediana habitual, porque suele estar a medio cargar.

**¿Qué pasa con las llamadas abandonadas?**
No entran en el volumen proyectado porque se proyecta la carga atendida, que es la que ocupa agentes. El 18 % de abandono se reporta en el exploratorio.

**¿El horario es de España o de Colombia?**
De España (Europe/Madrid), porque es donde están los clientes y los festivos que mueven la demanda.

### Sobre la estadística

**★ ¿Por qué no se cumple ningún supuesto y aun así el modelo funciona?**
Porque los supuestos se comprobaron precisamente para adaptar el método: Poisson por la heterocedasticidad, validación temporal por la autocorrelación, pruebas no paramétricas por la falta de normalidad, tendencia y pesos por el cambio de nivel. Un supuesto que no se cumple es un problema solo si se ignora.

**★ ¿Qué es un p-valor?**
La probabilidad de ver una diferencia igual o mayor si en realidad no hubiera ninguna. Un p menor que 0,05 dice que es poco probable que sea casualidad.

**¿Qué es un intervalo de confianza del 95 %?**
El rango donde, con el procedimiento usado, estaría la diferencia real el 95 % de las veces. Si no contiene el cero, la diferencia tiene signo claro.

**¿Por qué Wilcoxon y no la t de Student?**
La t supone que las diferencias son normales, y no lo son (Lilliefors lo rechaza). Wilcoxon solo usa el orden de las diferencias.

**¿Qué es la sobredispersión?**
Que la varianza de las llamadas es mayor que su media: 2,27 veces. En un proceso de Poisson puro serían iguales. Significa que hay variación extra de un día a otro, aparte del azar de las llamadas.

**¿Qué es la autocorrelación y por qué importa?**
Que un día se parece al anterior (0,47 a un día en llamadas). Si se ignora, las pruebas creen tener más información independiente de la que hay y dan p demasiado pequeños. Por eso el bootstrap es por bloques de semanas.

**¿Por qué 0,05 y no 0,01?**
Es el estándar. En la práctica no cambia nada: todos los p relevantes son menores que 0,001.

### Sobre los modelos

**★ ¿Por qué ganó el modelo más simple?**
Porque la demanda de Atención es muy regular: día de la semana, hora, festivo y tendencia explican casi todo. Lo que queda es ruido del propio conteo, que ningún modelo puede predecir. Los modelos complejos se gastan en aprender ese ruido.

**★ ¿Por qué no usar un modelo más moderno, como XGBoost o una red?**
Se probaron en las mismas condiciones y son peores, con significancia: en AHT, XGBoost es peor que la regresión las 28 semanas. SARIMA o una red recurrente pedirían años de historia que no hay.

**¿Qué ventaja práctica tiene la regresión además del error?**
Es interpretable (cada efecto se puede leer: «el lunes es 1,25 veces la media»), se entrena en segundos, es estable y es fácil de mantener y explicar a planificación.

**¿Se podría combinar varios modelos (ensemble)?**
Sí, es una extensión razonable. Pero como los otros son peores en la mayoría de semanas, el promedio difícilmente mejoraría a la regresión sola; habría que probarlo con el mismo backtest.

**★ ¿Por qué en rellamada y no solución no gana claramente ningún modelo?**
Porque son tasas diarias con poca señal: dependen de cosas que el modelo no ve (incidencias, averías, facturas). Con esa información, la logística, la media y los árboles empatan; solo XGBoost, que sobreajusta, es peor con significancia.

**¿Por qué la no solución tiene tan pocas respuestas?**
Solo responde la encuesta en torno al 3 % de las llamadas, así que la tasa diaria se calcula sobre unas pocas decenas o cientos de respuestas y varía mucho de un día a otro.

**¿Qué es la regresión logística de tipologías?**
Reparte las llamadas proyectadas de cada intervalo entre las 12 tipologías más frecuentes. Empata con la proporción histórica (log-loss 2,2002 frente a 2,2004), así que aporta poco por ahora.

### Sobre la validación y los resultados

**★ ¿Por qué el error por intervalo es del 15 % si el diario es del 5 %?**
En un intervalo de 15 minutos entran unas 60–110 llamadas, y el propio conteo tiene mucho ruido. Al sumar el día, ese ruido se compensa. Con una sobredispersión de 2,27, un 15 % está cerca del límite que permiten estos datos.

**★ ¿Por qué se sobrestimó el AHT en noviembre?**
El AHT subió en septiembre y octubre y el modelo proyectó que seguiría. En noviembre se frenó. Les pasó a los cinco modelos. Por eso se reentrena cada mes y se vigila el sesgo.

**¿Un mes bueno no puede ser suerte?**
Sí; por eso la elección no se hace con noviembre sino con 28 semanas de backtest. Noviembre confirma, fuera de muestra, que el error real coincide con el del backtest (15,4 % frente a 15,1 %).

**★ ¿Qué es la banda p10–p90?**
El rango donde cayó el 80 % de los casos reales en el backtest. Si la proyección dice 4.000, lo normal es estar entre unos 3.840 y 4.390. En noviembre cayeron dentro 29 de 30 días.

**¿Qué fiabilidad tiene la predicción de Navidad?**
Los efectos de los días especiales salen de 2 a 5 temporadas; cada día lleva su nivel de confianza. Para días como Nochebuena conviene planificar con la banda, no solo con la cifra central.

### Sobre el negocio y la aplicación

**★ ¿Cómo se usa esto en la operación?**
La proyección por intervalo entra al dimensionamiento: llamadas × AHT da la carga de cada 15 minutos, y con el nivel de servicio objetivo se calcula cuántos agentes hacen falta en cada franja.

**¿Cada cuánto se actualiza?**
Hoy se ejecuta a mano. El siguiente paso es subirla a BigQuery y programarla cada día, reevaluando el modelo cada mes.

**¿Cuánto ahorra?**
No se ha cuantificado en dinero. Lo que sí se mide es el error: un punto menos de error por intervalo reduce los intervalos con exceso o falta de personal. Calcular el ahorro exige cruzar con costes de personal y nivel de servicio, que queda como trabajo futuro.

**¿Sirve para otras colas o marcas?**
El método sí, porque no tiene nada específico de estas colas; habría que reentrenar y volver a validar con sus datos.

### Preguntas difíciles

**«Si un 15 % de error es casi ruido, ¿para qué sirve el modelo?»**
Para que el error sea solo ruido. La media de 4 semanas se equivoca más (16,4 %) y además arrastra sesgo; la regresión quita el sesgo (0,2 % en noviembre) y deja solo lo impredecible. Y el día completo se acierta con un 5 %.

**«¿No eligieron la regresión porque era lo que esperaban?»**
Las hipótesis se fijaron antes, y la H2 decía lo contrario: que los no lineales serían mejores. Se rechazó con datos.

**«¿Por qué confiar en efectos de 2021 si el servicio cambió?»**
Solo se usan efectos relativos (cuánto cae Nochebuena frente a un jueves normal), no niveles. Esos efectos son estables entre años, y donde no lo son la confianza baja y se dice.

**«¿Qué harían si el modelo empieza a fallar?»**
Se vigila el sesgo mensual; si pasa de un umbral, se reentrena o se acorta la vida media de los pesos. Y se puede volver en cualquier momento a la media de 4 semanas como respaldo.

## Glosario rápido

| Término | Qué es |
| --- | --- |
| AHT | Tiempo medio de gestión: espera + conversación + postllamada |
| TMO | AHT + timbre |
| Tramo | La parte de una conversación atendida por un agente |
| Intervalo | Franja de 15 minutos; 65 al día |
| STL | Descomposición en tendencia, efecto semanal y resto |
| Backtest | Simular el pasado: entrenar hasta una fecha y proyectar lo siguiente |
| Bootstrap por bloques | Remuestrear semanas enteras para medir la incertidumbre |
| Wilcoxon | Prueba no paramétrica de diferencias pareadas |
| Holm | Ajuste de p cuando se hacen varias comparaciones |
| Banda p10–p90 | Rango donde cae el 80 % de los casos reales |
| Poisson | Modelo para conteos cuya varianza crece con el nivel |
| Ridge | Regresión que encoge los efectos para no sobreajustar |
| AUC | Capacidad de ordenar casos por riesgo; 0,5 azar, 1 perfecto |
| Sesgo | Si se proyecta sistemáticamente de más (+) o de menos (−) |

## Cifras para memorizar

1.348.326 llamadas analizadas · 14,41 M tramos INBOUND · 82 % atendidos · AHT 698 s · 5 modelos · 28 semanas de backtest · regresión 15,1 % de error en llamadas y 9,4 % en AHT · gana 17 de 28 semanas · p de Holm < 0,001 · noviembre 114.695 proyectadas frente a 114.516 reales (0,2 %) · AHT +3,3 % · 29 de 30 días en la banda · diciembre 109.462 llamadas · Nochebuena 1.923 · Navidad 981.
