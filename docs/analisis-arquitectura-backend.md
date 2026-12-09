# Análisis de arquitectura del backend

Alcance: `backend/src/` (domain, application, infrastructure, web, runner, `main.py`, `config.py`).
Marco: arquitectura hexagonal (puertos y adaptadores), SOLID, clean code y code smells.
Método: lectura estática del código. No se ejecutó la aplicación ni la suite de tests, así que los puntos marcados como "defecto latente" deben confirmarse antes de corregirlos.

## Estado de las correcciones

Resueltos y fusionados en `main` (cada uno en su rama, con TDD): C1, C2, A2, A3, A4, A5, M2, M3, M4, M6 (path traversal y propiedad de las subidas), M8, M9, A1, C3, límite de tamaño de subida (`MAX_UPLOAD_MB`/`MAX_CHUNK_MB`, 413), CSRF (comprobación de Origin/Referer en peticiones no seguras; reutiliza `CORS_ALLOWED_ORIGINS`), A6, M7, B1, B2, B3, B4, B5, B6, B7, B8, M1, M5.
Pendientes: ninguno de los hallazgos listados. Opcional: migrar a `Settings` lo que aún lee el entorno por su cuenta (base de datos, `job_status`, CORS, autenticación).

## Resumen ejecutivo

La estructura de carpetas aparenta una arquitectura hexagonal (`domain/ports.py`, adaptadores en `infrastructure/`, casos de uso en `application/`). En la práctica solo el flujo de transcripción respeta los puertos. El resto de la aplicación (historial, chat, subida por chunks, jobs en background, persistencia, email, migraciones) vive en un único archivo adaptador de 856 líneas, `runner/web.py`, que habla directamente con SQLAlchemy, el sistema de ficheros, Gemini y `mail`. Además, la autenticación se basa en cookies sin firmar, lo que permite saltarla.

| Severidad | Cantidad |
|-----------|----------|
| Crítica   | 3 (2 resueltas) |
| Alta      | 6 (4 resueltas) |
| Media     | 9 (6 resueltas) |
| Baja      | 8 |

---

## 1. Críticas

### ✅ C1. Autenticación falsificable (cookies sin firmar) — RESUELTO
- `runner/web.py:17-19`: `_require_auth` solo comprueba que exista la cookie `logged_in`; no valida firma, token ni sesión.
- `web/auth/routes.py:149-156`: las cookies `logged_in`, `user_id`, `email`, `username` son texto plano. Cualquiera puede enviar `Cookie: logged_in=true` y acceder a toda la API protegida.
- `web/auth/routes.py:145-147`: si `/userinfo` falla, se inicia sesión igualmente con un usuario ficticio (`sub=1`, `user@example.com`). Es un fallo abierto.
- El token de acceso OAuth se obtiene y se descarta; nunca se usa para autorizar peticiones.
- `runner/web.py:109-115`: CORS con `allow_origins=["*"]` y `allow_credentials=True`.
- Hexagonal: la autorización es una regla de negocio y está dentro de un adaptador HTTP, sin puerto ni caso de uso.
- Acción: sesión del lado servidor o JWT/cookie firmada; verificar el token contra el proveedor; fallar cerrado ante errores de `/userinfo`; lista explícita de orígenes CORS.

### ✅ C2. Sin aislamiento de datos por usuario — RESUELTO
- `runner/web.py:90-97`: `get_or_create_anon_user` asigna todas las transcripciones al usuario `anonymous@local`.
- `list_transcriptions`, `get_transcription`, `rename_transcription`, `delete_transcription` y las rutas de conversación (`runner/web.py:599-735`) no filtran por el usuario autenticado. Todo usuario logueado ve, modifica y borra los datos de los demás, y el `user_id` de la cookie no se usa.
- Acción: propagar la identidad autenticada al caso de uso y filtrar siempre por propietario en el repositorio.

### ✅ C3. Adaptador HTTP monolítico que absorbe el hexágono entero — RESUELTO (historial, jobs, chat, subida por chunks y `process-audio` en casos de uso; el runner solo traduce HTTP, lo vigila `test_architecture.py`)
- `runner/web.py` (856 líneas) concentra: configuración de BD (`:36-39`), migraciones de esquema en tiempo de import (`:43-83`), repositorios, validación, orquestación del flujo, envío de email (`:190-199`, `:520-527`), escritura de ficheros (`:174`, `:395`), borrado de audio y llamadas HTTP directas a Gemini (`:786-856`).
- Solo `process-audio`/`process-text` pasan por casos de uso. Los 10 endpoints restantes saltan la capa de aplicación.
- Efecto: la lógica de negocio no es testeable sin FastAPI y BD, y no es reutilizable por el CLI (`main.py`).
- Acción: extraer casos de uso (`SaveTranscription`, `ListTranscriptions`, `DeleteTranscription`, `AddConversationMessage`, `StreamChat`, `ProcessAudioJob`, `UploadChunk`, `CompleteUpload`) con puertos propios; dejar `web.py` solo con parseo HTTP y mapeo de respuestas.

---

## 2. Altas

### ✅ A1. La persistencia no está detrás de ningún puerto — RESUELTO (`TranscriptionHistoryPort` + `SQLAlchemyTranscriptionHistory`; `runner/web.py` ya no importa SQLAlchemy, lo vigila `test_architecture.py`)
- `infrastructure/persistence/repositories.py` (`UserRepository`, `TranscriptionRepository`, …) son clases concretas sin puerto en `domain/ports.py`. `runner/web.py:30-34` las importa directamente.
- Los repositorios devuelven modelos ORM (`Transcription`, `User`), que se filtran hasta la capa web (`t.created_at.isoformat()`, `getattr(t, "summary_output")`). Es el antipatrón "ORM entity como dominio".
- Las entidades de dominio (`TranscriptionJob`, etc.) no se usan para persistir; existen en paralelo a los modelos ORM sin mapeo.

### ✅ A2. Dos mecanismos de persistencia compitiendo — RESUELTO
- `infrastructure/persistence/__init__.py:14-21` crea un engine SQLite fijo (ignora `DATABASE_URL` pese al comentario).
- `runner/web.py:36-39` crea otro engine y otro `SessionLocal` con `POSTGRES_URL`.
- `infrastructure/job_status/__init__.py:90` decide con `DATABASE_URL`/`ENVIRONMENT` si usar SQLAlchemy y usa `get_session()` del primer engine.
- Resultado: tres variables de entorno distintas, dos bases de datos posibles y estado de jobs que puede acabar en una BD distinta a la del historial.
- Además `SQLAlchemyJobStatusRepository.set_status` crea `Transcription` sin `user_id` ni `audio_filename` (ambos `nullable=False`) y lo sobrescribe con `None` en cada actualización (`transcription_text`, `summary_output`, `error_message`). Falla en producción y pisa datos.

### ✅ A3. Capa de dominio con I/O y conocimiento de adaptadores — RESUELTO
- `domain/services.py:74-88`: `print()` dentro del dominio.
- `domain/services.py:57-70`: el dominio filtra mensajes de validación buscando `"demasiado largo"` / `"too long"`. Acopla el dominio al texto concreto que producen los adaptadores (y a dos idiomas). Debe ser un resultado tipado (`ValidationResult` con códigos).
- Los puertos devuelven `Dict[str, Any]` (`AudioValidatorPort`, `JobStatusRepositoryPort`, `OutputFormatterPort.save_metrics`) y `tuple[str, Dict]`: contratos sin tipo, no verificables.
- `AISummarizerPort.get_agent() -> Any` filtra un detalle de implementación al contrato.
- `JobQueuePort.add_task(func, *args, **kwargs)` replica la API de `BackgroundTasks` de FastAPI.

### ✅ A4. Servicio de orquestación mal ubicado y duplicado — RESUELTO
- `domain/services.py` y `application/services.py` definen una `TranscriptionService` casi idéntica (la de `domain` además con `print`). Los casos de uso importan la de `domain`; la de `application` queda como código muerto que divergirá.
- Un servicio que orquesta puertos de I/O es lógica de aplicación, no de dominio. El dominio debería contener reglas (por ejemplo, transiciones de estado de `TranscriptionJob`).
- Las transiciones de estado son asignaciones de strings mágicos (`"processing"`, `"completed"`, `"error"`, `"validation_error"`, `"failed"`) repartidas por servicio y runner; incluso difieren (`error` vs `failed`).

### ✅ A5. Los casos de uso mutan estado compartido (no thread-safe) — RESUELTO
- `application/use_cases.py:96-109`: `ProcessTextUseCase` cambia `transcription_service.save_files` y lo restaura en `finally`. Es estado temporal sobre una instancia compartida: dos peticiones concurrentes se pisan.
- Acción: pasar `save_files` como parámetro de `process_text` o como política inyectada.
- `infrastructure/job_status/__init__.py:79-94`: singleton global con `global` y lectura de `os.getenv` en la factory.

### ✅ A6. Los casos de uso devuelven `dict` y engullen excepciones — RESUELTO (los casos de uso devuelven `ProcessingResult`; solo `AudioValidationError` se convierte en resultado fallido y el resto de errores se propaga: 500 JSON en el adaptador, `fail_job` en el job de fondo)
- `ProcessAudioUseCase.execute` devuelve `{"status": True}` en éxito y `{"status": "error"}` en fallo: un campo con tipo mixto. El runner lo compensa con `result.get("status") == True or == "success"` (`runner/web.py:~188`), y `process_audio_job` usa `status == "error" or result.get("error")`.
- `except Exception` captura todo, incluidos errores de programación, y los convierte en datos. Los clientes reciben HTTP 200 con `success: false` (`runner/web.py:~202`).
- Acción: DTO de resultado tipado (`ProcessingResult` ya existe y se descarta) y excepciones de dominio traducidas a códigos HTTP en el adaptador.

---

## 3. Medias

### ✅ M1. Raíz de composición dispersa y sin configuración inyectada — RESUELTO (`Settings` leída una vez e inyectada a los adaptadores; el servicio se construye una sola vez)
- `infrastructure/dependency_injection.py` crea todo con constructores sin argumentos. Cada adaptador lee `os.getenv` por su cuenta (`GroqAudioTranscriber:24-27`, `GeminiAISummarizer:472-473`, `LocalOutputFormatter:16`, la factory de job status), mientras que `config.py` existe y no se usa.
- `create_transcription_service()` se invoca en cada petición (`runner/web.py:~165`, `~497`), reconstruyendo todos los adaptadores y el cliente.
- `file_storage = LocalFileStorage()` se crea y no se usa (`dependency_injection.py:25`); los `get_*` auxiliares no tienen consumidores aparentes.
- `runner/web.py:26-29` importa DI desde `infrastructure/`: el runner debería ser el composition root; la dependencia correcta es runner → infra, no un módulo "DI" dentro de infra decidiendo.

### ✅ M2. `config.py` y `main.py` (CLI) rotos — RESUELTO
- `config.py:5` importa `backend.src.modules.logging.logging_config`; ese paquete no existe (el real es `backend.src.infrastructure.logging`). `main.py:8` importa `config`, así que el CLI falla con `ModuleNotFoundError`.
- `main.py:101-106` construye `TranscriptionJob` sin `email`, que es argumento posicional obligatorio (`entities.py:18`): `TypeError` aunque el import se arreglara.
- La ayuda de `main.py` apunta a `python -m transcriber_app.main`, un paquete que ya no existe.
- Si el CLI es un adaptador de entrada soportado, hoy no funciona; si no lo es, debe eliminarse. Existe además un `config.py` en la raíz del repo con el import antiguo (`transcriber_app.modules...`).

### ✅ M3. Adaptadores duplicados y muertos en `infrastructure/` — RESUELTO
- `job_status/` tiene tres implementaciones de `InMemoryJobStatusRepository` (en `__init__.py`, `in_memory.py`, `in_memory_job_status_repository.py`). La última no implementa `set_status`/`get_status`/`clear_all`, por lo que no se puede instanciar (clase abstracta). `in_memory.py` no implementa `clear_all` (misma consecuencia).
- `file_processing/local_audio_file_reader.py` duplica el reader de `__init__.py` y construye `AudioFile(size=...)`, un campo que no existe (faltan `filename` y `size_bytes`): `TypeError` si se usara.
- `output/local_output_formatter.py` duplica `LocalOutputFormatter` de `output/__init__.py`.
- `email/system_email_sender.py` es una función suelta, sin puerto (`NotificationPort`), invocada desde el adaptador web.
- Aplicar el estándar: un módulo por adaptador, `__init__.py` solo reexporta.

### ✅ M4. Servicios de autenticación infra sin uso real — RESUELTO
- `infrastructure/auth/__init__.py`: `JWTAuthenticator` con secreto por defecto `"default-secret-key"`; `get_auth_service()` acepta cualquier usuario/contraseña no vacíos; `InMemorySessionManager` sin expiración. No los usa el flujo real (que es OAuth por cookie) pero existen y están testeados (`tests/test_auth_infrastructure.py`), con riesgo de que alguien los enchufe. Eliminarlos o llevarlos tras un puerto `AuthenticatorPort`.

### ✅ M5. Lógica de negocio en el adaptador de infraestructura de IA — RESUELTO (prompts en `ai/prompts.py`, clave en cabecera, `SummaryMode` en el dominio, chat tras `ChatPort`)
- `infrastructure/ai/gemini_ai_summarizer.py` (515 líneas): ~450 líneas de prompts por modo incrustados como literales. Los modos disponibles están además triplicados: `config.AVAILABLE_MODES`, `config.AVAILABLE_MODES_DICT` y el módulo Gemini. La lista de modos de resumen es concepto de dominio y debería ser un `Enum`/value object.
- El chat usa Gemini directamente desde `runner/web.py:736-856` con una segunda API key y un segundo `_MODE_LABELS`, en lugar del adaptador/puerto de IA. La clave va en la URL (`?key=...`, `:~800`) y puede acabar en logs.

### ✅ M6. Fugas de ruta y de responsabilidad en subida de ficheros — RESUELTO
- `runner/web.py:122-123, 170-174, 395`: directorios `audios/` y `UPLOADS_TEMP_DIR` relativos al CWD, escritura directa con `open()`, ensamblado de chunks en el handler. Ya existe `FileStoragePort`/`LocalFileStorage` (y `ChunkUploadSession`/`AudioChunk` en el dominio) que no se usan.
- `process_audio_job` busca el audio por nombre probando extensiones (`:~486`): acoplamiento implícito entre el handler de subida y el job (el contrato es "un fichero con este nombre en `audios/`").
- Riesgo de path traversal a revisar: `nombre` y `uploadId` llegan del cliente y se usan para construir rutas.

### ✅ M7. Violaciones de DIP en infraestructura y runner — RESUELTO (caso de uso tipado contra el puerto, `AudioFile` inmutable, el runner sin ORM ni globals de base de datos; lo vigila `test_architecture.py`)
- `GetJobStatusUseCase.__init__(self, job_repo)` sin tipo: debe depender de `JobStatusRepositoryPort`.
- `runner/web.py` depende de `SessionLocal`, `engine` y modelos ORM concretos.
- `AudioFile` (value object de dominio) no es inmutable, ni `dataclass(frozen=True)`, y `validation_issues: List[str] | None` obliga a `__post_init__` para normalizar.

### ✅ M8. Migraciones de esquema en tiempo de import — RESUELTO
- `runner/web.py:41-83`: `ALTER TABLE` + migración de datos con SQL en crudo, ejecutados al importar el módulo (también en tests y workers). Usa `summaries::text` (solo PostgreSQL) en una rama que corre también con SQLite; las excepciones se silencian con `pass`. Usar Alembic o un script de migración explícito.
- `Base.metadata.create_all` en import tiene el mismo problema.

### ✅ M9. Uso de `datetime.utcnow()` / `datetime.now()` mezclados — RESUELTO
- `models.py` y `repositories.py` usan `utcnow` (naive, obsoleto desde Python 3.12); `entities.py` usa `now()` local. Los timestamps de dominio y persistencia no son comparables. Inyectar un `Clock` o usar `datetime.now(timezone.utc)`.

---

## 4. Bajas

| # | Hallazgo | Ubicación |
|---|----------|-----------|
| B1 ✅ | `print()` en lugar de `logger` en servicios y adaptadores (`[SVC]`, `[GROQ]`, `[EMAIL]`, `[JOB …]`); ya existe `logging_config` | `domain/services.py`, `groq_audio_transcriber.py`, `system_email_sender.py`, `runner/web.py` |
| B2 ✅ | `except Exception` + `pass` silenciando errores (migración, cleanup, parseo SSE) | `runner/web.py:53,79,402,540,840` |
| B3 ✅ | `payload: dict` sin esquema en endpoints (`process-text`, `transcriptions`, `conversations`, `chat/stream`): validación manual y sin documentación OpenAPI. Usar modelos Pydantic | `runner/web.py` |
| B4 ✅ | Mensaje de error genérico enmascara la causa real y lanza `Exception` genérica en lugar de `TranscriptionError` (que ya existe en `domain/exceptions.py`) | `groq_audio_transcriber.py:95,99` |
| B5 ✅ | `FFmpegAudioValidator` devuelve diccionarios de forma inconsistente (a veces sin `warnings`/`metadata`), parsea la salida de ffprobe línea a línea en vez de `-print_format json`, y repite `stat()`; método largo con constantes mágicas (3600, 500 MB, 1 KB) | `ffmpeg_audio_validator.py` |
| ✅ B6 (resuelto: ffmpeg/ffprobe se invocan siempre en local; `FFMPEG_API_URL` eliminada de `.env.example`, README y CI) | `FFmpegAudioValidator` e infraestructura ejecutan ffmpeg/ffprobe local mientras `config.FFMPEG_API_URL` apunta a un servicio ffmpeg externo: dos estrategias de media sin unificar | `config.py:26`, adaptadores |
| B7 ✅ | `audio_path.split("/")[-1]` en lugar de `Path.name` (no portable) | `use_cases.py:33` |
| B8 ✅ | Importes dentro de funciones y a mitad de módulo (`import sqlalchemy as _sa`, `import httpx as _httpx`, `import json as _json`, `import bcrypt`), y constantes de configuración repartidas | `runner/web.py`, `auth/__init__.py` |

---

## 5. Evaluación SOLID

| Principio | Estado | Evidencia principal |
|-----------|--------|---------------------|
| **S**RP | Incumplido | `runner/web.py` (HTTP + BD + migraciones + email + ficheros + chat); `TranscriptionService` mezcla orquestación, política de validación, persistencia de estado y formateo; `GeminiAISummarizer` mezcla cliente HTTP y catálogo de prompts. |
| **O**CP | Parcial | Añadir un modo de resumen exige editar `config`, el diccionario de prompts y `_MODE_LABELS`. Los puertos permiten cambiar proveedor sin tocar el servicio (bien). |
| **L**SP | Incumplido en puntos | Implementaciones de `JobStatusRepositoryPort` que no implementan todos los métodos abstractos o devuelven formas distintas (`in_memory.py` vs `__init__.py`: el segundo no conserva `mode`, `created_at`). Los repos SQL y en memoria no son intercambiables: el SQL requiere `user_id`. |
| **I**SP | Parcial | `JobStatusRepositoryPort` mezcla escritura de estado, lectura y `clear_all` (operación de test); `OutputFormatterPort` mezcla persistir transcripción, resumen y métricas; `LocalFileStorage` ofrece más métodos que `FileStoragePort`. |
| **D**IP | Parcial | El flujo de transcripción depende de puertos (bien). El historial, chat, email y persistencia dependen de concretos (A1, M5, M7). |

## 6. Code smells (resumen)

- **God module**: `runner/web.py`; **long method**: `process_audio`, `process_audio_job`, `upload_complete`, `chat_stream`, `FFmpegAudioValidator.validate`.
- **Duplicated code**: servicio duplicado, tres repositorios en memoria, dos formatters, dos readers.
- **Primitive obsession**: `status`, `mode`, `role` como strings sueltos; `dict` como contrato en puertos y casos de uso.
- **Dead code**: `application/services.py`, `get_*` de DI, `infrastructure/auth/*`, `ChunkUploadSession`/`AudioChunk`, `FileStoragePort` en el flujo web, `AVAILABLE_MODES_DICT`.
- **Global state**: singleton con `global`, `_OAUTH_SESSIONS` en memoria de proceso (se pierde con varios workers o reinicios, y el state se acumula sin límite si nadie llama al callback).
- **Feature envy / temporal coupling**: `ProcessTextUseCase` modifica el servicio; `FastAPIBackgroundTasksAdapter` exige `set_background_tasks()` previo.
- **Comentarios y docstrings obsoletos**: "copied from legacy", rutas `transcriber_app`, "IndexedDB", docstring de `get_session` con `src.infrastructure...`.

## 7. Qué está bien

- Dirección de dependencias correcta en el flujo principal: `domain` no importa nada de `infrastructure`.
- Los puertos principales (`AudioTranscriberPort`, `AISummarizerPort`, `AudioValidatorPort`, `OutputFormatterPort`) están bien elegidos y permiten fakes en tests.
- `TranscriptionService` recibe todas sus dependencias por constructor.
- Existe una jerarquía de excepciones de dominio.
- Hay tests de infraestructura y casos de uso en `backend/tests/`.

## 8. Plan de corrección sugerido

1. **Seguridad inmediata** (C1, C2): sesión firmada/validada y filtrado por usuario. No requiere refactor mayor.
2. **Unificar persistencia** (A2, M8): un único engine/URL de BD, Alembic, y corregir `SQLAlchemyJobStatusRepository` o retirarlo.
3. **Limpiar duplicados y código muerto** (A4, M2, M3, M4): borrar `application/services.py`, los tres readers/formatters/repos duplicados, arreglar o eliminar CLI y `config.py`.
4. **Puertos de persistencia y casos de uso de historial/chat** (A1, C3): `TranscriptionRepositoryPort`, `ConversationRepositoryPort`, `NotificationPort`, `ChatPort`; casos de uso con DTOs tipados; mapeo ORM ↔ dominio en el adaptador.
5. **Tipar contratos** (A3, A6): `ValidationResult`, `TranscriptionStatus`/`SummaryMode` como `Enum`, resultados tipados y excepciones de dominio traducidas en el borde HTTP.
6. **Composition root único** (M1, A5): configuración inyectada (`Settings` con pydantic), servicio creado una vez en el arranque, sin singletons globales ni mutación de `save_files`.
7. **Higiene** (B1-B8): logging, modelos Pydantic en endpoints, constantes y tests de arquitectura (`import-linter`) que impidan `domain → infrastructure` y `runner → persistence`.
