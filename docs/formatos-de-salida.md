# Formatos de salida

Una transcripción se puede guardar en cinco formatos. Los ejemplos de esta página son de la misma entrevista, y una prueba comprueba que coinciden con lo que escribe el programa.

| Formato | Para qué | Quién habla | Cuándo suena cada palabra |
| --- | --- | --- | --- |
| [SRT](#srt) | Subtítulos en casi cualquier reproductor | Delante del texto | No |
| [VTT](#vtt) | Subtítulos en una página web | En una etiqueta | No |
| [JSON](#json) | Volver a abrir la transcripción | Sí | Sí |
| [TSV](#tsv) | Hojas de cálculo y otros programas | No | No |
| [TXT](#txt) | Leerla | Al empezar cada párrafo | No |

La ventana todavía no usa este código: su menú solo exporta SRT y VTT, y lo hace con el de antes. Por ahora se usa desde Python. Así se pasa a SRT la entrevista de los ejemplos:

```python
from transcriptor.export import export, load_json

transcript = load_json("tests/media/subtitles/interview.json")
export(transcript, "entrevista.srt", "srt")
```

## SRT

```srt
1
00:00:00,420 --> 00:00:03,060
Ana: Buenos días. Hoy nos acompaña Marta,

2
00:00:03,420 --> 00:00:07,340
Ana: que lleva media vida haciendo
pan en el mismo horno de leña.

3
00:00:07,900 --> 00:00:09,260
Marta: Gracias por la invitación.

4
00:00:09,700 --> 00:00:11,640
Marta: El obrador se llama Ruiz & Hijas.

5
00:00:12,040 --> 00:00:12,920
Ana: ¿Desde cuándo?

6
00:00:13,200 --> 00:00:14,460
Marta: Desde 2014.
```

Los reproductores que usan FFmpeg no enseñan lo que hay entre `<` y `>`, porque lo toman por una etiqueta, y convierten `\N` en un salto de línea. SRT no permite avisar de que es texto. Por eso, detrás de `<`, de `\` y de los guiones de `-->` va un carácter que no se ve, el U+2060. [FFmpeg lo pone](https://github.com/FFmpeg/FFmpeg/blob/n8.0/libavcodec/ass.c#L193) detrás de `\` cuando convierte otros subtítulos. Lo que está entre llaves tampoco se ve, así que las llaves se cambian por paréntesis.

## VTT

```vtt
WEBVTT

00:00:00.420 --> 00:00:03.060
<v Ana>Buenos días. Hoy nos acompaña Marta,

00:00:03.420 --> 00:00:07.340
<v Ana>que lleva media vida haciendo
pan en el mismo horno de leña.

00:00:07.900 --> 00:00:09.260
<v Marta>Gracias por la invitación.

00:00:09.700 --> 00:00:11.640
<v Marta>El obrador se llama Ruiz &amp; Hijas.

00:00:12.040 --> 00:00:12.920
<v Ana>¿Desde cuándo?

00:00:13.200 --> 00:00:14.460
<v Marta>Desde 2014.
```

El nombre va en una [etiqueta de voz](https://www.w3.org/TR/webvtt1/#webvtt-cue-voice-span). El navegador no la enseña, pero la página puede dar un color a cada persona.

## Cómo se cortan los subtítulos

Un subtítulo ocupa como mucho dos líneas de 42 caracteres y dura como mucho siete segundos. Son los límites que pide Netflix en su [guía general](https://partnerhelp.netflixstudios.com/hc/en-us/articles/215758617-Timed-Text-Style-Guide-General-Requirements) y en [la del español](https://partnerhelp.netflixstudios.com/hc/en-us/articles/217349997-Castilian-Latin-American-Spanish-Timed-Text-Style-Guide).

La frase que se pasa se corta en dos, y cada parte otra vez si hace falta. Se corta por el silencio más largo si dura al menos segundo y medio, que es el hueco entre subtítulos que [prefiere la BBC](https://www.bbc.co.uk/accessibility/forproducts/guides/subtitles/#Gaps). Si no hay ninguno, el corte va cerca del centro: en un salto de línea de la frase, detrás de un signo de puntuación o entre dos palabras, por ese orden.

La primera parte sale cuando empieza la frase y la última se va cuando la frase acaba. Por dentro, cada parte sale cuando suena su primera palabra y se va cuando acaba la última. Si la frase no trae los tiempos de sus palabras, el suyo se reparte entre las letras.

Si corriges el texto, las palabras que no cambian siguen saliendo cuando suenan. Lo que escribes en lugar de una sale cuando sonaba ella, y lo que añades, entre la de antes y la de después. Si reescribes un trozo entero, sus palabras se reparten el tiempo de las que había.

- En SRT, el nombre cuenta en los 42 caracteres. Si ocupa más de una línea, se recorta.
- Las letras chinas, japonesas y coreanas son el doble de anchas, así que cuentan por dos.
- En los idiomas que no separan las palabras, como el chino o el japonés, los números y las palabras en letras latinas no se parten.
- Si dos personas hablan a la vez, el segundo subtítulo quita al primero. Nunca hay dos en la pantalla. Si empiezan en el mismo momento, el segundo espera a que se vaya el primero. Si para entonces ya ha pasado su tiempo, sale lo que iba a durar, y un segundo como mucho.
- Una frase que dura más de siete segundos y no tiene por dónde cortarse se va a los siete. Si su voz se oye más tarde, sale entonces.
- Un subtítulo que no dura nada se queda un segundo, o menos si antes empieza el siguiente. Lo mismo hace cada parte de una frase cortada que dure menos de un segundo, salvo la última, que se va cuando acaba la frase.

## JSON

Es el único que lo guarda todo y el único que se vuelve a abrir. Este ejemplo solo lleva la última frase:

```json
{
  "version": 1,
  "source": "interview.mp4",
  "language": "es",
  "model": "small",
  "segments": [
    {
      "start": 13.2,
      "end": 14.46,
      "text": "Desde 2014.",
      "words": [
        {
          "word": "Desde",
          "start": 13.2,
          "end": 13.58,
          "score": 0.97,
          "speaker": "Marta"
        },
        {
          "word": "2014.",
          "start": 13.58,
          "end": 14.46,
          "speaker": "Marta"
        }
      ],
      "speaker": "Marta"
    }
  ]
}
```

- `version` es la versión del formato. Un archivo de otra versión no se abre, y el error dice cuál es.
- `source` es el vídeo o el audio original. Si está en la misma carpeta que el JSON, solo va su nombre, y los dos se pueden mover juntos. Si está en otra, va la ruta entera, que puede llevar tu nombre de usuario: míralo antes de mandarle el archivo a alguien.
- `language` y `model` son el idioma y el modelo con los que se transcribió. Igual que `source`, pueden ser `null`.
- `segments` son las frases, con sus tiempos en segundos. `words` está vacío si no se sabe cuándo suena cada palabra. `score` es la confianza del modelo en la palabra, de 0 a 1, y `speaker` es quien habla. Cuando no se conocen, no aparecen.

## TSV

```tsv
start	end	text
420	7340	Buenos días. Hoy nos acompaña Marta, que lleva media vida haciendo pan en el mismo horno de leña.
7900	9260	Gracias por la invitación.
9700	11640	El obrador se llama Ruiz & Hijas.
12040	12920	¿Desde cuándo?
13200	14460	Desde 2014.
```

Tiene una fila por frase, con sus tiempos en milisegundos. Las columnas y las unidades son las de [la herramienta original de Whisper](https://github.com/openai/whisper/blob/86098128c0b4f24f0e2aa2994de830614b474227/whisper/utils.py#L265-L284), que tampoco escribe quién habla. Las comillas forman parte del texto y no encierran nada: en Python se lee con `csv.reader(archivo, delimiter="\t", quoting=csv.QUOTE_NONE)`.

Para abrirlo en una hoja de cálculo, deja vacío el delimitador de texto, que en LibreOffice se llama «Delimitador de cadena», y elige «Texto» como tipo de la tercera columna. Si no, cuando unas comillas se abren en una frase y se cierran al final de otra, todas las que hay entre las dos acaban en la misma celda, y una frase como «3/4» se convierte en una fecha. Está comprobado en LibreOffice Calc 26.2.7. En Excel no se ha probado.

## TXT

```txt
Ana: Buenos días. Hoy nos acompaña Marta, que lleva media vida haciendo pan en el mismo horno de leña.

Marta: Gracias por la invitación. El obrador se llama Ruiz & Hijas.

Ana: ¿Desde cuándo?

Marta: Desde 2014.
```

Empieza un párrafo cada vez que cambia quien habla. Si la transcripción no dice quién es, cada frase va en su línea, como en Whisper: una hora entera en un solo párrafo no hay quien la lea.

## Lo que tienen en común

- Los archivos están en UTF-8, sin marca al principio, y sus líneas acaban en `\n`, también en Windows.
- Los tiempos se redondean al milisegundo: 3661,9996 segundos son `01:01:02,000` en un SRT. Solo JSON los guarda sin redondear.
- En todos menos en JSON, los espacios seguidos se quedan en uno, las frases vacías no salen y los caracteres de control se quitan. Medio emoji, que UTF-8 no puede escribir, sale como `?`.
- El archivo nuevo se escribe al lado del anterior y ocupa su sitio cuando está completo. Si el disco se llena o la carpeta no deja escribir, el anterior se queda como estaba y salta un `ExportError` que dice por qué.
