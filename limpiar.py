"""Limpieza de respaldo (4:00 a.m. Colombia): vacía SOLO las carpetas 'publicados'.
Nunca toca 'cola' ni 'revisar' (Dropbox.borrar() lo bloquea por si algo se equivocara)."""
import sys

from comun import MARCAS, ErrorRed, abrir_issue, log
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

    for clave in MARCAS:
        carpeta = f"/{clave}/publicados"
        try:
            archivos = db.listar(carpeta)
            for e in archivos:
                db.borrar(e["path_lower"])
            log(f"[{clave}] Limpieza: {len(archivos)} archivo(s) borrados de {carpeta}.")
        except Exception as e:
            log(f"[{clave}] No se pudo limpiar {carpeta}: {e}")


if __name__ == "__main__":
    main()
    sys.exit(0)
