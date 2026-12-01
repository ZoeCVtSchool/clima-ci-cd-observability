# Clima Observability Demo

Aplicación académica de ejemplo con API FastAPI, interfaz web, SQLite, pruebas pytest y Playwright, pipeline GitHub Actions y telemetría OpenTelemetry hacia OpenObserve.

## Ejecutar y probar localmente

Requiere Python 3.12. En PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
pytest tests\unit
python -m playwright install chromium
```

Inicia la aplicación en una terminal:

```powershell
python -m uvicorn app.main:app --reload
```

Y ejecuta las pruebas de navegador en otra:

```powershell
$env:BASE_URL = "http://127.0.0.1:8000"
pytest tests\e2e
```

Interfaz: `http://127.0.0.1:8000`; salud: `/health`; API: `/api/weather/queretaro`. `/api/error` sirve para comprobar que los errores HTTP aparecen en la instrumentación.

## OpenObserve y métricas de EC2

1. Prepara una instancia Ubuntu 24.04 con Docker Engine y Docker Compose plugin. Para el entorno educativo de una sola máquina, dimensiona la instancia y el volumen según el tráfico y retención; OpenObserve y la app comparten recursos.
2. Copia `.env.example` a `.env` en el servidor y define una cuenta administradora y una cuenta de ingesta separada, cada una con una contraseña aleatoria fuerte. Da a la cuenta de ingesta solo los permisos necesarios para escribir telemetría. No uses los valores de ejemplo ni guardes `.env` en Git.
3. En el Security Group permite SSH (22) solo desde tu IP; permite la aplicación (8000) únicamente al origen que necesites. El puerto 5080 de OpenObserve está ligado a `127.0.0.1` y no se publica a Internet.
4. Abre el dashboard desde tu computadora mediante un túnel SSH, después de verificar la huella SSH del servidor:

   ```powershell
   ssh -i .\tu-clave.pem -L 5080:127.0.0.1:5080 ubuntu@IP_PUBLICA_EC2
   ```

   Visita `http://127.0.0.1:5080`. Para un servicio accesible por Internet, configura dominio, TLS y proxy inverso antes de exponerlo.
5. Inicia los servicios en EC2 con `docker compose up -d --build`. El Collector recibe trazas, métricas HTTP y logs de la app; además consulta CPU, memoria, disco, filesystem, carga y red del host Linux.
6. La métrica de red se exporta como contadores de bytes por interfaz; configura una transformación de tasa en las consultas del dashboard. EC2 no expone a la VM del cliente la temperatura física del host AWS; esa serie no está disponible en una instancia virtual estándar.

## GitHub Actions

Crea un repositorio propio para esta carpeta (no uses el repositorio Flutter existente) y publica la rama `main`; el workflow debe quedar en la raíz como `.github/workflows/ci-cd.yml`. Configura estos **Actions secrets**; no los incluyas en el código ni en el reporte:

```powershell
git add .
git commit -m "Add CI/CD and observability demo"
git remote add origin https://github.com/USUARIO/REPOSITORIO.git
git push -u origin main
```

Sustituye el remoto por el repositorio nuevo. No agregues `.env` ni claves privadas.

| Secret | Contenido |
| --- | --- |
| `OPENOBSERVE_URL` | URL base HTTPS de OpenObserve (sin `/api/...`) |
| `OPENOBSERVE_ORG` | Organización/tenant de OpenObserve |
| `OPENOBSERVE_USER` | Usuario de OpenObserve con permiso de escritura |
| `OPENOBSERVE_PASSWORD` | Contraseña/token de ese usuario |
| `EC2_HOST` | DNS público o IP fija de EC2 |
| `EC2_USER` | Usuario SSH, por ejemplo `ubuntu` |
| `EC2_SSH_PRIVATE_KEY` | Clave privada de despliegue (nunca la clave personal) |
| `EC2_KNOWN_HOSTS` | Línea de host key obtenida y verificada por un canal confiable |
| `AWS_ROLE_ARN` | ARN de rol IAM limitado a modificar la regla SSH del Security Group |
| `AWS_REGION` | Región AWS de EC2 |
| `EC2_SECURITY_GROUP_ID` | Security Group asociado a la instancia |

En AWS configura el proveedor OIDC de GitHub y un rol confiable solo para este repositorio y la rama `main`; limita su política a autorizar y revocar ingreso TCP/22 en el Security Group de EC2. Así el workflow habilita SSH solo desde la IP pública exacta del runner durante el job y elimina esa regla al finalizar. En el Security Group conserva SSH desde tu IP administrativa y no uses `0.0.0.0/0`. En EC2, prepara `/opt/clima-demo`, configura allí el archivo `.env` fuera de Git y concede al usuario de despliegue permisos para Docker y escritura en esa ruta.

El workflow registra el resultado de pruebas incluso si falla; el job de despliegue solo se ejecuta en `push` a `main`, si pruebas y registro CI terminaron correctamente. Si OpenObserve no está configurado o rechaza el evento, el pipeline falla y no despliega. Para crear una clave SSH dedicada, agrega únicamente su clave pública a `authorized_keys` del usuario de despliegue; guarda la privada solo en Actions Secrets y compara la host key de EC2 mediante un canal de confianza antes de establecer `EC2_KNOWN_HOSTS`.

## Paneles sugeridos en OpenObserve

- **CI/CD:** flujo `ci_events`, dimensiones `event_type`, `result`, `branch`, `actor` y `commit`.
- **Aplicación:** trazas de `clima-api`, latencia `http.server.request.duration`, recuento y códigos de respuesta; logs asociados a `trace_id`.
- **EC2:** series `system.cpu.utilization`, `system.memory.usage`, `system.network.io` y filesystem. Agrega alertas para errores HTTP 5xx, latencia elevada y memoria/disco por encima del umbral elegido.
- **Temperatura:** sin dato de temperatura del host físico en EC2; no se debe presentar una serie inventada como telemetría real.

## Reporte

El documento formal imprimible, con portada institucional, diagramas numerados, resultados y campos pendientes de completar, se encuentra en [docs/reporte.html](docs/reporte.html). Los enlaces reales del repositorio y servidor se completan después de crear el repositorio y provisionar EC2.
