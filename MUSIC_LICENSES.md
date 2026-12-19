# Licencias de música y recursos

## Música de fondo

- **Pista:** música instrumental sintetizada por código en `shorts/music.py` (pads, bajo, arpegio y percusión muy suave; 92 BPM; 48 kHz estéreo).
- **Licencia:** **CC0 1.0 Universal** (dominio público) — <https://creativecommons.org/publicdomain/zero/1.0/>
- **Origen:** 100 % generada con osciladores senoidales y ruido mediante NumPy. No contiene samples, grabaciones, melodías ni pistas de terceros.
- **Atribución:** no requiere atribución. Aun así, cada video guarda su propio `music_license.json` dentro de la carpeta de salida con la licencia, la fuente, la duración y el generador.
- **Volumen:** se mezcla a volumen bajo (`SHORTS_MUSIC_VOLUME=0.16` por defecto) y FFmpeg la atenúa todavía más cuando hay voz (`sidechaincompress`).

## Fuentes

- **Bangers** y **Lato** se distribuyen bajo **SIL Open Font License 1.1**. El texto de la licencia de Lato está en `assets/fonts/OFL.txt`; Bangers usa la misma licencia OFL 1.1 (consulta su archivo OFL en el repositorio de Google Fonts).
- Se descargan del repositorio oficial de Google Fonts con `scripts/setup.sh`.

## Voz

- **Piper TTS** (`piper-tts`): software libre bajo **GPL-3.0-or-later**.
- **Modelo de voz `es_MX-ald-medium`** (voz fija de Nico): publicado por el proyecto Piper voices (`rhasspy/piper-voices`); su `MODEL_CARD` indica idioma es_MX (es-419), voz masculina joven, calidad medium, 22 050 Hz y dataset `Aldo` (`rmcpantoja/Ald_Mexican_Spanish_speech_dataset`) con licencia **Unlicense** (dominio público).
- **Imágenes de Alex** (`assets/alex/`): generadas para este proyecto con IA (estilo animado 3D) y guardadas en el repositorio; no provienen de otros canales ni de material con derechos de terceros.

## FFmpeg

- Se usa FFmpeg del sistema (Ubuntu: paquete `ffmpeg`) o, si no existe, una compilación estática GPL (John Van Sickle en x86_64; BtbN/FFmpeg-Builds en aarch64 alojada en GitHub). FFmpeg es software libre; revisa la licencia de la compilación que uses si redistribuyes el binario.

## Contenido de los videos

- Los guiones del banco local (`shorts/data/topics.json`) y las plantillas (`shorts/data/templates.json`) son textos originales escritos para este proyecto. No se usan imágenes, videos, voces ni música de terceros con derechos.
- Si activas el LLM gratuito opcional, el texto del guion lo produce ese modelo externo; revisa las condiciones del proveedor que elijas y la exactitud de los datos antes de publicar.
