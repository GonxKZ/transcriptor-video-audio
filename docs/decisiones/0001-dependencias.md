# 0001. Versiones de las dependencias

- Estado: aceptada
- Fecha: 28 de diciembre de 2026

## Qué pasaba

`pyproject.toml` pedía once bibliotecas y solo una decía qué versión necesitaba. Cada instalación traía lo último que hubiera ese día, y a finales de 2026 lo último ya no funciona junto:

- PyAV 19 quitó un argumento que faster-whisper 1.2.1 todavía usa, y no se podía leer ningún archivo: `TypeError: open() got an unexpected keyword argument 'metadata_errors'`.
- WhisperX 3.8.6 no admite Python 3.14. Con esa versión, el instalador retrocedía hasta bibliotecas antiguas que hay que compilar.
- `onnxruntime-directml` y `onnxruntime` escriben en la misma carpeta, y la que se instala después pisa a la otra.
- En Linux, PyTorch llegaba con CUDA, y el entorno ocupaba unos 8 GB.

## Qué se ha decidido

**`uv.lock` fija la versión exacta de cada paquete.** Es la que instalan el CI y quien use `uv sync`. `pyproject.toml` conserva rangos y pone un tope donde una versión nueva rompe algo:

| Qué | Versión | Por qué |
|---|---|---|
| Python | 3.12 y 3.13 | WhisperX no admite la 3.14 |
| PyAV | 18 | faster-whisper 1.2.1 no funciona con la 19 |
| torch y torchaudio | 2.8, sin CUDA | WhisperX 3.8.6 no acepta otra. Sin CUDA, el entorno ocupa unos 3 GB |
| torchvision | 0.23, sin CUDA | La pide WhisperX, y la de PyPI no se carga junto a ese torch: `operator torchvision::nms does not exist` |
| pyannote.audio | 4.0 y 4.1 | La rama principal de WhisperX ya excluye la 4.2 |
| Qt | `PySide6-Essentials` y `PySide6-Addons` | El paquete `PySide6` trae además un navegador web, 117 MB de descarga en Linux que la aplicación no usa |

**PySide6 sustituye a PyQt6.** Las dos usan la misma Qt. PyQt6 tiene licencia GPL, que habría que aplicar también al ejecutable que la lleve dentro. PySide6 es LGPL, y el proyecto puede seguir con MIT.

**Las herramientas van en dos grupos.** `dev` reúne las de probar y revisar el código, y `uv sync` lo instala siempre. `security` es lo que ejecuta `security.yml`, que no necesita la aplicación.

**Salen `nuitka` y `onnxruntime-directml`.** Nadie usaba la primera, y el motor que necesitaba la segunda nunca devolvió una transcripción.

## Qué se ha descartado

- **Seguir con `requirements.txt`.** Repite los nombres sin decir versiones, así que no evita ninguno de los problemas de arriba. Continúa en el repositorio, pero ya no lo usa nadie.
- **Subir torch a la 2.9 o posterior.** WhisperX 3.8.6 es la última y pide `torch~=2.8.0`.
- **Instalar PyTorch con CUDA.** Son 5 GB más, y hoy ninguna parte del programa llega a usar la tarjeta.

## Qué cuesta

- **La rueda no recuerda de dónde sale PyTorch.** El índice sin CUDA está en `[tool.uv.sources]`, que solo vale dentro del repositorio. Quien instale la rueda en Linux tiene que añadir `--torch-backend cpu`, como hace el CI.
- **Quedan diecisiete avisos de seguridad sin corregir** en torch, transformers y pillow. WhisperX no acepta las versiones que arreglan los dos primeros, y pillow aún no ha publicado la suya. [`accepted-advisories.txt`](../../.github/accepted-advisories.txt) explica por qué no afectan al programa. Los acepta hasta el 31 de marzo de 2027; después, el CI vuelve a fallar.
- **Hay topes que quitar a mano.** El de PyAV está en `pyproject.toml` y en [`dependabot.yml`](../../.github/dependabot.yml), y sobra en cuanto salga un faster-whisper posterior al 1.2.1. Los de torch, cuando WhisperX admita otra versión.
