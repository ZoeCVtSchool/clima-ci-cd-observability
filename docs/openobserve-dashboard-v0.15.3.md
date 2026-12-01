# Un dashboard de operación en OpenObserve 0.15.3

Este procedimiento agrupa en **un dashboard y una sola pestaña** los eventos de CI/CD, HTTP y recursos EC2. El nombre exacto de algún botón puede variar entre revisiones del frontend de OpenObserve; no tenemos acceso a la instancia desplegada para confirmar su interfaz en vivo. La estructura de paneles y los datos de entrada corresponden a los streams/configuración de este repositorio.

## 1. Confirmar que los datos llegan

1. Inicia los servicios en EC2 con `cd /opt/clima-demo && docker compose up -d`.
2. Usa el dominio HTTPS de la app y visita `/`, `/api/weather/queretaro` y `/api/error` para generar peticiones.
3. En OpenObserve, entra a **Logs**, elige la organización `default`, y busca el stream `ci_events`. El pipeline crea este stream al recibir el primer evento.
4. En **Metrics**, busca `clima.http.requests`, `clima.http.request.duration` y las familias `system.*`. Los nombres de las series pueden mostrarse normalizados (por ejemplo, puntos convertidos a `_`); verifica el nombre exacto, unidad y labels que muestre el Explorer antes de guardar cada panel.
5. Si un stream no está visible, comprueba los logs `docker compose logs otel-collector openobserve` y que `OPENOBSERVE_ORG` coincida con la organización que estás consultando.

El middleware FastAPI publica:

- Counter `clima.http.requests` con atributos `http.route`, `http.request.method` y `http.response.status_code`.
- Histogram `clima.http.request.duration` en segundos con los mismos atributos.

`http.route` usa plantillas de ruta (por ejemplo `/api/users/{user_id}`), no el ID/email del usuario, para evitar alta cardinalidad. El Collector publica hostmetrics como `system.cpu.utilization`, `system.memory.usage` y `system.network.io`; la disponibilidad de una métrica depende de scraper, plataforma y versión de Collector.

## 2. Crear el dashboard de una sola pestaña

1. En la navegación lateral, abre **Dashboards**.
2. Usa la carpeta `default`.
3. Selecciona **New dashboard**.
4. Nombre: `Clima - Operación y CI/CD`.
5. Descripción: `Pipeline GitHub Actions, rendimiento HTTP y recursos del host EC2.`
6. Guarda.
7. Conserva la pestaña inicial `Default`. **No agregues tabs**: todas las gráficas y tablas de abajo van en esa misma pestaña.
8. Define el rango inicial en `Last 1 hour` y activa refresco automático de 1 minuto si esa opción aparece en tu build.
9. Añade los paneles indicados a continuación con **Add Panel** y guarda cada panel. Puedes reordenarlos en el modo de edición del dashboard.

## 3. Panel «Pipeline CI/CD»

1. Desde **Logs**, elige la organización `default` y el stream `ci_events`.
2. Ejecuta esta consulta en modo SQL, si está disponible:

   ```sql
   SELECT timestamp, event_type, result, commit, branch, actor, run_id
   FROM "ci_events"
   ORDER BY timestamp DESC
   LIMIT 100
   ```

   Si el editor ya tiene seleccionado `ci_events` y no acepta `FROM`, conserva el stream seleccionado y ejecuta el `SELECT` sobre ese stream.
3. Revisa que la tabla incluya eventos `ci_run` y, después de un push exitoso, eventos `deployment`.
4. Usa **Add to dashboard** / **Add Panel** y guarda la visualización como panel `Pipeline CI/CD`, tipo **Table/Logs**, en `Clima - Operación y CI/CD` > `Default`.
5. Deja `event_type`, `result`, `commit`, `branch`, `actor` y `timestamp` visibles. Filtra `event_type = ci_run` para la tabla de pruebas; crea otro panel pequeño en el mismo dashboard con `event_type = deployment` si deseas separar los despliegues.

El campo `result` será `success`, `failure` o el resultado que devolvió GitHub Actions. En un flujo fallido se registra el evento CI aunque no se ejecute el despliegue.

## 4. Panel «Peticiones por segundo»

1. Abre **Metrics** y localiza el Counter `clima.http.requests` (usa el nombre literal presentado en el catálogo del stream).
2. En su función/transformación elige **Rate** por ventana temporal de 1 minuto; si la pantalla no ofrece esa opción, abre **Visualize** y aplica `rate(<nombre_real_del_counter>[1m])`. Algunas versiones exponen Counters con sufijo `_total`; usa el nombre que realmente aparece.
3. Ejecuta la consulta y confirma que sube al refrescar solicitudes a `/api/weather/queretaro`.
4. Añade la visualización como `HTTP - peticiones/segundo`, tipo **Line**.
5. Conserva como series o filtros `http.route` y, si conviene, `http.request.method`.

El Counter es acumulativo; no lo grafiques como tasa sin aplicar `rate`/delta.

## 5. Panel «Latencia HTTP p95»

1. En **Metrics**, localiza el Histogram `clima.http.request.duration`.
2. Selecciona el percentil 95 (p95) como función de histograma, con agrupación por `http.route`.
3. Si la UI solicita una métrica de buckets, usa el nombre real mostrado en el catálogo y aplica la función de histograma/percentil que ofrezca la versión instalada; no supongas el sufijo hasta confirmar la serie.
4. Añade como `HTTP - latencia p95`, unidad **seconds** o convierte a milisegundos para la visualización.
5. Repite con p50/p99 solo si quieres paneles adicionales en la misma pestaña.

## 6. Panel «Errores por endpoint y status»

1. Abre el Counter de solicitudes en **Metrics**.
2. Filtra `http.response.status_code` por códigos `>= 400`. En PromQL, una vez verificado el nombre real y su normalización, la forma equivalente es:

   ```promql
   sum by (http_route, http_response_status_code) (
     rate(clima_http_requests_total{http_response_status_code=~"4..|5.."}[5m])
   )
   ```

3. Si el Explorer muestra otro nombre de métrica/labels, sustitúyelos por los nombres exactos que aparecen allí. Ejecuta la consulta y comprueba la respuesta `500` de `/api/error`.
4. Guarda como `HTTP - errores por endpoint/status`, tipo **Bar** o **Table**, agrupado por ruta y status code.

El valor de puntos (`.`) en los atributos OTLP puede normalizarse a `_` al presentarse como labels Prometheus. La consulta de arriba es una plantilla condicionada a esa normalización; verifica el catálogo real de la instancia.

## 7. Paneles de infraestructura EC2

Crea un panel por cada métrica; en cada caso selecciona la serie real en **Metrics**, confirma los atributos y guarda al mismo dashboard:

| Panel | Familia | Visualización |
|---|---|---|
| `EC2 - CPU` | `system.cpu.utilization` | Line o Gauge; el valor es una fracción entre 0 y 1 si la unidad es `1`; multiplícalo por 100 para porcentaje y filtra/agrupa por `cpu` y `state` si existen |
| `EC2 - memoria RAM` | `system.memory.usage` | Line o Gauge en bytes; muestra `state=used` y compara con total si el Collector la expone |
| `EC2 - RAM porcentaje` | `system.memory.utilization` si está presente | Line o Gauge; multiplica la fracción por 100 para mostrar porcentaje |
| `EC2 - red` | `system.network.io` | Line; usa diferencia/rate de contadores y separa dirección/interfaz |
| `EC2 - filesystem` | `system.filesystem.usage` | Gauge; filtra el punto de montaje/host que interesa |

`system.network.io` normalmente es un contador acumulativo de bytes; configura `rate`/delta para obtener bytes por segundo, y divide por `1024^2` si prefieres MiB/s. Verifica los labels reales (interfaz, dirección, unidad) en Metrics Explorer.

Si no aparecen métricas del host:

```bash
cd /opt/clima-demo
docker compose ps
docker compose logs --tail=200 otel-collector
```

Confirma que el servicio `hostmetrics` está activo, que `/hostfs`, `/proc` y `/sys` están montados, y que la versión del Collector acepta los scrapers configurados. Algunos valores pueden no existir dentro de una máquina virtual; no reemplaces datos ausentes con valores estimados.

## 8. Nota de temperatura en el mismo dashboard

1. En el dashboard `Clima - Operación y CI/CD`, usa **Add Panel**.
2. Selecciona **Markdown** o **HTML** si el build ofrece ese tipo.
3. Pega esta nota:

   > **Temperatura física del host AWS:** no disponible desde una instancia EC2 virtual estándar. No se ha generado ni estimado una serie de temperatura.

4. Nombra el panel `Limitación - temperatura EC2`, colócalo junto a los paneles de infraestructura y guarda.

## 9. Validación y captura

1. Comprueba que la lista de paneles esté en la pestaña única `Default`.
2. Espera al menos un minuto para que se acumulen métricas y cambia el rango de tiempo si dice `No data`.
3. Ejecuta un push válido y un fallo controlado de Playwright siguiendo README; verifica `ci_events` y las filas de CI/despliegue.
4. Genera solicitudes HTTP, abre una traza y provoca `/api/error`.
5. Toma una captura completa del dashboard y capturas acercadas de CI/CD, trazas, errores y métricas de host.

La documentación web disponible durante la preparación corresponde a la versión actual de OpenObserve, no al binario v0.15.3 de tu servidor. No puedo verificar desde aquí los nombres de botones ni la consulta/serialización exacta que expone esa instalación; por eso el procedimiento obliga a confirmar el nombre de métrica y labels en su propio **Metrics Explorer** antes de guardar las consultas.
