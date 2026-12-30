# 0004. Sin motor ONNX para tarjetas AMD e Intel

- Estado: aceptada
- Fecha: 28 de diciembre de 2026

## Qué pasaba

El README de septiembre de 2025 anunciaba dos motores: uno con CUDA, que solo sirve para las tarjetas NVIDIA, y otro con ONNX Runtime y DirectML, para los demás equipos con Windows. ONNX Runtime es una biblioteca que abre modelos guardados en el formato ONNX, y DirectML, la pieza de Windows que lleva los cálculos a cualquier tarjeta compatible con DirectX 12.

Ese motor estaba en `transcription/onnx_backend.py` y no transcribía. Con ONNX Runtime 1.32.0 y PyTorch 2.8.0 pasaba esto:

- **Tiraba la respuesta del modelo.** Con uno que siempre contesta «Buenos días. ¿Me oyes bien?», `transcribe()` devolvía `{'segments': [], 'language': 'en'}` y apuntaba en el registro que todo había ido bien.
- **Con sus valores por defecto no ejecutaba ningún modelo.** Mandaba la palabra `transcribe` donde ONNX Runtime espera una matriz de NumPy, y el resultado era `None`.
- **No conseguía modelos.** El conversor que debía crearlos falló con las cuatro formas de guardar un modelo de PyTorch que se probaron.
- **Nadie lo usaba.** Ningún módulo de la aplicación lo importaba.

Los dos guiones que lo comprueban y sus salidas están en [el PR que retira el motor](https://github.com/GonxKZ/transcriptor-video-audio/pull/10).

## Qué se ha decidido

**Se retiran el motor, el conversor y sus pruebas.** Una transcripción vacía que se da por buena engaña más que no tener motor. El código se recupera así:

```bash
git show archive/pre-cleanup:src/transcriptor/transcription/onnx_backend.py
```

**Quien tiene una tarjeta AMD o Intel usa el procesador.** No hay que configurar nada. faster-whisper, el motor que queda, hace los cálculos con CTranslate2, y en Windows y en Linux la versión de PyPI de esa biblioteca solo conoce el procesador y las tarjetas NVIDIA.

## Qué haría falta para tenerlo

1. **Un modelo en ONNX.** No hay que convertirlo: [onnx-community](https://huggingface.co/onnx-community/whisper-small_timestamped) publica los Whisper en dos partes, un codificador, que lee el audio, y un decodificador, que escribe el texto poco a poco. Hacen falta los que acaban en `_timestamped`, porque además dicen qué parte del audio miraba el modelo al escribir cada palabra, y de ahí salen sus tiempos.
2. **Preparar el audio.** Whisper no recibe el sonido, sino un espectrograma: cuánta energía hay en cada franja de frecuencias a lo largo del tiempo. `FeatureExtractor`, de faster-whisper, lo calcula con NumPy y se puede aprovechar.
3. **Buscar el texto.** Es lo más largo: comparar varias frases posibles, vigilar que las marcas de tiempo vayan en orden y saber cuándo parar. faster-whisper le pide a CTranslate2 cuatro operaciones: `encode`, `detect_language`, `generate` y `align`. Un motor que las ofrezca podría ocupar su sitio y conservar lo demás: el filtro de voz, los tramos de treinta segundos y los reintentos.
4. **Sustituir `onnxruntime`.** faster-whisper ya lo instala, y los paquetes con DirectML escriben en la misma carpeta más de 300 archivos con el mismo nombre. El último que se instala pisa al otro.
5. **Un Windows con una de esas tarjetas.** Hay que comprobar que sale el mismo texto que con el procesador, y en menos tiempo. El proyecto no tiene ninguno.

Del código retirado solo vale cómo elige el dispositivo: `_load_model()` pide DirectML si ONNX Runtime lo trae y, si no, sigue con el procesador.

## Por dónde empezar

Antes de escribir un motor conviene mirar estos caminos. **No se ha probado ninguno:**

- **AMD.** CTranslate2 publica desde febrero de 2026 [paquetes para ROCm](https://opennmt.net/CTranslate2/hardware_support.html), que es para AMD lo que CUDA para NVIDIA. Cubren las series RX 6000 y RX 7000, en Linux y en Windows, y la tarjeta se elige igual, con `device="cuda"`. Haría falta instalar ROCm, pero no cambiar de motor. [El issue #12](https://github.com/GonxKZ/transcriptor-video-audio/issues/12) dice qué hay que comprobar.
- **Intel.** [OpenVINO GenAI](https://openvinotoolkit.github.io/openvino.genai/docs/use-cases/speech-recognition/) ejecuta Whisper en la tarjeta y da el tiempo de cada palabra.
- **Cualquier marca.** [whisper.cpp](https://github.com/ggml-org/whisper.cpp#vulkan-gpu-support) usa la tarjeta a través de Vulkan, una interfaz común a las distintas marcas. En Windows hay que compilarlo, porque los programas que publica no traen Vulkan.
- **Cualquier marca, con ONNX.** [onnx-asr](https://github.com/istupakov/onnx-asr) ya ejecuta Whisper con ONNX Runtime y explica [cómo usar DirectML](https://istupakov.github.io/onnx-asr/installation/#hardware-acceleration). Se queda siempre con la palabra más probable, sin comparar frases, y la última versión publicada, la 0.13.0, no dice cuándo suena cada una. Su rama principal ya lo dice.

Microsoft [ya no añade nada a DirectML](https://github.com/microsoft/DirectML). Recomienda [Windows ML](https://learn.microsoft.com/en-us/windows/ai/new-windows-ml/overview), una copia de ONNX Runtime que mantiene el equipo de Windows y que lleva DirectML dentro. En Python, esa copia es el paquete `onnxruntime-windowsml`.

## Qué se ha descartado

- **Terminarlo ahora.** Habría que escribirlo casi entero, y no hay dónde comprobar que funciona.
- **Dejarlo donde estaba, sin usar.** Quien leyera el código creería que ese motor existe.

## Qué cuesta

En un equipo con una tarjeta AMD o Intel, la tarjeta no ayuda: transcribir tarda lo que tarde el procesador.
