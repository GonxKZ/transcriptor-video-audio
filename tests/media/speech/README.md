# Grabaciones de voz para las pruebas

Las usan las pruebas que transcriben con un modelo de verdad (`uv run pytest -m model`). Son WAV de un canal, 16 kHz y 16 bits.

| Archivo | Qué es | Origen y licencia |
|---|---|---|
| `kennedy.wav` | Once segundos en inglés: «And so my fellow Americans, ask not what your country can do for you…» | Discurso de investidura de John F. Kennedy, del 20 de enero de 1961. Es una obra del Gobierno de Estados Unidos y está en el dominio público |
| `interview.wav` | Veintinueve segundos en español: una entrevista de doce frases, con cifras y con respuestas de una palabra | Voz sintética, hecha con [Piper](https://github.com/OHF-Voice/piper1-gpl). Las voces se citan abajo |
| `interview.json` | Las doce frases de `interview.wav`, con el segundo en que empieza y acaba cada una y quién la dice | Escrito para estas pruebas |

`kennedy.wav` sale de [`tests/data/jfk.flac`](https://github.com/SYSTRAN/faster-whisper/blob/v1.2.1/tests/data/jfk.flac), de faster-whisper 1.2.1, convertido a un canal y 16 kHz. El original pasa de un megabyte.

Las dos personas de la entrevista son voces de Piper, entrenadas con grabaciones de personas de verdad:

- El entrevistador es [`es_ES-davefx-medium`](https://huggingface.co/rhasspy/piper-voices/tree/main/es/es_ES/davefx/medium), y sus grabaciones están bajo la licencia CC0.
- La entrevistada es la voz femenina de [`es_ES-sharvard-medium`](https://huggingface.co/rhasspy/piper-voices/tree/main/es/es_ES/sharvard/medium). Los autores de Piper la entrenaron con el corpus Sharvard, que está bajo la licencia [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/): Aubanel, Vincent; García Lecumberri, María Luisa; Cooke, Martin (2014). *Sharvard_IJA* [sonido]. LISTA Consortium. <https://doi.org/10.7488/ds/75>.
