"""Limpieza de respaldo (4:00 a.m. Colombia): vacía SOLO las carpetas 'publicados' de Dropbox
y las copias de video en R2.
Nunca toca 'cola' ni 'revisar' (Dropbox.borrar() lo bloquea por si algo se equivocara)."""
import sys
import time

import r2
from comun import MARCAS, RETENCION_BUFFER, ErrorRed, abrir_issue, limpio, log
from dropbox_api import Dropbox, ErrorDropbox


def limpiar_r2(en_uso):
    """Borra las copias de R2, salvo las que Buffer todavía no confirmó."""
    try:
        almacen = r2.R2()
        for clave in MARCAS:
            objetos = almacen.listar(f"{clave}/")
            borrables = [o for o in objetos if o not in en_uso]
            for o in borrables:
                almacen.borrar(o)
            log(f"[{clave}] Limpieza: {len(borrables)} copia(s) borradas de R2.")
            if len(borrables) < len(objetos):
                log(f"[{clave}] {len(objetos) - len(borrables)} copia(s) se conservan en R2: "
                    "Buffer no ha confirmado.")
    except Exception as e:
        log(f"No se pudo limpiar R2: {limpio(e)}")
        abrir_issue("No se pudo limpiar R2",
                    f"{limpio(e)}\n\nNo es urgente: la regla del bucket borra las copias a los 3 días. "
                    "Revisa los secretos R2_* si se repite.")


def main():
    try:
        db = Dropbox()
    except ErrorRed as e:
        log(f"Sin conexión con Dropbox: {e}")
        return
    except ErrorDropbox as e:
        abrir_issue("Dropbox no dio acceso al publicador", f"{e}\n\nRevisa los secretos DROPBOX_* en GitHub.")
        return

    # Videos que Buffer todavía puede estar descargando: se borran en una limpieza posterior.
    try:
        en_buffer = {ruta: d for ruta, d in db.leer_estado()["buffer"].items()
                     if time.time() - d["creado"] < RETENCION_BUFFER}
    except Exception as e:
        log(f"No pude leer la memoria del programa; hoy no se borra nada: {e}")
        return

    for clave in MARCAS:
        carpeta = f"/{clave}/publicados"
        try:
            archivos = db.listar(carpeta)
            borrables = [e for e in archivos if e["path_lower"] not in en_buffer]
            for e in borrables:
                db.borrar(e["path_lower"])
            log(f"[{clave}] Limpieza: {len(borrables)} archivo(s) borrados de {carpeta}.")
            carruseles = db.listar(carpeta, "folder")
            for e in carruseles:
                db.borrar(e["path_lower"])
            if carruseles:
                log(f"[{clave}] Limpieza: {len(carruseles)} carrusel(es) borrados de {carpeta}.")
            if len(borrables) < len(archivos):
                log(f"[{clave}] {len(archivos) - len(borrables)} video(s) se conservan: Buffer no ha confirmado.")
        except Exception as e:
            log(f"[{clave}] No se pudo limpiar {carpeta}: {e}")

    limpiar_r2({d.get("r2") for d in en_buffer.values()})


if __name__ == "__main__":
    main()
    sys.exit(0)
