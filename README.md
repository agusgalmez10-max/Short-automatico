# Bit Curioso — Videos automáticos (FASE 1 + FASE 2)

Sistema automático que crea videos verticales en español latino (`es-419`) con **historias adictivas en primera persona al estilo de «La Historia de Él»**: alguien común cuenta lo que le pasó, con un giro final que sorprende. Hay de todo: trabajo, amor, familia, escuela, dinero, vecinos, amistad y misterio. Todos los días (hora de Argentina) hace **tres publicaciones**: un **Short** a las **13:00**, un **video largo de 14 a 20 minutos** a las **17:00** (una **historia completa de un solo tema**, en capítulos, por ejemplo «Apocalipsis zombi») y otro **Short** a las **20:00**. Todo lo protagoniza **Nico**, un **joven 3D estilo película animada** (cara, pelo castaño, remera azul; no es stickman), que se ve igual en todas las historias y escenas, con la misma voz neural (`es-MX-JorgeNeural`) en todos los videos. Las escenas son **clips de video animado 3D** (movimiento real: el personaje respira, parpadea, mueve la cabeza y las manos) generados con IA a partir de las imágenes de Nico y guardados en `assets/nico/`. Los **publica de verdad en YouTube** con OAuth 2.0 y la YouTube Data API v3. Incluye un workflow de GitHub Actions para generar y publicar solo, con `schedule` y `workflow_dispatch`.

- Formato de salida: **MP4 vertical 1080x1920, 30 fps, H.264 (yuv420p) + AAC estéreo 48 kHz**, de **14 a 20 minutos** en el video largo diario (y de **20 a 40 segundos** si se genera un Short suelto).
- La generación de videos no necesita APIs de pago: los clips animados 3D se generan una sola vez con PixVerse (clave `PIXVERSE_API_KEY` opcional, con créditos) y quedan versionados en `assets/nico/`. Si falta un clip, el render usa la imagen 3D de esa escena. La publicación solo necesita las credenciales OAuth.
- Guion, voz, subtítulos, música, animaciones, edición, subida y registro se hacen solos.

## 1. Estado de la entrega

| Requisito | Estado |
|---|---|
| Historia automática con banco local y rotación sin repeticiones (32 historias en 8 categorías) | Hecho (`shorts/data/topics.json`, estado en `state/topics.json`) |
| Video largo de **un solo tema**: una historia completa en capítulos (14-20 min) con rotación | Hecho (`shorts/data/long_stories.json`, `shorts/longform.py`, estado en `state/long_stories.json`) |
| **Tres videos por día** (hora de Argentina): Short a las 13:00, video largo de 14–20 min a las 17:00 y Short a las 20:00, todos con Nico y la misma voz | Hecho: crons `0 16 * * *`, `0 20 * * *` y `0 23 * * *` en Actions; `python -m shorts make --auto --publish` (Short) y `make --auto --long --publish` (largo) |
| Guion original de 20–40 s en primera persona (gancho, 3–4 ideas, giro final) | Hecho: banco de historias + plantillas locales editables + LLM gratuito opcional por `.env` |
| Personaje fijo: **Nico**, joven 3D estilo película animada con clips de video animado 3D por escena o set genérico (`assets/nico/`), voz neural Edge `es-MX-JorgeNeural` (masculina, es-419; respaldo automático Piper `es_MX-ald-medium`), subtítulos quemados, música CC0 y render verificado | Hecho |
| **Publicación real en YouTube** (OAuth 2.0 + Data API v3, REST propio sin SDK de Google) | Hecho: `shorts/publish/`; comando `python -m shorts publish --video ...` y `make --auto --long --publish` |
| Dedupe por hash SHA-256 del MP4 y por tema/ID ya publicado; reintentos sin volver a subir | Hecho: `state/published.json`, `state/publish_inflight.json` y `state/history.json` |
| Reintentos con backoff (5xx, 429, cuota, red) y mensajes claros si faltan variables | Hecho |
| Verificación con `videos.list` (procesando / privado / oculto / publicado / fallido) | Hecho y registrado en el historial |
| Workflow de GitHub Actions (`schedule` + `workflow_dispatch`, artefacto 1 día, `state/` persistente) | Hecho: `.github/workflows/shorts.yml` |
| Pruebas | `pytest`: **72 pasan, 2 omitidas** (end-to-end lento y prueba real de YouTube, ambas opcionales) |

## 2. Estructura del proyecto

```text
.
├── README.md
├── MUSIC_LICENSES.md
├── requirements.txt
├── .env.example                 # copia a .env (nunca subas .env)
├── .gitignore                   # ignora secretos, binarios, modelos, output/ y logs/
├── .github/workflows/shorts.yml # generación + publicación programada/manual
├── shorts/
│   ├── cli.py                   # make / publish / batch / topics / history / doctor
│   ├── config.py                # ajustes, .env y credenciales OAuth (ocultas en repr/logs)
│   ├── doctor.py                # diagnóstico del entorno y de la configuración de publicación
│   ├── topics.py, script.py, voice.py, subtitles.py, timeline.py
│   ├── music.py, audio.py, art.py, scenes.py, render.py
│   ├── alex.py                  # personaje Alex: aspecto fijo y búsqueda de sus imágenes por historia
│   ├── history.py               # state/history.json
│   ├── pipeline.py              # orquestador de generación
│   ├── publish/
│   │   ├── base.py              # Publisher, PublishMetadata, PublishResult, errores
│   │   ├── http.py              # transporte urllib (inyectable para tests)
│   │   ├── metadata.py          # título #Shorts, descripción, tags, publishAt, cuerpo API
│   │   ├── registry.py          # state/published.json y state/publish_inflight.json
│   │   ├── youtube.py           # OAuth, subida resumible, videos.list, reintentos y dedupe
│   │   └── service.py           # publish_video(): publica y registra en historial/manifiesto
│   └── data/topics.json, templates.json
├── scripts/
│   ├── setup.sh                 # fuentes OFL, voz Piper y FFmpeg estático si falta
│   ├── install_ubuntu.sh        # instalación completa en Ubuntu
│   ├── run_auto.sh              # make --auto --long sin interfaz (cron/systemd)
│   └── install_systemd.sh
├── deploy/systemd/, deploy/cron/
├── tests/                       # unitarias + end-to-end y publicación real opcionales
├── assets/fonts/                # Bangers y Lato (OFL); se descargan con setup.sh
├── assets/alex/                 # Alex: alex_base.png, character.json y una carpeta por historia
│   └── <topic_id>/escena_01.png, escena_02.png, ...  # gancho, ideas y cierre en orden
├── models/piper/                # voz es_MX-ald-medium.onnx (+ .json y MODEL_CARD); no se versiona
├── state/                       # SÍ se versiona: history.json, topics.json, published.json, publish_inflight.json
├── output/                      # videos generados (ignorado por git)
├── logs/                        # shorts.log (ignorado por git)
└── .tools/bin/                  # FFmpeg/ffprobe estáticos de respaldo (ignorado por git)
```

## 3. Requisitos e instalación

- Linux (probado en Ubuntu 24.04 x86_64), Python 3.10+ (3.12 recomendado; el workflow usa 3.11), `venv`.
- **FFmpeg y ffprobe** con `libx264` y `aac` (FFmpeg 6+; probado con 7.0.2).
- ~2 GB de RAM libre y ~1,5 GB de disco. Sin GPU ni pantalla.
- `curl`, `tar`, `xz` solo para instalar recursos.

```bash
# Instalación completa en Ubuntu (apt + venv + setup.sh + doctor):
sudo bash scripts/install_ubuntu.sh

# O manual:
sudo apt-get update && sudo apt-get install -y ffmpeg python3 python3-venv python3-pip curl tar xz-utils
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
bash scripts/setup.sh
cp .env.example .env
python -m shorts doctor
```

`scripts/setup.sh` descarga las fuentes OFL (Google Fonts), la voz `es_MX-ald-medium` (Piper, `es-419`, desde Hugging Face) y, solo si no hay FFmpeg del sistema, un FFmpeg estático para `x86_64`/`aarch64`. En GitHub Actions el job instala FFmpeg con `apt-get` e invoca `bash scripts/setup.sh` después de cachear `models/piper`.

**Voz:** Edge TTS (`edge-tts`, gratuito y en línea) con la voz neuronal `es-MX-JorgeNeural`: voz masculina de narrador en español latino (`es-419`), más humana que la anterior. Si Edge falla, el pipeline usa como respaldo la voz local Piper `es_MX-ald-medium` (`piper-tts`, GPL-3.0-or-later) en la misma escena. Se elige con `SHORTS_TTS_ENGINE` (`edge` por defecto, o `piper`) y `SHORTS_EDGE_VOICE`. Si ninguna voz funciona, el pipeline falla de forma clara y no genera audio falso.

### Personaje fijo: Nico, el joven 3D animado

- **Todos los videos y Shorts usan al mismo Nico 3D**, un joven de 22 años estilo película animada (pelo castaño, ojos grandes, remera azul, jeans), como los personajes de «La Historia de Él». La imagen de referencia es `assets/nico/nico_base.png` y la descripción fija está en `assets/nico/character.json` y `shorts/alex.py`.
- Cada historia puede tener su propio arte en `assets/nico/<topic_id>/`: `escena_01.mp4` ... `escena_05.mp4` (clips animados 3D) y `escena_01.png` ... `escena_05.png` (imagen 3D de la que sale el clip). Si le falta algo, se completa escena por escena con el set genérico (`assets/nico/generico/`: `gancho`, `idea_01` a `idea_03` y `cierre`, en `.mp4` y `.png`).
- **Clips animados 3D (video IA):** `python -m shorts clips --all` (o `--topic <id>`, o `--topic generico`) manda cada imagen a PixVerse (`shorts/ai_video.py`, API oficial, clave `PIXVERSE_API_KEY`) y guarda el MP4 del clip. El render (`shorts/render.py`, clase `ClipPlayer`) reproduce esos clips a pantalla completa 1080x1920 a 30 fps, los repite si la escena dura más y dibuja encima títulos y marca. Prioridad por escena: clip propio > clip genérico > imagen propia > imagen genérica.
- Sin clips generados, el render usa las imágenes 3D fijas de `assets/nico/` con zoom y paneo suave; solo si no hay arte 3D cae al dibujo 2D por código (`shorts/art.py`, modo `stickman`). El manifiesto registra `"art": {"character": "Nico", "mode": "video-ia" | "imagenes-3d", "images": [...]}`.
- El **video largo diario** (`make --auto --long`) arma un solo guion con varias historias del banco y un solo render: cada historia muestra su título en el gancho, Nico 3D animado aparece en todas las escenas y la voz es la misma. Los cierres intermedios no repiten «Sígueme»: solo el final del video invita a seguir. El manifiesto lo registra con `"format": "long"` y la lista `compilation.topics`.
- Las imágenes del stickman anterior (`assets/stickman/`) y las de Alex (`assets/alex/`) siguen en el repo como referencia, pero el render ya no las usa.

## 4. Uso de la CLI

```bash
# Generar el video largo diario (14-20 min, una historia completa de un solo tema) y publicarlo en YouTube:
python -m shorts make --auto --long --publish

# Generar solo el video largo (sin publicar):
python -m shorts make --auto --long

# Generar un Short individual (tema automático con rotación) y publicarlo en YouTube:
python -m shorts make --auto --publish

# Generar sin publicar (solo FASE 1):
python -m shorts make --auto
python -m shorts make --topic jefe-no-sabia-quien-era
python -m shorts make --topic "la fotosíntesis"

# Generar y publicar con opciones:
python -m shorts make --auto --publish --visibility private
python -m shorts make --auto --publish --publish-at 2026-12-20T15:00:00Z

# Publicar (o comprobar duplicado) un MP4 ya generado:
python -m shorts publish --video output/2026-12-19_hipo/2026-12-19_hipo.mp4
python -m shorts publish --video output/2026-12-19_hipo/2026-12-19_hipo.mp4 --visibility unlisted
python -m shorts publish --video output/2026-12-19_hipo/2026-12-19_hipo.mp4 --publish-at 2026-12-20T15:00:00Z

# Otros comandos:
python -m shorts batch --count 2
python -m shorts topics
python -m shorts history --limit 5
python -m shorts doctor
python -m shorts publish --help
```

`publish --video RUTA` funciona con la carpeta de una ejecución (`manifest.json`/`guion.json` junto al MP4) o con un MP4 suelto (deriva título e historia del nombre). La salida muestra:

```text
Publicación en YouTube:
  Resultado: SUBIDO            (o DUPLICADO: ya estaba publicado; no se subió de nuevo)
  Título:    ¿Para qué sirve el hipo? #Shorts
  Video ID:  <id>
  URL:       https://youtube.com/shorts/<id>
  Estado:    published (publicado)   # processing | private | unlisted | published | failed | unknown
  Privacidad: public
```

### Variables de entorno (`.env` local o secrets/variables en Actions)

Copia `.env.example` a `.env`. `.env` está en `.gitignore`; **nunca** se sube al repositorio.

| Variable | Por defecto | Uso |
|---|---|---|
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN` | vacías | **Secretos OAuth** para publicar. No se imprimen en logs ni en `repr`. En Actions van en `secrets.*` |
| `SHORTS_YT_VISIBILITY` | `public` | `public`, `private` o `unlisted` (opción `--visibility` la sobrescribe) |
| `SHORTS_YT_PUBLISH_AT` | vacía | Hora programada ISO 8601 **con zona horaria** (p. ej. `2026-12-20T15:00:00Z`). Se normaliza a UTC; el video se sube como `private` con `publishAt` |
| `SHORTS_YT_NOTIFY_SUBSCRIBERS` | `true` | `notifySubscribers` de `videos.insert` |
| `SHORTS_YT_RETRIES` | `5` | Intentos máximos por petición ante 5xx/429/cuota/red |
| `SHORTS_YT_BACKOFF_BASE`, `SHORTS_YT_BACKOFF_MAX` | `2.0`, `60.0` | Espera exponencial: `base·2^(fallo-1)`, con tope |
| `SHORTS_YT_TIMEOUT` | `120` | Timeout HTTP en segundos |
| `SHORTS_YT_VERIFY_ATTEMPTS`, `SHORTS_YT_VERIFY_INTERVAL` | `3`, `3.0` | Consultas a `videos.list` y espera entre ellas mientras el video esté `processing` |
| `SHORTS_LONG_MIN_DURATION`, `SHORTS_LONG_MAX_DURATION`, `SHORTS_LONG_TARGET_DURATION` | `840`, `1200`, `1000` | Rango y objetivo en segundos del video largo diario (14–20 min; objetivo 16:40) |
| `SHORTS_BRAND`, `SHORTS_OUTPUT_DIR`, `SHORTS_STATE_DIR`, `SHORTS_LOGS_DIR`, `SHORTS_MUSIC_VOLUME`, `SHORTS_RETRIES`, `SHORTS_RETRY_DELAY`, `SHORTS_PIPER_MODEL`, `SHORTS_TTS_LENGTH_SCALE`, `SHORTS_FFMPEG`, `SHORTS_FFPROBE` | — | Ajustes de la FASE 1 (ver `.env.example`) |
| `SHORTS_LLM_BASE_URL`, `SHORTS_LLM_API_KEY`, `SHORTS_LLM_MODEL`, `SHORTS_LLM_TIMEOUT` | vacías | LLM gratuito **opcional** compatible con OpenAI; sin ellas se usan plantillas locales |

Si faltan credenciales, `publish` (o `make --publish`) falla con un mensaje que nombra exactamente las variables que faltan, sin intentar ninguna petición de red, y deja `youtube.status = "failed"` en el historial.

## 5. Publicación en YouTube (FASE 2)

### 5.1 Cómo obtener las credenciales OAuth (una sola vez)

1. En **Google Cloud Console** crea un proyecto y habilita **YouTube Data API v3**.
2. Configura la **pantalla de consentimiento OAuth** (tipo “External”), con tu cuenta de YouTube como usuario de prueba si la app sigue en modo *Testing*.
3. Crea un **ID de cliente OAuth de tipo “Aplicación de escritorio”** y anota el *Client ID* y el *Client Secret*.
4. Autoriza una vez en el navegador con el scope **`https://www.googleapis.com/auth/youtube.upload`** (por ejemplo con OAuth 2.0 Playground usando tu propio Client ID/Secret) y obtén el **refresh token**.
   - **Scope necesario: solo `youtube.upload`.** `https://www.googleapis.com/auth/youtube.readonly` **no hace falta**: con `youtube.upload` se puede subir (`videos.insert`) y consultar `videos.list` de los videos propios, que es lo que usa la verificación. Solo lo necesitarías si amplías el código para leer datos de videos ajenos.
   - El refresh token caduca a los 7 días si la app está en modo *Testing*; publica la app o repite la autorización cuando pase. Si se revoca, la API devuelve `invalid_grant` y el sistema lo explica.
5. Guarda los valores **solo** en `.env` local o en los secrets de GitHub. Nunca en archivos versionados.
6. Nota sobre auditoría de YouTube: los proyectos de Google Cloud sin auditoría de la API tienen las subidas restringidas a **privadas**; para que `public` funcione de verdad hay que solicitar la auditoría de cumplimiento de YouTube. Prueba primero con `--visibility private`.
7. Cuota por defecto: 10 000 unidades/día; cada subida cuesta 1 600 (≈6 videos/día). El cron de 2 videos/día queda holgado.

### 5.2 Qué se envía a la API

- Renovación del token: `POST https://oauth2.googleapis.com/token` con `grant_type=refresh_token`.
- Subida resumible: `POST https://youtube.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status&notifySubscribers=true` (cabeceras `X-Upload-Content-Length`, `X-Upload-Content-Type: video/mp4`), y luego `PUT` del MP4 a la URL `Location` devuelta. Si la conexión se corta, se consulta `bytes */total` y se reanuda desde el byte confirmado con `Content-Range`. Si la sesión caduca (404/410), se abre una sesión nueva (máximo 2).
- Cuerpo (`snippet` + `status`):
  - `title` ≤ 100 caracteres, atractivo y con `#Shorts` al final (se recorta sin partir palabras y sin duplicar el hashtag). En videos largos (`"format": "long"` en el manifiesto) no se agrega `#Shorts`: el título va limpio.
  - `description` con el resumen del guion, el título de la historia, créditos de voz/música y hashtags de la categoría (sin `#Shorts` en videos largos).
  - `tags` (sin `#`, máximo 15 y 500 caracteres), `categoryId = "24"` (Entertainment), `defaultLanguage = "es-419"`, `defaultAudioLanguage = "es-419"`.
  - `privacyStatus`: `public` (por defecto), `private` o `unlisted`. Si hay `publishAt`, se fuerza `private` y se añade `publishAt` en UTC (`...Z`); la hora debe ser futura y con zona horaria.
  - `selfDeclaredMadeForKids = false`, `notifySubscribers = true`.
- Verificación: `GET https://youtube.googleapis.com/youtube/v3/videos?part=status,snippet,processingDetails&id=<id>` (si la API rechaza `processingDetails` por permisos, se reintenta solo con `status,snippet`). Se registra:
  - `state`: `processing` (procesando), `private` (privado), `unlisted` (oculto), `published` (público), `failed` (falló o fue rechazado) o `unknown`.
  - `upload_status` (`uploaded`/`processed`/`failed`/`rejected`), `processing_status` (`processing`/`succeeded`/`failed`/`terminated`), `privacy_status`, `publish_at`, progreso y códigos de fallo, con `checked_at` y `poll_attempts`.
- Resultado: se guarda `video_id`, `url = https://youtube.com/shorts/<id>` (o `https://www.youtube.com/watch?v=<id>` en videos largos), estado y verificación.

### 5.3 Deduplicación (no publicar dos veces)

Antes de subir nada se comprueba, en este orden:

1. **`state/published.json`**: índice `videos[sha256]` (hash SHA-256 del MP4) e índice `topics[topic_id]`.
2. **`state/history.json`**: entradas con `youtube.status` `uploaded` o `duplicate` y `video_id`, comparando `youtube.sha256` y `topic_id`.

Si coincide por hash o por tema, **no se llama a la API**: se devuelve `status = "duplicate"`, `duplicate = true`, `ok = true`, el `video_id`/URL originales y `matched_by` (`sha256`, `topic_id`, `history_sha256` o `history_topic_id`). La CLI lo muestra como `DUPLICADO` y termina con código 0. El historial no pisa el registro `uploaded` original de ese mismo video.

Además, justo después de que YouTube confirma la subida y **antes** de verificar con `videos.list`, el `video_id` se guarda en `state/publish_inflight.json`. Si la verificación o cualquier paso posterior falla, el siguiente intento **no vuelve a subir**: detecta el inflight, verifica el `video_id` existente y completa el registro. Si el procesamiento queda en `failed`, el video no se vuelve a subir automáticamente (se indica el enlace para revisarlo en YouTube Studio).

### 5.4 Reintentos, errores y registro

- Se reintentan con backoff exponencial (`SHORTS_YT_RETRIES`, `SHORTS_YT_BACKOFF_BASE`, `SHORTS_YT_BACKOFF_MAX`): HTTP 408, 429, 500, 502, 503, 504, errores de red, 403 con `quotaExceeded`, `rateLimitExceeded`, `userRateLimitExceeded`, `backendError` o `internalError`. Un 401 renueva el token una vez y repite.
- **No** se reintentan: 400, 401/403 normales, `uploadLimitExceeded`, `invalid_grant`, `invalid_client`. Cada uno da un mensaje claro (cuota agotada, límite diario, token revocado, credenciales incorrectas, falta de canal, etc.).
- El token de acceso se cachea en memoria; los secretos no se imprimen en logs, URLs ni errores.
- En `state/history.json` cada entrada conserva su estado de generación (`status`) y añade `youtube`:
  - `status`: `uploaded` | `duplicate` | `failed`
  - `video_id`, `url`, `title`, `visibility`/`privacy_status`, `publish_at`, `state`, `sha256`, `attempts`
  - `verification` (respuesta resumida de `videos.list` o `matched_by` si es duplicado)
  - `error` (texto claro) si falló.
- El `manifest.json` de la carpeta del video guarda el mismo resultado en `publish` (antes `pending`).
- Si `publish` falla, el MP4 generado se conserva: puedes reintentar más tarde con el mismo comando y, si ya existía, no se duplica.

## 6. Automatización en GitHub Actions

`.github/workflows/shorts.yml` se ejecuta en `ubuntu-latest` y tiene:

- **Disparadores:** `schedule` con tres cron (hora de Argentina, UTC-3; edítalos en el YAML para cambiar las horas):
  - `0 16 * * *` = **13:00** → Short de 20–40 s.
  - `0 20 * * *` = **17:00** → video largo de 14–20 min (`--long`).
  - `0 23 * * *` = **20:00** → Short de 20–40 s.
  El paso de generación mira `github.event.schedule`: el cron de las 20:00 UTC usa `make --auto --long --publish` y los otros dos usan `make --auto --publish`. `workflow_dispatch` manual tiene tres campos opcionales: `format` (`short` o `long`), `visibility` y `publish_at`.
- **Permisos:** `permissions: contents: write` (para empujar `state/`), `concurrency` sin cancelar ejecuciones en curso (se encolan), `timeout-minutes: 120` (el render largo tarda bastante más que un Short).
- **Pasos:** checkout → Python 3.11 con caché pip → `apt-get install ffmpeg` → `pip install -r requirements.txt` → caché de `models/piper` → `bash scripts/setup.sh` (voz y fuentes) → `python -m shorts doctor` → **Generar y publicar** (Short o video largo según el cron) → artefacto y commit de `state/`.
- **Secretos usados:** `secrets.GOOGLE_CLIENT_ID`, `secrets.GOOGLE_CLIENT_SECRET`, `secrets.YOUTUBE_REFRESH_TOKEN`.
- **Variables opcionales del repositorio** (Settings → Secrets and variables → Actions → *Variables*): `SHORTS_YT_VISIBILITY` (por defecto `public`) y `SHORTS_YT_PUBLISH_AT` (vacía). Los campos de `workflow_dispatch` tienen prioridad. `SHORTS_BRAND` también se puede definir como variable.
- **Persistencia entre ejecuciones:** el paso final (`if: always()`) hace `git add -A state/`, commit con `github-actions[bot]` (`[skip ci]`) y `git push` usando el `GITHUB_TOKEN` del workflow. Así `history.json`, `topics.json`, `published.json` y `publish_inflight.json` sobreviven y no se repiten temas ni videos, incluso si la publicación falló. Si `state/` no cambió, no hace commit.
- **Artefacto:** sube `output/**/*.mp4` (con `manifest.json`, `guion.json`, `subtitles.srt`) como artefacto `video-<run_id>-<attempt>` con **retención de 1 día** (`actions/upload-artifact@v4`, `if-no-files-found: ignore`). `output/` y `logs/` no se commitean.

### 6.1 Configurar el repositorio (una vez)

1. Sube el proyecto a GitHub (rama `main`).
2. En **Settings → Secrets and variables → Actions → Secrets**, crea:
   - `GOOGLE_CLIENT_ID`
   - `GOOGLE_CLIENT_SECRET`
   - `YOUTUBE_REFRESH_TOKEN`
3. (Opcional) En **Variables**, crea `SHORTS_YT_VISIBILITY` (`public`, `private` o `unlisted`) y/o `SHORTS_YT_PUBLISH_AT`.
4. Comprueba en **Settings → Actions → General** que *Workflow permissions* permita leer y escribir (el YAML ya declara `contents: write`; si la organización lo restringe, habilítalo).
5. Prueba manual: pestaña **Actions** → **Videos automaticos (generar y publicar)** → **Run workflow**. Elige `format` (`short` o `long`); para la primera prueba usa `short` y `visibility: private`, y deja `publish_at` vacío. Revisa el resumen, el artefacto (MP4) y el enlace (`https://youtube.com/shorts/<id>` o `https://www.youtube.com/watch?v=<id>`) en los logs.
6. Cuando funcione en privado, cambia la variable a `public` o lanza otro `Run workflow` con `visibility: public` (recuerda la auditoría de la API si YouTube aún restringe la visibilidad pública).

También puedes ejecutar el workflow a mano con `publish_at` (p. ej. `2026-12-20T15:00:00Z`) para programar la salida; se subirá como privado y YouTube lo publicará a esa hora.

## 7. Pruebas

```bash
python -m pytest -q
# 72 passed, 2 skipped

# End-to-end del pipeline real (lento; genera 2 videos):
SHORTS_RUN_E2E=1 python -m pytest -q tests/test_media.py::test_full_pipeline_end_to_end

# Prueba REAL opcional contra YouTube (requiere credenciales en .env/entorno y un MP4 en output/):
SHORTS_RUN_LIVE_PUBLISH=1 SHORTS_LIVE_VISIBILITY=private python -m pytest -q tests/test_publish_live.py
# Variables opcionales: SHORTS_LIVE_VIDEO=RUTA_AL_MP4, SHORTS_LIVE_PUBLISH_AT=ISO8601
```

- `tests/test_publish.py` usa una **API simulada** (`FakeTransport`): flujo de subida y cuerpo enviado, reanudación tras corte de red con `Content-Range`, reintentos con backoff (503, 429, 403 cuota, 500 en subida), error no reintentable, `invalid_grant`, credenciales faltantes, dedupe por hash/tema (registro e historial), inflight reutilizado sin resubir, procesamiento fallido, polling de `processing` a `private`/`published`/`unlisted`, `publishAt`, fallback sin `processingDetails`, MP4 suelto y política de backoff.
- `tests/test_publish_live.py` se omite salvo `SHORTS_RUN_LIVE_PUBLISH=1`; por defecto sube en `private` para no publicar sin querer.
- `tests/test_script.py` y `tests/test_topics.py` cubren el compilado largo: unión de historias, un solo «Sígueme» al final, selección con rotación y rango de 14–20 minutos. `tests/test_publish.py` cubre que un video largo se publica sin `#Shorts` y con URL `watch?v=`.
- La prueba real contra la API de YouTube **no se ejecutó en este entorno** porque no hay credenciales reales; el flujo está cubierto con la API simulada.

## 8. Despliegue en una VM Ubuntu (opcional, FASE 1)

Además de GitHub Actions, el proyecto se puede ejecutar en una VM Ubuntu (por ejemplo Oracle Cloud Always Free ARM64, 2 OCPU y 12 GB):

```bash
sudo bash scripts/install_ubuntu.sh
nano .env                       # marca, credenciales OAuth si publicas desde la VM, LLM opcional
.venv/bin/python -m shorts make --auto --long
sudo bash scripts/install_systemd.sh 17:00   # o usa deploy/cron/shorts.cron.example
```

- `scripts/run_auto.sh [short|long]` ejecuta `python -m shorts make --auto` (Short) o `python -m shorts make --auto --long` (video largo, por defecto) con `flock` y logs en `logs/cron.log`. Para publicar desde la VM, añade `--publish` o define credenciales y ejecuta `python -m shorts make --auto --publish` (Short) o `python -m shorts make --auto --long --publish` (largo).
- `scripts/install_systemd.sh 17:00` programa solo el video largo diario a esa hora. Para los tres horarios diarios (Short 13:00, largo 17:00, Short 20:00) usa cron: copia las tres líneas de `deploy/cron/shorts.cron.example` en `crontab -e`.
- Los timers de systemd y el cron usan la hora local del servidor; el `schedule` de GitHub Actions usa UTC (`0 16`, `0 20` y `0 23` = 13:00, 17:00 y 20:00 en Argentina).
- No uses a la vez Actions y la VM con el mismo `state/` (cada uno tendría su propio registro de publicados y podrían duplicarse videos).

## 9. Qué produce cada ejecución

```text
output/AAAA-MM-DD_slug/       # en el video largo: AAAA-MM-DD_apocalipsis-zombi (id de la historia larga)
├── AAAA-MM-DD_slug.mp4      # video final H.264 + AAC
├── guion.json               # tema, guion, generador (en el largo: tema, historias y guion)
├── timeline.json            # escenas, audio real, subtítulos, voz y música
├── subtitles.srt
├── music_license.json       # licencia CC0
├── probe.json               # salida de ffprobe
├── manifest.json            # manifiesto; "publish" guarda el resultado de YouTube
├── audio/                   # voz por escena, voz completa, música y mezcla
└── render/                  # video silencioso y log de FFmpeg
```

- `manifest.json` del video largo lleva `"format": "long"`, `"story": {"id", "subject", "chapters", "chapter_titles"}` y el `"art"` de Nico; el video se publica sin `#Shorts` y con URL `https://www.youtube.com/watch?v=<id>`.
- `state/history.json`: ejecuciones (más reciente primero) con `run_id`, tema, título, guion, ruta del video, duración, verificación, estado de generación (`running`/`success`/`failed`), errores y `youtube` (`status`, `video_id`, `url`, `state`, `verification`, `error`...). En el video largo la entrada guarda además `"mode": "long"` y la lista `topics` de las historias usadas.
- `state/topics.json`: ciclo y temas usados (se marca usado solo si el video termina bien).
- `state/published.json` y `state/publish_inflight.json`: registro de publicados y subidas en curso.
- `logs/shorts.log`: detalle de todas las etapas.

## 10. Video de muestra (FASE 1)

**Video largo diario de muestra:** `output/2026-12-19_compilado-32-historias/2026-12-19_compilado-32-historias.mp4` — «32 historias con giro final que te van a sorprender»: **942.17 s (15.70 min)**, 32 historias, 160 escenas, 691 subtítulos, 1080x1920, 30 fps, H.264 + AAC, 121.2 MB, volumen medio **-15.0 dB**, manifiesto `"format": "long"` y `"art": {"character": "Nico", "mode": "stickman"}`. Cada historia muestra su título en el gancho y el stickman Nico; los cierres intermedios no dicen «Sígueme» y la escena final (160/160) tiene el único «¡SÍGUEME!». Se generó con `python -m shorts make --auto --long` (~18 min en 2 núcleos: voz 5 min, música 45 s, render 17 min). Los MP4 locales no se versionan (los crea el pipeline o el workflow).

```text
output/2026-12-19_jefe-no-sabia-quien-era/2026-12-19_jefe-no-sabia-quien-era.mp4
output/2026-12-19_mi-novia-y-mi-auto-viejo/2026-12-19_mi-novia-y-mi-auto-viejo.mp4
```

Muestras nuevas (hechas con el arte 3D de Alex antes del cambio a stickman; el render actual usa siempre a Nico): `jefe-no-sabia-quien-era` — «Mi jefe me despidió frente a todos, pero no sabía quién era mi abuela»: **33.50 s**, 1080x1920, 30 fps, H.264 + AAC, imagen de Alex en las 5 escenas; `mi-novia-y-mi-auto-viejo` — «Mi novia se burló de mi auto viejo frente a todos sus amigos»: **32.87 s**, igual formato y arte. Los MP4 locales no se versionan (los crea el pipeline o el workflow).

Muestra anterior (datos curiosos, arte 2D):

Muestras de la versión anterior (datos curiosos): tema `hipo` — «¿Para qué sirve el hipo?»: **29.87 s**, **1080x1920**, **30 fps**, H.264 High/yuv420p + AAC LC estéreo 48 kHz, 3.94 MB, volumen medio **-14.8 dB**, 21 subtítulos. También se generaron `output/2026-12-19_venus-dia-largo/` (32.53 s) y `output/2026-12-19_la-fotosintesis/` (30.67 s). Esos MP4 locales no se versionan (los crea el pipeline o el workflow).

## 11. Limitaciones conocidas

- **Probado a fondo en Ubuntu 24.04 x86_64.** El workflow está validado en sintaxis/lógica, pero no se ejecutó en GitHub Actions desde este entorno; la prueba real de subida a YouTube tampoco (faltan credenciales). Los scripts ARM64/systemd/cron están escritos y revisados, no ejecutados en una VM ARM real.
- **Visibilidad pública:** depende de la auditoría de la API de YouTube para tu proyecto de Google Cloud; sin ella las subidas pueden quedar privadas aunque pidas `public`.
- **Cuota:** 1 600 unidades por subida, 10 000 al día por defecto (≈6/día). Un fallo de cuota se reintenta con backoff y, si persiste, queda registrado como `failed`.
- **Refresh token en modo *Testing*:** caduca a los 7 días.
- **Dedupe por tema:** un tema del banco publicado una vez no se vuelve a subir automáticamente (para repetirlo con otro video habría que quitarlo de `state/published.json` y del historial). Los temas libres usan `video-<slug>` como id. El video largo usa el id de su historia larga más la corrida (`<story_id>-<run_id>`), así que cada día es un video nuevo aunque se repita la historia.
- **Subtítulos:** sincronía proporcional por frase (puede haber < 0,2–0,3 s de desfase dentro de una frase); no hay alineación por palabra.
- **Estilo de las historias:** el banco tiene 32 relatos originales en primera persona con giro final, de 8 categorías (trabajo, amor, familia, escuela, dinero, vecinos, amistad y misterio). No se copian guiones ni personajes de otros canales. Si activas el LLM, revisa que el guion mantenga la primera persona, el giro y la invitación a seguir.
- **Video largo diario (un solo tema):** cada video largo es una historia completa de 14–20 min sobre **un solo tema** (por ejemplo «Apocalipsis zombi»), en primera persona y en capítulos, desde `shorts/data/long_stories.json`. La rotación (`state/long_stories.json`) elige la historia menos usada y no repite hasta agotar el banco. Para agregar un tema nuevo, copia el formato de una historia (gancho, 14–16 capítulos de ~150 palabras y cierre con «Sígueme»). Los Shorts siguen usando `shorts/data/topics.json`.
- **Límite de 15 minutos de YouTube:** las cuentas sin verificar por teléfono no pueden subir videos de más de 15 minutos. Si el canal está verificado, los 14–20 min funcionan; si no, verifícalo o baja `SHORTS_LONG_TARGET_DURATION` (p. ej. `870` = 14:30) para quedar por debajo de 15 min.
- **Temas libres:** las plantillas de historia son genéricas; para relatos más ricos hace falta el LLM opcional.
- **Duración:** Shorts sueltos: guiones de 52–100 palabras; fuera de 20–40 s se alarga el cierre, se acelera la voz (hasta 1,35x) o se falla con mensaje claro. Video largo: se eligen historias hasta cerca de los 16:40; si queda entre 14 y 20 min se acepta, si no se alarga el cierre, se acelera levemente (hasta 1,15x) o se falla con mensaje claro.
- **Voz y música:** una sola voz sintética fija (la de Nico) y una pista CC0 sencilla y repetitiva pensada como fondo.
- **Nico (3D animado):** es un personaje 3D generado con IA; los clips animados salen de PixVerse a partir de las imágenes de `assets/nico/`. Si todavía no hay clips para una escena, se ve la imagen 3D fija con zoom y paneo.
- **Rendimiento:** render en un proceso y un núcleo (~35–60 s por Short; el video largo de ~16 min tiene 160 escenas y ~29 000 fotogramas: unos 15–25 min de render, por eso el workflow tiene `timeout-minutes: 120`). La música y los pintores se generan por bloques para no agotar la memoria.
- **`batch` y estado:** no hay bloqueo dentro del pipeline (sí en `run_auto.sh` con `flock` y en Actions con `concurrency`); no lances dos `make`/`publish` manuales simultáneos sobre el mismo `state/`.
- **LLM externo:** latencia, cuota y calidad dependen del proveedor; revisa los datos de un guion generado por LLM antes de publicar.

## 12. Solución de problemas

| Síntoma | Causa probable | Solución |
|---|---|---|
| `Faltan variables de entorno para publicar en YouTube: ...` | Faltan `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` o `YOUTUBE_REFRESH_TOKEN` | Ponlas en `.env` local o en los secrets de Actions. En Actions, vuelve a lanzar el workflow tras guardarlas |
| `invalid_grant` / `El refresh token ... no es válido, caducó o fue revocado` | Token revocado, app en modo *Testing* (>7 días) o mal copiado | Repite la autorización con el scope `youtube.upload` y actualiza el secret |
| `invalid_client` / `GOOGLE_CLIENT_ID o GOOGLE_CLIENT_SECRET no son válidos` | Client ID/Secret incorrectos o de otro proyecto | Copia de nuevo las credenciales del cliente OAuth de escritorio |
| `HTTP 403 ... cuota` / `quotaExceeded` | Cuota diaria agotada (10 000 unidades; cada subida 1 600) | Espera a medianoche hora del Pacífico o reduce la frecuencia. Se reintenta con backoff antes de fallar |
| `uploadLimitExceeded` | Límite diario de subidas del canal | Sube menos videos por día |
| Video subido pero queda privado aunque pediste `public` | Proyecto de Google Cloud sin auditoría de la API de YouTube | Solicita la auditoría de cumplimiento; mientras tanto usa `private`/`unlisted` |
| `YouTube recibió el video ..., pero el procesamiento falló` | El MP4 no pasó la validación de YouTube | Revisa el enlace en YouTube Studio; no se reintenta la subida |
| `publish_at ... debe incluir zona horaria` / `debe ser una hora futura` | ISO 8601 sin `Z`/offset o ya pasada | Usa por ejemplo `2026-12-20T15:00:00Z` (UTC) o `2026-12-20T09:00:00-06:00` |
| `DUPLICADO` al publicar | Ese MP4 o ese tema ya se publicó | Es el comportamiento esperado; mirá `url` e `matched_by`. Para republicar otro video del mismo tema, quita la entrada de `state/published.json` y del historial |
| El workflow falla en el paso de `git push` de `state/` | Permisos de escritura restringidos o rama protegida | Permite `contents: write` en Settings → Actions → General y evita proteger `state/` contra pushes del bot |
| `No se encontró FFmpeg` / voz / fuentes | Recursos no instalados | `bash scripts/setup.sh` o `sudo apt-get install ffmpeg` |
| `python -m shorts` no existe | Paquete no importable desde esa carpeta | Ejecuta desde la raíz del proyecto (o activa `.venv`) |

## 13. Licencias y créditos

- Código del proyecto: creado para esta entrega.
- Fuentes **Bangers** y **Lato**: SIL Open Font License 1.1.
- **Piper TTS**: GPL-3.0-or-later; modelo `es_MX-ald-medium`: Unlicense según su `MODEL_CARD`.
- **Edge TTS (`edge-tts`)**: voz neuronal gratuita de Microsoft Edge; se usa en línea solo para la narración.
- **Imágenes de Alex** (`assets/alex/`): generadas con IA para este proyecto; detalle en `MUSIC_LICENSES.md`.
- **FFmpeg**: software libre (paquete de Ubuntu o compilación estática GPL).
- **Música**: CC0 1.0, generada por código; detalle en `MUSIC_LICENSES.md`.
- **YouTube Data API v3 / OAuth 2.0**: se usan según sus términos; las credenciales son del dueño del canal y no se guardan en el repositorio.
