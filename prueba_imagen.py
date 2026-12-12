"""Prueba una imagen suelta contra Meta SIN publicar nada visible.

Lee /<marca>/pruebas/imagen-prueba.jpg (o .png) y su .txt de Dropbox (el publicador nunca publica
desde 'pruebas'). No mueve ni borra nada de lo que dejaste allí.
  - Instagram: prepara la foto y NO la publica (Meta la descarta en 24 horas).
  - Facebook: sube la foto oculta, arma la publicación oculta y borra las dos.
"""
import os
import sys
from datetime import datetime

import carrusel
import imagen
import meta
from comun import MARCAS, ZONA_COLOMBIA, limpio, log
from dropbox_api import Dropbox
from publicar import comprobar_meta, leer_txt

NOMBRE = "imagen-prueba"


def _existe(token, objeto):
    try:
        meta._llamar("GET", objeto, token, params={"fields": "id"})
        return True
    except meta.ErrorMeta:
        return False


def main():
    clave = os.environ.get("MARCA", "cartas")
    cfg = MARCAS[clave]
    db = Dropbox()

    grupo = imagen.agrupar(db.listar(f"/{clave}/pruebas")).get(NOMBRE)
    if not grupo:
        log(f"No encuentro {NOMBRE} en /{clave}/pruebas.")
        return 1
    r = imagen.evaluar(db, grupo, datetime.now(ZONA_COLOMBIA), leer_txt)
    if r["estado"] == "incompleta":
        log(f"Falta {r['falta']}.")
        return 1
    if r["estado"] == "mal":
        log(f"Está mal: {r['motivo']}")
        return 1
    token = comprobar_meta(clave, cfg)
    if not token:
        log("Meta no está disponible.")
        return 1

    foto = r["imagen"]
    resultado = 0
    creados = []
    try:
        enlace = imagen.preparar_enlace(db, clave, foto)
        log(f"Imagen lista: {foto['name']}{' (pasada a JPG)' if carrusel.es_png(foto) else ''}.")

        try:
            contenedor = meta.ig_crear_imagen(cfg, token, enlace, r["copy"])
            meta.ig_esperar(token, contenedor, "la imagen")
            log("Instagram: OK. Aceptó la imagen (sin publicarla).")
        except Exception as e:
            log(f"Instagram: PROBLEMA. {limpio(e)}")
            resultado = 1

        try:
            creados.append(meta.fb_subir_foto(cfg, token, enlace))
            log("Facebook: recibió la foto (oculta).")
            publicacion = meta.fb_publicar_fotos(cfg, token, creados[:1], r["copy"], visible=False)
            creados.insert(0, publicacion)
            visible = meta._llamar("GET", publicacion, token, params={"fields": "is_published"}).get("is_published")
            log(f"Facebook: OK. Armó la publicación con una sola foto. ¿Visible?: {'SÍ' if visible else 'no'}.")
            if visible:
                resultado = 1
        except Exception as e:
            log(f"Facebook: PROBLEMA. {limpio(e)}")
            resultado = 1
    finally:
        # La publicación va primero: al borrarla, Facebook puede llevarse también la foto.
        for objeto in creados:
            if _existe(token, objeto):
                carrusel.borrar_de_facebook(token, [objeto])
        quedan = sum(_existe(token, objeto) for objeto in creados)
        log(f"Facebook: se crearon {len(creados)} elementos ocultos; quedan sin borrar: {quedan}.")
        if quedan:
            resultado = 1
        imagen._recoger_jpg(db, clave, foto)

    log("RESULTADO: " + ("todo bien" if resultado == 0 else "hubo problemas"))
    return resultado


if __name__ == "__main__":
    sys.exit(main())
