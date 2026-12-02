# Guion: Predicción de Atención en 20 minutos

2 de diciembre de 2026

## Reparto del tiempo

Veinte minutos en 16 diapositivas: 4:30 de contexto, 3:45 de calidad de datos, 7:15 de modelos y 4:30 de resultados. El texto en cursiva es lo que se dice en voz alta; lo que va entre corchetes es lo que haces en pantalla.

| # | Diapositiva | Tiempo | Acumulado |
| --- | --- | --- | --- |
| 1 | Portada | 0:40 | 0:40 |
| 2 | Objetivo y alcance | 0:50 | 1:30 |
| 3 | Descripción de la base | 1:00 | 2:30 |
| 4 | Volumen diario | 1:00 | 3:30 |
| 5 | Semana y hora | 1:00 | 4:30 |
| 6 | Datos nulos | 1:00 | 5:30 |
| 7 | Tratamiento de nulos, duplicados y atípicos | 1:15 | 6:45 |
| 8 | Supuestos probados | 1:30 | 8:15 |
| 9 | Modelos y fórmulas | 1:30 | 9:45 |
| 10 | Por qué estos modelos | 1:45 | 11:30 |
| 11 | Métricas y método de selección | 1:15 | 12:45 |
| 12 | Comparación de modelos (28 semanas) | 1:30 | 14:15 |
| 13 | Hipótesis y rellamada | 1:15 | 15:30 |
| 14 | Noviembre: real frente a proyectado | 2:00 | 17:30 |
| 15 | Diciembre: predicción | 1:30 | 19:00 |
| 16 | Conclusiones | 1:00 | 20:00 |

Si vas justo de tiempo, recorta las diapositivas 6 y 7 a 45 segundos cada una: el público suele preguntar más por los resultados que por la limpieza.

## Bloque 1. Contexto y datos (0:00 a 4:30)

### 1. Portada (0:40)

*«Buenos días. La pregunta de hoy es sencilla: cuántas llamadas va a recibir Atención y cuánto van a durar, cada 15 minutos. Esta curva es el lunes 30 de noviembre: la línea continua es lo que pasó y la discontinua lo que el modelo proyectó un mes antes. Se parecen bastante, y en estos 20 minutos os cuento cómo llegamos ahí.»*

[Señala la curva y luego las cuatro cifras de abajo: 1.348.326 llamadas analizadas, 5 modelos, 5,4 % de error diario y 109.462 llamadas previstas para diciembre.]

### 2. Objetivo y alcance (0:50)

*«Proyectamos tres indicadores: llamadas, AHT y TMO. El AHT es espera más conversación más postllamada; el TMO añade el timbre, así que sale un segundo por encima. Partimos de una tabla de 17 millones de filas y nos quedamos con las entrantes atendidas de las 8 colas de Atención: 1,25 millones de filas, el 7 % de la tabla.»*

[Recorre el flujo de filtros de izquierda a derecha.]

### 3. Descripción de la base (1:00)

*«Cada fila es un tramo de agente. Son 140 columnas y 308 días sin ningún día vacío. El 99 % es voz. Lo importante para el modelo está a la derecha: el AHT medio es de 701 segundos y casi todo es conversación. La mediana, 567, es más baja que la media porque hay llamadas muy largas.»*

### 4. Volumen diario (1:00)

*«Así se ve el año. Las llamadas bajan de unas 4.400 al día en enero a 3.350 en julio y se recuperan en otoño. Hay un salto de nivel el 12 de marzo, una caída del 15 %, que el modelo tiene que tener en cuenta. Los círculos son festivos: siempre hunden el volumen.»*

[Pulsa la pestaña AHT:] *«El AHT estuvo estable en unos 685 segundos y sube desde septiembre.»*

### 5. Semana y hora (1:00)

*«Esta es la estacionalidad que el modelo tiene que capturar. De lunes a viernes se recibe entre 1,2 y 1,3 veces el día medio; el sábado la mitad y el domingo un tercio. El pico es de 10 a 13 h. Y los festivos entre semana bajan las llamadas entre un 61 y un 81 %, por eso los tratamos como domingos.»*

**Transición:** *«Antes de modelar, había que saber si los datos eran fiables.»*

## Bloque 2. Calidad de datos y supuestos (4:30 a 8:15)

### 6. Datos nulos (1:00)

*«El 47 % de las celdas está vacío, que suena alarmante pero no lo es. Casi todos son nulos estructurales: el campo solo existe si pasa algo, como una rellamada, una encuesta o un desborde. Lo que importa: en el universo de la proyección no hay ningún tramo sin tiempos, así que AHT y TMO no tienen nada que imputar.»*

[Señala la barra corta de abajo:] *«El único nulo relevante es la rellamada a 72 horas: un 12 % de las llamadas.»*

### 7. Tratamiento de nulos, duplicados y atípicos (1:15)

*«Las reglas se aplican en este orden: duplicados, tiempos y rellamada. Los duplicados venían casi todos de dos días cargados dos veces, el 28 de junio y el 4 de julio, que aparecían con más del doble de volumen. Los atípicos no se recortan: quitar las llamadas de más de dos horas cambia el AHT un 0,01 %. Son llamadas reales.»*

### 8. Supuestos probados (1:30)

*«Antes de elegir modelos comprobamos qué supone cada uno. Tres resultados mandan sobre todo lo demás:»*

- *«Las llamadas tienen más varianza que la que supone Poisson, 2,2 veces la media. Por eso las bandas de confianza salen del error real del backtest, no de la teoría.»*
- *«El nivel no es estable: hay un salto en marzo. Por eso pesa más lo reciente, con una media vida de 56 días.»*
- *«Las observaciones no son independientes. Por eso validamos siempre en orden temporal y con bootstrap por bloques de días.»*

*«Además comprobamos que la hora está bien convertida a hora de España y que tratar los festivos como domingos baja su error del 45 % al 13 %.»*

**Transición:** *«Con los datos limpios y los supuestos claros, pasamos a los modelos.»*

## Bloque 3. Modelos y elección (8:15 a 15:30)

### 9. Modelos y fórmulas (1:30)

*«Comparamos cinco modelos con las mismas variables, los mismos datos y la misma validación, para que sea justo. La referencia es la media de las 4 últimas semanas: lo que haría un planificador a mano. Después, la regresión lineal: Poisson para llamadas, porque son conteos, y Ridge para AHT y TMO. Y tres modelos más flexibles: gradient boosting, XGBoost y una red neuronal.»*

[Pulsa la pestaña «Regresión lineal» y señala la fórmula común de abajo:] *«Todos pesan más lo reciente: un dato de hace 56 días cuenta la mitad que uno de hoy.»*

### 10. Por qué estos modelos (1:45)

*«Los elegimos por lo que exigían los datos.»* [Señala las cuatro tarjetas:] *«Conteos que no pueden ser negativos, un patrón día por intervalo muy marcado, solo 11 meses de historia con un salto en marzo y un uso diario en planificación, que obliga a entrenar en minutos y a poder explicarlo.»*

[Baja a la tabla:] *«Cada modelo responde a una pregunta. La media nos dice si la complejidad compensa. La regresión es interpretable: cada coeficiente es el efecto de un día, una hora o un festivo. Los árboles y la red comprueban si hay patrones que la regresión no capta. Spoiler: no los hay.»*

[Si sobra tiempo, menciona la tarjeta de otras familias:] *«SARIMA o una red recurrente piden años de historia que no tenemos.»*

### 11. Métricas y método de selección (1:15)

*«La métrica principal es el error por intervalo de 15 minutos, porque eso es lo que planificación usa. El error diario desempata y el sesgo nos dice si proyectamos de más o de menos.»*

*«Y lo más importante: no basta con que un modelo tenga menos error en una prueba. Probamos en 28 semanas, calculamos intervalos de confianza con bootstrap y corregimos por comparaciones múltiples. Solo decimos que un modelo es mejor si la diferencia es estadísticamente real.»*

### 12. Comparación de modelos, 28 semanas (1:30)

*«Este es el resultado. La regresión lineal tiene el menor error en los tres indicadores: 15,1 % en llamadas y 9,4 % en AHT y TMO. Gana 17 de 28 semanas.»*

[Señala el gráfico de la derecha:] *«Cada punto es la diferencia de otro modelo con la regresión. Todos quedan a la derecha del cero y su intervalo no lo toca: son peores, y no por azar.»*

[Pulsa la pestaña AHT para mostrarlo también en tiempos.]

### 13. Hipótesis y rellamada (1:15)

*«Resumimos el trabajo en seis hipótesis. La clave es la H2: los modelos complejos no mejoran a la lineal. Se rechaza.»*

[Señala el gráfico de AUC:] *«Donde sí ayudan los árboles es en la rellamada por llamada: el gradient boosting llega a un AUC de 0,68 frente a 0,54 de la referencia, y a 0,73 si añadimos información de Insights. Sirve para puntuar el riesgo al terminar la llamada, no para proyectar volumen.»*

**Transición:** *«Ahora, la prueba de fuego: ¿cómo le fue al modelo en noviembre?»*

## Bloque 4. Resultados (15:30 a 20:00)

### 14. Noviembre: real frente a proyectado (2:00)

*«Entrenamos el modelo solo con datos hasta el 31 de octubre y le pedimos el mes entero, como si estuviéramos a 1 de noviembre. En volumen casi clavó el mes: 114.695 llamadas proyectadas frente a 114.516 reales, un 0,2 % de diferencia. El error medio por día fue del 5,4 %.»*

*«Donde falló fue en el AHT: proyectó 713,5 segundos y fueron 690,4, un 3,3 % de más. El modelo arrastró la subida de septiembre y octubre, que en noviembre no continuó. Todos los modelos cometieron ese mismo error.»*

[Haz clic en el miércoles 11/11 en el gráfico; la tabla de abajo se abre en ese día.] *«El peor día fue el miércoles 11: 3.781 llamadas frente a 4.754 proyectadas. Y aquí veis el detalle cada 15 minutos.»*

[Despliega un intervalo y vuelve arriba; no te quedes más de 20 segundos en la tabla.]

### 15. Diciembre: predicción (1:30)

*«Para diciembre reentrenamos con todo hasta el 30 de noviembre. Se esperan 109.462 llamadas, un 4,4 % menos que en noviembre, con un AHT de 690 segundos.»*

[Señala la tabla de días especiales:] *«Navidad es lo difícil. Los 16 días especiales se corrigen con lo que pasó en las temporadas de 2021 a 2025. El día más cargado será el lunes 7, víspera del puente de la Inmaculada, con 5.626 llamadas. Las caídas fuertes: Inmaculada, Nochebuena con 1.923 y Navidad con 981.»*

[Pulsa Nochebuena en la tabla de días especiales para mostrar su detalle por intervalo.]

### 16. Conclusiones (1:00)

*«Tres ideas para quedarse. Una: la regresión lineal es el modelo elegido, con evidencia estadística y no por intuición. Dos: en noviembre acertó el volumen y sobrestimó el AHT un 3 %, algo a vigilar. Tres: la información limita más que el algoritmo. Para mejorar no hace falta un modelo más complejo, sino datos nuevos, como incidencias, averías o facturas.»*

*«Los próximos pasos son subir la proyección a BigQuery, programarla cada día y reevaluar el modelo cada mes. Gracias, ¿preguntas?»*

## Preguntas probables

**¿Por qué el error por intervalo es del 15 % si el diario es del 5 %?**
En un intervalo de 15 minutos entran unas 60 llamadas y el propio conteo tiene mucho ruido (sobredispersión de 2,2). Al sumar el día ese ruido se compensa. Un 15 % está cerca del límite que permiten estos datos.

**¿Por qué no usar un modelo más moderno, como XGBoost o una red?**
Los probamos con las mismas condiciones y son peores, con significación estadística: en AHT, XGBoost tiene 1,3 puntos más de error que la regresión. El patrón es tan regular que la regresión lo recoge entero.

**¿Por qué se sobrestimó el AHT en noviembre?**
El AHT subió en septiembre y octubre y el modelo proyectó que seguiría subiendo. En noviembre se frenó. Por eso conviene reevaluar cada mes y vigilar el sesgo.

**¿Qué fiabilidad tiene la predicción de Navidad?**
Los efectos de los días especiales salen de 2 a 5 temporadas anteriores; cada día lleva su nivel de confianza en la tabla. Para días como Nochebuena conviene planificar con la banda p10–p90, no solo con la cifra central.

**¿Qué es la banda p10–p90?**
El rango donde cayó el 80 % de los casos reales en el backtest. Si la proyección dice 4.000, lo normal es estar entre el borde bajo y el alto de la banda.

**¿Cada cuánto se actualiza?**
Hoy se ejecuta a mano. El siguiente paso es subirla a BigQuery y programarla cada día.
