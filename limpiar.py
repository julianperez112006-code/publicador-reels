"""Limpieza de respaldo (4:00 a.m. Colombia): vacía SOLO las carpetas 'publicados'.
Nunca toca 'cola' ni 'revisar' (Dropbox.borrar() lo bloquea por si algo se equivocara)."""
import sys
import time

from comun import MARCAS, RETENCION_BUFFER, ErrorRed, abrir_issue, log
from dropbox_api import Dropbox, ErrorDropbox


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
        en_buffer = {ruta for ruta, d in db.leer_estado()["buffer"].items()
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
            if len(borrables) < len(archivos):
                log(f"[{clave}] {len(archivos) - len(borrables)} video(s) se conservan: Buffer no ha confirmado.")
        except Exception as e:
            log(f"[{clave}] No se pudo limpiar {carpeta}: {e}")


if __name__ == "__main__":
    main()
    sys.exit(0)
