# Conexiones

Solo hace falta **BigQuery** para la proyección. No van contraseñas ni tokens en este paquete.

## BigQuery por ODBC (DSN `BQCOL`)

- Driver: **Simba ODBC Driver for Google BigQuery**, 64 bits
  (`C:\Program Files\Simba ODBC Driver for Google BigQuery\lib\GoogleBigQueryODBC_sb64.dll`).
- DSN **de usuario** llamado `BQCOL`. Cadena de conexión: `DSN=BQCOL;`.
- Configuración (la de `BQCOL-sin-token.reg`):

  | Clave | Valor |
  |---|---|
  | Catalog (proyecto de facturación) | `mo-customer-ops-reporting` |
  | SQLDialect | 1 (SQL estándar) |
  | OAuthMechanism | 2 (cuenta de usuario de Google) |
  | ProxyHost / ProxyPort | `10.148.216.5` / `8080` (proxy corporativo) |
  | AllowLargeResults | 1 |
  | Timeout | 300 |
  | RowsFetchedPerBlock | 5000 |
  | UseWVarChar | 1 |
  | DefaultStringColumnLength | 16384 |
  | Min_TLS | 1.2 |

- **El token no viaja**: va cifrado con la cuenta de Windows (`RefreshToken_Enc`) y no sirve en otro equipo.
- **En el PC nuevo**:
  1. Instalar el driver Simba de BigQuery (64 bits).
  2. Importar `BQCOL-sin-token.reg` (doble clic) o crear el DSN a mano en «Orígenes de datos ODBC (64 bits)» con los valores de la tabla.
  3. Abrir el DSN, pulsar «Sign In» e iniciar sesión con la cuenta de Google corporativa para que guarde un token nuevo.
  4. Probar: `python -c "import pyodbc; c=pyodbc.connect('DSN=BQCOL;', autocommit=True); print(c.cursor().execute('SELECT 1').fetchone())"`.
- Si el PC nuevo no está en la red de MasOrange, hace falta la **VPN**; sin ella el DSN falla. Si no usa el proxy corporativo, borrar
  ProxyHost y ProxyPort.
- Si la ruta del driver o del `cacerts.pem` es otra en el PC nuevo, corregir `Driver` y `TrustedCerts` en el .reg antes de importarlo.

## Tablas que se leen

| Tabla | Para qué |
|---|---|
| `mm-datamart-kd.ATC.genesys_cloud_agent_kpi` | Los reales de Atención (desde el 04/11/2026; la consulta `reales_atencion_15min.sql`) |
| `mo-vendor-management-reporting.JZZBOGOTA.Insights-YGMM` | El Motivo 2 de cada tramo, por el id externo |

Permiso necesario: lectura en esos dos datasets y poder lanzar trabajos en `mo-customer-ops-reporting`.

## Lo que no hace falta para la proyección

La web SOLARIS completa usa además SQL Server de Planificación, una base LocalDB de usuarios y la API de OpenAI. Nada de eso interviene
en la proyección y no va en el paquete; esas credenciales se ponen como variables de entorno `SOLARIS_*` en el servidor de la web.
