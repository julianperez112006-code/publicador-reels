# Videos automáticos (guiones → video con voz → cola)

`crear_videos.py` (Actions > "Crear videos") convierte guiones en videos verticales estilo TikTok:
voz (edge-tts, Jorge de México por defecto), subtítulos palabra por palabra, zooms, sacudidas, efectos de
sonido y música. Los deja en la cola y el publicador los saca a su hora, como siempre.

## Cómo se usa
1. Pon un guion `.json` en Dropbox: `Aplicaciones/publicador-reels-julian/<marca>/guiones/`
   (`cafe` o `cartas`). El nombre del archivo será el nombre del video (sin tildes ni espacios).
2. El workflow corre solo a las **6:17 a.m.** y a las **12:17 p.m.** (o a mano: Actions > Crear videos > Run workflow).
3. Queda en `<marca>/cola/` el `.mp4` + su `.txt`. El guion pasa a `guiones/hechos/`.
   Si está mal escrito pasa a `guiones/revisar/` y te llega una Issue.
4. Cada video queda anotado en `metricas/creados-<marca>.md` (plantillas usadas y gancho) para
   compararlo con `metricas/<marca>.md` y mejorar los siguientes.

Si la voz no responde, el video sale igual con subtítulos y música, y llega una Issue "Video sin voz".

## Formato del guion
```json
{
  "fecha": "2026-12-08 15:00",
  "copy": "Primera frase = título de YouTube.\n\nResto del copy con #hashtags",
  "destacar": ["QR", "WHATSAPP"],
  "voz_tts": "es-CO-GonzaloNeural",
  "velocidad": "+8%",
  "escenas": [ { "tipo": "gancho", "voz": "Lo que dice la voz en esta escena", "...": "..." } ]
}
```
- `fecha`: hora de Colombia, mejor **en punto**. Misma regla que los `.txt` (LEEME.md).
- `destacar` (opcional): palabras que salen en amarillo en los subtítulos.
- `voz_tts` (opcional): si no se pone, se alternan `es-MX-JorgeNeural` y `es-MX-DaliaNeural` (un video cada una, por marca)
  y queda anotada en la columna Voz de `metricas/creados-<marca>.md` para ver cuál funciona mejor.
- `voz_clonada` (opcional): `true` usa la voz clonada de Julian (los subtítulos quedan aproximados).
- `transicion` (opcional): cómo se pasa de una escena a otra: `fundido`, `zoom` (acercamiento con desenfoque
  tipo CapCut) o `deslizar`. Si no se pone, se va rotando sola y queda anotada en `metricas/creados-<marca>.md`.
  La tarea de la mañana compara con las métricas y, cuando una funcione claramente mejor, la pone en todos.
- `velocidad` (opcional): `+0%` normal, `+8%` (por defecto) un poco más rápido.
- Cada escena dura lo que dura su `voz` (mínimo 1,8 s; cámbialo con `"min": 3`). Máximo total: 90 s.
  Lo ideal: **20 a 35 segundos** y la primera escena con el gancho más fuerte.

## Fotos de fondo con IA (gratis con Cloudflare)
Cualquier escena puede llevar `"fotos": ["descripción en inglés", ...]`. El sistema las crea con
FLUX.2 klein en Cloudflare, con FLUX.1 Schnell de respaldo (gratis hasta ~90 imágenes al día) y cambia de toma cada ~1,4 s con
zoom y paneo (de cada foto saca una toma abierta y un primer plano).
- `personajes` (en el guion): `{"cliente": "a Colombian man ... green t-shirt"}` y en las fotos se usa `{cliente}`,
  para que el personaje se parezca en todas. Describirlo siempre igual y con detalle.
- `visual` (en el guion): `"real"` (por defecto, foto realista tipo cine) o `"3d"` (muñecos tipo caricatura).
- `estilo` (opcional, en el guion): se suma al estilo de la marca.
- Las descripciones van **en inglés** y **sin textos** dentro de la imagen (los textos los pone el video).
- Una foto por cada 1,5 a 3 segundos de voz. Máximo 45 fotos por guion.
- Si Cloudflare se queda sin cupo, sigue con ModelScope (`MODELSCOPE_TOKEN`), luego Pexels (`PEXELS_API_KEY`)
  y luego Pixabay (`PIXABAY_API_KEY`): fotos reales buscadas con las palabras antes de la primera coma de la
  descripción. Las que no tengan llave se saltan. Las fotos no se guardan en ningún lado.
- Si todo falla, el video sale igual con fondo de color y llega una Issue.
- Secretos en GitHub: `CLOUDFLARE_ACCOUNT_ID` y `CLOUDFLARE_API_TOKEN` (+ los de respaldo de arriba).

### Personajes fijos con fichas (lo aprobado por Julian el 10 dic 2026)
Con `"fichas": true` el sistema primero hace un retrato ("ficha") de cada personaje que sale en las fotos
y una foto del lugar vacío, y luego pide cada foto pasando esas fichas como referencia: las mismas caras,
la misma ropa y el mismo lugar en todo el video (videos/fichas.py).
- `visual`: `"real"` (foto de cine) o `"dibujo"` (ilustración). Los dos están aprobados: alternarlos.
- `lugar` (opcional): descripción en inglés del sitio donde pasa la historia (si no, uno por marca).
- Máximo 3 personajes por foto. Cada video gasta ~(personajes + 1 + fotos) imágenes del cupo diario:
  usar 3 personajes y 8 a 10 fotos por video.
- Café: los cafeteros se ven de estrato 3-4 (ropa planchada, casa bonita, camioneta), nunca pobres.
- Las tomas sin personajes también salen con IA; solo si se acaba el cupo pasan al banco de fotos.

## El gancho (lo más importante)
Los primeros 2 segundos deciden si la gente se queda. La primera escena debe usar una de estas fórmulas:
- **Historia con consecuencia:** "Este cliente esperó 30 minutos... y lo que hizo después le costó caro al restaurante."
- **Error que duele:** "Si su carta todavía es un PDF, está perdiendo clientes y no lo sabe."
- **Número + promesa:** "3 errores que hacen que los clientes no vuelvan a su restaurante."
- **POV / identificación:** "POV: es dueño de restaurante y un cliente le pregunta ¿y eso qué trae?"
- **Pregunta incómoda:** "¿Cuánto le dejó la cosecha... de verdad?"
- **Contraste:** "Mismo restaurante, mismo menú. Uno vende el doble. La diferencia: esto."
Reglas: abrir con la tensión (nunca con "hola" ni con el nombre de la marca), dejar algo sin resolver para
que esperen el final, y que la primera foto muestre el problema (cara de rabia, mesa vacía, reloj).

## Plantillas (`tipo`)
| tipo | Para qué | Campos |
|---|---|---|
| `escena` | Historias con fotos de fondo | `fotos`, `arriba`, `centro`, `marcador` {`texto`, `desde`, `hasta`} |
| `gancho` | Abrir con algo grande | `arriba`, `grande`, `abajo` |
| `numero` | "3 errores…" | `numero`, `palabra`, `abajo` |
| `burbuja` | Lo que dice alguien | `quien`, `texto`, `nota` |
| `lista` | Gastos, problemas, ventajas | `titulo`, `items` [[nombre, valor]], `total`, `color` (`rojo`/`verde`) |
| `punto` | Punto numerado con dibujo | `n`, `de`, `titulo`, `equis` (true/false), `dibujo`: `pdf`, `lapicero` (`plato`, `antes`, `despues`), `sinfoto` (`platos`), `papelitos`, `reloj` (`hasta`: "30:05") |
| `telefono` | La app o la carta en el celular | `titulo`, `filas` [[nombre, valor]], `circulos` (true/false: dibujito de plato al lado), `boton`, `total` {`etiqueta`, `valor` número} |
| `precio` | Cambiar un precio en segundos | `titulo`, `plato`, `antes`, `despues` |
| `chulos` | Lista de ventajas con ✓ | `titulo`, `items` |
| `texto` | Frases sueltas grandes | `lineas` (una con `*` al inicio sale en color) |
| `cta` | Cierre | `grande`, `medio`, `boton`, `abajo`, `marca`, `qr` (true/false) |

Valores que empiezan con `-` salen en rojo y con `+` en verde. Ejemplos completos: `videos/ejemplos/`.

## Para la tarea de Claude de la mañana
Cada mañana: lee `metricas/<marca>.md`, `metricas/creados-<marca>.md` y `metricas/competencia-<marca>.md`
(lo que mejor le funciona a la competencia; las cuentas se eligen en `competencia.txt`), mira qué ganchos y
plantillas tuvieron más vistas, compartidos y guardados, y escribe los guiones del día en
`<marca>/guiones/` con este formato. Repite lo que funcionó, cambia lo que no, y no uses el mismo
gancho dos veces seguidas.

## Probar en el computador
```
pip install pillow numpy edge-tts
python videos/armar.py videos/ejemplos/cartas-espera.json cartas prueba.mp4
```
Necesita ffmpeg instalado.
