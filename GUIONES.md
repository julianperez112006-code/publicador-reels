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

## Plantillas (`tipo`)
| tipo | Para qué | Campos |
|---|---|---|
| `gancho` | Abrir con algo grande | `arriba`, `grande`, `abajo` |
| `numero` | "3 errores…" | `numero`, `palabra`, `abajo` |
| `burbuja` | Lo que dice alguien | `quien`, `texto`, `nota` |
| `lista` | Gastos, problemas, ventajas | `titulo`, `items` [[nombre, valor]], `total`, `color` (`rojo`/`verde`) |
| `punto` | Punto numerado con dibujo | `n`, `de`, `titulo`, `equis` (true/false), `dibujo`: `pdf`, `lapicero` (`plato`, `antes`, `despues`), `sinfoto` (`platos`), `papelitos`, `reloj` (`hasta`: "30:05") |
| `telefono` | La app o la carta en el celular | `titulo`, `filas` [[nombre, valor]], `fotos` (true/false), `boton`, `total` {`etiqueta`, `valor` número} |
| `precio` | Cambiar un precio en segundos | `titulo`, `plato`, `antes`, `despues` |
| `chulos` | Lista de ventajas con ✓ | `titulo`, `items` |
| `texto` | Frases sueltas grandes | `lineas` (una con `*` al inicio sale en color) |
| `cta` | Cierre | `grande`, `medio`, `boton`, `abajo`, `marca`, `qr` (true/false) |

Valores que empiezan con `-` salen en rojo y con `+` en verde. Ejemplos completos: `videos/ejemplos/`.

## Para la tarea de Claude de la mañana
Cada mañana: lee `metricas/<marca>.md` y `metricas/creados-<marca>.md`, mira qué ganchos y
plantillas tuvieron más vistas, compartidos y guardados, y escribe los guiones del día en
`<marca>/guiones/` con este formato. Repite lo que funcionó, cambia lo que no, y no uses el mismo
gancho dos veces seguidas.

## Probar en el computador
```
pip install pillow numpy edge-tts
python videos/armar.py videos/ejemplos/cartas-espera.json cartas prueba.mp4
```
Necesita ffmpeg instalado.
