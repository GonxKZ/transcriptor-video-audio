# Transcriptor de vídeo y audio

[![CI](https://github.com/GonxKZ/transcriptor-video-audio/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/GonxKZ/transcriptor-video-audio/actions/workflows/ci.yml)

Una aplicación de escritorio para convertir en texto vídeos y audios sin que salgan de tu ordenador. Está hecha con Python, Qt y Whisper.

**Todavía no transcribe.** Puedes abrirla, añadir un vídeo y ver la onda de su sonido, pero el trabajo se para antes de pasar la voz a texto. No hay ninguna versión publicada.

## Qué funciona hoy

- La ventana se abre sin conexión y sin descargar ningún modelo, y un recorrido guiado enseña sus cuatro partes.
- Al añadir un vídeo o un audio, FFmpeg saca el sonido a un WAV mono de 16 kHz y le ajusta el volumen, y la ventana dibuja su onda.
- El programa localiza los tramos en los que alguien habla.
- Los ajustes se guardan en un archivo y se leen al arrancar.

Cada punto tiene su prueba en `tests/`. En cada cambio se pasan en Ubuntu 24.04, con Python 3.12 y 3.13, y en Windows Server 2025, con Python 3.13, donde se saltan las que necesitan FFmpeg.

## Qué falta

- **Transcribir.** Los hilos que pasan la voz a texto, sitúan cada palabra y distinguen a quien habla terminan con un error al arrancar. El progreso se queda en el 50 % y el editor, vacío, así que tampoco hay nada que exportar.
- **Cambiar los ajustes desde la ventana.** El diálogo no se abre.
- **Reproducir el sonido sin errores.** A cada avance, la consola recibe uno: el editor busca la palabra que suena y aún no tiene ninguna.
- **Contar qué ha fallado.** Casi todos los errores salen solo en la consola.
- **Quitar el ruido.** El ajuste existe, pero no hace nada.
- **Usar la tarjeta gráfica.** PyTorch se instala sin CUDA, y el motor para DirectML no transcribe.
- **Instalarse en Windows.** Las recetas de PyInstaller e Inno Setup (`transcriptor.spec` y `transcriptor.iss`) no dan todavía un programa que arranque.

## Instalación

Necesitas:

- Git, para descargar el código.
- [uv](https://docs.astral.sh/uv/getting-started/installation/), que instala las bibliotecas y, si hace falta, Python. Sirven Python 3.12 y 3.13. Con 3.14 no se puede, porque WhisperX aún no lo admite.
- FFmpeg, con `ffmpeg` y `ffprobe` en el `PATH`. Sin él la ventana se abre, pero no lee ningún archivo.
- Sitio en el disco. En Linux se descarga cerca de 1 GB, que instalado ocupa unos 3.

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

## Dónde guarda las cosas

Todo va a la carpeta `.transcriptor` de tu usuario, o a la que diga la variable `TRANSCRIPTOR_HOME`:

- `settings.json` son los ajustes.
- `jobs/` guarda el sonido de cada archivo que añades, entero y cortado en tramos. El programa no lo borra: hazlo tú si la grabación es delicada.

## Qué sale de tu ordenador

Nada: ni las grabaciones, ni el texto, ni cómo usas el programa. ONNX Runtime, pyannote.audio y las bibliotecas de Hugging Face informan de su uso a quien las hace si nadie lo impide, y el programa lo apaga antes de cargarlas. Si ya has puesto tú `ORT_DISABLE_TELEMETRY`, `PYANNOTE_METRICS_ENABLED` o `HF_HUB_DISABLE_TELEMETRY`, respeta lo que digan.

Lo único que tendrá que descargar son los modelos, la primera vez que hagan falta. Hoy no llega a pedir ninguno.

## Desarrollo

`uv sync` instala también las herramientas. El CI pasa estas cuatro órdenes:

```bash
uv run ruff format --check .
uv run ruff check .
uv run pyright
uv run pytest
```

Las pruebas no usan la red, los modelos ni tus ajustes, y en Linux no necesitan pantalla. En un servidor o en un contenedor, Qt pide además las bibliotecas que instala [`ci.yml`](.github/workflows/ci.yml).

| Carpeta | Qué hace |
|---|---|
| `src/transcriptor/audio` | Saca el sonido de un archivo, localiza la voz y lo reproduce |
| `src/transcriptor/pipeline` | Lleva cada archivo de una etapa a la siguiente, cada una en su hilo |
| `src/transcriptor/transcription` | Llama a los motores que transcriben, sitúan las palabras y distinguen a quien habla |
| `src/transcriptor/ui` | La ventana, el editor y el recorrido guiado |
| `src/transcriptor/utils` | Los ajustes y las carpetas del usuario |
| `benchmarks` | Mide la velocidad y la tasa de palabras equivocadas |
| `tools` | Comprueba que la licencia de cada dependencia está aceptada |

[Por qué cada dependencia está en la versión que está](docs/decisiones/0001-dependencias.md) explica los topes de `pyproject.toml`. Los cambios se apuntan en [CHANGELOG.md](CHANGELOG.md), y los fallos de seguridad se avisan como dice [SECURITY.md](SECURITY.md).

`PROJECT_SUMMARY.md`, `UI_UX_IMPROVEMENTS_SUMMARY.md`, `TODO.md` y `TESTING_PLAN.md` son de septiembre de 2025 y cuentan lo que se quería hacer, no lo que hace el programa.

## Licencia

MIT: Copyright (c) 2025 Gonzalo García Lama. El texto está en [LICENSE](LICENSE).

La interfaz usa Qt a través de PySide6, que se reparte con licencia LGPLv3. El modelo con el que WhisperX sitúa las palabras en español ([VoxPopuli](https://github.com/facebookresearch/voxpopuli#license)) tiene licencia CC BY-NC 4.0, que no permite el uso comercial. Hoy el programa no lo descarga.

El CI falla si una dependencia trae una licencia que no está en [`accepted-licences.toml`](.github/accepted-licences.toml), que también explica las excepciones.
