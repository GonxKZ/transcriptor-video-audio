# Seguridad

## Cómo avisar de un fallo

Usa el [aviso privado de vulnerabilidades](https://github.com/GonxKZ/transcriptor-video-audio/security/advisories/new) de GitHub, que solo lee quien mantiene el proyecto. No abras una incidencia: es pública desde el primer momento.

Cuenta qué commit y qué sistema usas, cómo se reproduce el fallo y qué puede conseguir quien lo aproveche. Si hace falta un archivo para reproducirlo, adjúntalo.

Todavía no hay versiones publicadas, así que las correcciones van a la rama `main`.

## Qué cuenta como fallo de seguridad

El programa abre vídeos y audios que pueden venir de cualquiera. Interesa sobre todo cualquier archivo que consiga ejecutar código, escribir fuera de la carpeta de datos o sacar información del ordenador.

## Lo que ya se sabe

- El sonido de los archivos que añades se queda en `~/.transcriptor/jobs` hasta que lo borras.
- El token de Hugging Face se guarda sin cifrar en `~/.transcriptor/settings.json`.
- Algunas dependencias tienen avisos publicados que todavía no se pueden corregir. [`accepted-advisories.txt`](.github/accepted-advisories.txt) dice por qué no afectan al programa y hasta cuándo se aceptan.
