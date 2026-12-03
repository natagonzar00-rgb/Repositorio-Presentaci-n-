# Guion: Predicción de Atención en 20 minutos

3 de diciembre de 2026

## Reparto del tiempo

Veinte minutos en 12 diapositivas: 5:00 de contexto y datos, 9:00 de modelos y validación y 6:00 de resultados. El texto en cursiva es lo que se dice en voz alta; lo que va entre corchetes es lo que haces en pantalla.

| # | Diapositiva | Tiempo | Acumulado |
| --- | --- | --- | --- |
| 1 | Título | 0:20 | 0:20 |
| 2 | Introducción | 0:30 | 0:50 |
| 3 | Objetivos | 0:50 | 1:40 |
| 4 | Análisis exploratorio | 1:50 | 3:30 |
| 5 | Tratamiento de datos | 1:30 | 5:00 |
| 6 | Hipótesis | 1:45 | 6:45 |
| 7 | Supuestos probados | 1:30 | 8:15 |
| 8 | Modelos y variables | 2:00 | 10:15 |
| 9 | Validación y significancia | 3:45 | 14:00 |
| 10 | Noviembre: real frente a proyectado | 2:30 | 16:30 |
| 11 | Diciembre: predicción | 2:00 | 18:30 |
| 12 | Conclusiones | 1:30 | 20:00 |

Si vas justo de tiempo, en la diapositiva 9 enseña solo tres pasos (backtest, bootstrap y Wilcoxon) y deja los otros para las preguntas.

## Bloque 1. Contexto y datos (0:00 a 5:00)

### 1. Título (0:20)

*«Buenos días. Este es el proyecto de analítica predictiva sobre el servicio de Atención: cuántas llamadas va a recibir y cuánto van a durar, cada 15 minutos.»*

### 2. Introducción (0:30)

*«Esta curva es el lunes 30 de noviembre: la línea continua es lo que pasó y la discontinua lo que el modelo proyectó un mes antes. Se parecen bastante, y en estos 20 minutos os cuento cómo llegamos ahí.»*

[Señala las cuatro cifras de abajo: 1.348.326 llamadas analizadas, 5 modelos, 5,4 % de error diario y 109.462 llamadas previstas para diciembre.]

### 3. Objetivos (0:50)

*«El objetivo general es proyectar, por intervalo de 15 minutos y por día, las llamadas, el AHT y el TMO de Atención, y elegir el modelo con evidencia estadística, no por intuición. El AHT es espera más conversación más postllamada; el TMO le suma el timbre.»*

[Señala las tres tarjetas en orden:] *«Para llegar ahí hay tres objetivos específicos: conocer y depurar la base, comparar cinco modelos con validación temporal y pruebas de significancia, y validar con el noviembre real antes de proyectar diciembre. La presentación sigue ese orden.»*

### 4. Análisis exploratorio (1:50)

*«Primero, qué es la base. La tabla genesys_cloud_agent_kpi guarda un tramo de agente por fila. Analizamos solo las llamadas entrantes, INBOUND, de este año, del 1 de enero al 30 de noviembre: 14,4 millones de tramos en 334 días, sin ninguno vacío. El 82 % se atiende y el 99 % es voz.»*

[Señala la tabla de duraciones:] *«El AHT medio es de 698 segundos y casi todo es conversación. La mediana, 564, queda por debajo de la media porque hay llamadas muy largas.»*

[Señala la columna de la derecha:] *«Y así se comporta la demanda, que es lo que el modelo tiene que capturar. De lunes a viernes entra entre 1,2 y 1,3 veces el día medio; el sábado la mitad y el domingo un tercio. El pico va de 10 a 13 h. Y un festivo entre semana baja las llamadas entre un 61 y un 81 %, por eso lo tratamos como un domingo.»*

### 5. Tratamiento de datos (1:30)

[Deja que se anime el embudo.] *«De los tramos INBOUND a la serie del modelo: de 14,4 millones nos quedamos con 11,8 millones atendidos, y de ellos con 1,35 millones de las 8 colas de Atención. Quitamos 379 duplicados exactos y agregamos por día, intervalo y motivo. Quedan 74.760 filas con 1.348.326 llamadas, la misma cifra de la portada.»*

[Recorre las cuatro tarjetas de imputación:] *«Cada variable se imputa a su manera. AHT y TMO no necesitaron nada: no hay tramos sin tiempos. La rellamada a 24 horas, si falta, se pone a 0. La de 72 horas, si falta, significa “no evaluada” y se deja fuera. Y un intervalo sin llamadas se rellena con la media de 4 semanas si hay evidencia; si no, con 0.»*

*«Los atípicos no se recortan: quitar las llamadas de más de dos horas cambia el AHT un 0,01 %. Son llamadas reales.»*

**Transición:** *«Con los datos limpios, esto es lo que queríamos contrastar.»*

## Bloque 2. Modelos y validación (5:00 a 14:00)

### 6. Hipótesis (1:45)

*«El trabajo contrasta cinco hipótesis. Las adelanto con su veredicto, y en las siguientes diapositivas os enseño cómo se llegó a cada uno: tres se aceptan y dos se rechazan.»*

*«La clave es la H2: que los modelos no lineales mejorarían a la regresión. Se rechaza. Donde sí ayudan es en la rellamada por llamada, H1 y H3: el historial del cliente y del agente predice mejor que la media, y la información de Insights sube el AUC hasta 0,73. Eso sirve para puntuar el riesgo al cerrar la llamada, no para proyectar volumen.»*

[Señala la regla de arriba:] *«Y una regla para todas: una diferencia solo cuenta si su intervalo del 95 % no contiene el cero y el p de Holm es menor que 0,05.»*

**Transición:** *«Para contrastarlas con rigor, primero había que saber qué podía suponer cada modelo.»*

### 7. Supuestos probados (1:30)

*«Antes de elegir modelos comprobamos cinco supuestos, cada uno con su prueba formal, sobre 327 días sin festivos.»*

[Pulsa cada supuesto arriba; a la izquierda sale la prueba, su hipótesis nula y el p, y a la derecha la gráfica que lo explica:]

- [Normalidad, histograma:] *«Kolmogorov-Smirnov con corrección de Lilliefors rechaza la normalidad, con p de 0,001 en llamadas. Se ve en la gráfica: hay más días en los extremos que en la curva normal. Por eso las bandas salen del error real y comparamos con pruebas que no suponen normalidad.»*
- [Homocedasticidad, nube de puntos:] *«Breusch-Pagan la rechaza. Cada punto es un intervalo: cuantas más llamadas, más varía, 2,3 veces la media. Por eso usamos Poisson; en AHT ponderamos por llamadas.»*
- [Independencia, autocorrelación:] *«Ljung-Box y Durbin-Watson muestran autocorrelación: las barras se salen de la banda del azar los primeros días. Por eso validamos en orden temporal y con bootstrap por bloques.»*
- [Estacionariedad, serie diaria:] *«Dickey-Fuller no encuentra raíz unitaria, pero KPSS detecta el cambio de nivel del 12 de marzo, la línea vertical. Por eso hay tendencia y pesa más lo reciente.»*
- [Estacionalidad, barras por día y por hora:] *«Kruskal-Wallis la confirma por día de la semana y por hora, con p menor que 0,001. El lunes entra cuatro veces lo del domingo.»*

[Abajo del todo se elige el indicador: los seis KPIs probados tienen sus pruebas y gráficas. Si hay tiempo, cambia a AHT o TMO para enseñar que son estacionarios, y a rellamada 72 h, que es la única normal.]

*«Lo mismo vale para los seis indicadores: en todos hay heterocedasticidad, autocorrelación y estacionalidad. Las diferencias: la rellamada a 72 horas sí es normal, y las dos rellamadas no son estacionarias porque bajan en el año, de un 14 a un 11 % la de 24 horas.»*

### 8. Modelos y variables (2:00)

*«Comparamos cinco modelos con los mismos datos, pesos y validación. Para cada uno veis qué variables usa y qué hace, paso a paso.»*

[Pulsa «Media 4 semanas»:] *«La referencia es lo que haría un planificador a mano: toma el mismo día de la semana e intervalo de las 4 semanas anteriores y los promedia. Para el AHT suma los segundos, Suma_AHT, y los divide entre las llamadas.»*

[Pulsa «Regresión lineal»:] *«La regresión convierte cada día e intervalo en unas 190 columnas: día de la semana, intervalo, cruce día por hora, festivo y tendencia. Aprende un efecto por columna, por ejemplo que el lunes es 1,25 veces el día medio, y para proyectar los suma.»*

[Pulsa «Gradient boosting»:] *«Los árboles usan casi las mismas variables, pero aprenden los cruces solos: 400 árboles en cadena, cada uno corrigiendo el error del anterior.»*

[Señala la tabla de la derecha:] *«Y aquí, de dónde sale cada variable en la tabla: las llamadas son tramos entrantes atendidos; Suma_AHT es hold_time más talk_time más after_call_time; el TMO suma también ringing_time.»*

### 9. Validación y significancia (3:45)

*«Esta es la diapositiva clave: cómo sabemos que el modelo elegido es mejor de verdad. Son seis pasos.»*

[Paso 1, Error por intervalo:] *«Medimos el error en cada intervalo de 15 minutos, que es lo que usa planificación. La regresión se equivoca un 15,1 % en llamadas; la media de 4 semanas, un 16,4 %.»*

[Paso 2, Backtest temporal:] *«Simulamos el uso real: entrenamos solo con el pasado y proyectamos las 4 semanas siguientes, en 28 domingos seguidos. La línea azul, la regresión, va por debajo casi siempre: gana 17 de 28 semanas.»*

[Paso 3, Bootstrap por bloques. Pulsa «Volver a remuestrear» una vez:] *«Remuestreamos semanas enteras miles de veces y miramos la diferencia de error. El 95 % central es el intervalo de confianza, y no toca el cero: la diferencia es real.»*

[Paso 4, Comparación pareada:] *«Semana a semana, con las mismas semanas para todos. Las barras rojas son semanas en que el otro modelo falló más. La media de 4 semanas es peor en 25 de 28.»*

[Paso 5, Wilcoxon y Holm:] *«Wilcoxon comprueba que esas diferencias no son azar, y Holm corrige porque comparamos cuatro modelos a la vez. Todos los p ajustados son menores que 0,001.»*

[Paso 6, Banda p10–p90:] *«Y para planificar damos un rango, no solo una cifra: la banda donde cae normalmente lo real. En noviembre casi todos los días cayeron dentro.»*

[Señala el recuadro de abajo:] *«Conclusión: la regresión lineal es el modelo elegido, con el menor error en los tres indicadores, 15,1 % en llamadas y 9,4 % en AHT y TMO. Y la regla es esta: solo decimos que un modelo es mejor si el intervalo no contiene el cero y el p de Holm es menor que 0,05.»*

[Cambia el indicador a Rellamada 24 h en el paso 5:] *«En rellamada y no solución, que son tasas diarias, la logística empata con la media y con los árboles; solo XGBoost es peor con significancia. Ahí la información limita aún más.»*

**Transición:** *«Ahora, la prueba de fuego: ¿cómo le fue al modelo en noviembre?»*

## Bloque 3. Resultados (14:00 a 20:00)

### 10. Noviembre: real frente a proyectado (2:30)

*«Entrenamos el modelo solo con datos hasta el 31 de octubre y le pedimos el mes entero, como si estuviéramos a 1 de noviembre. En volumen casi clavó el mes: 114.695 llamadas proyectadas frente a 114.516 reales, un 0,2 % de diferencia. El error medio por día fue del 5,4 %.»*

*«Donde falló fue en el AHT: proyectó 713,5 segundos y fueron 690,4, un 3,3 % de más. El modelo arrastró la subida de septiembre y octubre, que en noviembre no continuó. Todos los modelos cometieron ese mismo error.»*

[Haz clic en el miércoles 11/11 en el gráfico; la tabla de abajo se abre en ese día.] *«El peor día fue el miércoles 11: 3.781 llamadas frente a 4.754 proyectadas. Y aquí veis el detalle cada 15 minutos.»*

[Despliega un intervalo y vuelve arriba; no te quedes más de 20 segundos en la tabla.]

[Cambia arriba a Rellamada 24 h:] *«Y las tasas también: la rellamada a 24 horas fue un 10,8 % y se proyectó un 10,6 %; la de 72 horas, 21,8 % frente a 21,8 %; y la no solución, 16,9 % frente a 17,0 %.»*

### 11. Diciembre: predicción (2:00)

*«Para diciembre reentrenamos con todo hasta el 30 de noviembre. Se esperan 109.462 llamadas, un 4,4 % menos que en noviembre, con un AHT de 690 segundos.»*

[Señala la tabla de días especiales:] *«Navidad es lo difícil. Los 16 días especiales se corrigen con lo que pasó en las temporadas de 2021 a 2025. El día más cargado será el lunes 7, víspera del puente de la Inmaculada, con 5.626 llamadas. Las caídas fuertes: Inmaculada, Nochebuena con 1.923 y Navidad con 981.»*

[Pulsa Nochebuena en la tabla de días especiales para mostrar su detalle por intervalo.]

*«Para las tasas se espera una rellamada a 24 horas en torno al 10,7 %, a 72 horas en torno al 22,3 % y una no solución en torno al 16,5 %.»* [Cambia el indicador arriba si lo preguntan.]

### 12. Conclusiones (1:30)

[Recorre las tres cifras de arriba:] *«Tres ideas para quedarse. Una: la regresión lineal es el modelo elegido; gana 17 de 28 semanas y no por azar. Dos: en noviembre acertó el volumen, con un 0,2 % de diferencia, pero sobrestimó el AHT un 3 %, algo a vigilar. Tres: diciembre trae 109.462 llamadas con caídas fuertes en los festivos.»*

[Señala la frase del centro:] *«Y una lección: la información limita más que el algoritmo. Un 15 % de error por intervalo está cerca del ruido del propio conteo; para bajarlo hacen falta datos nuevos, no un modelo más complejo.»*

[Recorre los cuatro pasos:] *«Los próximos pasos: subir la proyección a BigQuery, programarla cada día, reevaluar el modelo cada mes e incorporar incidencias, averías y facturas. Gracias, ¿preguntas?»*

## Preguntas probables

**¿Por qué el error por intervalo es del 15 % si el diario es del 5 %?**
En un intervalo de 15 minutos entran unas 60 llamadas y el propio conteo tiene mucho ruido (sobredispersión de 2,2). Al sumar el día ese ruido se compensa. Un 15 % está cerca del límite que permiten estos datos.

**¿Por qué no usar un modelo más moderno, como XGBoost o una red?**
Los probamos con las mismas condiciones y son peores, con significación estadística: en AHT, XGBoost es peor que la regresión las 28 semanas. El patrón es tan regular que la regresión lo recoge entero. SARIMA o una red recurrente pedirían años de historia que no tenemos.

**¿Qué diferencia hay entre el bootstrap y Wilcoxon?**
El bootstrap da el tamaño de la diferencia y su intervalo de confianza; Wilcoxon da la probabilidad de que la diferencia sea azar. Usamos los dos y además corregimos con Holm porque comparamos cuatro modelos a la vez.

**¿Por qué se sobrestimó el AHT en noviembre?**
El AHT subió en septiembre y octubre y el modelo proyectó que seguiría subiendo. En noviembre se frenó. Por eso conviene reevaluar cada mes y vigilar el sesgo.

**¿Qué fiabilidad tiene la predicción de Navidad?**
Los efectos de los días especiales salen de 2 a 5 temporadas anteriores; cada día lleva su nivel de confianza en la tabla. Para días como Nochebuena conviene planificar con la banda p10–p90, no solo con la cifra central.

**¿Qué es la banda p10–p90?**
El rango donde cayó el 80 % de los casos reales en el backtest. Si la proyección dice 4.000, lo normal es estar entre el borde bajo y el alto de la banda.

**¿Cada cuánto se actualiza?**
Hoy se ejecuta a mano. El siguiente paso es subirla a BigQuery y programarla cada día.
