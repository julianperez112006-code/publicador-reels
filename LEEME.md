# Publicador de Reels (Facebook + Instagram + TikTok + YouTube Shorts)

## Cómo subir un video (desde el celular, app de Dropbox)
Sube a `Aplicaciones/publicador-reels-julian/<marca>/cola/` DOS archivos con el mismo nombre:

- `reel1.mp4`  (el video)
- `reel1.txt`  (el copy y la fecha)

Marcas: `cafe` (Mi Cuaderno Cafetero) y `cartas` (Julián Cartas Digitales).
Lo que está en `cafe/cola` solo se publica en las cuentas de café; lo de `cartas/cola`, solo en las de cartas.

## Cómo es el .txt
Una línea con la fecha y hora de Colombia, y el resto es el copy tal cual:

```
FECHA: 2026-12-05 14:30
Este es el copy del Reel.
Puede tener varias líneas y #hashtags.
```

Formatos de fecha que entiende:
- `FECHA: 2026-12-05 14:30`
- `FECHA: 05/12/2026 14:30`  (día/mes/año)
- `FECHA: 05/12/2026 2:30 pm`

**Pon siempre la hora EN PUNTO** (14:00, 15:00, ...). Con el disparador de cron-job.org (`DISPARADOR.md`),
el programa revisa cada hora en el minuto 2, así que un video de las 14:00 sale pocos minutos después.
Una hora con minutos, por ejemplo 14:30, sale en la siguiente revisión: normalmente a las 15:02,
o antes si justo pasa el respaldo de GitHub.
El copy puede tener hasta 2.200 caracteres (límite de Instagram).

## Qué texto sale en cada red
| Red | Texto |
|---|---|
| Facebook, Instagram | el copy completo |
| TikTok | el copy completo |
| YouTube (Shorts), título | la primera frase del copy, máximo 100 caracteres |
| YouTube (Shorts), descripción | el copy completo |

- La primera frase termina en el primer `.` `!` `?` o salto de línea. Escribe esa frase pensando en que es el título.
  Si el copy está vacío, el título es el nombre del archivo.
- YouTube no acepta `<` ni `>`: se cambian por `‹` `›`.
- Los emojis cuentan doble en Buffer. Un copy muy cerca de 2.200 con emojis puede salir en
  Facebook e Instagram y ser rechazado por TikTok (te llega una Issue).
- YouTube se publica como público, categoría "People & Blogs" y marcado como **no** creado para niños.
- Para que salga como Short, el video debe ser vertical y corto; YouTube es quien decide.

## Qué pasa después
- Salió en Facebook e Instagram: el video y el .txt pasan a `publicados` y el programa lo manda
  **ya** (sin usar la cola de Buffer) al TikTok y al YouTube de la misma marca.
- Salió en una sola red, o no se sabe: pasan a `revisar` y GitHub te avisa por correo (Issue).
  En ese caso **no** se manda a TikTok ni a YouTube.
- No salió en ninguna: se reintenta en la siguiente revisión; tras 3 fallos pasa a `revisar`.
- `.txt` mal escrito: pasa a `revisar` con el motivo en la Issue.
- A las 4:00 a.m. se vacía `publicados` (solo `publicados`). El video ya no se borra al instante
  porque Buffer lo descarga desde Dropbox. Si Buffer todavía no confirmó, ese video se
  conserva para una limpieza posterior (espera máxima: 24 horas).
- Si falta el .mp4 o el .txt, el programa espera.

## Quién lo ejecuta cada hora
- **cron-job.org** llama a GitHub cada hora y a las 4:00 a.m. Cómo configurarlo y renovarlo: `DISPARADOR.md`.
- El **cron de GitHub** es solo respaldo (cada 2 horas): puede atrasarse o saltarse ejecuciones.
- Nunca se publica dos veces aunque coincidan dos ejecuciones: hay una fila de espera y un candado
  por video. Si una ejecución se corta a mitad, el video va a `revisar` (tras 45 minutos), no se republica.

## TikTok y YouTube (Buffer)
- Una cuenta de Buffer (plan Free) por marca, cada una con 1 TikTok y 1 YouTube.
  El programa busca los canales solo. Si no encuentra exactamente uno utilizable de cada red, no publica en esa red.
- Si Buffer falla, Facebook e Instagram no se afectan. Se abre una Issue
  "Buffer falló en <red> (<marca>)". **No se reintenta**, para no publicar dos veces.
  El video queda en `publicados` hasta la limpieza: si quieres subirlo a mano, descárgalo antes.
- Si la Issue dice "NO SE SABE si salió", mira la red antes de volver a subirlo.
- Buffer acepta el envío y publica después. El programa lo comprueba unos minutos y, si hace falta,
  en las revisiones siguientes.
- La API de Buffer no deja subir el archivo; recibe un enlace. El programa pide a Dropbox un enlace
  temporal de descarga directa (dura 4 horas) y, ANTES de enviarlo, lo prueba como lo hará Buffer:
  pedir el primer byte debe responder `video/mp4` (obligatorio; si no, no se envía y se abre una
  Issue por cada red). También hace una consulta HEAD: si no responde `video/mp4` solo lo anota en
  el log como ADVERTENCIA y envía igual. Facebook e Instagram no dependen de esto. El enlace no se
  imprime en los logs: quien lo tenga podría ver el video durante esas 4 horas.
- El plan Free limita las consultas a la API (por cuenta: 150 cada 15 minutos, 600 al día y
  1.000 por canal cada 30 días). Las revisiones sin nada que publicar ni confirmar no gastan consultas.
- Renovar las llaves: ver `RENOVAR-BUFFER.md`.

## Secretos que debe tener GitHub (Settings > Secrets and variables > Actions)
DROPBOX_APP_KEY, DROPBOX_APP_SECRET, DROPBOX_REFRESH_TOKEN,
META_TOKEN_CAFE, META_TOKEN_CARTAS, META_APP_SECRET,
BUFFER_KEY_CAFE, BUFFER_KEY_CARTAS

## Probar sin publicar
Actions > "Publicar Reels" > Run workflow > simulacro = 1. No publica ni mueve nada. Revisa:
- las llaves de Meta y la cola;
- las llaves de Buffer, y lista los canales de cada marca (nombre y tipo);
- el permiso de Dropbox para crear enlaces;
- que el candado contra publicar dos veces funcione (crea uno de prueba en Dropbox y lo borra).

El programa no puede saber si pusiste una llave de Buffer en la marca equivocada:
**comprueba tú que debajo de `[cafe]` salgan canales de café y debajo de `[cartas]` los de cartas.**
