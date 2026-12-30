# Los ajustes, el token y el registro

Los ajustes se cambian en «Edit > Settings…», y el tema también en el menú «View». Se guardan en `settings.json`, dentro de la carpeta de datos: `.transcriptor` en la de tu usuario, o la que diga la variable `TRANSCRIPTOR_HOME`. El archivo aparece la primera vez que guardas un cambio. Con los valores de fábrica sería este:

```json
{
  "version": 1,
  "model_size": "auto",
  "language": null,
  "beam_size": 5,
  "backend": "auto",
  "compute_type": "auto",
  "normalize_loudness": false,
  "use_word_alignment": false,
  "use_diarization": false,
  "theme": "auto",
  "show_guided_tours": true
}
```

## Qué hace cada ajuste

| En el archivo | En el diálogo | Qué admite | Para qué sirve |
|---|---|---|---|
| `model_size` | Model | `auto`, `tiny`, `base`, `small`, `medium` y `large-v3` | Elige el modelo de Whisper. Cuanto más grande, menos se equivoca, más tarda y más ocupa. Con `auto` lo escoge el programa |
| `language` | Language | `null` o el código de un idioma, como `"es"` | Dice qué idioma se habla en la grabación. Con `null`, Whisper lo averigua |
| `backend` | Device | `auto`, `cuda` y `cpu` | Elige entre la tarjeta gráfica de NVIDIA (`cuda`) y el procesador (`cpu`). Con `auto` lo escoge el programa |
| `compute_type` | Precision | `auto`, `int8`, `int8_float32` y `float32`. Con `cuda`, también `int8_float16` y `float16` | Dice con cuántos bits se guardan los números del modelo. Con menos, ocupa menos memoria |
| `beam_size` | Beam size | Un número del `1` al `10` | Dice cuántas formas de escribir cada frase se comparan antes de quedarse con una. Cuantas más, más tarda |
| `theme` | Theme | `auto`, `light` y `dark` | Elige entre el tema claro y el oscuro. Con `auto`, la ventana sigue al sistema |
| `normalize_loudness` | Even out the volume of the recording | `true` o `false` | Iguala el volumen antes de transcribir. Puede ayudar a los modelos pequeños cuando la grabación se oye muy bajo, y alarga mucho la preparación del sonido |
| `show_guided_tours` | Show the guided tour when Transcriptor opens | `true` o `false` | Enseña el recorrido por las partes de la ventana cada vez que se abre |
| `use_word_alignment` | No está | `true` o `false` | Sitúa cada palabra en el sonido con un segundo modelo |
| `use_diarization` | No está | `true` o `false` | Distingue a las personas que hablan |

El cantonés (`"yue"`) solo lo entiende `large-v3`.

`version` es el formato del archivo, y no hay que tocarlo. Los primeros archivos no lo llevan, y cuatro de sus valores venían de fábrica sin que nadie los eligiera: el modelo `large-v3`, la tarjeta gráfica, el volumen igualado y el segundo modelo para las palabras. Al leer uno de esos archivos, el programa cambia los cuatro por los de ahora y conserva lo demás.

También puedes escribir en el archivo con el programa cerrado. Si pones un valor que no se admite o un nombre que no existe, el programa lo ignora, lo apunta en el registro y sigue con el resto. Si no entiende el archivo, usa los valores de fábrica y te avisa, pero no lo toca hasta que los ajustes se guarden otra vez, al aceptar el diálogo o al elegir el tema en «View». Entonces lo escribe entero de nuevo y se pierde lo que habías puesto: corrígelo antes, con el programa cerrado. Si `settings.json` es un enlace a otro archivo, el que cambia es ese otro.

## El token de Hugging Face

Distinguir a quien habla necesita un modelo de pyannote.audio, y Hugging Face solo deja descargarlo a quien acepta sus condiciones con una cuenta. El token demuestra que la cuenta es tuya. El programa lo busca en dos sitios, por este orden:

1. La variable de entorno `HF_TOKEN`.
2. El que guarda la orden `uv run hf auth login`, que te lo pide. Queda sin cifrar en la carpeta de Hugging Face de tu usuario, y sirve también para las demás herramientas que descargan de allí.

El programa no lo escribe nunca en `settings.json` ni en el registro. Las versiones anteriores sí lo aceptaban en ese archivo. Si el tuyo todavía lo tiene, el programa te lo dice al abrirse y lo quita en cuanto los ajustes se guarden otra vez. Cópialo antes si vas a seguir usándolo.

## El registro

`logs/transcriptor.log`, en la carpeta de datos, apunta lo que hace el programa, los avisos de las bibliotecas y los errores con todos sus detalles. No pasa de 1 MB: cuando se llena, se convierte en `transcriptor.log.1` y empieza otro. Se conservan los tres anteriores, hasta `transcriptor.log.3`, y el más viejo se borra.

Si algo falla sin que el programa lo esperase, un diálogo lo cuenta, y su botón «Copy details» copia los detalles. Un error que se repite sin parar sale una sola vez, y el registro apunta las diez primeras veces, la 100, la 1000 y así sucesivamente. Si lo vuelves a intentar y falla otra vez, lo verás de nuevo.

El registro lleva los nombres de los archivos que abres, con sus carpetas. Míralo antes de mandárselo a alguien.

## Una ventana por carpeta

Mientras la ventana está abierta, `transcriptor.lock` reserva la carpeta de datos para ella. Una segunda ventana lo dice y se cierra, porque las dos se pisarían los archivos. Si el programa muere sin poder borrarlo, la ventana siguiente lo descarta sola.

Para tener dos ventanas, la segunda necesita otra carpeta. En Linux:

```bash
TRANSCRIPTOR_HOME=~/otra-carpeta uv run python -m transcriptor
```

En Windows, con PowerShell. La variable dura hasta que cierres esa consola:

```powershell
$env:TRANSCRIPTOR_HOME = "$HOME\otra-carpeta"; uv run python -m transcriptor
```

Si el programa no puede escribir en la carpeta de datos, porque el disco está lleno o porque no tiene permiso, te avisa y trabaja, con una copia de tus ajustes, en una carpeta temporal que borra al cerrarse. Exporta antes lo que quieras conservar. Si tampoco hay sitio para esa carpeta, la ventana se abre igual, pero no guarda nada.
