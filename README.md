# NuevaMente

Sistema inteligente de adaptación y generación de contenido educativo desarrollado para el Hackathon ONE G10 de Oracle Next Education y Alura.

NuevaMente transforma documentación técnica en materiales didácticos adaptados al perfil de quien aprende, el formato deseado, el sector de aplicación y el nivel de detalle. El proyecto combina recuperación semántica (RAG), Google Gemini, evaluación de fidelidad y persistencia en OCI Object Storage.

## Demo

[Probar NuevaMente](https://nuevamente.sachadev.me)

El acceso requiere usuario y contraseña. Solicitá las credenciales al equipo por privado.
Consultá la [guía de acceso](deploy/oci/DEMO_ACCESS.md) para más información.

## Problema que resuelve

La documentación técnica suele asumir conocimientos previos y presentar el mismo contenido a públicos con necesidades distintas. NuevaMente permite convertir una fuente técnica en tutoriales, flashcards, cuestionarios, resúmenes ejecutivos o guiones de clase, manteniendo el contenido anclado al documento original.

El caso de uso principal pertenece al sector **EdTech**, con contextualización adicional para Fintech, Salud, Ecommerce o un dominio general.

## Funcionalidades

- Extracción y normalización de documentos PDF, Markdown y TXT.
- Segmentación, embeddings e indexación local con ChromaDB.
- Recuperación de contexto relevante antes de generar contenido.
- Adaptación mediante Google Gemini con salida estructurada.
- Flujo multi-agente seleccionable con Investigador RAG, Redactor Pedagógico y Crítico/Revisor.
- Interpretación de imágenes y diagramas técnicos embebidos en PDF con texto extraíble.
- Cinco formatos pedagógicos: Tutorial, Flashcards, Quiz, Resumen Ejecutivo y Guion de Clase.
- Evaluación de fidelidad y claridad pedagógica.
- Metadatos de aprendizaje y estimación del tiempo de estudio.
- Persistencia de documentos y resultados en OCI Object Storage.
- API REST con FastAPI y contratos validados mediante Pydantic v2.
- Interfaz Streamlit para cargar documentos y configurar la adaptación.
- Quiz interactivo con retroalimentación y avisos sobre preguntas que requieren revisión.
- Descarga en JSON, Markdown y PDF; exportación de Flashcards a CSV para Anki.
- Despliegue de FastAPI y Streamlit en OCI Compute mediante contenedores Docker.

## Arquitectura

```mermaid
flowchart TD
    A[Documento PDF / MD / TXT] --> B[Extracción y normalización]
    B --> C[Chunking]
    B -- imágenes de PDF --> V[Interpretación multimodal con Gemini]
    V -- descripciones con página de origen --> C
    C --> D[Embeddings]
    D --> E[(ChromaDB)]
    E --> F[Retrieval semántico]
    F --> G[Orquestación lineal del MVP]
    G --> H[Google Gemini]
    H --> I[Evaluación de fidelidad]
    F -. flujo multi-agente disponible .-> N1[Investigador RAG]
    N1 --> N2[Redactor Pedagógico]
    N2 --> N3[Crítico / Revisor]
    N3 -- score bajo y quedan reintentos --> N2
    N3 --> J
    I --> J[Metadatos pedagógicos]
    J --> K[Respuesta JSON]
    B --> L[(OCI Object Storage)]
    K --> L
    K --> M[Cliente / Streamlit]
```

El backend mantiene separadas las capas HTTP, los contratos y la lógica de negocio:

```text
endpoint -> servicio de adaptación -> RAG / Gemini / evaluación / metadatos
                                \-> servicio de almacenamiento -> OCI
```

El endpoint utiliza el flujo lineal por defecto (`USE_MULTIAGENT=false`). Con `USE_MOCK_LLM=false` y `USE_MULTIAGENT=true`, selecciona el servicio multi-agente de LangGraph, que reutiliza retrieval, generación y evaluación para permitir ciclos de revisión controlados. La selección del flujo depende de la configuración del entorno desplegado.

La descripción completa y los contratos de datos se encuentran en [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

### Advertencias de fidelidad

La política se aplica en el backend, tanto al flujo lineal como al multiagente,
sin modificar el cálculo de fidelidad.
`FIDELITY_SCORE_THRESHOLD` (por defecto `0.7`, entre 0 y 1) determina cuándo
el score queda por debajo del mínimo. Igualar el umbral no se considera estar por debajo.
Además, cualquier afirmación que el verificador marque sin respaldo requiere revisión,
aunque el score global supere ese mínimo.

El bloque `evaluacion_calidad` agrega estos campos:

| Campo | Significado |
|---|---|
| `umbral_fidelidad` | Umbral aplicado por el backend. |
| `requiere_revision` | `true` si el score está bajo el umbral o hay afirmaciones sin respaldo. |
| `afirmaciones_no_respaldadas` | Lista de `{ "item": 1, "texto": "..." }`. El índice 0 representa la introducción y 1..N la posición del item. |

Streamlit muestra el score como porcentaje con un indicador de color y texto respecto
del umbral. Los resultados observados muestran una advertencia, no una confirmación
verde de generación. En Quiz se marca visiblemente cada pregunta observada y su respuesta
se presenta como propuesta pendiente de revisión. Si solo hay un score bajo, sin detalle
por item, se advierte sobre todas las preguntas. Las advertencias no agregan regeneración ni eliminan
items. El flujo multiagente conserva sus ciclos de revisión; las advertencias
se aplican al resultado final, incluso si agotó los reintentos o conserva afirmaciones
sin respaldo con un score alto. El detalle se conserva en la respuesta,
en el JSON descargable y en el paquete enviado a OCI.

Antes de indexar o generar, ambos flujos reales exigen `DOCUMENT_MIN_WORDS` palabras (por defecto
`30`, configurable con un entero positivo). Si no se alcanza, devuelve HTTP 422 con
`DOCUMENTO_INSUFICIENTE` y la interfaz pide ampliar la fuente. Es un filtro preventivo
de longitud común a los cinco formatos, no una garantía de suficiencia semántica:
superarlo no asegura que el documento permita responder cualquier pregunta.
La evaluación posterior sigue siendo necesaria y depende del verificador.

Los paquetes antiguos pueden tener los nuevos campos ausentes o nulos: se muestran
sin decisión de calidad, sin asumir un umbral ni aprobarlos. El modo mock devuelve
una evaluación sintética, no valida la suficiencia de la fuente ni llama a proveedores.

## Tecnologías principales

| Componente | Tecnología |
|---|---|
| API | FastAPI + Python 3.11+ |
| Interfaz | Streamlit |
| Validación | Pydantic v2 |
| LLM y embeddings | Google Gemini |
| Orquestación | LangChain + LangGraph, seleccionables desde el endpoint |
| Base vectorial | ChromaDB |
| Persistencia | OCI Object Storage |
| Despliegue | OCI Compute + Docker Compose + Traefik |
| Secretos en OCI | OCI Vault + Instance Principal |
| Pruebas | Pytest |

### Componentes

| Componente | Descripción |
|---|---|
| Backend FastAPI | Ingesta, RAG, generación, fidelidad, metadatos y persistencia en OCI. |
| Pipeline lineal | Disponible en `POST /api/v1/adaptar-contenido`. |
| Flujo multi-agente | Disponible en el mismo endpoint; se selecciona con `USE_MULTIAGENT=true` y `USE_MOCK_LLM=false`. |
| Frontend Streamlit | Conectado a los endpoints de extracción y adaptación de FastAPI. |
| Despliegue OCI Compute | Backend, frontend y servicio de acceso en contenedores, con HTTPS y autenticación. |
| Vínculo entre original y paquete | `documento_id` y `objeto_origen_id` se conservan en la respuesta y en el JSON persistido. |
| Contrato uniforme de errores | Los errores de dominio, validación, HTTP y los fallos inesperados usan el sobre `status` / `error`. |
| Diagramas técnicos | Extracción, interpretación multimodal (con modelo de respaldo opcional) e inclusión de las descripciones en el contexto RAG. |
| Quiz y exportaciones | Respuestas interactivas, explicación inmediata y exportación del paquete. |

## Estructura del repositorio

```text
backend/
├── app/
│   ├── api/v1/endpoints/   # Rutas HTTP
│   ├── core/               # Configuración global
│   ├── schemas/            # Contratos Pydantic
│   ├── services/           # Ingesta, RAG, Gemini y reglas de negocio
│   └── main.py             # Aplicación FastAPI
├── scripts/                # Utilidades y benchmarks
├── tests/                  # Pruebas automatizadas
├── .env.example            # Plantilla de configuración sin secretos
└── requirements.txt        # Dependencias fijadas
frontend/
├── components/              # Componentes de la interfaz Streamlit
├── services/                # Cliente HTTP para FastAPI
├── tests/                   # Pruebas del frontend
├── app.py                   # Punto de entrada de Streamlit
├── .env.example             # URL local de la API
└── requirements.txt         # Dependencias del frontend
deploy/oci/
├── compose.backend.yml      # Backend, frontend y demo_auth; acceso público mediante Traefik
├── demo_auth/               # Página de acceso y verificación de sesiones
├── DEMO_ACCESS.md           # Acceso protegido y comprobaciones
└── README.md                # Guía operativa de despliegue en OCI Compute
docs/
└── ARCHITECTURE.md          # Arquitectura y contratos oficiales
```

## Requisitos

- Python 3.11 o superior.
- Git.
- Docker y Docker Compose para reproducir el despliegue en contenedores.
- Una API key de Google Gemini para probar el pipeline real.
- Una cuenta de OCI con Object Storage para probar la persistencia real.

El modo mock permite probar el contrato de adaptación sin consumir Gemini ni escribir objetos en OCI.

## Instalación local

Clonar el repositorio y entrar al backend:

```powershell
git clone https://github.com/LeandroMelchiori/nuevamente-g10-latam-equipo21.git
cd nuevamente-g10-latam-equipo21/backend
```

Crear y activar un entorno virtual:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

En Linux o macOS, la activación equivalente es:

```bash
source .venv/bin/activate
```

Instalar las dependencias:

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Crear la configuración local a partir de la plantilla:

```powershell
Copy-Item .env.example .env
```

En Linux o macOS:

```bash
cp .env.example .env
```

El archivo `.env` contiene configuración local y secretos: **nunca debe agregarse a Git**.

### Instalación del frontend

En una segunda terminal, entrar a `frontend/`, crear otro entorno virtual e
instalar sus dependencias:

```powershell
cd ..\frontend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

En Linux o macOS, utilizar `source .venv/bin/activate` y
`cp .env.example .env`. La plantilla configura el acceso local a FastAPI sin
incluir secretos.

## Configuración

Las variables disponibles se encuentran en [`backend/.env.example`](backend/.env.example).

### Aplicación

| Variable | Valor de ejemplo | Uso |
|---|---|---|
| `ENVIRONMENT` | `development` | Entorno de ejecución. |
| `API_V1_STR` | `/api/v1` | Prefijo de las rutas de la API. |
| `PROJECT_NAME` | `NuevaMente API` | Nombre expuesto por FastAPI. |
| `VERSION` | `0.1.0` | Versión informativa de la API. |
| `USE_MOCK_LLM` | `true` | Activa la respuesta mock sin llamadas externas. |
| `USE_MULTIAGENT` | `false` | Selecciona el grafo multiagente cuando el modo mock está desactivado. Ambos flujos reales aplican la política de advertencias de fidelidad. |
| `CORS_ORIGINS` | `["http://localhost:8501"]` | Orígenes autorizados para el frontend. |

### Gemini y RAG

| Variable | Valor de ejemplo | Uso |
|---|---|---|
| `GEMINI_API_KEY` | `tu_api_key_aqui` | Credencial de Gemini; obligatoria para el pipeline real. |
| `GEMINI_MODEL_NAME` | `gemini-3.8-flash` | Modelo generativo. |
| `GEMINI_FALLBACK_MODEL_NAME` | vacío | Modelo de respaldo opcional ante cuota (429) o indisponibilidad (503); debe ser distinto del principal. |
| `GEMINI_EMBEDDING_MODEL_NAME` | `gemini-embedding-001` | Modelo de embeddings. |
| `GEMINI_TIMEOUT_SECONDS` | `30` | Tiempo máximo por llamada al proveedor. |
| `DIAGRAM_MAX_IMAGES_PER_DOCUMENT` | `10` | Máximo de imágenes interpretadas por PDF antes de rechazar la solicitud. |
| `DIAGRAM_MIN_IMAGE_AREA_PIXELS` | `10000` | Área mínima para interpretar una imagen y descartar íconos pequeños. |
| `CHROMA_PERSIST_DIRECTORY` | `./chroma_db` | Directorio local de ChromaDB. |
| `RETRIEVAL_TOP_K` | `5` | Límite de recuperación de una consulta simple; el flujo por ventanas utiliza cupos por zona. |
| `RETRIEVAL_SCORE_THRESHOLD` | `0.35` | Umbral mínimo de similitud. |
| `RETRIEVAL_MAX_CONTEXT_TOKENS` | `6000` | Presupuesto global aproximado del contexto ensamblado, incluidas sus referencias. |
| `RETRIEVAL_MAX_VENTANAS` | `10` | Máximo de zonas del documento consultadas para ampliar cobertura. |
| `RETRIEVAL_VENTANA_CHARS` | `2000` | Tamaño utilizado para calcular la cantidad de ventanas. |
| `RETRIEVAL_VENTANA_CANDIDATOS` | `8` | Mínimo de candidatos solicitados por ventana; puede crecer según su cupo. |
| `RETRIEVAL_FRAGMENTOS_POR_VENTANA` | `2` | Cupo mínimo por zona, sujeto a candidatos disponibles y al presupuesto global. |
| `FIDELITY_SCORE_THRESHOLD` | `0.7` | Umbral de fidelidad contra la fuente. |
| `DOCUMENT_MIN_WORDS` | `30` | Mínimo preventivo de palabras antes de indexar y generar en el flujo real. |
| `MULTI_AGENT_MAX_ITERATIONS` | `3` | Máximo de iteraciones Redactor-Crítico del flujo multi-agente. |

Si se configura un modelo de respaldo, `GeminiProvider` lo utiliza solo cuando el
principal falla por cuota o indisponibilidad. Los demás errores mantienen el
comportamiento anterior. Si ambos modelos fallan, la API conserva el error
`LLM_NO_DISPONIBLE`; el modelo utilizado y el motivo del cambio quedan solo en logs.

La interpretación de diagramas también recurre al modelo de respaldo cuando el principal
falla por cuota (429) o indisponibilidad (503). Ese modelo debe aceptar imágenes. Si ambos
fallan, la imagen se omite y la extracción continúa.

### OCI Object Storage

| Variable | Valor de ejemplo | Uso |
|---|---|---|
| `OCI_AUTH_MODE` | `api_key` | Valor de la plantilla local `.env.example`. Si no se define, el código usa `instance_principal`, recomendado en OCI Compute. |
| `OCI_NAMESPACE` | `tu_namespace_oci_aqui` | Namespace de Object Storage. |
| `OCI_BUCKET_NAME` | `nuevamente-contenidos-educativos` | Bucket privado del proyecto. |
| `OCI_REGION` | `sa-saopaulo-1` | Región de OCI. |
| `OCI_USER_OCID` | valor local | Usuario técnico para autenticación por API key. |
| `OCI_TENANCY_OCID` | valor local | Tenancy de OCI. |
| `OCI_FINGERPRINT` | valor local | Fingerprint de la clave pública. |
| `OCI_KEY_FILE` | `~/.oci/oci_api_key.pem` | Ruta local a la clave privada. |
| `OCI_KEY_PASSPHRASE` | vacío | Passphrase, si la clave privada utiliza una. |

No compartas el archivo `.env`, `~/.oci/config`, claves `.pem` ni credenciales reales.

### Validación de configuración al iniciar

Cuando `USE_MOCK_LLM=false`, el backend valida la configuración del pipeline real al arrancar. Deben estar definidas como mínimo:

- `GEMINI_API_KEY`
- `OCI_NAMESPACE`

Si alguna falta, la aplicación no inicia y el mensaje de configuración identifica la variable ausente.

`OCI_AUTH_MODE` mantiene `instance_principal` como valor predeterminado para el despliegue en OCI Compute.

Para desarrollo local con credenciales de usuario:

```dotenv
USE_MOCK_LLM=false
GEMINI_API_KEY=tu_api_key
OCI_NAMESPACE=tu_namespace
OCI_AUTH_MODE=api_key
```

Para una VM de OCI Compute:

```dotenv
USE_MOCK_LLM=false
GEMINI_API_KEY=tu_api_key
OCI_NAMESPACE=tu_namespace
OCI_AUTH_MODE=instance_principal
```

En la VM no deben copiarse `OCI_USER_OCID`, `OCI_TENANCY_OCID`, `OCI_FINGERPRINT` ni claves privadas cuando se utiliza `instance_principal`.

## Configuración de OCI Object Storage

1. Seleccionar la región donde se ejecutará el proyecto; el entorno actual utiliza São Paulo (`sa-saopaulo-1`).
2. Crear un bucket **privado** llamado `nuevamente-contenidos-educativos` o definir otro nombre mediante `OCI_BUCKET_NAME`.
3. Crear un grupo IAM para el servicio y asignarle una política limitada al bucket requerido.
4. Crear un usuario técnico, agregarlo al grupo y registrar su clave pública de API.
5. Guardar la clave privada solamente en el equipo o instancia que ejecuta el backend.
6. En local, completar `OCI_AUTH_MODE=api_key` y las variables de la credencial dentro del `.env`.
7. En OCI Compute, utilizar `OCI_AUTH_MODE=instance_principal` y dejar vacías las variables de API key.
8. Verificar permisos de carga y lectura sin otorgar acceso a otros buckets.

Para despliegues sobre una instancia de OCI debe utilizarse la autenticación mediante principal de instancia, evitando claves de usuario almacenadas en el servidor.

La carga del documento original y del paquete generado está conectada al pipeline integral.

Las fallas normales de persistencia en OCI no descartan el contenido generado: el endpoint conserva HTTP 200 y devuelve `almacenamiento_oci.status_upload="error"`.

Las fallas de autenticación o autorización contra OCI se consideran errores de configuración o credenciales y se devuelven al cliente como HTTP 502 con el código `OCI_AUTENTICACION_ERROR`, sin exponer credenciales ni detalles sensibles.

## Despliegue en OCI Compute

El despliegue validado ejecuta FastAPI y Streamlit como contenedores separados.
La demo cuenta con HTTPS y autenticación mediante usuario y contraseña. El acceso
de evaluadores, las pruebas externas y la limpieza administrativa del bucket se
describen en [la guía de acceso protegido](deploy/oci/DEMO_ACCESS.md).

Traefik publica Streamlit y las rutas del servicio `demo_auth` para iniciar y
cerrar sesión. `ForwardAuth` verifica la cookie antes de servir la interfaz.
FastAPI no publica puertos en el host
ni tiene una ruta habilitada en Traefik; el frontend lo consume mediante la red
`backend_internal`. El backend también está conectado a `proxy` para tener
egreso hacia Gemini, OCI y el servicio de metadatos de Instance Principal:
esto no implica aislamiento exclusivo respecto de otros contenedores de esa
red compartida. La VM utiliza Instance Principal para acceder a Object Storage
y recuperar desde OCI Vault la clave de Gemini sin versionarla.

La construcción de imágenes, configuración de Vault, inicio de servicios,
health checks y prueba end-to-end de persistencia están documentados en
[`deploy/oci/README.md`](deploy/oci/README.md).

## Ejecución

Los comandos del backend deben ejecutarse desde `backend/`, con su entorno virtual activo.

### Modo mock

Permite comprobar el contrato HTTP sin utilizar Gemini, ChromaDB ni OCI:

```dotenv
USE_MOCK_LLM=true
```

Después de iniciar la API, puede comprobarse el modo mock desde PowerShell:

```powershell
$body = @{
    documento_titulo = "Introducción a las redes VCN"
    documento_contenido = "Una Virtual Cloud Network es una red privada y configurable dentro de Oracle Cloud Infrastructure."
    perfil_destinatario = "Principiante"
    formato_salida = "Flashcards"
    nicho_sector = "General"
    nivel_detalle = "Didactico"
} | ConvertTo-Json

Invoke-RestMethod `
    -Method Post `
    -Uri "http://127.0.0.1:8000/api/v1/adaptar-contenido" `
    -ContentType "application/json" `
    -Body $body
```

### Pipeline real

Ejecuta recuperación, Gemini, evaluación, metadatos y persistencia en OCI:

```dotenv
USE_MOCK_LLM=false
GEMINI_API_KEY=tu_api_key
OCI_AUTH_MODE=api_key
OCI_NAMESPACE=tu_namespace
```

En el pipeline real también deben completarse las variables OCI restantes descritas en la sección de configuración. Dentro de OCI Compute debe utilizarse `OCI_AUTH_MODE=instance_principal` y no deben copiarse credenciales de usuario a la instancia.

Iniciar la API en modo desarrollo:

```powershell
python -m uvicorn app.main:app --reload
```

Servicios disponibles:

- API: <http://127.0.0.1:8000>
- Estado: <http://127.0.0.1:8000/api/v1/health>
- Swagger UI: <http://127.0.0.1:8000/api/v1/docs>
- Acceso corto a Swagger: <http://127.0.0.1:8000/docs>.
- OpenAPI: <http://127.0.0.1:8000/api/v1/openapi.json>

### Frontend Streamlit

Con FastAPI en ejecución, iniciar la interfaz desde `frontend/` y con el entorno
virtual del frontend activo:

```powershell
python -m streamlit run app.py
```

La interfaz queda disponible en <http://127.0.0.1:8501> y consume por defecto
la API en `http://127.0.0.1:8000/api/v1`. La variable `API_BASE_URL` de
`frontend/.env` permite utilizar otra dirección.

### Pruebas automatizadas

Desde `backend/`, con el entorno virtual del backend activo:

```powershell
python -m pytest tests -q
```

Desde `frontend/`, con el entorno virtual del frontend activo:

```powershell
python -m pytest tests -q
```

El entorno de pruebas del frontend necesita Pytest además de sus dependencias
de ejecución (`python -m pip install pytest==9.1.1`). Para comprobar el servicio
de acceso, desde la raíz del repositorio y con las dependencias de
`deploy/oci/demo_auth/requirements.txt`, Pytest y HTTPX instalados:

```powershell
python -m pytest deploy/oci/demo_auth/test_app.py -q
```

La prueba contra el bucket real es opt-in para evitar escrituras accidentales durante una ejecución normal:

```powershell
$env:RUN_OCI_INTEGRATION = "1"
python -m pytest tests/test_storage_oci_integration.py -v -s
Remove-Item Env:RUN_OCI_INTEGRATION
```

La política IAM del proyecto permite crear y leer objetos, pero no eliminarlos. Por ese motivo, el objeto pequeño generado por la prueba puede permanecer en el bucket y requerir limpieza manual desde una identidad administrativa.

## Uso de la API

### 1. Extraer texto de un documento

`POST /api/v1/documents/extract` recibe un archivo PDF, Markdown o TXT como `multipart/form-data`.

Ejemplo con `curl`:

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/documents/extract" \
  -F "file=@documento.pdf"
```

La respuesta entrega `text`, `pages`, `metadata`, `documento_id`, `objeto_id` y
`status_upload`. Si se interpretaron imágenes, también incluye `diagramas` con
su descripción, página, índice y nombre. El frontend reenvía `text` como
`documento_contenido`, `pages` como `documento_paginas`, el identificador estable,
`objeto_id` como `objeto_origen_id` solo si la carga fue exitosa, y `diagramas`.

La extracción procesa imágenes embebidas de PDF con texto extraíble. Descarta imágenes
pequeñas según `DIAGRAM_MIN_IMAGE_AREA_PIXELS` y rechaza antes de consumir Gemini
los documentos que superan `DIAGRAM_MAX_IMAGES_PER_DOCUMENT` candidatos. Una
imagen inválida o cuya interpretación falla se omite y se conserva la extracción
textual.

### 2. Adaptar el contenido

`POST /api/v1/adaptar-contenido` recibe texto previamente extraído y los cuatro ejes de personalización.

Request de ejemplo:

```json
{
  "documento_titulo": "Introducción a las redes VCN",
  "documento_contenido": "Una Virtual Cloud Network es una red privada y configurable dentro de Oracle Cloud Infrastructure. Sus subredes organizan los recursos. Un Internet Gateway permite la conexión a Internet cuando las rutas y las reglas de seguridad lo autorizan.",
  "perfil_destinatario": "Principiante",
  "formato_salida": "Flashcards",
  "nicho_sector": "General",
  "nivel_detalle": "Didactico"
}
```

Response de ejemplo:

```json
{
  "status": "exito",
  "metadatos": {
    "perfil_aplicado": "Principiante",
    "formato_generado": "Flashcards",
    "tiempo_estimado_estudio_minutos": 5,
    "conceptos_clave": ["VCN", "Subredes", "Internet Gateway"],
    "prerrequisitos": []
  },
  "contenido_adaptado": {
    "titulo": "Introducción a las redes VCN",
    "introduccion_contextualizada": "Estas tarjetas resumen los conceptos principales del documento.",
    "items": [
      {
        "frente": "¿Qué es una VCN?",
        "dorso": "Una red privada configurable dentro de OCI.",
        "pista_didactica": "Imagina una red aislada propia dentro de la nube."
      }
    ]
  },
  "evaluacion_calidad": {
    "anclaje_fuente_score": 0.95,
    "claridad_pedagogica": "Alta",
    "observaciones": "El contenido se encuentra respaldado por la fuente.",
    "umbral_fidelidad": 0.7,
    "requiere_revision": false,
    "afirmaciones_no_respaldadas": []
  },
  "almacenamiento_oci": {
    "documento_id": "identificador-derivado-del-texto",
    "objeto_origen_id": null,
    "bucket": "nuevamente-contenidos-educativos",
    "objeto_id": "contenido-introduccion-a-las-redes-vcn-principiante-flashcards-a1b2c3d4e5f6.json",
    "status_upload": "completado"
  }
}
```

Los identificadores del ejemplo son ilustrativos. `objeto_origen_id` queda nulo
cuando se adapta texto directo sin una carga previa; al reenviar el objeto
original de la extracción, el paquete conserva ese vínculo. La estructura
completa está descrita en [Arquitectura y contratos](docs/ARCHITECTURE.md).

Valores admitidos:

- `perfil_destinatario`: `Principiante`, `Desarrollador_Junior_SemiSenior`, `Lider_Tecnico_Arquitecto`, `Gestor_Ejecutivo_No_Tecnico`.
- `formato_salida`: `Tutorial`, `Flashcards`, `Quiz`, `Resumen_Ejecutivo`, `Guion_Clase`.
- `nicho_sector`: `Fintech`, `Salud`, `Ecommerce`, `General`.
- `nivel_detalle`: `Introductorio`, `Didactico`, `Tecnico_Profundo`.

> Con `USE_MOCK_LLM=true`, el endpoint devuelve datos de prueba respetando el contrato y no ejecuta servicios externos. Con `USE_MOCK_LLM=false`, utiliza el pipeline real y persiste el paquete generado mediante OCI Object Storage.

### Comportamiento ante errores

- Una entrada inválida devuelve HTTP 422 con `status: "error"` y el bloque `error` (`codigo`, `mensaje`).
- Un fallo del LLM o del vector store devuelve HTTP 502 sin exponer trazas ni credenciales.
- Un fallo ordinario de carga en OCI no invalida el contenido generado: devuelve HTTP 200 con `almacenamiento_oci.status_upload: "error"`. Los errores de autenticación o permisos devuelven HTTP 502 con `OCI_AUTENTICACION_ERROR`.
- Los errores quedan asociados a un identificador de petición en los logs del backend.

Ejemplo de entrada inválida:

```json
{
  "status": "error",
  "error": {
    "codigo": "ENTRADA_INVALIDA",
    "mensaje": "Campo 'perfil_destinatario': Input should be 'Principiante', 'Desarrollador_Junior_SemiSenior', 'Lider_Tecnico_Arquitecto' or 'Gestor_Ejecutivo_No_Tecnico'"
  }
}
```

## Seguridad

- No versionar `.env`, claves privadas, tokens ni archivos `.pem`.
- No incluir credenciales reales en capturas, issues, logs o pull requests.
- Utilizar usuarios técnicos y permisos de mínimo privilegio en OCI.
- Rotar inmediatamente cualquier credencial que haya sido expuesta.

## Documentación adicional

- [Arquitectura y contratos](docs/ARCHITECTURE.md)
- [Despliegue en OCI Compute](deploy/oci/README.md)
- [Guía de contribución](CONTRIBUTING.md)
