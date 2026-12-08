# Proyecto final: GalMorph

Un sistema RAG que responde preguntas de investigación sobre morfología de galaxias.

| Equipo GalMorph |
| --- |
| Castillo Aranda Ángel Ricardo |
| Lara Andrade Luis |

- Descarga: [Video](<Videos/PruebaDeUso.mp4>)
- Ver: [Ver en YouTube](https://youtu.be/-sSZmlpma9c)


## Organización del proyecto

```text
Proyecto final - RAG - GalMorph/
├── .streamlit/
│   └── config.toml
├── app/
│   ├── __init__.py
│   ├── main.py
│   ├── config.py
│   ├── dependencies.py
│   ├── api/
│   │   ├── __init__.py
│   │   ├── query.py
│   │   ├── documents.py
│   │   ├── conversations.py
│   │   └── errors.py
│   ├── application/
│   │   ├── __init__.py
│   │   ├── orchestrator.py
│   │   ├── ingestion.py
│   │   └── errors.py
│   ├── domain/
│   │   ├── __init__.py
│   │   ├── retrieval.py
│   │   └── validator.py
│   └── infrastructure/
│       ├── __init__.py
│       ├── google_ai.py
│       ├── chroma_store.py
│       └── memory_repository.py
├── contracts/
│   ├── __init__.py
│   ├── schemas.py
│   └── backend_ports.py
├── corpus/
│   ├── 01_foundations/
│   ├── 02_basic_theories/
│   ├── 03_advanced_theories/
│   ├── 04_research_infrastructure/
│   └── 05_research_frontier/
├── corpus_metadata/
│   ├── coverage.json
│   ├── manifest.json
│   ├── sources.json
│   └── taxonomy.json
├── scripts/
│   ├── README.md
│   ├── download_corpus.py
│   ├── requirements-corpus.txt
│   ├── sources.json
│   ├── taxonomy.json
│   └── test_download_corpus.py
├── tests/
│   ├── test_fastapi.py
│   ├── test_orchestrator.py
│   └── test_ingestion_minimal.py
├── ui/
│   ├── __init__.py
│   ├── streamlit_app.py
│   └── frontend/
│       ├── __init__.py
│       ├── config.py
│       ├── demo.py
│       ├── gateway.py
│       ├── state.py
│       └── views.py
├── .env.example
├── INTEGRATION.md
├── main.py
├── pyproject.toml
├── requirements.txt
└── README.md
```

Durante la configuración y ejecución también se crean `venv/` (entorno virtual), `.env` (configuración local) y `storage/chroma/` (índice vectorial persistente). Estos archivos y directorios no deben subirse al repositorio. Se omiten los directorios generados por Python, como `__pycache__/`.

## Arquitectura del sistema

GalMorph-RAG está constituido por cinco módulos principales.
Los siguientes diagramas representan el flujo de información,
las interfaces entre componentes y las transformaciones de
datos realizadas durante la ejecución del sistema.

### 1. Interfaz de usuario y API

Representa la comunicación entre Streamlit y FastAPI,
así como las interfaces que conectan la capa de presentación
con los motores de ingesta y procesamiento de consultas.

![Interfaz de usuario y API](Images/01_frontend_and_api.svg)

### 2. Motor de ingesta

Se encarga de la extracción, segmentación y transformación
vectorial de los documentos, así como del almacenamiento
de sus contenidos y metadatos en ChromaDB.

![Motor de ingesta](Images/02_ingestion_engine.svg)

### 3. Motor de recuperación

Transforma las consultas del usuario en representaciones
vectoriales y recupera los fragmentos documentales más
relevantes mediante búsquedas por similitud semántica.

![Motor de recuperación](Images/03_retrieval_engine.svg)

### 4. Orquestador RAG

Coordina los módulos responsables del procesamiento de
consultas, la evaluación del dominio, la recuperación de
evidencia y la toma de decisiones para generar una respuesta
o abstenerse cuando la información disponible es insuficiente.

![Orquestador RAG](Images/04_rag_orchestrator.svg)

### 5. Motor de generación y validación

Construye el contexto a partir de la evidencia recuperada,
genera una respuesta mediante Gemini y valida las referencias
documentales antes de entregar el resultado al usuario.

![Motor de generación y validación](Images/05_generation_and_validation_engine.svg)

## Módulos del proyecto

| Directorio | Descripción |
| --- | --- |
| `.streamlit/` | Configuración de la interfaz web de Streamlit. |
| `app/` | Backend de GalMorph. Contiene la aplicación FastAPI, la configuración y la inicialización de sus dependencias. |
| `app/api/` | Endpoints HTTP para consultas, documentos y conversaciones, así como el manejo de errores de la API. |
| `app/application/` | Casos de uso del sistema: orquestación del flujo RAG e ingesta de documentos. |
| `app/domain/` | Lógica de recuperación semántica y validación de citas. |
| `app/infrastructure/` | Integración con Google AI y ChromaDB; almacenamiento temporal de conversaciones en memoria. |
| `contracts/` | Esquemas de datos compartidos y protocolos que definen las interfaces entre los módulos del sistema. |
| `corpus/` | Documentos científicos organizados por categoría temática, utilizados como fuente de conocimiento. |
| `corpus_metadata/` | Registro de fuentes, taxonomía, manifiesto de documentos descargados y cobertura temática del corpus. |
| `scripts/` | Herramientas para descargar, organizar y verificar el corpus científico. |
| `tests/` | Pruebas de los endpoints de FastAPI, del orquestador y de la ingesta. |
| `ui/` | Punto de entrada de la interfaz web desarrollada con Streamlit. |
| `ui/frontend/` | Configuración, cliente HTTP, estado de sesión, vistas y modo de demostración de la interfaz. |
| `storage/chroma/` | Directorio local generado durante la ejecución. Almacena los vectores, fragmentos y metadatos de ChromaDB de forma persistente. |

El archivo `main.py` de la raíz inicia y supervisa los procesos de FastAPI y Streamlit. `requirements.txt` contiene las dependencias del proyecto y `pyproject.toml` configura las herramientas de desarrollo y pruebas.

## Build

### 1. Crear y activar el entorno virtual

Se recomienda Python 3.12. Ejecutar los siguientes comandos desde el directorio raíz del proyecto:

```bash
python3 -m venv venv
```

Activar el entorno virtual con el comando correspondiente al intérprete de comandos utilizado.

**Bash o Zsh (Linux/macOS):**

```bash
source venv/bin/activate
```

**Fish:**

```fish
source venv/bin/activate.fish
```

**PowerShell (Windows):**

```powershell
.\venv\Scripts\Activate.ps1
```

Una vez activado el entorno virtual, instalar las dependencias:

```bash
python -m pip install -r requirements.txt
```

Para salir del entorno virtual, ejecutar `deactivate`.

### 2. Usar tu propia clave API de Google AI Studio

GalMorph utiliza Google AI para generar los embeddings de los documentos y de las preguntas, y Gemini para generar las respuestas. ChromaDB se ejecuta localmente y no requiere una clave API.

1. Acceder a [Google AI Studio](https://aistudio.google.com/apikey) e iniciar sesión con una cuenta de Google.
2. Seleccionar **Create API key** (Crear clave de API).
3. Seleccionar un proyecto de Google Cloud existente o crear uno nuevo.
4. Copiar la clave API generada.

Desde el directorio raíz de GalMorph, crear el archivo `.env` a partir del archivo de ejemplo (si aún no existe):

```bash
cp -n .env.example .env
```

En Windows se puede utilizar `Copy-Item .env.example .env` si el archivo de destino aún no existe.

Abrir `.env` con un editor de texto y asignar la clave obtenida a la variable `GOOGLE_API_KEY`:

```dotenv
GOOGLE_API_KEY=TU_CLAVE_API
```

Conservar las demás variables de configuración de `.env.example`. Entre ellas se encuentran los modelos de Google AI, la ruta local de ChromaDB, el tamaño de los fragmentos y el umbral de similitud utilizado durante la recuperación.

Verificar que los siguientes patrones estén incluidos en `.gitignore` (sin eliminar las reglas existentes):

```gitignore
.env
.env.*
!.env.example
venv/
storage/chroma/
__pycache__/
.pytest_cache/
```

**No subir el archivo `.env` ni compartir la clave API.** Únicamente se debe versionar `.env.example`, sin credenciales. Para verificar que Git ignora la configuración local:

```bash
git check-ignore .env
```

### 3. Ejecutar la aplicación

Con el entorno virtual activado y el archivo `.env` configurado, ejecutar en Linux/macOS:

```bash
python main.py
```

Este comando inicia ambos servicios. Con los puertos predeterminados:

| Servicio | Dirección |
| --- | --- |
| Interfaz Streamlit | <http://127.0.0.1:8501> |
| FastAPI (Swagger) | <http://127.0.0.1:8000/docs> |

Para detener la aplicación, presionar `Ctrl+C`.

También es posible iniciar ambos servicios por separado, en dos terminales con el entorno virtual activado (incluido Windows):

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

```bash
python -m streamlit run ui/streamlit_app.py
```

### 4. Indexar documentos y realizar consultas

Desde la interfaz de Streamlit, cargar al menos cinco documentos distintos del directorio `corpus/` en formato PDF, TXT o Markdown. La presencia de archivos en `corpus/` no implica que hayan sido indexados: primero deben pasar por el proceso de ingesta.

Después de indexar los documentos, formular una pregunta relacionada con su contenido, por ejemplo: «¿Cómo permiten las curvas de rotación detectar la presencia de materia oscura?». El sistema debe responder en español y mostrar las citas, los fragmentos utilizados y sus puntuaciones de similitud cuando exista evidencia suficiente.

Para probar la abstención, formular una pregunta sin evidencia en el corpus, por ejemplo: «¿Cómo funciona el algoritmo de Dijkstra?».

GalMorph recupera los fragmentos mediante similitud coseno, con `top_k=5` por defecto y un umbral inicial configurable de `0.50`. Si no hay fragmentos que superen o igualen el umbral, o Gemini determina que no contienen evidencia suficiente, el sistema se abstiene. También se comprueba que las citas correspondan a fragmentos recuperados. El umbral es un valor inicial que puede ajustarse con pruebas del corpus.

ChromaDB conserva el índice al reiniciar FastAPI. El historial de conversaciones se mantiene únicamente en memoria durante la ejecución; no se utiliza una base de datos SQLite independiente.

# Referencias

- Alammar, J., & Grootendorst, M. (2024). Hands-on large language models: Language understanding and generation. O'Reilly Media.

- Mendelevitch, O., & Bao, F. S. (2026). Hands-on RAG for production: Design, develop, and deploy production-ready RAG applications. O'Reilly Media.

- Chip Huyen (2024). AI engineering: building applications with foundation models. O'Reilly Media.
