# Formatos de entrada

El programa lee los archivos con [PyAV](https://github.com/PyAV-Org/PyAV), una biblioteca de Python que lleva dentro las de FFmpeg, así que no hay que instalar nada más. De cada uno saca un WAV de un canal, 16 kHz y 16 bits, que es lo que escucha el motor. Ocupa 115 MB por hora. Lo hace [`extraction.py`](../src/transcriptor/audio/extraction.py), y [el ADR 0003](decisiones/0003-extraccion-de-audio.md) explica por qué así.

## Los que tienen prueba

La ventana ofrece abrir trece extensiones. De cada una hay [una muestra](../tests/media/containers) y una prueba que comprueba que el sonido sale entero y en su sitio.

| Extensión | Sonido e imagen de la muestra | Si el archivo está cortado |
|---|---|---|
| `.mp3` | MP3 | Avisa, si tiene la cabecera que dice cuánto dura |
| `.wav` | PCM de 16 bits | Avisa |
| `.flac` | FLAC | Avisa |
| `.wma` | WMA 2 | Avisa |
| `.mkv` | AC-3 y H.264 | Avisa |
| `.webm` | Opus y VP8 | Avisa |
| `.avi` | MP3 y MPEG-4 | Avisa |
| `.flv` | AAC y H.264 | Avisa |
| `.mp4` | AAC y H.264 | No se abre si el índice iba al final; si no, avisa |
| `.mov` | PCM de 16 bits y JPEG | Como el MP4 |
| `.m4a` | AAC | Como el MP4 |
| `.aac` | AAC | No se nota |
| `.ogg` | Vorbis | No se nota |

El programa avisa si el audio se queda más de un segundo corto respecto a lo que declara el archivo. Un MKV, un WebM, un AVI y un FLV solo dicen cuánto duran enteros, así que también avisa si el sonido acaba antes que la imagen. Un AAC suelto y un Ogg no declaran nada. Un MP3 lo dice en una cabecera, llamada Xing o Info, que FFmpeg y LAME escriben de fábrica y otros programas no. A uno cortado que no la tenga no se le nota nada: se transcribe hasta donde llega y parece completo. Tampoco si lo que falta es el principio, porque la cabecera se ha ido con él.

El MP4 guarda al final, salvo que se le pida otra cosa, el índice que dice dónde está cada trozo. Por eso una grabación que se interrumpió no se puede abrir, aunque el sonido esté dentro.

## Qué ocurre con los demás

- **Otros formatos que FFmpeg conoce**, como `.opus`, `.ts`, `.aiff`, `.mka` o `.3gp`. La ventana no los ofrece. `extract_audio` mira lo que hay dentro y no la extensión, así que los lee, pero ninguna prueba lo asegura.
- **Sonido que FFmpeg no sabe leer**, como el audio espacial que graban los iPhone 16. Al lado llevan [otra pista normal, en AAC](https://developer.apple.com/documentation/technotes/tn3177-understanding-alternate-audio-track-groups-in-movie-files), y el programa usa esa. Si no hay ninguna que se pueda leer, lo dice y propone convertir el archivo.
- **Archivos protegidos contra la copia.** Dice que el archivo está dañado, incompleto o protegido, porque desde fuera las tres cosas se parecen.
- **Listas de reproducción y otros archivos que apuntan a otro sitio.** No las sigue: ni abre la red ni lee otro archivo del disco, tampoco si llevan la extensión `.mp4`.
- **Un archivo de texto.** Lo distingue del resto porque es lo que queda a menudo de una descarga fallida: una página de error con el nombre de un vídeo.

## Qué hace con el sonido

- **Conserva el segundo de cada cosa.** Si el audio empieza más tarde que la imagen, o se interrumpe, pone silencio en el hueco. Sin él, los subtítulos se adelantarían. En un Ogg, un salto de más de diez segundos no cuenta como hueco: suele ser otra grabación, pegada detrás con su propio reloj.
- **Elige una pista.** Con varias usa la que el archivo marca como predeterminada o, si no marca ninguna, la primera. Avisa de cuál ha sido.
- **Oye todos los micrófonos.** Si una grabación tiene más de dos canales y no dice dónde estaba cada uno, hace la media. FFmpeg supondría una sala de cine y dejaría alguno fuera. De un vídeo de 360 grados usa el canal que oye todo alrededor y, si lo hay, a quien lo narra.
- **Sigue después de un trozo dañado**, como los ceros que deja una descarga a medias. Pone silencio en su lugar, salvo en un MP3, un AAC suelto y un AVI: no dicen a qué segundo va cada trozo, así que lo que sigue se adelanta. Avisa en un MP3, un MP4, un M4A, un Ogg y un AVI. En los demás no se nota, porque FFmpeg se salta el trozo sin decirlo o, en un WAV, lo da por sonido.
- **No cambia el volumen** si no se le pide.
