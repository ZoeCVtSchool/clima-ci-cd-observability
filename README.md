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

Inicia la aplicación en una terminal. Para desarrollo local por HTTP, configura una clave temporal de al menos 32 bytes y desactiva `Secure` únicamente en este entorno:

```powershell
$secretBytes = New-Object byte[] 48
$rng = [Security.Cryptography.RandomNumberGenerator]::Create()
$rng.GetBytes($secretBytes)
$env:APP_SESSION_SECRET = [Convert]::ToBase64String($secretBytes)
$env:SESSION_COOKIE_SECURE = "false"
python -m uvicorn app.main:app --reload
```

Y ejecuta las pruebas de navegador en otra:

```powershell
$env:BASE_URL = "http://127.0.0.1:8000"
pytest tests\e2e
```

Con el servidor todavía ejecutándose, `pytest` ejecuta la suite completa (unitarias y E2E):

```powershell
pytest
```

Interfaz: `http://127.0.0.1:8000`; salud: `/health`; API: `/api/weather/queretaro`. `/api/error` sirve para comprobar que los errores HTTP aparecen en la instrumentación.

La aplicación también incluye registro, login/logout y CRUD autenticado en las pestañas **Cuenta** y **Usuarios**. Los endpoints son `/api/auth/register`, `/api/auth/login`, `/api/auth/logout`, `/api/auth/me`, `/api/users` y `/api/users/{id}`. Los POST/PUT/DELETE exigen el header `X-CSRF-Token` que entrega `/api/auth/csrf`. Las contraseñas se guardan con bcrypt; la cookie de sesión contiene un identificador opaco firmado y HttpOnly, SameSite=Lax, con expiración del lado cliente y del servidor. La sesión se revoca en SQLite al cerrar sesión.

### Servir la app con el Caddy que ya tienes

En `/opt/clima-demo/.env`, configura `SESSION_COOKIE_SECURE=true` y conserva `APP_SESSION_SECRET` como valor estable. El Compose publica la app solo en `127.0.0.1:8000`, para que Caddy local sea el único proxy de entrada. Añade un bloque a tu Caddyfile existente, manteniendo sin cambios el bloque de OpenObserve:

```caddyfile
clima.tu-dominio.com {
    encode zstd gzip
    header {
        Strict-Transport-Security "max-age=31536000"
        X-Content-Type-Options "nosniff"
        Referrer-Policy "strict-origin-when-cross-origin"
    }
    reverse_proxy 127.0.0.1:8000
}
```

Sustituye `clima.tu-dominio.com` por un dominio cuyo registro A/AAAA apunte a EC2. Permite entrada TCP 80/443 en el Security Group para el certificado automático de Caddy y para HTTPS; no expongas 8000/5080 directamente. El bloque mostrado asume que Caddy corre como servicio en el host EC2. Si Caddy corre en un contenedor, `127.0.0.1` apunta al propio contenedor Caddy: conecta ese contenedor a la red Docker de Compose del proyecto y usa `reverse_proxy app:8000` (el nombre del servicio Compose), o configura una ruta de host explícita. No cambies a `app:8000` si Caddy no comparte la red Docker.

Valida y recarga el Caddy del host:

```bash
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl reload caddy
```

En HTTP, el tráfico y las contraseñas de login viajan sin cifrado y pueden ser leídos o alterados por un tercero en la red. Una cookie `Secure` no se envía por HTTP; por eso producción usa HTTPS y `SESSION_COOKIE_SECURE=true`. En local HTTP se desactiva solo para pruebas. No pongas `false` en el servidor público.

En `/opt/clima-demo/.env`, agrega exactamente estas variables además de las existentes de OpenObserve:

```dotenv
APP_SESSION_SECRET=REEMPLAZAR_POR_64_CARACTERES_HEXADECIMALES_ALEATORIOS
SESSION_COOKIE_SECURE=true
SESSION_MAX_AGE_SECONDS=28800
```

Genera el secreto en EC2 sin publicarlo:

```bash
openssl rand -hex 32
```

Pega el resultado en `APP_SESSION_SECRET` y protege el archivo:

```bash
chmod 600 /opt/clima-demo/.env
cd /opt/clima-demo && docker compose up -d --build
```

La tabla de usuarios y las sesiones se guardan en la base de datos configurada por `DATABASE_PATH=/data/weather.db`; ese archivo está en el volumen persistente `weather_data`. No borres ese volumen si quieres conservar usuarios.

## OpenObserve y métricas de EC2

1. Prepara una instancia Ubuntu 24.04 con Docker Engine y Docker Compose plugin. Para el entorno educativo de una sola máquina, dimensiona la instancia y el volumen según el tráfico y retención; OpenObserve y la app comparten recursos.
2. Copia `.env.example` a `.env` en el servidor y define una cuenta administradora y una cuenta de ingesta separada, cada una con una contraseña aleatoria fuerte. Da a la cuenta de ingesta solo los permisos necesarios para escribir telemetría. No uses los valores de ejemplo ni guardes `.env` en Git.
3. En el Security Group permite SSH (22) solo desde tu IP administrativa y TCP 80/443 para Caddy. No agregues reglas públicas para 8000 ni 5080: Compose publica FastAPI en `127.0.0.1:8000` para Caddy y OpenObserve en `127.0.0.1:5080` para acceso por túnel/proxy HTTPS.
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
- **Aplicación:** trazas de `clima-api`, histograma `clima.http.request.duration`, counter `clima.http.requests` con ruta/método/status code; logs asociados a `trace_id`.
- **EC2:** series `system.cpu.utilization`, `system.memory.usage`, `system.network.io` y filesystem. Agrega alertas para errores HTTP 5xx, latencia elevada y memoria/disco por encima del umbral elegido.
- **Temperatura:** sin dato de temperatura del host físico en EC2; no se debe presentar una serie inventada como telemetría real.

Los pasos para un solo dashboard con paneles de CI/CD, HTTP y hostmetrics se detallan en [docs/openobserve-dashboard-v0.15.3.md](docs/openobserve-dashboard-v0.15.3.md).

## Demostrar que Playwright bloquea y luego permite el despliegue

En GitHub, abre **Settings > Secrets and variables > Actions > Variables** y crea la variable `DEMO_FAIL_PLAYWRIGHT` con valor `1`. El test intencionalmente falla con ese valor y por defecto pasa si la variable no existe o vale `0`. No cambia la aplicación ni agrega una contraseña o secreto al código.

En PowerShell, desde la raíz del repo:

```powershell
# Commit de demo: Playwright falla y deploy debe quedar skipped
git commit --allow-empty -m "test: demonstrate Playwright deployment gate"
git push origin main
```

Confirma en Actions que `Run Playwright end-to-end tests` falle, `ci_event` registre `failure` y `deploy` quede `skipped`. Luego cambia la variable en GitHub a `0` y realiza otro push:

```powershell
git commit --allow-empty -m "test: restore passing Playwright gate"
git push origin main
```

En esa ejecución Playwright debe pasar y, si los demás secrets/configuración AWS y OpenObserve están bien, el pipeline permitirá el despliegue. Al terminar la demostración, elimina la variable `DEMO_FAIL_PLAYWRIGHT` o déjala en `0`.

Los Secrets de OpenObserve y EC2 descritos más abajo deben estar configurados en ambos casos; de lo contrario, `ci_event` fallará explícitamente y también bloqueará el deploy.

## Reporte

El documento formal imprimible, con portada institucional, diagramas numerados, resultados y campos pendientes de completar, se encuentra en [docs/reporte.html](docs/reporte.html). Los enlaces reales del repositorio y servidor se completan después de crear el repositorio y provisionar EC2.
