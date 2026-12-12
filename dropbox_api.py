"""Dropbox (carpeta de aplicación: las rutas empiezan en /cafe/... y /cartas/...)."""
import json
import os
import re

from comun import ErrorApi, como_json, http, limpio

# Lo ÚNICO que el programa puede borrar. Nunca "cola", nunca "revisar".
CARPETAS_BORRABLES = ("/cafe/publicados/", "/cartas/publicados/")
RUTA_ESTADO = "/estado.json"
CARPETA_CANDADOS = "/candados/"


def ruta_candado(clave, video):
    """Un candado por video. Usa el id de Dropbox, que no cambia al moverlo o renombrarlo."""
    identificador = re.sub(r"[^A-Za-z0-9_-]", "_", video["id"].partition(":")[2] or video["id"])
    return f"{CARPETA_CANDADOS}{clave}-{identificador}.json"


class ErrorDropbox(ErrorApi):
    pass


class Dropbox:
    def __init__(self):
        self._token = self._renovar_token()

    def _renovar_token(self):
        estado, _, c = http("POST", "https://api.dropboxapi.com/oauth2/token", form={
            "grant_type": "refresh_token",
            "refresh_token": os.environ["DROPBOX_REFRESH_TOKEN"],
            "client_id": os.environ["DROPBOX_APP_KEY"],
            "client_secret": os.environ["DROPBOX_APP_SECRET"],
        })
        datos = como_json(c)
        if estado != 200 or "access_token" not in datos:
            raise ErrorDropbox(limpio(f"Dropbox no dio acceso (HTTP {estado}): "
                                      f"{datos.get('error_description') or datos.get('error') or datos}"))
        return datos["access_token"]

    def _cab(self):
        return {"Authorization": f"Bearer {self._token}"}

    def _rpc(self, ruta, cuerpo):
        estado, _, c = http("POST", f"https://api.dropboxapi.com/2/{ruta}", self._cab(), json_body=cuerpo)
        datos = como_json(c)
        if estado != 200:
            raise ErrorDropbox(limpio(f"Dropbox {ruta}: {datos.get('error_summary') or datos}"))
        return datos

    def listar(self, carpeta, tipo="file"):
        """Solo archivos de la carpeta (o solo subcarpetas, con tipo="folder")."""
        r = self._rpc("files/list_folder", {"path": carpeta})
        entradas = list(r["entries"])
        while r.get("has_more"):
            r = self._rpc("files/list_folder/continue", {"cursor": r["cursor"]})
            entradas += r["entries"]
        return [e for e in entradas if e.get(".tag") == tipo]

    def descargar(self, ruta):
        estado, _, c = http("POST", "https://content.dropboxapi.com/2/files/download",
                            {**self._cab(), "Dropbox-API-Arg": json.dumps({"path": ruta})})
        if estado != 200:
            raise ErrorDropbox(limpio(f"Dropbox descargar {ruta}: {como_json(c).get('error_summary') or estado}"))
        return c

    def enlace_temporal(self, ruta):
        return self._rpc("files/get_temporary_link", {"path": ruta})["link"]

    def mover(self, desde, hasta):
        r = self._rpc("files/move_v2", {"from_path": desde, "to_path": hasta, "autorename": True})
        return r["metadata"]["path_lower"]

    def borrar(self, ruta):
        if ".." in ruta or not ruta.lower().startswith(CARPETAS_BORRABLES):
            raise ErrorDropbox(f"Borrado bloqueado: {ruta} no está dentro de una carpeta 'publicados'.")
        self._rpc("files/delete_v2", {"path": ruta})

    # --- carruseles: láminas PNG pasadas a JPG, en <carpeta>/_jpg/ ---
    def _carpeta_jpg(self, carpeta):
        if ".." in carpeta or not re.fullmatch(r"/(cafe|cartas)/(cola|pruebas)/[^/]+", carpeta):
            raise ErrorDropbox(f"Ruta de carrusel no válida: {carpeta}")
        return f"{carpeta}/_jpg"

    def subir_convertida(self, carpeta, numero, datos):
        """Sube (o reemplaza) <carpeta>/_jpg/NN.jpg y devuelve su ruta."""
        ruta = f"{self._carpeta_jpg(carpeta)}/{int(numero):02d}.jpg"
        resp, _, c = http("POST", "https://content.dropboxapi.com/2/files/upload", {
            **self._cab(),
            "Dropbox-API-Arg": json.dumps({"path": ruta, "mode": "overwrite", "mute": True}),
            "Content-Type": "application/octet-stream",
        }, raw=datos, timeout=300)
        if resp != 200:
            raise ErrorDropbox(limpio(f"Dropbox no subió {ruta}: {como_json(c).get('error_summary') or resp}"))
        return ruta

    def borrar_convertidas(self, carpeta):
        """Borra SOLO la subcarpeta _jpg de un carrusel."""
        try:
            self._rpc("files/delete_v2", {"path": self._carpeta_jpg(carpeta)})
        except ErrorDropbox as e:
            if "not_found" not in str(e):
                raise

    # --- imágenes sueltas: PNG pasado a JPG, en /<marca>/imagenes/_jpg/ ---
    def _jpg_de_imagenes(self, clave):
        if clave not in ("cafe", "cartas"):
            raise ErrorDropbox(f"Marca no válida: {clave}")
        return f"/{clave}/imagenes/_jpg"

    def subir_jpg_imagen(self, clave, datos):
        """Sube (o reemplaza) /<marca>/imagenes/_jpg/convertida.jpg y devuelve su ruta."""
        ruta = f"{self._jpg_de_imagenes(clave)}/convertida.jpg"
        resp, _, c = http("POST", "https://content.dropboxapi.com/2/files/upload", {
            **self._cab(),
            "Dropbox-API-Arg": json.dumps({"path": ruta, "mode": "overwrite", "mute": True}),
            "Content-Type": "application/octet-stream",
        }, raw=datos, timeout=300)
        if resp != 200:
            raise ErrorDropbox(limpio(f"Dropbox no subió {ruta}: {como_json(c).get('error_summary') or resp}"))
        return ruta

    def borrar_jpg_imagenes(self, clave):
        """Borra SOLO la subcarpeta _jpg de las imágenes sueltas."""
        try:
            self._rpc("files/delete_v2", {"path": self._jpg_de_imagenes(clave)})
        except ErrorDropbox as e:
            if "not_found" not in str(e):
                raise

    # --- candados: impiden que dos ejecuciones publiquen el mismo video ---
    def tomar_candado(self, ruta, contenido):
        """Crea el archivo SOLO si no existe. Dropbox garantiza que solo una ejecución lo logra."""
        estado, _, c = http("POST", "https://content.dropboxapi.com/2/files/upload", {
            **self._cab(),
            "Dropbox-API-Arg": json.dumps({"path": ruta, "mode": "add", "autorename": False,
                                           "strict_conflict": True, "mute": True}),
            "Content-Type": "application/octet-stream",
        }, raw=json.dumps(contenido).encode("utf-8"))
        if estado == 200:
            return True
        resumen = str(como_json(c).get("error_summary") or estado)
        if "path/conflict" in resumen:
            return False
        raise ErrorDropbox(limpio(f"Dropbox no creó el candado: {resumen}"))

    def soltar_candado(self, ruta):
        if ".." in ruta or not ruta.startswith(CARPETA_CANDADOS):
            raise ErrorDropbox(f"Borrado bloqueado: {ruta} no es un candado.")
        try:
            self._rpc("files/delete_v2", {"path": ruta})
        except ErrorDropbox as e:
            if "not_found" not in str(e):
                raise

    def sigue_en(self, ruta, id_archivo):
        """¿El mismo archivo sigue en esa ruta? (consulta fresca, no la lista del inicio)"""
        try:
            return self._rpc("files/get_metadata", {"path": ruta}).get("id") == id_archivo
        except ErrorDropbox as e:
            if "not_found" in str(e):
                return False
            raise

    def guardar_metricas(self, nombre, texto):
        """Escribe (reemplaza) un archivo SOLO dentro de /metricas/."""
        ruta = f"/metricas/{nombre}"
        if ".." in nombre or "/" in nombre:
            raise ErrorDropbox(f"Nombre de métricas inválido: {nombre}")
        resp, _, c = http("POST", "https://content.dropboxapi.com/2/files/upload", {
            **self._cab(),
            "Dropbox-API-Arg": json.dumps({"path": ruta, "mode": "overwrite", "mute": True}),
            "Content-Type": "application/octet-stream",
        }, raw=texto.encode("utf-8"))
        if resp != 200:
            raise ErrorDropbox(limpio(f"Dropbox no guardó {ruta}: {como_json(c).get('error_summary') or resp}"))

    # --- videos creados por crear_videos.py ---
    def subir_a_cola(self, clave, nombre, datos, renombrar=True, carpeta="cola"):
        """Sube un archivo SOLO a /<marca>/cola/ (o /<marca>/pruebas/). Nunca reemplaza: si el
        nombre existe, Dropbox le pone (1), (2)... Devuelve el nombre final."""
        if clave not in ("cafe", "cartas") or carpeta not in ("cola", "pruebas") or "/" in nombre or ".." in nombre:
            raise ErrorDropbox(f"Subida bloqueada: {clave}/{carpeta}/{nombre}")
        ruta = f"/{clave}/{carpeta}/{nombre}"
        resp, _, c = http("POST", "https://content.dropboxapi.com/2/files/upload", {
            **self._cab(),
            "Dropbox-API-Arg": json.dumps({"path": ruta, "mode": "add", "autorename": renombrar,
                                           "strict_conflict": not renombrar, "mute": True}),
            "Content-Type": "application/octet-stream",
        }, raw=datos, timeout=300)
        if resp != 200:
            raise ErrorDropbox(limpio(f"Dropbox no subió {ruta}: {como_json(c).get('error_summary') or resp}"))
        return como_json(c)["name"]

    def leer_metricas(self, nombre):
        """Lee /metricas/<nombre>; '' si no existe."""
        try:
            return self.descargar(f"/metricas/{nombre}").decode("utf-8")
        except ErrorDropbox as e:
            if "not_found" in str(e):
                return ""
            raise

    # --- memoria del programa (intentos fallidos, movimientos y envíos de Buffer pendientes) ---
    def leer_estado(self):
        try:
            datos = json.loads(self.descargar(RUTA_ESTADO).decode("utf-8"))
        except ErrorDropbox as e:
            if "not_found" not in str(e):
                raise
            datos = {}
        datos.setdefault("intentos", {})
        datos.setdefault("pendientes", {})
        datos.setdefault("buffer", {})
        return datos

    def guardar_estado(self, estado):
        cuerpo = json.dumps(estado, ensure_ascii=True, indent=1).encode("utf-8")
        resp, _, c = http("POST", "https://content.dropboxapi.com/2/files/upload", {
            **self._cab(),
            "Dropbox-API-Arg": json.dumps({"path": RUTA_ESTADO, "mode": "overwrite", "mute": True}),
            "Content-Type": "application/octet-stream",
        }, raw=cuerpo)
        if resp != 200:
            raise ErrorDropbox(limpio(f"Dropbox no guardó el estado: {como_json(c).get('error_summary') or resp}"))
