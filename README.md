# TranscriberApp

[![CI](https://github.com/felix-murcia/transcriberapp-v2/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/felix-murcia/transcriberapp-v2/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-blue?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.116-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green)

Aplicación autoalojada para transcribir audio y resumirlo con IA. Subes o grabas un audio, Groq (Whisper) lo transcribe y un proveedor de IA (hoy Gemini) genera resúmenes estructurados con doce modos pensados para roles y situaciones distintas. Un chat con respuesta en streaming permite hacer preguntas sobre cada transcripción. También puedes grabar una reunión de Teams, Zoom o Meet desde el navegador, o importar la transcripción que esas herramientas ya generan.

**Público objetivo:** equipos de ingeniería, product managers, project managers y QA que necesitan resúmenes por rol de reuniones, y cualquiera que quiera revisar una entrevista de trabajo.

---

## Capturas

**Pantalla principal:** sesión, modo de procesamiento, grabación de audio o de una reunión e importación de transcripciones.

![Pantalla principal de TranscriberApp para crear un trabajo nuevo](docs/images/nuevo-trabajo.webp)

| Historial | Chat sobre el trabajo |
|---|---|
| ![Panel lateral con el historial de trabajos y sus modos](docs/images/historial.webp) | ![Panel del agente de IA junto a la evaluación de una entrevista](docs/images/chat.webp) |

---

## Funcionalidades

- **Grabación en el navegador** (MediaRecorder) con descarga y borrado.
- **Grabar una reunión online** (botón «Grabar reunión»). El navegador pide compartir una pestaña con audio (`getDisplayMedia`), por ejemplo la de Teams, Zoom o Meet en la web, y mezcla ese audio con tu micrófono. Así no hace falta poner el móvil en el altavoz. Funciona en Chrome o Edge de escritorio; si la pestaña se comparte sin audio, la aplicación avisa. Para el audio de una aplicación de escritorio hay que usar su versión web.
- **Importar una transcripción** ya hecha (`.vtt`, `.srt` o `.txt`): entiende los VTT de Teams (`<v Nombre>`), las líneas «Nombre: texto» de Zoom y el SRT, une los turnos consecutivos del mismo hablante y salta la transcripción con Groq. Después se puede resumir con cualquier modo.
- **Subida de ficheros por partes** (chunks de 2 MB) con barra de progreso, cancelación y consulta de las partes ya recibidas para poder reanudar.
- **Transcripción con Whisper**, en Groq (`whisper-large-v3`, por defecto) o en un servidor propio (`STT_PROVIDER=local`). El audio se convierte a MP3 mono de 16 kHz con `ffmpeg`; si supera el límite, se trocea y las partes se transcriben en paralelo (con reintento ante límites de velocidad) y se unen en orden.
- **Doce modos de resumen:**

  | Modo | Nombre | Propósito |
  |---|---|---|
  | `resumen` | Resumen general | Resumen estructurado con puntos clave y siguientes pasos |
  | `tecnico` | Análisis técnico | Arquitectura, decisiones, riesgos y recomendaciones |
  | `ejecutivo` | Resumen ejecutivo | Impacto de negocio y decisiones requeridas |
  | `refinamiento` | Refinamiento | Decisiones, historias de usuario, tareas y dudas abiertas |
  | `bullet` | Puntos clave | Máximo 12 viñetas |
  | `comparative` | Análisis comparativo | Tabla de alternativas con pros, contras y matriz de decisión |
  | `product_manager` | Perspectiva Product Manager | Funcionalidades, priorización, métricas y roadmap |
  | `project_manager` | Perspectiva Project Manager | Estado, hitos, bloqueos y recursos |
  | `quality_assurance` | Perspectiva QA | Escenarios de prueba, huecos de cobertura y riesgos |
  | `segunda_lectura` | Segunda lectura | Lectura crítica de lo que el equipo pudo pasar por alto, con una cita literal por hallazgo y lo que debería haberse tratado y no se tocó |
  | `tareas` | Tareas estructuradas | Lista de tareas con responsable, prioridad, estimación y criterios de aceptación; se descarga en CSV o JSON |
  | `entrevista` | Entrevista de trabajo | Examinador estricto y honesto: nota por pregunta, puntos fuertes y débiles, respuesta mejorada (método STAR) y plan de mejora |

  **Orden de uso:** la primera pasada de cada audio siempre es `resumen`, así que el selector de modo está bloqueado (con una nota que lo explica) hasta que termina todo el proceso. Después se habilita para lanzar el resto de modos sobre la transcripción guardada, sin volver a transcribir.

- **Identificación de hablantes local.** Con los modelos de la imagen (sherpa-onnx, CPU, sin enviar el audio a terceros) la transcripción sale etiquetada «Hablante N: …» y los modos de IA atribuyen tareas y compromisos. Es opcional por audio: se marca la casilla «Identificar hablantes» antes de subir o grabar (por defecto desactivada, porque es lenta). Está disponible si los modelos están instalados; `DIARIZATION_ENABLED=false` la apaga y `DIARIZATION_THRESHOLD` (0,7 por defecto) ajusta el agrupado (más alto = menos hablantes) y `DIARIZATION_THREADS` (4) los hilos de CPU. Si salen más de 8 hablantes se da el agrupado por fallido y se conserva la transcripción sin etiquetar. Es lenta: unos 15–20 minutos por cada hora de audio. Si falla, se conserva la transcripción sin etiquetar.
- **Procesamiento en segundo plano.** El cliente recibe un `job_id` y consulta `/api/status/{job_id}` (`uploading`, `pending`, `processing`, `completed`, `failed`; `404` si el trabajo no existe).
- **Recuperación ante fallos, sin repetir trabajo ni volver a subir el audio:**
  - Si falla el resumen, **Reintentar resumen** reutiliza la transcripción guardada (no vuelve a gastar Groq).
  - Si falla antes de transcribir, **Reintentar con el audio guardado** reutiliza el audio del servidor.
  - Al arrancar, los trabajos que quedaron a medias (por un reinicio) se marcan como fallidos y son reintentables.
- **Re-resumir sin re-transcribir:** carga una transcripción del historial y ejecuta otro modo sobre el texto guardado.
- **Chat en streaming** basado solo en el contenido del trabajo. El servidor carga el contexto por `job_id`: por defecto envía los resúmenes y, a petición, la transcripción completa; el historial se recorta a los últimos 10 mensajes para ahorrar tokens.
- **Historial persistente** (PostgreSQL, o SQLite en local): cada audio agrupa sus resúmenes por modo; se puede renombrar, borrar y recargar. **Borrar un trabajo elimina también todos sus ficheros del disco.**
- **Notificación por email** opcional al terminar (`mailutils`).
- **Autenticación OAuth2** contra el [servidor OAuth2](https://github.com/felix-murcia/OAuth2Server) propio del proyecto (es el que se utiliza para la autenticación), con sesión por cookie firmada y comprobación de origen (CSRF).
- **Interfaz oscura** en React, con un único mensaje de estado bajo el audio y la etapa del proceso en vivo («Transcribiendo…», «Identificando a los hablantes…», «Generando el resumen…»). El campo del chat crece en vertical (Enter envía, Mayús+Enter salta de línea) y las tablas de los resúmenes se desplazan en horizontal sin deformar las columnas.
- **Diseño móvil:** barra de título fija con el menú del historial, el estado a la derecha del identificador del trabajo, y la barra se oculta al bajar.

---

## Transcripción: Groq o servidor propio

`STT_PROVIDER` elige el motor. Ambos usan la API de transcripción con formato OpenAI (`infrastructure/transcription/`), que debe devolver `verbose_json` con `segments` para poder identificar hablantes. Con `local`, el audio no sale de tu red (el resumen y el chat siguen usando el proveedor de IA) las partes se envían de una en una y cada petición espera hasta 20 minutos (5 en Groq). No hay cambio automático de motor: si el servidor elegido no responde, el trabajo falla y se puede reintentar.

---

## Arquitectura

Backend **hexagonal** (puertos y adaptadores); `backend/tests/test_architecture.py` hace cumplir por AST que el dominio no depende de nada exterior y que la aplicación no depende de adaptadores.

```
runner/web.py (FastAPI)  ──►  application (casos de uso)  ──►  domain (entidades + puertos)
                                                                    ▲
                                  infrastructure (adaptadores) ─────┘
```

Flujo de un audio:

1. `upload-chunk` × N → `upload-complete`: el trabajo se crea con la primera parte (estado `uploading`, el `jobId` viaja en la respuesta); `upload-complete` ensambla `audios/<job_id>.<ext>`, lo pasa a `processing` y lo encola. Cancelar o borrar un trabajo en subida elimina el registro y sus partes; volver a elegir el mismo fichero reanuda la subida bajo el mismo trabajo.
2. Groq transcribe → se guarda la transcripción.
3. El proveedor de IA genera el resumen → se guarda el resultado y se libera el audio.
4. El cliente consulta `/api/status/{job_id}` hasta `completed` o `failed`.

Las tareas corren dentro del proceso (`BackgroundTasks`), con un máximo de trabajos simultáneos configurable (`MAX_CONCURRENT_JOBS`).

### Nombres de ficheros de un trabajo

Todo lo que un trabajo guarda o genera empieza por su **job id**; así `find / -name '*<job_id>*'` lo encuentra todo. La convención está en `domain/job_files.py`:

| Fichero | Ruta |
|---|---|
| Audio subido | `audios/<job_id>.<ext>` |
| Transcripción | `transcripts/<job_id>.txt` |
| Resumen | `outputs/<job_id>-<modo>.md` |
| Métricas | `outputs/metrics/<job_id>-<modo>.json` |
| Temporales de ffmpeg | `<job_id>-stt-…/` (se borran al terminar) |

### Proveedores de IA

Un registro (`infrastructure/ai/providers.py`) construye el resumidor y el chat según `AI_PROVIDER` (o `USE_PROVIDER`; el primero tiene prioridad; por defecto `gemini`). Un proveedor desconocido falla al arrancar con la lista de los disponibles.

| Proveedor | Paquete | Notas |
|---|---|---|
| `gemini` | `infrastructure/ai/gemini/` | API nativa de Gemini; es el único que usa la API propia y el valor por defecto |
| `openrouter`, `nvidia`, `groq`, `opencode`, `kilo` | `infrastructure/ai/openai_compatible/` | Un único adaptador para cualquier endpoint compatible con la API de OpenAI |

Ningún otro módulo nombra a Gemini y un test lo impone. Las plantillas de los prompts son Jinja2 (`infrastructure/ai/prompt_templates/*.j2`), una por modo.

Añadir un proveedor compatible con OpenAI = su prefijo en `settings.PROVIDER_PREFIXES`, su nombre en `PROVIDER_NAMES` y sus variables `<PREFIJO>_API_KEY`, `_MODEL` y `_API_URL`. Cambiar de proveedor = solo la variable.

---

## Stack

| Capa | Tecnología |
|---|---|
| Backend | FastAPI 0.116, Uvicorn |
| Transcripción | Whisper: Groq API o servidor propio compatible con OpenAI |
| Resumen y chat | Gemini u otro proveedor registrado (ver arriba) |
| Audio | `ffmpeg` / `ffprobe` (binarios del sistema) |
| Hablantes | sherpa-onnx (CPU, local) con modelos pyannote y WeSpeaker |
| Plantillas de prompts | Jinja2 |
| Base de datos | SQLAlchemy 2.0 — PostgreSQL 16 (prod) o SQLite (local) |
| Redis | Presente en compose; el código todavía no lo usa |
| Frontend | React 18, TypeScript 5, Vite 6, `marked` |
| Proxy | Nginx (alpine): `/api/` y `/health` al backend, SPA para el resto. `nginx.conf` es configuración del servidor y está en `.gitignore` |
| Contenedores | Docker Compose (dev y prod) |
| CI | GitHub Actions: tests del backend y construcción de la imagen con prueba de arranque |

---

## Requisitos

- Docker y Docker Compose v2.
- Node.js 20+ y npm (el frontend se compila fuera de Docker con `npm run build`).
- Clave de [Groq](https://console.groq.com/) (transcripción) y de [Google AI Studio](https://aistudio.google.com/app/apikey) (resumen y chat), o la de otro proveedor compatible.
- Para grabar reuniones: Chrome o Edge de escritorio (el móvil no permite compartir una pestaña).
- El [servidor OAuth2](https://github.com/felix-murcia/OAuth2Server) en marcha: es el que utiliza la aplicación para el inicio de sesión.

---

## Puesta en marcha

### 1. Configuración

```bash
cp .env.example .env.dev    # desarrollo
cp .env.example .env.prod   # producción
```

Las claves y los parámetros de los proveedores de IA **no van en estos ficheros**: se leen de `.config/ai-keys.env` (ver [Configuración](#configuración)). Los `.env.*` llevan el resto: base de datos, OAuth2, sesión, límites.

### 2. Desarrollo

```bash
./run_dev.sh            # up (por defecto) | down | restart | logs
```

Compila el frontend, construye el backend y levanta el stack con recarga automática. Backend en el puerto **8003**, aplicación en `http://localhost:8088`.

### 3. Producción

```bash
./run_prod.sh           # up (por defecto) | down | restart | logs
```

Nginx (puerto 80), backend, PostgreSQL y Redis. `restart` recompila el frontend y reconstruye la imagen. Los scripts paran el entorno contrario antes de arrancar para evitar conflictos de red.

Los volúmenes del host (`/tmp/audios`, `/tmp/transcripts`, `/tmp/outputs`, `/tmp/outputs/metrics`, `/tmp/data`, `/tmp/logs`) conservan lo generado entre reinicios. **Reiniciar durante un procesado corta el trabajo**: queda como fallido y se puede reintentar.

### 4. Sin Docker

```bash
python -m venv venv_transcriber
source venv_transcriber/bin/activate
pip install -r backend/requirements-dev.txt   # solo runtime: requirements.txt
cp .env.example .env
python -m uvicorn backend.src.runner.web:app --host 0.0.0.0 --port 8002 --reload

# Frontend (otra terminal)
cd frontend && npm install && npm run dev
```

El esquema de la base de datos se crea y migra solo al arrancar.

---

## Configuración

### Claves y proveedores: `.config/ai-keys.env`

El compose de producción carga `.config/ai-keys.env` (enlace simbólico `.config` → `~/.config`). La plantilla es `ai-keys.env.example` y no debe contener secretos. La aplicación lee de cada bloque de proveedor (`GEMINI_`, `GROQ_`, `OPENROUTER_`, `NVIDIA_`, `OPENCODE_`, `KILOCODE_`) solo:

| Variable | Uso |
|---|---|
| `<PREFIJO>_API_KEY` | Clave del proveedor |
| `<PREFIJO>_MODEL` | Modelo (Gemini por defecto: `gemini-2.5-flash-lite`) |
| `<PREFIJO>_API_URL` | Se lee, pero los adaptadores de Gemini no la aplican (apunta al endpoint compatible con OpenAI y usan la API nativa) |

**Valores fijos en la aplicación**, ignorando lo que diga `ai-keys.env`: timeouts, límites de tokens, temperatura, `top_p` y formato de respuesta.

| Parámetro | Resumen | Chat | Transcripción (Groq) |
|---|---|---|---|
| Timeout | 120 s | 60 s | 300 s |
| Tokens máximos | 8192 | 4096 | — |
| Temperatura | 0.3 | 0.4 | — |

Los valores vacíos de la plantilla cuentan como no definidos.

### Variables principales

| Variable | Defecto | Descripción |
|---|---|---|
| `AI_PROVIDER` / `USE_PROVIDER` | `gemini` | Proveedor de IA (`AI_PROVIDER` tiene prioridad) |
| `GROQ_API_KEY` | — | Clave de transcripción |
| `GROQ_TTS_MODEL` | `whisper-large-v3` | Modelo de transcripción |
| `GROQ_API_URL_TTS` | `https://api.groq.com/openai/v1/audio/transcriptions` | Endpoint de transcripción de Groq |
| `LANGUAGE` | `es` | Idioma que se pasa a Whisper |
| `STT_PROVIDER` | `groq` | Motor de transcripción: `groq` o `local` |
| `LOCAL_STT_URL` | — | **Obligatoria con `local`.** URL completa del servidor, p. ej. `http://mi-servidor:8081/v1/audio/transcriptions` |
| `LOCAL_STT_MODEL` / `LOCAL_STT_API_KEY` | `whisper-1` / vacía | Modelo y clave del servidor local, si los necesita |
| `DIARIZATION_ENABLED` | automático | `false` apaga la identificación de hablantes; sin definir, se activa si los modelos están instalados |
| `DIARIZATION_THRESHOLD` | `0.7` | Umbral de agrupado (más alto = menos hablantes) |
| `DIARIZATION_THREADS` | `4` | Hilos de CPU |
| `DIARIZATION_SEGMENTATION_MODEL` / `DIARIZATION_EMBEDDING_MODEL` | `/app/models/segmentation.onnx` / `/app/models/embedding.onnx` | Rutas de los modelos (los descarga el `Dockerfile`) |
| `POSTGRES_URL` / `DATABASE_URL` | `sqlite:///./local.db` | Base de datos |
| `SESSION_SECRET` | — | **Obligatoria.** Firma de la cookie de sesión |
| `CORS_ALLOWED_ORIGINS` | vacío | Orígenes CORS separados por comas |
| `PUBLIC_OAUTH2_URL`, `OAUTH2_URL`, `OAUTH2_CLIENT_ID`, `OAUTH2_CLIENT_SECRET`, `PUBLIC_REDIRECT_URI` | — | [servidor OAuth2](https://github.com/felix-murcia/OAuth2Server) (URL pública, interna, cliente y redirección) |
| `OAUTH2_TOKEN_ENDPOINT`, `OAUTH2_USERINFO_ENDPOINT` | `/oauth2/token`, `/userinfo` | Rutas del [servidor OAuth2](https://github.com/felix-murcia/OAuth2Server) |
| `MAX_UPLOAD_MB` / `MAX_CHUNK_MB` | `500` / `8` | Límites de subida (total y por parte) |
| `MAX_CONCURRENT_JOBS` | `2` | Trabajos simultáneos |
| `APP_BASE_DIR` | `/app` | Base de `transcripts/` y `outputs/` |
| `UPLOADS_TEMP_DIR` | `/tmp/audios_chunks` | Zona temporal de subidas |
| `LOG_LEVEL` | `INFO` | Nivel de log |
| `ENVIRONMENT` | — | Con `production` el estado de los trabajos se guarda en SQL (también si se define `DATABASE_URL`) |

---

## API

Todas las rutas `/api/*` (salvo las de autenticación) requieren sesión.

**Salud:** `GET /health`.

**Autenticación**

| Método | Ruta | Descripción |
|---|---|---|
| `POST` | `/api/auth/oauth2/start` | Inicia el flujo OAuth2 |
| `GET` | `/oauth/callback` | Retorno del [servidor OAuth2](https://github.com/felix-murcia/OAuth2Server) |
| `GET` | `/api/auth/check` | Comprueba la sesión |
| `POST` | `/api/auth/logout` | Cierra la sesión |

**Procesamiento**

| Método | Ruta | Descripción |
|---|---|---|
| `POST` | `/api/process-audio` | Sube un audio y lo procesa en segundo plano; devuelve `job_id` |
| `POST` | `/api/process-text` | Resume un texto ya transcrito |
| `POST` | `/api/parse-transcript` | Convierte una transcripción importada (VTT, SRT o texto) en texto plano con hablantes; `400` si queda vacía |
| `POST` | `/api/upload-chunk` | Sube una parte de un fichero grande |
| `GET` | `/api/upload-status/{upload_id}` | Partes ya recibidas (para reanudar) |
| `POST` | `/api/upload-complete` | Ensambla las partes, pasa el trabajo a `processing` y lo encola |
| `POST` | `/api/upload-cancel` | Descarta una subida parcial |
| `GET` | `/api/status/{job_id}` | Estado, transcripción, resumen y error del trabajo |
| `POST` | `/api/retry-summary/{job_id}` | Reintenta solo el resumen con la transcripción guardada |
| `POST` | `/api/retry-audio/{job_id}` | Reintenta todo con el audio guardado en el servidor |

**Historial y conversaciones**

| Método | Ruta | Descripción |
|---|---|---|
| `POST` | `/api/transcriptions` | Guarda o actualiza un registro |
| `GET` | `/api/transcriptions` | Últimas 50 transcripciones del usuario |
| `GET` | `/api/transcriptions/{job_id}` | Registro completo |
| `PATCH` | `/api/transcriptions/{job_id}` | Renombra |
| `DELETE` | `/api/transcriptions/{job_id}` | Elimina el registro **y todos los ficheros del trabajo** |
| `POST` | `/api/conversations` | Guarda un mensaje de chat |
| `GET` | `/api/conversations/{job_id}` | Mensajes de un trabajo |
| `POST` | `/api/chat/stream` | Respuesta del chat en streaming (`job_id`, `message`, `history`, `include_transcription`) |

**Formatos de audio:** `.mp3`, `.webm`, `.wav`, `.m4a`, `.ogg`.

---

## Estructura

```
transcriberapp-v2/
├── backend/
│   ├── requirements.txt / requirements-dev.txt
│   ├── src/
│   │   ├── domain/            # entidades, puertos, modos, hablantes, importación de transcripciones, convención de nombres (job_files.py)
│   │   ├── application/       # audio_jobs, summary_retry, uploads, history, chat, use_cases
│   │   ├── infrastructure/
│   │   │   ├── ai/            # providers.py (registro), gemini/, openai_compatible/, prompts y prompt_templates/*.j2
│   │   │   ├── transcription/ # Groq + ffmpeg
│   │   │   ├── diarization/   # identificación local de hablantes (sherpa-onnx)
│   │   │   ├── persistence/   # SQLAlchemy: modelos, repositorios, historial, migraciones
│   │   │   ├── storage/       # audios, subidas por partes, borrado de ficheros de un trabajo
│   │   │   ├── output/        # transcripciones, resúmenes y métricas
│   │   │   ├── email/ job_status/ queue/ validation/ file_processing/ logging/
│   │   │   ├── settings.py    # configuración leída del entorno (Settings, ProviderConfig)
│   │   │   └── dependency_injection.py
│   │   ├── web/               # autenticación, CSRF, esquemas
│   │   └── runner/web.py      # app FastAPI y raíz de composición
│   └── tests/
├── frontend/src/              # components, pages, context, hooks, lib (grabación de reuniones, tareas), styles
├── docs/                      # análisis de arquitectura y QA
├── scripts/                   # utilidades (descarga de audio de YouTube)
├── .github/workflows/ci.yml   # CI
├── docker-compose.yml / docker-compose.dev.yml
├── Dockerfile / Dockerfile.dev / Dockerfile.frontend
├── nginx.conf                 # solo en el servidor (en .gitignore)
├── run_dev.sh / run_prod.sh
└── .env.example
```

---

## Tests

```bash
source venv_transcriber/bin/activate
pytest backend/tests/ -v
```

Con cobertura:

```bash
pytest backend/tests/ --cov=backend/src --cov-report=html
```

Frontend: `cd frontend && npx tsc --noEmit && npm run build`.

La CI de GitHub Actions ejecuta los tests del backend y, después, construye la imagen y comprueba que arranca (`/health` y `/api/auth/check`). `test_nginx_conf.py` solo se ejecuta donde existe `nginx.conf`; en la CI se salta.

---

## Cómo contribuir

1. Cada corrección o funcionalidad va en su **propia rama** y con **commits atómicos**.
2. Desarrollo guiado por tests (TDD): primero el test en rojo, luego el código.
3. Tras comprobar que funciona, se fusiona en `main` y se borra la rama.
4. Sigue las convenciones de `CLAUDE.md`: cambios quirúrgicos, el mínimo código necesario, sin funcionalidades especulativas.

---

## Licencia

MIT.
