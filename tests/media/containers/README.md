# Muestras de cada formato

- `whistle.*` son dos segundos de un silbido que sube de 300 a 3000 Hz y un poco de silencio, guardados en cada formato que la ventana ofrece abrir. Como cada instante suena distinto, una prueba puede decir a qué segundo ha ido a parar.
- `interview.mp4` es una entrevista de 29 segundos en español. Nadie la ha grabado: el guion se escribió para las pruebas y las dos voces son sintéticas.

Las hace [`make.py`](make.py) con GStreamer 1.28. La aplicación lee los archivos con FFmpeg, y si las muestras salieran también de FFmpeg, un error suyo al escribir podría tapar otro al leer. Las pruebas no necesitan GStreamer.

## Las voces

Las lee [Piper](https://github.com/OHF-Voice/piper1-gpl), que aprendió cada una de unas grabaciones públicas:

| Voz | Grabaciones | Licencia |
|---|---|---|
| `es_ES-davefx-medium` | [OHF-Voice/voice-datasets](https://github.com/OHF-Voice/voice-datasets) | CC0 |
| `es_ES-sharvard-medium` | Vincent Aubanel, María Luisa García Lecumberri y Martin Cooke, [*Sharvard_IJA*](https://hdl.handle.net/10283/574), 2014 | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) |
