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

## Carruseles (Instagram y Facebook)
En `<marca>/cola/` crea una CARPETA por publicación, con las láminas y un `texto.txt`:

```
cartas/cola/2026-12-12-mi-carrusel/
  01.jpg
  02.jpg
  ...
  09.jpg
  texto.txt
```

```
FECHA: 2026-12-12 15:00
LAMINAS: 9
Este es el texto de la publicación, con #hashtags.
```

- El número del nombre da el orden. De 2 a 10 láminas, en **JPG o PNG**, máximo 8 MB cada una.
  Todas con la misma forma (1080×1350 va bien): Instagram las recorta según la primera.
- Los PNG se pasan solos a JPG (calidad 90; lo transparente queda blanco) y se guardan en `_jpg`.
  Si hay `01.jpg` y `01.png`, se usa el JPG.
- `LAMINAS:` dice cuántas son. Hasta que estén todas, el programa espera (y avisa si pasan 3 horas
  de la hora programada). Los demás archivos (`revision.jpg`) se ignoran.
- En vez de `texto.txt` sirve el `caption.txt` que entrega la skill de carruseles. **Agrégale arriba la
  línea `FECHA:`**: sin fecha no se publica. Ahí `LAMINAS:` es opcional: sin ella se publican las
  láminas que haya, numeradas desde la 1, cuando la carpeta lleve 10 minutos sin cambios.
- Una carpeta que lleve 3 horas sin texto (o `caption.txt` sin fecha) abre una Issue.
- Sale en Instagram como carrusel y en Facebook como una publicación con varias fotos.
  **No** va a TikTok ni a YouTube.
- Si sale bien, la carpeta pasa a `publicados` (se borra a las 4:00 a.m.). Ante cualquier duda o error
  en la carpeta, pasa a `revisar` y llega una Issue.
- Probar sin publicar: pon la carpeta en `<marca>/pruebas/carrusel-prueba/` y ejecuta
  Actions > "Pruebas (Buffer, carrusel o imagen)" con `que = carrusel`.

## Imágenes sueltas (Instagram y Facebook)
En `<marca>/imagenes/` deja DOS archivos con el mismo nombre:

```
cartas/imagenes/
  promo-qr.jpg      (o .png)
  promo-qr.txt
```

El `.txt` es igual al de los videos:

```
FECHA: 2026-12-15 12:00
Este es el texto de la publicación, con #hashtags.
```

- Imagen en **JPG o PNG**, máximo 8 MB. Cuadrada (1080×1080) o 1080×1350 van bien.
  El PNG se pasa solo a JPG (calidad 90; lo transparente queda blanco). Si hay JPG y PNG, se usa el JPG.
- **Máximo 1 imagen por marca en cada revisión.** Si hay varias atrasadas, sale primero la de fecha más
  antigua y las demás en las horas siguientes. Si una falla, cuenta como la de esa revisión.
- Si falta la imagen, el `.txt` o la línea `FECHA:`, espera; pasadas 3 horas abre una Issue.
- Sale como publicación normal (no como anuncio pagado). **No** va a TikTok ni a YouTube.
- Si sale bien, pasa a `publicados` (se borra a las 4:00 a.m.: guarda el original aparte).
  Ante cualquier duda, pasa a `revisar` y llega una Issue.
- Probar sin publicar: el simulacro de "Publicar Reels" convierte la imagen y comprueba su enlace.
  Para que además Meta la reciba (oculta, y se borra): deja `imagen-prueba.jpg` y `imagen-prueba.txt`
  en `cartas/pruebas/` y ejecuta "Pruebas (Buffer, carrusel o imagen)" con `que = imagen`.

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
- TikTok y YouTube salen **siempre** marcados como **generados con IA** (`isAiGenerated` de Buffer),
  en café y en cartas. No hay que escribir nada en el .txt. Facebook e Instagram no llevan esa marca.
- Para que salga como Short, el video debe ser vertical y corto; YouTube es quien decide.

## Qué pasa después
- Salió en Facebook e Instagram: el video y el .txt pasan a `publicados` y el programa lo manda
  **ya** (sin usar la cola de Buffer) al TikTok y al YouTube de la misma marca.
- Salió en una sola red, o no se sabe: pasan a `revisar` y GitHub te avisa por correo (Issue).
  En ese caso **no** se manda a TikTok ni a YouTube.
- No salió en ninguna: se reintenta en la siguiente revisión; tras 3 fallos pasa a `revisar`.
- `.txt` mal escrito: pasa a `revisar` con el motivo en la Issue.
- A las 4:00 a.m. se vacía `publicados` (en Dropbox solo `publicados`) y se borran las copias de
  video en R2. Si Buffer todavía no confirmó un video, se conservan los dos para una limpieza
  posterior (espera máxima: 24 horas).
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
- **YouTube: máximo 2 videos por marca en 24 horas** (YouTube cuenta así, no desde medianoche).
  Los que pasan del tope salen igual en Facebook, Instagram y TikTok, se quedan sin YouTube y
  **no** abren Issue. Entran a YouTube los primeros en publicarse. Tampoco abre Issue si YouTube
  dice que se llegó a su tope diario. El número se cambia en `tiktok_youtube.py` (`TOPE_YOUTUBE`).
- Buffer acepta el envío y publica después. El programa lo comprueba unos minutos y, si hace falta,
  en las revisiones siguientes.
- La API de Buffer no deja subir el archivo; recibe un enlace, y no pudo leer los de Dropbox.
  Por eso el programa copia el video a un bucket público de Cloudflare R2 (con un nombre al azar),
  comprueba que el enlace responda `video/mp4` y se lo pasa a Buffer. Si algo de esto falla, no se
  envía y se abre una Issue. Facebook e Instagram no dependen de R2. El enlace no se
  imprime en los logs: quien lo tenga puede ver el video hasta que se borre. Como respaldo, el
  bucket borra todo a los 3 días. Configuración: `PRUEBA-R2.md`.
- Se usa la dirección gratuita `r2.dev`, que Cloudflare limita. Si aparecen errores HTTP 429,
  conecta un dominio propio al bucket y cambia el secreto `R2_PUBLIC_URL`.
- El plan Free limita las consultas a la API (por cuenta: 150 cada 15 minutos, 600 al día y
  1.000 por canal cada 30 días). Las revisiones sin nada que publicar ni confirmar no gastan consultas.
- Renovar las llaves: ver `RENOVAR-BUFFER.md`.

## Secretos que debe tener GitHub (Settings > Secrets and variables > Actions)
DROPBOX_APP_KEY, DROPBOX_APP_SECRET, DROPBOX_REFRESH_TOKEN,
META_TOKEN_CAFE, META_TOKEN_CARTAS, META_APP_SECRET,
BUFFER_KEY_CAFE, BUFFER_KEY_CARTAS,
R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET, R2_PUBLIC_URL

## Probar sin publicar
Actions > "Publicar Reels" > Run workflow > simulacro = 1. No publica ni mueve nada. Revisa:
- las llaves de Meta y la cola;
- las llaves de Buffer, y lista los canales de cada marca (nombre y tipo);
- R2: sube un archivo diminuto de prueba, abre su enlace, lo lista y lo borra;
- que el candado contra publicar dos veces funcione (crea uno de prueba en Dropbox y lo borra).

El programa no puede saber si pusiste una llave de Buffer en la marca equivocada:
**comprueba tú que debajo de `[cafe]` salgan canales de café y debajo de `[cartas]` los de cartas.**

## Videos automáticos con voz
Pon guiones `.json` en `<marca>/guiones/` y el workflow "Crear videos" (6:17 a.m. y 12:17 p.m.)
arma el video con voz, subtítulos y música y lo deja en la cola. Todo explicado en `GUIONES.md`.

## Métricas diarias
Todos los días a las 4:41 a.m. (Actions > "Métricas diarias") se leen los Reels de Facebook e
Instagram de los últimos 21 días de cada marca y se guardan en Dropbox:
`Aplicaciones/publicador-reels-julian/metricas/cafe.md` y `.../metricas/cartas.md`.
Solo lee: no toca la cola. Las tareas de Claude de la mañana leen esos archivos para mejorar los videos.
Vistas, alcance, guardados, compartidos y tiempo visto necesitan los permisos `read_insights` e
`instagram_manage_insights` en el token de Meta (ver `RENOVAR-META.md`). TikTok y YouTube aún no.
