# Despliegue de NuevaMente en OCI

Esta guía documenta el despliegue de NuevaMente sobre una instancia OCI
Compute de desarrollo/demo. FastAPI, Streamlit y el servicio de acceso `demo_auth`
se ejecutan como contenedores independientes administrados con Docker Compose.

El despliegue requiere HTTPS y autenticación. Antes de iniciar o
actualizar servicios, completar [el procedimiento de acceso protegido](DEMO_ACCESS.md).

## Arquitectura desplegada

```mermaid
flowchart TD
    U[Internet] --> T[Traefik: HTTP 80 / HTTPS 443]
    T -- /acceso y /salir --> A[demo_auth:8080]
    T -- ForwardAuth /verificar --> A
    T -- sesión válida --> F[Streamlit:8501]
    F -- nuevamente-internal --> B[FastAPI:8000]
    B --> G[Google Gemini]
    B --> O[OCI Object Storage]
```

- Traefik publica Streamlit y las rutas de acceso de `demo_auth`; verifica la
  sesión mediante `ForwardAuth` antes de servir la interfaz.
- FastAPI utiliza `expose` y no publica el puerto 8000 en la VM.
- FastAPI y Streamlit comparten `nuevamente-internal`. FastAPI también se conecta
  a `proxy` para disponer de egreso hacia Gemini, OCI y los metadatos de
  Instance Principal; esa conexión no publica puertos. Se deshabilita
  explícitamente su descubrimiento por Traefik con `traefik.enable=false`.
- Streamlit consume la API mediante `http://backend:8000/api/v1`.
- FastAPI se autentica contra OCI mediante Instance Principal.
- La clave de Gemini se almacena en OCI Vault y se materializa únicamente en
  un archivo `runtime.env` protegido dentro de la VM.
- El entorno es de desarrollo/demo y cuenta con dominio propio, HTTPS y
  autenticación mediante usuario y contraseña.

## Recursos previos

La plataforma OCI debe proporcionar:

- una instancia Compute con Docker y Docker Compose;
- una red Docker externa llamada `proxy`;
- Traefik conectado a esa red, con `web`, `websecure` y resolver `letsencrypt`;
- el hash privado de usuarios y la clave de firma montados únicamente en
  `demo_auth`, como se describe en [la guía de acceso protegido](DEMO_ACCESS.md);
- el Dynamic Group y las políticas IAM de la instancia;
- acceso de Instance Principal al secreto de Gemini y al bucket privado
  `nuevamente-contenidos-educativos`;
- el archivo root-owned
  `/etc/docker-platform/apps/nuevamente/runtime.env` con permisos `0600`.

Este repositorio contiene únicamente la configuración de la aplicación. Los
recursos compartidos se administran en el repositorio público
[infrastructure-as-code](https://github.com/LeandroMelchiori/infrastructure-as-code).
La referencia de implementación local es `oci/docker-platform` y el caso práctico
`oci/case-studies/nuevamente-dev-oci.md` de ese repositorio. Para reproducir la plataforma sin depender
de esa IaC, los requisitos mínimos son:

1. VM Linux ARM64 con Docker Engine, Compose v2 o posterior y OCI CLI instalada.
   La instancia usa `VM.Standard.A1.Flex`, **1 OCPU y 6 GB de RAM**, con un boot
   volume de **50 GB**. Construir las imágenes en la VM conserva la arquitectura ARM64.
2. Subnet con salida a Internet para Gemini, OCI y las descargas de imágenes.
   Las reglas de entrada de NuevaMente son TCP **80/443** públicos y TCP **22** solo
   desde la IP administrativa `/32`; **8000 y 8501 no se abren**. Aplicar la misma
   restricción en NSG, security lists y firewall del sistema operativo.
3. Crear la red `proxy` con `sudo docker network create proxy` si no existe.
   Traefik debe conectarse a ella, publicar `80:80` y `443:443`, tener los entrypoints `web` y `websecure`,
   el proveedor Docker y `providers.docker.exposedByDefault=false`. No publicar
   su dashboard. El Compose de la aplicación crea `nuevamente-internal`.
4. Crear un Dynamic Group limitado a la instancia, con regla
   `instance.id = '<OCID_INSTANCIA>'`. Conceder lectura de `secret-bundles` en el
   compartimento del secreto, lectura del bucket y operaciones de inspección,
   lectura, creación y sobrescritura de objetos limitadas al bucket de contenidos.
   No conceder borrado desde la aplicación. El administrador debe configurar las
   políticas en los compartimentos correspondientes antes de iniciar el backend.
5. Crear el secreto `nuevamente-gemini-api-key` en Vault y el bucket privado de
   contenidos, y preparar `runtime.env` mediante los pasos siguientes.

La VM actualmente comparte Traefik con otra aplicación. NuevaMente usa una regla
`Host` configurable: `NUEVAMENTE_PUBLIC_HOST` debe ser su dominio HTTPS,
sin `http://`, ruta ni puerto. Esto evita que NuevaMente capture peticiones
dirigidas a otros hosts. Una regla para el mismo host y ruta en otra aplicación
requiere resolver esa asignación antes de desplegar.

### Always Free

El dimensionamiento está dentro de las cuotas publicadas de
[Always Free](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)
para Compute y almacenamiento de volúmenes y objetos: una instancia
`VM.Standard.A1.Flex` de 1 OCPU y 6 GB de RAM, un volumen de arranque de 50 GB
y buckets de tamaño reducido en la región `sa-saopaulo-1`. Las cuotas son
compartidas por el tenancy y los reportes de costos pueden tener demora. La
cuota de Gemini es independiente de Always Free de OCI.

El despliegue utiliza dominio propio y TLS.

## Secretos en la VM

El contenedor no recibe credenciales OCI estáticas. La VM consulta Vault con su
Instance Principal y genera el archivo de entorno sin imprimir el secreto:

```bash
sudo install -d -o root -g root -m 0750 \
  /etc/docker-platform/apps/nuevamente

sudo bash -c '
  set -euo pipefail
  umask 077
  printf "GEMINI_API_KEY=" > /etc/docker-platform/apps/nuevamente/runtime.env
  oci secrets secret-bundle get-secret-bundle-by-name \
    --auth instance_principal \
    --secret-name nuevamente-gemini-api-key \
    --vault-id OCID_DEL_VAULT \
    --stage CURRENT \
    --query "data.\"secret-bundle-content\".content" \
    --raw-output \
    | base64 --decode >> /etc/docker-platform/apps/nuevamente/runtime.env
  printf "\nGEMINI_MODEL_NAME=gemini-3.1-flash-lite\n" \
    >> /etc/docker-platform/apps/nuevamente/runtime.env
  printf "GEMINI_FALLBACK_MODEL_NAME=\n" \
    >> /etc/docker-platform/apps/nuevamente/runtime.env
  printf "GEMINI_EMBEDDING_MODEL_NAME=gemini-embedding-001\n" \
    >> /etc/docker-platform/apps/nuevamente/runtime.env
  printf "GEMINI_TIMEOUT_SECONDS=60\n" \
    >> /etc/docker-platform/apps/nuevamente/runtime.env
  printf "OCI_NAMESPACE=TU_NAMESPACE\n" \
    >> /etc/docker-platform/apps/nuevamente/runtime.env
  printf "OCI_BUCKET_NAME=nuevamente-contenidos-educativos\n" \
    >> /etc/docker-platform/apps/nuevamente/runtime.env
  printf "OCI_REGION=sa-saopaulo-1\n" \
    >> /etc/docker-platform/apps/nuevamente/runtime.env
  chmod 600 /etc/docker-platform/apps/nuevamente/runtime.env
'
```

`TU_NAMESPACE` debe reemplazarse por el namespace de Object Storage obtenido
desde OCI y `OCID_DEL_VAULT` por el identificador del Vault que contiene el secreto.
Configurar también la región de OCI CLI para ese Vault. El archivo no debe
copiarse al repositorio ni mostrarse en logs. El bloque crea un archivo nuevo:
no ejecutarlo sobre un `runtime.env` existente sin preservar su configuración.

El modelo `gemini-3.1-flash-lite` y el timeout de 60 segundos son overrides del
entorno desplegado. No son los valores predeterminados del código
(`gemini-3.8-flash` y 30 segundos). Un cambio de modelo debe evaluarse con pruebas de
calidad, fidelidad,
tiempos y cuotas, consultando el
[calendario oficial de Gemini](https://ai.google.dev/gemini-api/docs/deprecations/).

`GEMINI_FALLBACK_MODEL_NAME` es opcional y el archivo de ejemplo la deja vacía.
La VM tiene configurado `gemini-3.5-flash-lite` como respaldo. Se usa ante cuota
(429) o indisponibilidad (503) del
principal, después de sus reintentos. Si la variable queda vacía o no se define,
solo se usa el modelo principal. Al
configurarlo en un `runtime.env` existente, editar ese archivo sin recrearlo
ni imprimir su contenido para conservar el resto de la configuración y el secreto.

El timeout configurado en la VM es de 60 segundos por llamada al proveedor. El respaldo
se intenta después de los reintentos del principal, por lo que el tiempo total de una
petición puede superar ese valor.

La interpretación de diagramas usa el mismo respaldo, que debe aceptar imágenes.

El backend exige `GEMINI_API_KEY` y `OCI_NAMESPACE` no vacíos cuando se usa el pipeline
real. Compose fija `USE_MOCK_LLM=false` y `OCI_AUTH_MODE=instance_principal`;
no se requieren claves OCI de usuario. La recuperación usa por defecto
`RETRIEVAL_MAX_VENTANAS=10`, `RETRIEVAL_VENTANA_CHARS=2000`,
`RETRIEVAL_VENTANA_CANDIDATOS=8`, `RETRIEVAL_FRAGMENTOS_POR_VENTANA=2` y
`RETRIEVAL_MAX_CONTEXT_TOKENS=6000`. Se pueden declarar en `runtime.env` si se
desea cambiarlos, sin copiar todo el `.env.example` local.

La interpretación de diagramas usa `DIAGRAM_MAX_IMAGES_PER_DOCUMENT=10` y
`DIAGRAM_MIN_IMAGE_AREA_PIXELS=10000` por defecto. Cada imagen candidata agrega
una llamada multimodal con el timeout del proveedor; el límite se comprueba antes
de interpretar imágenes y los íconos pequeños se filtran. La extracción continúa
si una imagen es inválida o falla su interpretación.

**Actualización de una VM existente.** Si `runtime.env` ya declara
`RETRIEVAL_MAX_CONTEXT_TOKENS` (por ejemplo `2000`), ese valor pisa el default de
`6000` del código. Al desplegar este cambio:

1. Editar `runtime.env` sin recrearlo ni imprimir su contenido y dejar
   `RETRIEVAL_MAX_CONTEXT_TOKENS=6000` (o quitar la línea para usar el default).
2. Recrear el contenedor del backend para que relea `runtime.env` (un reinicio
   simple no recarga el `env_file`), con el mismo comando `docker compose -f
   compose.backend.yml up -d` y las variables de la sección de despliegue, y
   esperar a que `nuevamente-backend-1` vuelva a `healthy`.
3. Repetir la prueba de cobertura con el PDF de 12 páginas y comprobar que las
   últimas secciones aparecen en el contexto y que el tiempo total de la
   petición sigue por debajo del timeout de lectura del frontend (180 s).
4. Comprobar el valor efectivo sin mostrar el resto de la configuración:
   `sudo docker exec nuevamente-backend-1 printenv RETRIEVAL_MAX_CONTEXT_TOKENS`
   debe devolver `6000`.

## Construcción de imágenes

Desde la raíz de un release del proyecto en la VM:

```bash
sudo docker build \
  --tag nuevamente-backend:<version> \
  backend

sudo docker build \
  --tag nuevamente-frontend:<version> \
  frontend

sudo docker build \
  --tag nuevamente-auth:<version> \
  deploy/oci/demo_auth
```

Las imágenes se ejecutan con usuarios numéricos sin privilegios, filesystem
de solo lectura, capacidades eliminadas, límites de recursos y health checks.
La preparación de los archivos privados del acceso se describe en
[Acceso a la demo](DEMO_ACCESS.md).

## Inicio de los servicios

```bash
cd deploy/oci

sudo env \
  NUEVAMENTE_BACKEND_IMAGE=nuevamente-backend:<version-backend> \
  NUEVAMENTE_FRONTEND_IMAGE=nuevamente-frontend:<version-frontend> \
  NUEVAMENTE_AUTH_IMAGE=nuevamente-auth:<version-auth> \
  NUEVAMENTE_PUBLIC_HOST=nuevamente.sachadev.me \
  NUEVAMENTE_BACKEND_ENV_FILE=/etc/docker-platform/apps/nuevamente/runtime.env \
  docker compose -f compose.backend.yml up -d
```

Compose espera a que FastAPI y el servicio de acceso estén saludables antes de
iniciar Streamlit.

## Verificación del despliegue

### Regresión local antes del despliegue

Con las dependencias de backend y frontend instaladas en el entorno de pruebas:

```bash
(cd backend && USE_MOCK_LLM=true RUN_OCI_INTEGRATION=0 python -m pytest -q)
(cd frontend && python -m pytest tests -q)
python -m pytest deploy/oci/demo_auth/test_app.py -q
```

El entorno del frontend requiere Pytest además de sus dependencias de ejecución.
La prueba del acceso requiere sus dependencias, Pytest y HTTPX; puede ejecutarse
desde un entorno de pruebas compartido con el backend.

### Servicios en la VM

Estado de los contenedores:

```bash
sudo docker ps --format '{{.Names}} | {{.Image}} | {{.Status}}'
```

Comunicación interna desde Streamlit hacia FastAPI:

```bash
sudo docker exec nuevamente-frontend-1 python -c \
  "import urllib.request; print(urllib.request.urlopen(
  'http://backend:8000/api/v1/health', timeout=5).read().decode())"
```

Sin sesión, la portada debe redirigir a `/acceso`. Después de iniciar sesión en
el navegador, comprobar que Streamlit carga y permite generar contenido:

```bash
curl -I https://nuevamente.sachadev.me/
```

Con sesión válida, la portada debe responder 200 en:

```text
https://nuevamente.sachadev.me/
```

FastAPI debe seguir sin puertos publicados:

```bash
sudo docker port nuevamente-backend-1
```

El comando no debe devolver ninguna asignación de puertos.

Desde una computadora externa a la VM, comprobar primero que la interfaz
responde y que el acceso directo a FastAPI falla:

```bash
curl -I --max-time 10 https://nuevamente.sachadev.me/
curl --connect-timeout 5 --max-time 10 http://IP_PUBLICA:8000/api/v1/health
```

El primero debe redirigir a `/acceso`; el segundo debe fallar por conexión rechazada o
timeout. Un timeout aislado no demuestra aislamiento si la interfaz tampoco
responde. Las rutas `/docs` y `/api/v1/health` del host público no deben entregar
Swagger ni el JSON de FastAPI (Streamlit puede devolver su propio HTML).

### Reinicio automático

En una ventana coordinada sin generaciones activas, simular la caída de cada
proceso por separado. Para el backend:

```bash
sudo docker inspect --format '{{.RestartCount}} {{.State.StartedAt}}' nuevamente-backend-1
sudo docker exec nuevamente-backend-1 python -c '
import os, signal
from pathlib import Path
children = Path("/proc/1/task/1/children").read_text().split()
assert len(children) == 1, "Abortado: se esperaba un único proceso hijo del init"
pid = int(children[0])
command = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
assert any(b"uvicorn" in arg or arg == b"streamlit" for arg in command), "Abortado: proceso inesperado"
os.kill(pid, signal.SIGKILL)
'
sudo docker ps --filter name=nuevamente-backend-1
sudo docker inspect --format '{{.RestartCount}} {{.State.StartedAt}} {{.State.Health.Status}}' nuevamente-backend-1
```

Esperar a que vuelva a `healthy`, comprobar el incremento de `RestartCount` y
repetir con `nuevamente-frontend-1`. Después verificar la URL pública y una
generación. El procedimiento termina únicamente el proceso de la aplicación,
hijo del init que configura `init: true`, desde dentro del contenedor. Si cambia
esa estructura, aborta antes de enviar la señal. No usar `docker stop` ni
`docker kill`: Docker puede registrar una parada manual y suprimir la política
de reinicio. Ver la [política de reinicio de Docker](https://docs.docker.com/engine/containers/start-containers-automatically/).

Se verificó la recuperación ante la caída de los procesos de la aplicación.

### Persistencia en Object Storage

Con `USE_MOCK_LLM=false`, cargar un documento admitido desde la URL pública de
Streamlit y solicitar una generación. La interfaz debe confirmar que la
adaptación se completó correctamente.

Desde la instancia se puede comprobar la persistencia mediante Instance
Principal, sin utilizar credenciales OCI estáticas:

```bash
oci os object list \
  --auth instance_principal \
  --bucket-name nuevamente-contenidos-educativos \
  --all \
  --query 'data[].{nombre:name,creado:"time-created",tamano:size}' \
  --output table
```

El documento original y el paquete educativo generado deben aparecer en el
mismo bucket. Una respuesta exitosa de la interfaz sin el JSON correspondiente
no se considera una validación completa del despliegue.

## Actualización del frontend

Cuando se integre un cambio del frontend no es necesario recrear la infraestructura
ni el backend:

```bash
sudo docker build \
  --tag nuevamente-frontend:<nueva-version> \
  frontend

cd deploy/oci

sudo env \
  NUEVAMENTE_BACKEND_IMAGE=nuevamente-backend:<version-backend-actual> \
  NUEVAMENTE_FRONTEND_IMAGE=nuevamente-frontend:<nueva-version> \
  NUEVAMENTE_AUTH_IMAGE=nuevamente-auth:<version-auth-actual> \
  NUEVAMENTE_PUBLIC_HOST=nuevamente.sachadev.me \
  NUEVAMENTE_BACKEND_ENV_FILE=/etc/docker-platform/apps/nuevamente/runtime.env \
  docker compose -f compose.backend.yml up -d
```

Después de la actualización deben repetirse el health check público y una prueba
funcional de generación contra el backend real.

## Despliegue continuo del fork personal

El workflow [CI y publicación OCI](../../.github/workflows/oci.yml) ejecuta
las suites de backend, frontend y acceso en los PR hacia `main` y después de
cada integración. Cuando pasan en `main` del fork de Leandro, publica las tres
imágenes ARM64 en GHCR con el SHA completo del commit. Las pruebas usan Gemini
simulado y no requieren credenciales de OCI.

La VM consulta `main` por HTTPS y espera a que estén disponibles las tres
imágenes de la misma revisión. Las fija por digest, aplica el Compose y verifica
que los servicios estén sanos y que el dominio redirija al acceso protegido.
Si falla, restaura el release anterior. La configuración de la demo sigue en
`/etc/docker-platform/apps/nuevamente` y el volumen de ChromaDB conserva su nombre.

### Activación inicial en la VM

1. Confirmar que el workflow del fork publicó las tres imágenes. Para paquetes
   privados, iniciar sesión en GHCR en la VM como el usuario que ejecutará
   Docker, con la configuración dedicada de NuevaMente y una credencial de
   solo lectura de paquetes. GitHub Actions publica con su propio token.

   ```bash
   sudo install -d -m 0700 /etc/docker-platform/apps/nuevamente/docker
   sudo docker --config /etc/docker-platform/apps/nuevamente/docker login ghcr.io --username LeandroMelchiori
   ```
2. Desde el checkout del fork en la VM, instalar el Compose revisado y las
   unidades. El servicio usa el Compose instalado. Los cambios futuros de
   configuración de infraestructura requieren actualizar ese archivo en la VM.

   ```bash
   sudo install -m 0640 deploy/oci/compose.backend.yml deploy/oci/sync-fork.sh /etc/docker-platform/apps/nuevamente/
   sudo install -m 0644 deploy/oci/nuevamente-fork.{service,timer} /etc/systemd/system/
   sudo systemctl daemon-reload
   sudo systemctl start nuevamente-fork.service
   sudo journalctl -u nuevamente-fork.service -n 30 --no-pager
   ```

3. Comprobar que el registro muestra el SHA esperado y que la generación y
   persistencia funcionan desde la demo. Activar entonces la consulta cada
   cinco minutos con `sudo systemctl enable --now nuevamente-fork.timer`.

El servicio guarda las referencias de las imágenes en `active.env` y
`previous.env` dentro del directorio de configuración. Conservá las imágenes
de ambos releases para poder revertir. Si el despliegue de un SHA falla después
de aplicar Compose y la restauración pasa, ese SHA queda registrado en
`rejected`. Tras corregir la causa, publicá otro commit o eliminá el marcador
antes de reintentar el mismo. Para mantenimiento manual, detené el timer y
esperá a que termine cualquier ejecución del servicio antes de cambiar el
Compose o la versión activa.

## Acceso administrativo

SSH permanece restringido a una única dirección IPv4 `/32`. Si cambia la IP del
operador, primero se debe ejecutar un `terraform plan` en el repositorio IaC y
comprobar que el resultado sea únicamente una actualización en sitio de la regla
SSH, con `0 to destroy`, antes de aplicar el cambio.

NuevaMente usa HTTP 80 para redirigir y HTTPS 443 para el acceso protegido. La VM
compartida puede tener reglas adicionales para otras aplicaciones; no se deben
cerrar ni modificar al desplegar NuevaMente. Revisar las reglas efectivas del NSG,
security lists y firewall antes de describir la exposición de toda la VM.

## Uso de la demo

La demo cuenta con HTTPS y autenticación mediante usuario y contraseña. Las
comprobaciones y el acceso se registran en [la guía de acceso](DEMO_ACCESS.md).
La autenticación restringe el acceso, pero no limita el consumo de los usuarios
autorizados. No cargar documentos privados o credenciales en la demo.

La VM comparte Traefik, CPU, memoria y disco con otra aplicación; la carga o el
mantenimiento de la plataforma pueden afectar a ambas. Las cuotas Always Free
de OCI se comparten en el tenancy.
