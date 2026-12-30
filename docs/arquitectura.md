# Cómo funciona por dentro

Este documento sigue un archivo desde que se añade hasta que su texto aparece en el editor: quién hace el trabajo, qué se guarda y qué puede fallar por el camino.

## Los procesos

![La ventana y dos hilos forman el programa, y los dos hilos le cuentan a la ventana cómo va cada archivo. Cada hilo tiene un proceso hijo: uno repone el audio que falta y el otro extrae el audio y transcribe. En la carpeta del trabajo, los procesos escriben el audio, el hilo del motor guarda las frases y el de recepción las lee](diagramas/procesos.svg)

La ventana no espera nunca. Da órdenes a la tubería (`StreamingPipeline`, en [`pipeline/streaming.py`](../src/transcriptor/pipeline/streaming.py)) y recibe avisos. La tubería tiene dos hilos:

- **El de recepción** mira si el archivo ya está hecho. Si lo está, entrega su texto al momento, aunque el motor esté ocupado con otro. Si no, lo pone en la cola.
- **El del motor** atiende la cola, un archivo tras otro. Dos transcripciones a la vez pedirían el doble de procesador y de memoria.

El trabajo pesado va en otros procesos, uno por hilo ([`transcription/worker.py`](../src/transcriptor/transcription/worker.py)). [El ADR 0002](decisiones/0002-un-trabajo-cada-vez.md) explica por qué. Lo que hay que saber de ellos:

- Abrir el programa no los arranca, ni carga ni descarga nada. El primero empieza con el primer archivo.
- Se quedan para el siguiente, porque el modelo tarda en cargarse. Tras cinco minutos sin nada que hacer se cierran y devuelven la memoria.
- Cancelar los mata. No hay otra forma de parar un modelo a mitad de un cálculo.
- Si uno se cae, la ventana sigue abierta y dice que ese archivo ha fallado. El siguiente empieza en un proceso nuevo.
- Vigilan al programa. Si alguien lo mata, terminan solos.

El programa y cada proceso se hablan por un `Pipe`. En un sentido van las tareas: extraer un audio o transcribirlo desde cierto segundo. En el otro, los avisos: cuánto se ha descargado, qué idioma es, cada frase. Después de mandar una frase, el proceso espera una respuesta antes de buscar la siguiente. Mientras, el programa la guarda, y si alguien ha pulsado pausa, la respuesta tarda lo que dure la pausa.

## Los estados

![Un archivo espera su turno, se extrae su audio, se transcribe y termina con su texto. Si resulta que ya estaba hecho, pasa de la espera al final. Mientras espera y mientras se trabaja en él puede pararse, cancelarse o fallar. Una pausa termina siguiendo o cancelando](diagramas/estados.svg)

`running` vale para la extracción y para la transcripción, y la etapa dice cuál de las dos es. Una pausa no deja nada a medias: llega cuando acaba la extracción o la frase en curso.

Cada aviso es un `ProcessingState`, que no cambia una vez creado. Lleva la etapa (`stage`), cómo va (`status`), un mensaje para el usuario, el avance de la etapa (`progress`) y el de todo el archivo (`overall`), que nunca retrocede.

| Etapa | `status` | Qué trae |
|---|---|---|
| `extract_audio` | `pending`, `running`, `paused` | |
| `extract_audio` | `completed` | En `result`, la ruta del WAV, para dibujar la onda y reproducirlo |
| `transcription` | `running`, `paused` | En `details`, el idioma, el modelo y si usa la tarjeta o el procesador |
| `export` | `completed` | En `result`, las frases, cada una con sus palabras y sus tiempos en segundos |
| Cualquiera | `failed` | En `error`, qué ha pasado y qué hacer |
| Cualquiera | `cancelled` | |

Un archivo acaba siempre en uno de los tres últimos. El que ya está hecho cuando se añade va directo a `completed`. Si no hay voz, acaba bien, con una lista vacía y el mensaje «No speech found».

`ProcessingStage` tiene más nombres, como `alignment` o `diarization`, que todavía no usa nadie.

## Lo que se guarda

Cada trabajo tiene su carpeta en `jobs/`, y su nombre es una huella: un resumen del tamaño del archivo, su fecha, unos trozos de su contenido y los ajustes que cambian el texto. No se lee entero porque un vídeo puede ocupar varios gigas. De ahí salen tres cosas:

- Dos archivos distintos que se llaman igual no se pisan.
- Volver a añadir un archivo que ya está hecho enseña el texto guardado.
- Si el archivo o el idioma cambian, se transcribe otra vez.

Dentro hay dos archivos ([`pipeline/jobs.py`](../src/transcriptor/pipeline/jobs.py)):

- `job.jsonl` cuenta lo que se ha hecho, con una línea en JSON por cada cosa. Cada frase se escribe en cuanto sale. Si el programa muere a mitad de una línea, esa se descarta y las demás valen. La vez siguiente continúa desde el final de la última frase guardada. Mientras se transcribe un archivo, en él solo escribe el hilo del motor: pedir otra vez el audio no lo toca.
- `audio.wav` es el sonido, mono y a 16 kHz. La onda y el reproductor lo usan mientras la ventana está abierta. Al arrancar se borran los de los trabajos que terminaron, y si hacen falta se vuelven a extraer.

Seguir desde una frase no da siempre el mismo texto que hacerlo de una vez: Whisper se ayuda de lo que acaba de oír, y al volver a empezar no lo tiene. Lo guardado no cambia, pero lo que viene detrás puede salir con otras palabras. Se probó a cortar la entrevista de las pruebas al final de cada frase, con el modelo más pequeño. El resto cambió en ocho de los once cortes, y en uno se perdió un «No». [El issue 26](https://github.com/GonxKZ/transcriptor-video-audio/issues/26) explica cómo evitarlo.

## El motor

[`FasterWhisperTranscriber`](../src/transcriptor/transcription/faster_whisper.py) recibe el sonido entero, no cortado en tramos. Así Whisper sabe de qué se venía hablando y no pierde respuestas cortas como «Sí» o «No». Pide siempre dos cosas juntas: que un filtro quite los silencios (`vad_filter`) y el tiempo de cada palabra (`word_timestamps`). Con una sola, lo que viene después de un silencio largo sale con el tiempo equivocado. Como Whisper no oye esos silencios, a veces junta en una frase lo que hay a los dos lados, y el programa la vuelve a cortar por ahí.

Para preparar el sonido entero hacen falta unos 4 GB de memoria por cada hora de grabación. Es lo que llegó a pedir el proceso con una hora de voz y el modelo más pequeño.

[`devices.py`](../src/transcriptor/transcription/devices.py) elige dónde trabaja: en una tarjeta NVIDIA, si la hay y nadie ha pedido lo contrario, o en el procesador. Si la tarjeta falla al cargar el modelo o a mitad de un archivo, el procesador hace lo que queda, y el trabajo termina con un aviso. Las pruebas sustituyen la tarjeta por una imitación. Con una RTX 4070 de portátil y sin las bibliotecas de NVIDIA, el programa hizo justo eso. Con las bibliotecas está por comprobar.

[`models.py`](../src/transcriptor/transcription/models.py) tiene la lista de modelos. De cada uno guarda el repositorio de Hugging Face, el commit exacto y el tamaño, así que nadie puede cambiar lo que descarga el programa. Una descarga que se corta sigue por donde iba.

`auto` es hoy `small` en todos los equipos. Es provisional: falta medir cuál conviene en cada uno. [El issue 27](https://github.com/GonxKZ/transcriptor-video-audio/issues/27) reúne lo que queda por medir, también con la tarjeta.
