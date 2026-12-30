# 0002. Un trabajo cada vez, en otro proceso

- Estado: aceptada
- Fecha: 30 de diciembre de 2026

## Qué pasaba

La tubería tenía siete clases de hilo con el mismo esqueleto, una por etapa: extraer el audio, localizar la voz, transcribir, alinear las palabras, distinguir a quien habla, unir los resultados y exportarlos. Ningún archivo llegaba al final:

- El hilo que transcribe y el que alinea terminaban al arrancar, porque pedían los ajustes de una forma que no existe. El progreso se quedaba en el 50 % y nadie decía por qué.
- Con ese fallo corregido, aparecían otros. El audio se cortaba en tramos y el motor recibía cada uno por separado, así que los tiempos de las frases se contaban desde el principio del tramo y no del archivo.
- Dos archivos con el mismo nombre escribían en la misma carpeta, y cada uno pisaba el audio del otro.
- Dos archivos a la vez usaban el mismo modelo desde dos hilos y tumbaban el programa.
- No se podía cancelar. Al cerrar, la ventana esperaba a unos hilos que nadie puede parar.

Arreglar los hilos de uno en uno no dejaba en ningún momento un programa que funcionara. Por eso se ha hecho junto.

## Qué se ha decidido

**Se hace un trabajo cada vez.** El motor ocupa cuatro núcleos del procesador y la memoria de un modelo entero. Dos a la vez pedirían el doble de las dos cosas, y muchos portátiles no las tienen.

**El motor trabaja en un proceso hijo.** Un cálculo de CTranslate2 no se puede interrumpir desde Python: un hilo no se mata, y un proceso sí. Además, si el motor se cae no se lleva la ventana, y cuando se cierra devuelve toda la memoria. El proceso se arranca con `spawn`, el único modo que hay en Windows, para que en los dos sistemas pase lo mismo.

**Hay un segundo proceso para el audio.** Al abrir una transcripción ya hecha cuyo sonido se borró, hay que extraerlo otra vez. Si lo hiciera el motor, habría que esperar a que terminara el archivo que tiene entre manos, que puede durar horas.

**Solo el programa escribe en el diario del trabajo.** El proceso hijo manda cada frase y espera a que le digan que está guardada. Así, si muere cualquiera de los dos, en el disco están todas las frases anteriores, y la pausa se resuelve en el mismo sitio: el programa tarda en contestar.

**El motor recibe el archivo entero.** Es él quien quita los silencios y busca dónde empieza cada frase. La etapa que localizaba la voz desaparece, y con ella `silero-vad`, que obligaba a instalar PyTorch.

**PyTorch, WhisperX y pyannote.audio pasan a ser opcionales.** [El 0001](0001-dependencias.md) los instalaba siempre. Ahora son los extras `align` y `speakers`, porque nada de lo que funciona hoy los necesita. Sin ellos se instalan 31 paquetes en lugar de 114, y ninguno tiene avisos de seguridad pendientes. Las bibliotecas de NVIDIA van en el extra `cuda`.

## Qué se ha descartado

- **Un hilo, con una marca que el motor mire de vez en cuando.** El motor solo podría mirarla entre frase y frase, y cargar el modelo o preparar una hora de audio son un solo paso.
- **Un proceso nuevo para cada archivo.** Es más sencillo, pero carga el modelo cada vez.
- **Varios procesos a la vez con menos núcleos cada uno.** Cada uno necesita su copia del modelo en memoria.
- **SQLite para guardar las frases.** Aguanta los cortes igual de bien. Aquí se escribe siempre al final y se lee entero, y para eso basta un archivo de texto, que además se puede abrir con cualquier editor.
- **Forzar la escritura en el disco con `fsync` en cada frase.** Lo que escribe un programa sobrevive aunque lo maten. Solo se perderían las últimas frases en un corte de luz, y se vuelven a transcribir.

## Qué cuesta

- **El primer archivo tarda más en empezar**, porque hay que arrancar otro Python e importar las bibliotecas.
- **Lo que viaja entre procesos tiene que poder copiarse.** Las pruebas no pueden sustituir una función dentro del proceso hijo. Le dan un motor falso, que obedece a lo que dice el archivo que se le pasa.
- **Al seguir un trabajo a medias, el resto puede salir con otras palabras.** Whisper escribe cada frase teniendo en cuenta las anteriores, y al continuar no las tiene.
