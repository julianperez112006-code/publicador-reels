# Videos automáticos (guiones → video con voz → cola)

`crear_videos.py` (Actions > "Crear videos") convierte guiones en videos verticales estilo TikTok:
voz (edge-tts, voces de Colombia), subtítulos palabra por palabra, zooms, sacudidas, efectos de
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
- `voz_tts` (opcional): por defecto cartas = `es-CO-GonzaloNeural` (hombre), café = `es-CO-SalomeNeural` (mujer).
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
- **Muchas imágenes (sobre todo en Café):** casi todas las escenas deben ser `escena` con 2 o 3 fotos, como en
  Cartas. Las plantillas (`burbuja`, `lista`, `texto`, `chulos`…) también aceptan `fotos` y las ponen de fondo.
  Si una escena no trae fotos, el sistema le pone de fondo la foto de la escena vecina, desenfocada.
- Si Cloudflare falla o se acaba el cupo, el video sale igual con fondo de color y llega una Issue.
- Secretos en GitHub: `CLOUDFLARE_ACCOUNT_ID` y `CLOUDFLARE_API_TOKEN`.

## El gancho (lo más importante)
Los primeros 2 segundos deciden si la gente se queda. La primera escena debe usar una de estas fórmulas:
- **Historia con consecuencia:** "Este cliente esperó 30 minutos... y lo que hizo después le costó caro al restaurante."
- **Error que duele:** "Si su carta todavía es un PDF, está perdiendo clientes y no lo sabe."
- **Número + promesa:** "3 errores que hacen que los clientes no vuelvan a su restaurante."
- **POV / identificación:** "POV: es dueño de restaurante y un cliente le pregunta ¿y eso qué trae?"
- **Pregunta incómoda:** "¿Cuánto le dejó la cosecha... de verdad?"
- **Contraste:** "Mismo restaurante, mismo menú. Uno vende el doble. La diferencia: esto."
Reglas: abrir con la tensión (nunca con "hola" ni con el nombre de la marca), dejar algo sin resolver para
que esperen el final, y que la primera foto muestre el problema (cara de rabia, mesa vacía).

## Plantillas (`tipo`)
| tipo | Para qué | Campos |
|---|---|---|
| `escena` | Historias con fotos de fondo | `fotos`, `arriba`, `centro`, `etiqueta`, `estilo_etiqueta`, `marcador` {`texto`, `desde`, `hasta`} |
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

Valores que empiezan con `-` salen en rojo y con `+` en verde. Ejemplos completos: `videos/ejemplos/`
(son solo para ver el formato: **no copie su estructura ni sus stickers**; cada guion debe armarse según su historia).

### Etiquetas y cronómetro (solo si tienen que ver con la historia)
- `etiqueta` (en `escena`): una palabra clave como sticker arriba, por ejemplo `"PARTE 2"`, `"40 CARTAS"`, `"3D"`.
  Sale con uno de 4 estilos (`sello`, `cinta`, `globo`, `neon`) que cambia según el texto; se puede forzar con
  `estilo_etiqueta`. Úsela solo cuando aporte algo; la mayoría de escenas van sin etiqueta.
- `marcador` = **cronómetro**. Solo para historias de **esperar o de tiempo** ("llevo media hora", "30 minutos"),
  con tiempos `"mm:ss"`: `{"texto": "ESPERANDO", "desde": "00:00", "hasta": "30:05"}`. Si el marcador no habla de
  tiempo, el sistema no muestra el reloj y lo pone como etiqueta.

## Animaciones y efectos (cambian solos en cada video)
El sistema elige para cada escena el movimiento de cámara, la transición, cómo entran los textos, el color de
las fotos, las partículas y el fondo, según el **ánimo** de la escena, y no repite el mismo efecto dos escenas
seguidas. Los subtítulos y la música también cambian de un video a otro. El ánimo se adivina por la voz y el tipo
de escena, pero conviene ponerlo:
- `animo` (opcional, en cada escena): `tension` (problema, espera, rabia), `triste` (se fue, solo, perdió),
  `alegre` (celebra, sonríe), `solucion` (la app, la carta digital, el QR), `comico` (situación chistosa),
  `dato` (cifras, cuentas), `calma`.

| Ánimo | Se ve así |
|---|---|
| `tension` | acercamientos rápidos, cámara en mano, transición glitch o barrido, color frío, textos que se estiran o tiemblan |
| `triste` | la cámara se aleja, fundido a negro, color gris, lluvia suave, textos tipo máquina de escribir |
| `alegre` | cámara que sube o gira, transición en círculo, color cálido, confeti o brillos, textos que caen |
| `solucion` | acercamiento, transición en círculo o zoom, imagen brillante, brillos, textos que entran deslizando |
| `comico` | empujones de cámara, giros, barridos, colores vivos, textos que caen o tiemblan |
| `dato` | paneos, cortina de color, textos que se escriben letra por letra |

Para forzar algo en una escena (casi nunca hace falta): `movimiento` (`acercar`, `alejar`, `paneo_izq`,
`paneo_der`, `subir`, `bajar`, `empuje`, `mano`, `diagonal`, `giro`), `transicion` (`destello`, `barrido`,
`barrido_vertical`, `zoom`, `glitch`, `negro`, `cortina`, `circulo`, `deslizar`, `desenfoque`), `texto_entra`
(`pop`, `caer`, `deslizar`, `maquina`, `estirar`, `sacudir`), `particulas` (`nada`, `polvo`, `chispas`,
`confeti`, `bokeh`, `lluvia`). En el guion: `subtitulos` (`pop`, `caja`, `rebote`, `subrayado`).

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
