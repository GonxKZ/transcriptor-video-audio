# 0003. El audio se saca con PyAV y no se retoca

- Estado: aceptada
- Fecha: 30 de diciembre de 2026

## Qué pasaba

Para sacar el sonido de un vídeo, la aplicación llamaba a `ffmpeg` y a `ffprobe`, dos programas que cada persona tenía que instalar. Cuando algo iba mal, el mensaje era siempre `Audio extraction failed`, tanto si faltaban los programas como si el archivo estaba roto o no tenía audio. Además:

- Un vídeo con dos pistas de audio fallaba entero.
- Los huecos desaparecían. Si el audio empezaba dos segundos después que la imagen, los subtítulos iban dos segundos adelantados.
- Un archivo cortado por la mitad se daba por bueno.
- `ffmpeg` se quedaba con lo que se tecleara en la consola de la aplicación.
- El volumen se normalizaba siempre, y para eso se leía el audio dos veces, aunque la primera medida se tiraba.
- La reducción de ruido no funcionaba, porque su modelo nunca estuvo en el repositorio.

## Qué se ha decidido

**PyAV lee el archivo sin salir del programa.** Lleva dentro las bibliotecas de FFmpeg, y faster-whisper ya la instala. Permite decir qué ha fallado, contar el avance de verdad y parar al momento.

**FFmpeg recibe el archivo abierto, no su ruta.** Con la ruta entendería algunos nombres como una dirección o como una serie de imágenes (`concat:a|b.mp4`, `%03d.mp4`) y no podría abrir los que no están en UTF-8. Se le prohíben además todos los protocolos, así que una lista de reproducción no lleva a la red ni a otros archivos. No basta con controlar las aperturas desde Python: las listas `ffconcat` y los SDP se lo saltan.

**Tampoco sabe cuánto ocupa.** FFmpeg usa el tamaño para corregir la duración que declara el archivo, y entonces ya no se distingue uno cortado de uno corto. Se le dice solo en los MP3, que sin él no la dan.

**Cada sonido conserva su segundo.** Los huecos se llenan de silencio, y el tiempo se cuenta desde donde empieza el archivo, que casi nunca es cero. Un MP3 de 16 kHz hecho con LAME empieza en 0,069 s y un WebM declara 0,013 s, y eso no es un retraso, sino lo que el codificador necesita para arrancar.

**El volumen no se toca si nadie lo pide.** `normalize=True` pasa el audio una vez por `loudnorm`, el filtro de FFmpeg que lleva la voz a −16 LUFS, el volumen que [Apple pide para los pódcast](https://podcasters.apple.com/support/893-audio-requirements). Viene apagado porque no ayuda al modelo de fábrica y multiplica el trabajo del procesador: por 22 en un M4A y por 28 en un WAV.

**La reducción de ruido no se recupera.** Con el modelo de fábrica quita más palabras de las que salva.

## Las medidas

Las dos tablas dan el error por palabras de la misma entrevista sintética de 29 segundos que hay en [las pruebas](../../tests/media/containers). Tiene 52 palabras, así que una equivocada suma 0,019. Son pocas y las voces no son de verdad: solo dicen algo las diferencias grandes. Se midieron el 28 de diciembre de 2026 con faster-whisper 1.2.1, en el procesador, con `int8` y el filtro de voz puesto.

Antes y después de normalizar. El ruido es blanco y está 20 dB por debajo de la voz:

| Volumen | `tiny`, sin ruido | `tiny`, con ruido | `small`, sin ruido | `small`, con ruido |
|---|---|---|---|---|
| Original | 0,096 → 0,096 | 0,096 → 0,096 | 0,038 → 0,038 | 0,038 → 0,038 |
| −12 dB | 0,096 → 0,096 | 0,115 → 0,115 | 0,038 → 0,038 | 0,077 → 0,058 |
| −24 dB | 0,077 → 0,096 | 0,173 → 0,115 | 0,019 → 0,038 | 0,038 → 0,019 |
| −36 dB | 0,096 → 0,096 | 0,077 → 0,077 | 0,019 → 0,038 | 0,038 → 0,038 |
| −48 dB | 0,135 → 0,096 | 0,212 → 0,173 | 0,019 → 0,038 | sin medir |

Con `small`, que es el modelo de fábrica, nunca cambia más de una palabra, unas veces a mejor y otras a peor. Con `tiny` ayuda en grabaciones muy bajas. También sirve para escucharlas, y por eso se queda como opción.

Antes y después de quitar el ruido con `arnndn`, el filtro de FFmpeg que usa RNNoise, una red neuronal pequeña. El modelo es el original de Xiph, `std.rnnn`, y las voces de fondo son la propia entrevista del revés, en cinco copias desplazadas:

| Ruido | `tiny`, blanco | `tiny`, grave | `tiny`, voces | `small`, blanco | `small`, grave | `small`, voces |
|---|---|---|---|---|---|---|
| 10 dB por debajo de la voz | 0,269 → 0,192 | 0,135 → 0,077 | 0,231 → 0,154 | 0,019 → 0,058 | 0,019 → 0,019 | 0,077 → 0,135 |
| 5 dB por debajo | 0,346 → 0,327 | 0,096 → 0,077 | 0,385 → 0,404 | 0,077 → 0,135 | 0,019 → 0,019 | 0,115 → 0,192 |
| Tan fuerte como la voz | 0,385 → 0,462 | 0,135 → 0,115 | 0,885 → 1,558 | 0,192 → 0,346 | 0,019 → 0,019 | 0,519 → 0,615 |
| 5 dB por encima | 0,731 → 0,865 | 0,231 → 0,192 | 1,000 → 1,000 | 0,404 → 0,673 | 0,038 → 0,019 | 0,923 → 1,000 |

Con `small` mejora una palabra en un caso de doce y empeora ocho, hasta en 14 palabras. Con `tiny` gana hasta cuatro cuando el ruido es flojo y pierde hasta 35 cuando es fuerte. Quien transcribe no puede saber de antemano en qué caso está.

## Qué se ha descartado

- **Seguir con el programa `ffmpeg`.** Habría que repartirlo con el instalador, y para saber qué ha fallado hay que buscarlo en un texto pensado para personas.
- **`decode_audio`, la función de faster-whisper que ya lee archivos con PyAV.** Junta los trozos sin mirar a qué segundo va cada uno, no avisa de lo que falta y guarda la hora entera en memoria.
- **Rellenar los huecos con `aresample=async=1:first_pts=0`.** Es una línea, pero cuenta como hueco el arranque del codificador y no entiende los relojes que vuelven a empezar.
- **Normalizar en dos pasadas.** Deja el volumen más exacto, a cambio de leer el archivo entero antes de escribir nada.
- **Otros modelos y filtros contra el ruido.** Dos de los modelos de Gregor Richards para RNNoise, `bd` y `sh`, quedan de media por detrás del original. `afftdn`, el filtro de FFmpeg que no necesita modelo, cambia tres palabras como mucho con `small`, unas veces a mejor y otras a peor, y con `tiny` empeora siete casos de doce.

## Qué cuesta

- **Sin cabecera, un MP3 cortado pasa por entero.** [La guía de formatos](../formatos-de-entrada.md) dice cuáles avisan y cuáles no.
- **La voz baja tarda en subir después de un silencio largo.** En una pasada, `loudnorm` no sabe lo que viene después. Con medio minuto en silencio delante de la entrevista a −39 LUFS, sus 29 segundos salen a −30 y, si se repite, los 29 siguientes a −18.
- **Nunca se tira sonido, aunque el reloj del archivo diga que dos trozos se pisan.** Si el reloj de una grabadora va lento, los subtítulos pueden retrasarse un poco a lo largo de una hora.
- **PyAV lleva dentro dos codificadores GPL que aquí no se usan.** [El ADR 0001](0001-dependencias.md) cuenta qué supone para repartir un ejecutable.
