# Guion: Predicción de Atención en 20 minutos

3 de diciembre de 2026

## Reparto del tiempo

Veinte minutos en 12 diapositivas: 5:00 de contexto y datos, 9:30 de modelos y validación y 5:30 de resultados. El texto en cursiva es lo que se dice en voz alta; lo que va entre corchetes es lo que haces en pantalla.

| # | Diapositiva | Tiempo | Acumulado |
| --- | --- | --- | --- |
| 1 | Portada | 0:40 | 0:40 |
| 2 | Objetivos | 1:00 | 1:40 |
| 3 | Análisis exploratorio | 1:50 | 3:30 |
| 4 | Tratamiento de datos | 1:30 | 5:00 |
| 5 | Supuestos probados | 1:30 | 6:30 |
| 6 | Modelos y variables | 2:00 | 8:30 |
| 7 | Validación y significancia | 3:00 | 11:30 |
| 8 | Comparación de modelos (28 semanas) | 1:30 | 13:00 |
| 9 | Hipótesis | 1:30 | 14:30 |
| 10 | Noviembre: real frente a proyectado | 2:15 | 16:45 |
| 11 | Diciembre: predicción | 1:45 | 18:30 |
| 12 | Conclusiones | 1:30 | 20:00 |

Si vas justo de tiempo, en la diapositiva 7 enseña solo tres pasos (backtest, bootstrap y Wilcoxon) y deja los otros para las preguntas.

## Bloque 1. Contexto y datos (0:00 a 5:00)

### 1. Portada (0:40)

*«Buenos días. La pregunta de hoy es sencilla: cuántas llamadas va a recibir Atención y cuánto van a durar, cada 15 minutos. Esta curva es el lunes 30 de noviembre: la línea continua es lo que pasó y la discontinua lo que el modelo proyectó un mes antes. Se parecen bastante, y en estos 20 minutos os cuento cómo llegamos ahí.»*

[Señala la curva y luego las cuatro cifras de abajo: 1.348.326 llamadas analizadas, 5 modelos, 5,4 % de error diario y 109.462 llamadas previstas para diciembre.]

### 2. Objetivos (1:00)

*«El objetivo general es proyectar, por intervalo de 15 minutos y por día, las llamadas, el AHT y el TMO de Atención, y elegir el modelo con evidencia estadística, no por intuición. El AHT es espera más conversación más postllamada; el TMO le suma el timbre.»*

[Señala las tres tarjetas en orden:] *«Para llegar ahí hay tres objetivos específicos: conocer y depurar la base, comparar cinco modelos con validación temporal y pruebas de significancia, y validar con el noviembre real antes de proyectar diciembre. La presentación sigue ese orden.»*

### 3. Análisis exploratorio (1:50)

*«Primero, qué es la base. La tabla genesys_cloud_agent_kpi guarda un tramo de agente por fila: 17 millones de filas, 140 columnas y 308 días sin ninguno vacío. El 79 % son entrantes y el 99 % es voz.»*

[Señala la tabla de duraciones:] *«El AHT medio es de 701 segundos y casi todo es conversación. La mediana, 567, queda por debajo de la media porque hay llamadas muy largas.»*

[Señala la columna de la derecha:] *«Y así se comporta la demanda, que es lo que el modelo tiene que capturar. De lunes a viernes entra entre 1,2 y 1,3 veces el día medio; el sábado la mitad y el domingo un tercio. El pico va de 10 a 13 h. Y un festivo entre semana baja las llamadas entre un 61 y un 81 %, por eso lo tratamos como un domingo.»*

### 4. Tratamiento de datos (1:30)

[Deja que se anime el embudo.] *«De la tabla completa a la serie del modelo: de 17 millones de filas pasamos a 1,25 millones del universo de Atención, quitamos 379 duplicados exactos y agregamos por día, intervalo y motivo. Quedan 74.760 filas con 1,35 millones de llamadas.»*

[Recorre las cuatro tarjetas de imputación:] *«Cada variable se imputa a su manera. AHT y TMO no necesitaron nada: no hay tramos sin tiempos. La rellamada a 24 horas, si falta, se pone a 0. La de 72 horas, si falta, significa “no evaluada” y se deja fuera. Y un intervalo sin llamadas se rellena con la media de 4 semanas si hay evidencia; si no, con 0.»*

*«Los atípicos no se recortan: quitar las llamadas de más de dos horas cambia el AHT un 0,01 %. Son llamadas reales.»*

**Transición:** *«Con los datos limpios, había que saber qué podía suponer cada modelo.»*

## Bloque 2. Modelos y validación (5:00 a 14:30)

### 5. Supuestos probados (1:30)

*«Antes de elegir modelos comprobamos cinco supuestos, cada uno con su prueba formal, sobre 327 días sin festivos.»*

[Recorre la tabla fila a fila:]

- *«Normalidad: Kolmogorov-Smirnov, Shapiro-Wilk y Jarque-Bera la rechazan; hay colas pesadas. Por eso las bandas salen del error real y comparamos con pruebas que no suponen normalidad.»*
- *«Homocedasticidad: Breusch-Pagan la rechaza. En llamadas la varianza crece con el volumen, 2,2 veces la media, por eso usamos Poisson; en AHT ponderamos por llamadas.»*
- *«Independencia: Ljung-Box y Durbin-Watson muestran autocorrelación. Por eso validamos en orden temporal y con bootstrap por bloques.»*
- *«Estacionariedad: Dickey-Fuller no encuentra raíz unitaria, pero KPSS detecta el cambio de nivel de marzo en llamadas. Por eso hay tendencia y pesa más lo reciente.»*
- *«Estacionalidad: Kruskal-Wallis la confirma por día de la semana y por hora, con p menor que 0,001. Es lo que más explica las llamadas.»*

### 6. Modelos y variables (2:00)

*«Comparamos cinco modelos con los mismos datos, pesos y validación. Para cada uno veis qué variables usa y qué hace, paso a paso.»*

[Pulsa «Media 4 semanas»:] *«La referencia es lo que haría un planificador a mano: toma el mismo día de la semana e intervalo de las 4 semanas anteriores y los promedia. Para el AHT suma los segundos, Suma_AHT, y los divide entre las llamadas.»*

[Pulsa «Regresión lineal»:] *«La regresión convierte cada día e intervalo en unas 190 columnas: día de la semana, intervalo, cruce día por hora, festivo y tendencia. Aprende un efecto por columna, por ejemplo que el lunes es 1,25 veces el día medio, y para proyectar los suma.»*

[Pulsa «Gradient boosting»:] *«Los árboles usan casi las mismas variables, pero aprenden los cruces solos: 400 árboles en cadena, cada uno corrigiendo el error del anterior.»*

[Señala la tabla de la derecha:] *«Y aquí, de dónde sale cada variable en la tabla: las llamadas son tramos entrantes atendidos; Suma_AHT es hold_time más talk_time más after_call_time; el TMO suma también ringing_time.»*

### 7. Validación y significancia (3:00)

*«Esta es la diapositiva clave: cómo sabemos que el modelo elegido es mejor de verdad. Son seis pasos.»*

[Paso 1, Error por intervalo:] *«Medimos el error en cada intervalo de 15 minutos, que es lo que usa planificación. La regresión se equivoca un 15,1 % en llamadas; la media de 4 semanas, un 16,4 %.»*

[Paso 2, Backtest temporal:] *«Simulamos el uso real: entrenamos solo con el pasado y proyectamos las 4 semanas siguientes, en 28 domingos seguidos. La línea morada, la regresión, va por debajo casi siempre: gana 17 de 28 semanas.»*

[Paso 3, Bootstrap por bloques. Pulsa «Volver a remuestrear» una vez:] *«Remuestreamos semanas enteras miles de veces y miramos la diferencia de error. El 95 % central es el intervalo de confianza, y no toca el cero: la diferencia es real.»*

[Paso 4, Comparación pareada:] *«Semana a semana, con las mismas semanas para todos. Las barras rojas son semanas en que el otro modelo falló más. La media de 4 semanas es peor en 25 de 28.»*

[Paso 5, Wilcoxon y Holm:] *«Wilcoxon comprueba que esas diferencias no son azar, y Holm corrige porque comparamos cuatro modelos a la vez. Todos los p ajustados son menores que 0,001.»*

[Paso 6, Banda p10–p90:] *«Y para planificar damos un rango, no solo una cifra: la banda donde cae normalmente lo real. En noviembre casi todos los días cayeron dentro.»*

[Señala la regla de abajo:] *«La regla es esta: solo decimos que un modelo es mejor si el intervalo no contiene el cero y el p de Holm es menor que 0,05.»*

### 8. Comparación de modelos, 28 semanas (1:30)

*«El resultado: la regresión lineal tiene el menor error en los tres indicadores, 15,1 % en llamadas y 9,4 % en AHT y TMO.»*

[Señala el gráfico de la derecha:] *«Cada punto es la diferencia de otro modelo con la regresión. Todos quedan a la derecha del cero: son peores, y no por azar.»*

[Pulsa la pestaña AHT para mostrarlo también en tiempos.]

### 9. Hipótesis (1:30)

*«El trabajo se resume en cinco hipótesis: tres se aceptan y dos se rechazan.»*

*«La clave es la H2: los modelos no lineales no mejoran a la regresión; se rechaza. Donde sí ayudan es en la rellamada por llamada, H1 y H3: el historial del cliente y del agente predice mejor que la media, y la información de Insights sube el AUC hasta 0,73. Eso sirve para puntuar el riesgo al cerrar la llamada, no para proyectar volumen.»*

**Transición:** *«Ahora, la prueba de fuego: ¿cómo le fue al modelo en noviembre?»*

## Bloque 3. Resultados (14:30 a 20:00)

### 10. Noviembre: real frente a proyectado (2:15)

*«Entrenamos el modelo solo con datos hasta el 31 de octubre y le pedimos el mes entero, como si estuviéramos a 1 de noviembre. En volumen casi clavó el mes: 114.695 llamadas proyectadas frente a 114.516 reales, un 0,2 % de diferencia. El error medio por día fue del 5,4 %.»*

*«Donde falló fue en el AHT: proyectó 713,5 segundos y fueron 690,4, un 3,3 % de más. El modelo arrastró la subida de septiembre y octubre, que en noviembre no continuó. Todos los modelos cometieron ese mismo error.»*

[Haz clic en el miércoles 11/11 en el gráfico; la tabla de abajo se abre en ese día.] *«El peor día fue el miércoles 11: 3.781 llamadas frente a 4.754 proyectadas. Y aquí veis el detalle cada 15 minutos.»*

[Despliega un intervalo y vuelve arriba; no te quedes más de 20 segundos en la tabla.]

### 11. Diciembre: predicción (1:45)

*«Para diciembre reentrenamos con todo hasta el 30 de noviembre. Se esperan 109.462 llamadas, un 4,4 % menos que en noviembre, con un AHT de 690 segundos.»*

[Señala la tabla de días especiales:] *«Navidad es lo difícil. Los 16 días especiales se corrigen con lo que pasó en las temporadas de 2021 a 2025. El día más cargado será el lunes 7, víspera del puente de la Inmaculada, con 5.626 llamadas. Las caídas fuertes: Inmaculada, Nochebuena con 1.923 y Navidad con 981.»*

[Pulsa Nochebuena en la tabla de días especiales para mostrar su detalle por intervalo.]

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
