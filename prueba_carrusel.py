"""Prueba un carrusel programado contra Meta SIN publicar nada visible.

Lee /<marca>/pruebas/carrusel-prueba/ de Dropbox (el publicador nunca publica desde 'pruebas').
No mueve ni borra nada de Dropbox. Si falta una lámina, dice que espera. Si aún no es la hora,
espera hasta 10 minutos. Llegada la hora:
  - Instagram: crea las láminas y el carrusel, y NO los publica (Meta los descarta en 24 horas).
  - Facebook: crea la publicación OCULTA con las fotos y la borra enseguida.
"""
import os
import sys
import time
from datetime import datetime

import carrusel
import meta
from comun import MARCAS, ZONA_COLOMBIA, limpio, log
from dropbox_api import Dropbox
from publicar import comprobar_meta, leer_txt

ESPERA_MAXIMA = 10 * 60  # segundos


def main():
    clave = os.environ.get("MARCA", "cartas")
    cfg = MARCAS[clave]
    ruta = f"/{clave}/pruebas/carrusel-prueba"
    db = Dropbox()
    inicio = time.time()

    while True:
        ahora = datetime.now(ZONA_COLOMBIA)
        r = carrusel.evaluar(db, ruta, ahora, leer_txt)
        if r["estado"] in ("sin_texto", "sin_fecha"):
            log("Falta texto.txt, o caption.txt con su línea FECHA: se espera.")
            return 0
        if r["estado"] == "subiendo":
            log("La carpeta acaba de cambiar: vuelve a probar en unos minutos.")
            return 0
        if r["estado"] == "mal":
            log(f"La carpeta está mal: {r['motivo']}")
            return 1
        if r["estado"] == "incompleto":
            log(f"{ahora:%H:%M:%S} Hay {r['total'] - len(r['faltan'])} de {r['total']} láminas "
                f"(faltan {r['faltan']}): se espera, no se prepara nada.")
            return 0
        if r["estado"] == "listo":
            break
        falta = (r["fecha"] - ahora).total_seconds()
        log(f"{ahora:%H:%M:%S} Programado para {r['fecha']:%H:%M}: todavía no.")
        if time.time() - inicio + falta > ESPERA_MAXIMA:
            log("Falta demasiado para esperar en esta prueba.")
            return 0
        time.sleep(falta + 2)

    log(f"{ahora:%H:%M:%S} Llegó la hora ({r['fecha']:%H:%M}). Están las {r['total']} láminas.")
    token = comprobar_meta(clave, cfg)
    if not token:
        log("Meta no está disponible.")
        return 1

    enlaces = carrusel.preparar_enlaces(db, ruta, r["laminas"])
    resultado = 0

    try:
        carrusel.preparar_instagram(cfg, token, enlaces, r["copy"])
        log(f"Instagram: OK. Aceptó las {len(enlaces)} láminas y armó el carrusel (sin publicarlo).")
    except Exception as e:
        log(f"Instagram: PROBLEMA. {limpio(e)}")
        resultado = 1

    creados = []
    try:
        carrusel.subir_fotos_facebook(cfg, token, enlaces, creados)
        log(f"Facebook: recibió las {len(creados)} fotos (ocultas).")
        publicacion = meta.fb_publicar_fotos(cfg, token, creados, r["copy"], visible=False)
        creados.insert(0, publicacion)
        log("Facebook: OK. Armó la publicación con todas las fotos (oculta).")
    except Exception as e:
        log(f"Facebook: PROBLEMA. {limpio(e)}")
        resultado = 1
    finally:
        carrusel.borrar_de_facebook(token, creados)
        log(f"Facebook: borrado lo oculto ({len(creados)} elementos).")

    return resultado


if __name__ == "__main__":
    sys.exit(main())
