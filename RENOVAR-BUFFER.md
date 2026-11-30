# Cómo renovar las llaves de Buffer

## Fechas
- Las llaves de café y cartas vencen el **30 de noviembre de 2027**.
- El programa abre la Issue "Aviso: renovar las llaves de Buffer" desde el **15 de noviembre de 2027**.
- Esas fechas están escritas en `comun.py`. La API de Buffer no informa cuándo vence una llave,
  así que **hay que cambiarlas a mano** en cada renovación.

## Qué pasa si vencen
Dejan de salir TikTok y YouTube, y cada video abre una Issue "Buffer falló...".
Facebook e Instagram siguen publicando normal.

## Pasos
Hay una cuenta de Buffer por marca. Haz los pasos 1 a 4 primero con una y luego con la otra.
Cierra sesión entre una y otra (o usa una ventana de incógnito) para **no cruzar las llaves**.

1. Entra a Buffer con la cuenta de la marca (café o cartas).
2. Abre https://publish.buffer.com/settings/api
3. Crea una llave nueva. Si Buffer pide vencimiento, elige el más lejano y anota la fecha.
   El plan Free permite solo 1 llave: si no te deja crear otra, borra la vieja primero
   (desde ese momento TikTok y YouTube fallan hasta que termines el paso 4).
4. Copia la llave y pégala en GitHub: repositorio > Settings > Secrets and variables > Actions:
   - cuenta de café  -> `BUFFER_KEY_CAFE`
   - cuenta de cartas -> `BUFFER_KEY_CARTAS`
5. Actualiza tu archivo Documentos\secretos-publicador.txt.
6. En GitHub, edita `comun.py` (botón del lápiz) y guarda con "Commit changes":
   - `BUFFER_VENCE = date(año, mes, día)`: el día en que vence la llave que venza primero.
   - `BUFFER_AVISAR_DESDE = date(año, mes, día)`: unos 15 días antes.
   Anota también las fechas nuevas arriba, en este archivo.
7. Actions > "Publicar Reels" > Run workflow > simulacro = 1. En el log, comprueba que:
   - las dos marcas digan "Llave de Buffer: OK";
   - debajo de `[cafe]` salgan **solo canales de café** y debajo de `[cartas]` **solo de cartas**.
8. Cierra la Issue "Aviso: renovar las llaves de Buffer". Hazlo **después** del paso 6;
   si no, se vuelve a abrir. Si la dejas abierta, el próximo año no se abre otra nueva.

## El mismo día
Renueva también el token de GitHub que usa cron-job.org ("Renovar el token" en `DISPARADOR.md`).

## Reglas
- Nunca pegar llaves en el chat ni dentro del proyecto.
- No hay que anotar IDs de canales: el programa los busca solo (tipo `tiktok` y `youtube`).
