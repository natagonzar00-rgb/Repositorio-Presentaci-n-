# Proyecciones de Atención (Yoigo · MásMóvil): AHT, TMO, llamadas y tipologías

Paquete del 03/11/2026, puesto al día el 04/11/2026 con la fuente nueva, sacado del proyecto SOLARIS / GAIA para seguir trabajando en otro PC con otro Claude.
Si eres Claude y acabas de recibir esto: lee este fichero entero antes de tocar nada.

## 1. Qué se pidió

Cesar (dueño del proyecto), el 03/11/2026:

> «Proyectar el AHT y el TMO con los datos reales de la consulta de Atención (el caso de uso de Transferencia)… hacerlo en Python y
> luego subirlo a una tabla en BigQuery; mientras tanto, léelo de un Excel… regresión lineal o logística, o la que mejor sea… por
> intervalos de 15 minutos y el diario general… cómo se comporta en el transcurso del día… y cuáles son las tipologías por esos
> intervalos».

Hecho y publicado en la web interna (SOLARIS, hoja `/Portal/Proyecciones?marca=ygmm`). Hoy el script se lanza a mano y deja un Excel;
la web lee ese Excel.

## 2. Qué hay en el .zip

| Ruta | Qué es |
|---|---|
| `Herramientas/proyecciones/proyectar_atencion.py` | El script: consulta, modelos, backtest, proyección y Excel |
| `Herramientas/proyecciones/reales_atencion_15min.sql` | La consulta a BigQuery de los datos reales |
| `App_Data/proyecciones/reales_atencion_15min.csv` | Los reales ya descargados de la fuente nueva (01/01–03/11/2026), para correr sin BigQuery |
| `App_Data/proyecciones/proyecciones_atencion.xlsx` | La última salida (generada el 04/11 con la fuente nueva) |
| `web/` | Las piezas de la web ASP.NET Core (.NET 10) que leen y pintan el Excel |
| `conexiones/BQCOL-sin-token.reg` | El DSN ODBC de BigQuery, sin el token |
| `conexiones/CONEXIONES.md` | Cómo conectar en otro equipo |
| `Herramientas/prueba_proyecciones.py` | Prueba de la hoja web (solo contra localhost) |

No van contraseñas, tokens ni la clave de OpenAI. La proyección no necesita ninguna de ellas: solo el DSN de BigQuery.

## 3. Cómo se ejecuta

Requisitos: Python 3.11+ con `pandas`, `numpy`, `scikit-learn`, `openpyxl`, `holidays` y `pyodbc`.

```bash
pip install pandas numpy scikit-learn openpyxl holidays pyodbc
```

Sin conexión a BigQuery (usa el CSV del paquete):

```bash
python Herramientas/proyecciones/proyectar_atencion.py --sin-consulta
```

Con BigQuery (necesita el DSN `BQCOL`, la VPN corporativa y el driver Simba; ver `conexiones/CONEXIONES.md`):

```bash
python Herramientas/proyecciones/proyectar_atencion.py
```

Opciones: `--dias 14` (horizonte) y `--salida ruta.xlsx`. Las rutas son relativas a la raíz del proyecto (dos carpetas por encima del
script), así que respeta la estructura de carpetas del .zip.

## 4. Los datos 

- **Fuente** (desde el 04/11/2026): `mm-datamart-kd.ATC.genesys_cloud_agent_kpi`. Antes era
  `mo-customer-ops-reporting.CALLS_CHATS.ALL_LLAMADAS_EJECUTIVO_BRUTOS_RELLAMADA`. No tiene exactamente los mismos campos:
  - no trae `AHT` ni `TMO`: se calculan con sus componentes (ver más abajo la definición del 30/11/2026);
  - `start_time` va en UTC: se pasa a `Europe/Madrid` para el intervalo y para el día. `day` es la fecha UTC del inicio, así que
    desde el 30/11/2026 las consultas toman la fecha de `start_time` en hora de España (antes, lo de las 00:00-02:00 caía en el día anterior);
  - la marca es `agent_brand` (antes `agent_brand_norm`);
  - no trae el Motivo 2: se toma de `mo-vendor-management-reporting.JZZBOGOTA.Insights-YGMM` (`Zoom_Motivo_2`) por
    `externalConversationId = conversation_id + '_' + agent_step_order`. `Insights-YGMM` guarda solo ~3 meses: antes de agosto todo
    sale «(sin tipología)», y el modelo de tipologías entrena solo con los días en que eso no pasa del 30 %.
  - Contraste con la vieja: llamadas, AHT y TMO iguales mes a mes al 0,0 % salvo junio (+1,2 %) y julio (+1,9 %), y la nueva llega más al día.
- **Universo**: llamadas entrantes atendidas (`attended_call_kpi = 1`), Yoigo y MásMóvil, las 8 colas de Atención (ATENFIDE), desde el
  01/01/2026 hasta ayer.
- **Grano**: día × intervalo de 15 minutos (`start_time_m`, hora de España) × Motivo 2 (la tipología de DataOrb).
- **AHT** = espera + conversación + postllamada, **sin timbre** (definición decidida el 30/11/2026).
- **TMO** = timbre + espera + conversación + postllamada. Sale ~1 s por encima del AHT porque el timbre medio es de 1 s.
- Hasta el 30/11/2026 era al revés (AHT con timbre, que era la columna `AHT` de la tabla vieja, y TMO sin él): las cifras de esta guía
  anteriores a esa fecha usan esa definición. Si cambia otra vez, se tocan `Suma_AHT` y `Suma_TMO` en el SQL y `COMPONENTES` en `codigo/limpieza.py`.

## 5. Por qué estos modelos

No se eligió el modelo a ojo: el script pone a competir varios y se queda con el que menos se equivoca en datos que no ha visto.

### 5.1 Método de elección (backtest)

1. Se apartan las **últimas 4 semanas** reales (en la corrida del 03/11: 06/10 a 01/11).
2. Cada modelo se entrena con todo lo anterior y proyecta esas 4 semanas.
3. Se mide el error:
   - **error por intervalo**: suma de |proyectado − real| / suma de lo real, ponderado por llamadas en AHT y TMO (un intervalo de 3
     llamadas no pesa lo mismo que uno de 300);
   - **error diario**: el mismo error sobre el total del día.
4. Gana el de menos **error por intervalo** (el de desempate, el diario), porque Cesar pidió explícitamente la curva de 15 minutos.

### 5.2 Candidatos

| Modelo | Por qué está |
|---|---|
| **Regresión lineal (Ridge)** para AHT y TMO; **Poisson** para llamadas | Lo que pidió Cesar. Variables: día de la semana, intervalo, día de la semana × hora, festivo de España y tendencia. Poisson en llamadas porque son conteos (no salen negativas y la varianza crece con el volumen). Ridge regulariza las ~170 variables dummy |
| **Gradient boosting** (`HistGradientBoostingRegressor`) | Recoge interacciones que la lineal no tiene (por ejemplo, el lunes por la mañana distinto del lunes por la tarde más allá de la suma de efectos) |
| **Media estacional de 4 semanas** | La referencia ingenua: mismo día de la semana y mismo intervalo de las últimas 4 semanas. Si un modelo no le gana a esto, no merece la pena |

Todos pesan más lo reciente: media vida de 8 semanas (`MEDIA_VIDA_DIAS = 56`), para que los cambios de operación del año no arrastren.

### 5.3 Resultados del 03/11/2026 (con la fuente vieja)

| Indicador | Modelo | Error intervalo % | Error diario % | Elegido |
|---|---|---|---|---|
| Llamadas | Lineal (Poisson) | 15,54 | 8,57 | |
| Llamadas | **Gradient boosting** | **14,81** | **6,16** | sí |
| Llamadas | Media estacional | 17,87 | 12,29 | |
| AHT | **Lineal (Ridge)** | **8,59** | 3,71 | sí |
| AHT | Gradient boosting | 8,92 | 3,33 | |
| AHT | Media estacional | 9,21 | 3,24 | |
| TMO | **Lineal (Ridge)** | 8,60 | 3,72 | sí (forzado, ver abajo) |
| TMO | Gradient boosting | 8,58 | 2,95 | |
| TMO | Media estacional | 9,23 | 3,25 | |

Lectura:
- **Llamadas → gradient boosting**: gana con claridad en los dos errores. El volumen tiene interacciones fuertes (día × franja,
  festivos) que los árboles captan mejor.
- **AHT → regresión lineal (Ridge)**: es la mejor en el intervalo, que es lo que se pidió. En el diario la media estacional queda algo
  mejor (3,24 frente a 3,71): el AHT del día es muy estable y casi cualquier media lo clava; lo difícil es la forma dentro del día.
- **TMO → el mismo modelo que el AHT, a propósito.** En el intervalo empatan (8,58 frente a 8,60), pero con modelos distintos el TMO
  proyectado salía **por encima** del AHT (761 s frente a 715 s el 03/11), cosa imposible porque, con la definición de entonces, el TMO era
  el AHT menos el timbre (desde el 30/11/2026 es el AHT más el timbre; la regla sigue igual). Por
  coherencia, `elegir()` fuerza `elegido["TMO"] = elegido["AHT"]`.
- **Con la fuente nueva (04/11)** ganan los mismos: llamadas gradient boosting (15,13 % / 6,81 %), AHT y TMO la lineal (8,49 % / 3,51 % y
  8,51 % / 3,52 %). Tipologías: log-loss 2,1971 frente a 2,1988, acierto 45,7 %.
- **Las diferencias son pequeñas** (menos de 1 punto entre lineal y boosting en AHT). Si en otra corrida gana otro, el script lo elige
  solo; no hay nada fijo salvo la regla del TMO.

### 5.4 Tipologías

- **Modelo**: regresión logística multinomial, P(Motivo 2 | día de la semana, intervalo, tendencia), sobre las últimas 16 semanas, con
  las 12 tipologías que más pesan y «Otras». Es la «logística» que pidió Cesar y es la forma natural de proyectar una proporción entre
  categorías por franja.
- **Comparada con** la proporción histórica del intervalo (últimas 4 semanas), por log-loss ponderado por llamadas.
- **Resultado**: log-loss 2,2002 frente a 2,2004. **Empata con lo simple**: la mezcla de tipologías por franja es muy estable y la
  logística no aporta información. Acierta la tipología principal del intervalo en el 42 % de los casos.
- Se dejó la logística porque es lo que se pidió y no es peor; si se quiere algo más ligero, la proporción histórica da lo mismo.

### 5.5 Ajustes que salieron al probar

- **Días a medio cargar**: el último día suele llegar incompleto (el 02/11 a las 06:55 traía hasta las 18:00 y un 25 % menos). Con él
  dentro, las llamadas proyectadas salían un 20 % bajas. El script quita del final los días por debajo del 85 % de la mediana de su
  mismo día de la semana en las 4 semanas anteriores (salvo festivos) y lo dice en la hoja Resumen.
- **Intervalos**: solo los que tienen al menos 20 llamadas en total en las últimas 8 semanas (65 intervalos, de 07:45 a 23:45).
- **Banda de confianza**: percentiles 10 y 90 del cociente real / proyectado en el backtest, por hora (intervalos) y por día (diario).
  Para el AHT salió asimétrica (715–770 s el 03/11): en el backtest lo real quedó algo por encima de lo proyectado.

## 6. El Excel de salida

Fechas como texto `aaaa-mm-dd` (la web las lee así). Se escribe en un `.tmp.xlsx` y luego sustituye al fichero, para que la web nunca
lea uno a medias.

| Hoja | Contenido |
|---|---|
| Resumen | Clave / Valor: fechas, modelos elegidos, días descartados, definiciones |
| Diario | Fecha, Tipo (Real / Proyección), Llamadas, AHT, TMO y sus `_bajo` / `_alto` (90 días reales + 14 proyectados) |
| Intervalos | Lo mismo por intervalo de 15 min, más Tipologia_principal y Proporcion_principal |
| Tipologias | Fecha, Intervalo, Llamadas, Tipologia, Proporcion |
| Perfil | Dia_semana (1 = lunes), Intervalo, Llamadas_media, AHT, TMO de las últimas 8 semanas |
| Modelos | La tabla del backtest de §5.3 y §5.4 |

## 7. La parte web (`web/`)

ASP.NET Core MVC, .NET 10. Las piezas:

- `Service/ProyeccionesAtencion.cs`: singleton que lee el Excel (ruta `Proyecciones:Atencion`, por defecto
  `App_Data/proyecciones/proyecciones_atencion.xlsx`) y lo relee si cambia la fecha del fichero.
- `Service/LectorXlsx.cs`: lector de .xlsx sin paquetes NuGet (ZipArchive + XML).
- `Models/ProyeccionAtencion.cs`: los registros y el view model.
- `Controllers/PortalController.cs`: la acción `Proyecciones(marca, dia, gran)`.
- `Views/Portal/Proyecciones.cshtml`, `_ProyeccionAtencion.cshtml` y `_Proyecciones.cshtml`: la hoja y la tarjeta del menú.
- `wwwroot/css/proyecciones.css` y `proyecciones-atencion.css`.
- Registro en `Program.cs`: `builder.Services.AddSingleton<ProyeccionesAtencion>();`.

Gráficas en SVG generado en el servidor, sin librerías ni CDN (la red corporativa los bloquea). Usa los tokens de color del proyecto
(`tema.css`, no incluido): fuera de SOLARIS hará falta definir `--s-*` y `--marca` o sustituirlos.

## 8. Pendiente

1. **Subir la proyección a una tabla de BigQuery** (lo que pidió Cesar como destino final). Propuesta: una tabla por hoja
   (`Proy_Atencion_Intervalos`, `Proy_Atencion_Diario`, `Proy_Atencion_Tipologias`) en el dataset `JZZBOGOTA` de
   `mo-vendor-management-reporting`, reescrita en cada corrida, con la columna `Generado`. Con el ODBC es lento para cargar: mejor
   `google-cloud-bigquery` con `load_table_from_dataframe` si en el otro PC hay credenciales de servicio.
2. **Programar el script cada día**, después de que se cargue la tabla de origen (de madrugada). Hoy se lanza a mano.
3. **Confirmar con Cesar qué es el TMO** (§4).
4. Si se quiere mejorar tipologías: probar con más historia o con variables de campaña; con las actuales no hay ganancia.

## 9. Reglas del proyecto que conviene mantener

- Todo en español: código, comentarios, interfaz y respuestas.
- Contrastar cualquier cifra con BigQuery antes de darla por buena.
- Nunca dos consultas ODBC a la vez en el mismo proceso: el driver Simba aborta.
- El primer intento de conexión a BigQuery falla a menudo; el script ya reintenta 3 veces.
- Sin emojis; colores solo con los tokens del proyecto.
