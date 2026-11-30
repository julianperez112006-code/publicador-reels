# Publicador de Reels (Facebook + Instagram)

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

**Pon siempre la hora EN PUNTO** (14:00, 15:00, ...). El programa revisa una vez por hora, en el minuto 7,
así que un video de las 14:00 sale hacia las 14:07 (GitHub puede tardar unos minutos más).
Si pones una hora con minutos, por ejemplo 14:30, el video sale en la siguiente revisión: a las 15:07.
El copy puede tener hasta 2.200 caracteres (límite de Instagram).

## Qué pasa después
- Salió en Facebook e Instagram: el video y el .txt se borran de Dropbox.
- Salió en una sola red, o no se sabe: pasan a `revisar` y GitHub te avisa por correo (Issue).
- No salió en ninguna: se reintenta en la siguiente revisión; tras 3 fallos pasa a `revisar`.
- `.txt` mal escrito: pasa a `revisar` con el motivo en la Issue.
- A las 4:00 a.m. se vacía `publicados` (solo `publicados`) como respaldo.
- Si falta el .mp4 o el .txt, el programa espera.

## Secretos que debe tener GitHub (Settings > Secrets and variables > Actions)
DROPBOX_APP_KEY, DROPBOX_APP_SECRET, DROPBOX_REFRESH_TOKEN,
META_TOKEN_CAFE, META_TOKEN_CARTAS, META_APP_SECRET

## Probar sin publicar
Actions > "Publicar Reels" > Run workflow > simulacro = 1. Solo revisa llaves y cola.
