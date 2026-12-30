# Transcriptor de vídeo y audio

[![CI](https://github.com/GonxKZ/transcriptor-video-audio/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/GonxKZ/transcriptor-video-audio/actions/workflows/ci.yml)

Una aplicación de escritorio para convertir en texto vídeos y audios sin que salgan de tu ordenador. Está hecha con Python, Qt y Whisper.

**Está a medio hacer.** Ya transcribe: añades un vídeo y, cuando termina, el texto aparece en el editor. Pero le faltan partes importantes, y no hay ninguna versión publicada.

## Qué funciona hoy

- La ventana se abre sin conexión y sin descargar ningún modelo, y un recorrido guiado enseña sus cuatro partes.
- Al añadir un vídeo o un audio, la ventana dibuja la onda de su sonido y Whisper lo pasa a texto. El editor enseña cada frase con el momento en que se dice, y también cada palabra.
- El idioma se reconoce solo.
- Si añades otro archivo mientras tanto, espera su turno.
- Cada frase se guarda en cuanto sale. Si cierras el programa a medias, o se cae, vuelve a añadir el archivo y sigue por donde iba.
- Un archivo que ya está hecho se abre al momento, sin volver a transcribirlo.
- Si algo falla, la barra de estado dice qué ha pasado, y el archivo siguiente continúa.

Las pruebas se pasan en cada cambio en Ubuntu 24.04, con Python 3.12 y 3.13, y en Windows Server 2025, con Python 3.13. En los dos sistemas se transcriben además dos grabaciones con el modelo más pequeño.

[Cómo funciona por dentro](docs/arquitectura.md) explica qué hace cada parte y qué se guarda.

## Qué falta

- **Corregir el texto.** El editor deja escribir, pero los cambios se pierden: los subtítulos salen con lo que reconoció el programa.
- **Cambiar los ajustes desde la ventana.** El diálogo no se abre. Hasta que lo haga, se cambian a mano en `settings.json`.
- **Decir quién habla y afinar el momento de cada palabra.** Los dos ajustes existen, pero el programa todavía no les hace caso.
- **Grabaciones largas.** El programa prepara el sonido entero de una vez, y una hora pide unos 4 GB de memoria. Además, la ventana no responde mientras dibuja la onda, y con unos minutos de sonido parece colgada.
- **Usar una tarjeta NVIDIA.** El programa la busca, y si no consigue usarla sigue con el procesador. Las bibliotecas que necesita se instalan con `uv sync --extra cuda` (1,4 GB, con la licencia propia de NVIDIA), pero falta comprobar con una tarjeta de verdad que las encuentra. Con una tarjeta AMD o Intel se usa el procesador: [por qué, y por dónde empezar a cambiarlo](docs/decisiones/0004-sin-motor-onnx.md).
- **Quitar el ruido.** El ajuste existe, pero no hace nada.
- **Instalarse en Windows.** Las recetas de PyInstaller e Inno Setup (`transcriptor.spec` y `transcriptor.iss`) no dan todavía un programa que arranque.

## Instalación

Necesitas:

- Git, para descargar el código.
- [uv](https://docs.astral.sh/uv/getting-started/installation/), que instala las bibliotecas y, si hace falta, Python. Sirven Python 3.12 y 3.13.
- FFmpeg, con `ffmpeg` y `ffprobe` en el `PATH`. Sin él la ventana se abre, pero no lee ningún archivo.
- Unos 300 MB de descarga, que instalados en Linux ocupan 1 GB. El modelo que pasa la voz a texto son otros 500 MB, y se baja solo con el primer archivo.

A un Ubuntu 24.04 con escritorio le faltan Git, FFmpeg y una biblioteca que usa Qt:

```bash
sudo apt-get install git ffmpeg libxcb-cursor0
```

Y en cualquier sistema:

```bash
git clone https://github.com/GonxKZ/transcriptor-video-audio.git
cd transcriptor-video-audio
uv sync
uv run python -m transcriptor
```

`uv run python -m transcriptor --version` escribe la versión sin abrir la ventana.

## Cómo se usa

1. Pulsa «Add Audio/Video File» y elige un vídeo o un audio.
2. Primero aparece la onda del sonido y, al terminar, el texto. La primera vez se descarga antes el modelo, y la barra de progreso avanza mientras tanto.
3. `File > Export` lo guarda como subtítulos en SRT o en VTT.

Los ajustes se cambian en `settings.json`, con el programa cerrado. Estos son los que cuentan hoy al transcribir:

| Ajuste | Qué hace |
|---|---|
| `model_size` | El modelo: `tiny`, `base`, `small`, `medium` o `large-v3`. Cuanto más grande, menos se equivoca, más tarda y más memoria pide. `auto` es `small` |
| `language` | El idioma, con sus dos letras: `"es"`, `"en"`… Con `null` lo reconoce el programa |
| `backend` | `auto` usa una tarjeta NVIDIA si la hay. `cpu` obliga a usar el procesador |
| `beam_size` | Cuántas frases posibles compara antes de decidirse. Son cinco |
| `normalize_loudness` | Iguala el volumen del sonido antes de transcribirlo |

## Dónde guarda las cosas

Casi todo va a la carpeta `.transcriptor` de tu usuario, o a la que diga la variable `TRANSCRIPTOR_HOME`:

- `settings.json` son los ajustes.
- `jobs/` tiene una carpeta por cada archivo, con su sonido y su texto. El sonido se borra al volver a abrir el programa, si el archivo se terminó. El texto se queda: bórralo tú si la grabación es delicada.

Los modelos van a la carpeta de Hugging Face, `.cache/huggingface`, que comparten todos los programas que los usan. La variable `HF_HOME` la cambia.

## Qué sale de tu ordenador

Ni las grabaciones, ni el texto, ni cómo usas el programa. ONNX Runtime, pyannote.audio y las bibliotecas de Hugging Face informan de su uso a quien las hace si nadie lo impide, y el programa lo apaga antes de cargarlas. Si ya has puesto tú `ORT_DISABLE_TELEMETRY`, `PYANNOTE_METRICS_ENABLED` o `HF_HUB_DISABLE_TELEMETRY`, respeta lo que digan.

La única conexión es para descargar un modelo de [Hugging Face](https://huggingface.co/Systran), la primera vez que hace falta. Después funciona sin internet.

## Desarrollo

`uv sync` instala también las herramientas. El CI pasa estas órdenes:

```bash
uv run ruff format --check .
uv run ruff check .
uv run deptry src
uv run pyright
uv run pytest
uv run pytest -m model
```

La última transcribe de verdad, con el modelo `tiny`, que descarga la primera vez (78 MB). Las demás pruebas no usan la red ni los modelos. Ninguna toca tus ajustes, y en Linux no necesitan pantalla. En un servidor o en un contenedor, Qt pide además las bibliotecas que instala [`ci.yml`](.github/workflows/ci.yml).

| Carpeta | Qué hace |
|---|---|
| `src/transcriptor/audio` | Saca el sonido de un archivo y lo reproduce |
| `src/transcriptor/pipeline` | Lleva cada archivo hasta su texto y guarda lo que va saliendo |
| `src/transcriptor/transcription` | El motor que transcribe, el proceso donde trabaja y los modelos que usa |
| `src/transcriptor/ui` | La ventana, el editor y el recorrido guiado |
| `src/transcriptor/utils` | Los ajustes y las carpetas del usuario |
| `benchmarks` | Mide la velocidad y la tasa de palabras equivocadas |
| `tools` | Comprueba que la licencia de cada dependencia está aceptada |

Las decisiones están escritas con sus motivos: [qué versión lleva cada dependencia](docs/decisiones/0001-dependencias.md) y [por qué el motor trabaja en otro proceso](docs/decisiones/0002-un-trabajo-cada-vez.md). Los cambios se apuntan en [CHANGELOG.md](CHANGELOG.md), y los fallos de seguridad se avisan como dice [SECURITY.md](SECURITY.md).

`PROJECT_SUMMARY.md`, `UI_UX_IMPROVEMENTS_SUMMARY.md`, `TODO.md` y `TESTING_PLAN.md` son de septiembre de 2025 y cuentan lo que se quería hacer, no lo que hace el programa.

## Licencia

MIT: Copyright (c) 2025 Gonzalo García Lama. El texto está en [LICENSE](LICENSE).

La interfaz usa Qt a través de PySide6, que se reparte con licencia LGPLv3. El modelo con el que WhisperX sitúa las palabras en español ([VoxPopuli](https://github.com/facebookresearch/voxpopuli#license)) tiene licencia CC BY-NC 4.0, que no permite el uso comercial. Hoy el programa no lo descarga.

El CI falla si una dependencia trae una licencia que no está en [`accepted-licences.toml`](.github/accepted-licences.toml), que también explica las excepciones.
