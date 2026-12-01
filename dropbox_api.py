"""Dropbox (carpeta de aplicación: las rutas empiezan en /cafe/... y /cartas/...)."""
import json
import os
import re
import urllib.error
import urllib.request

from comun import ErrorApi, ErrorRed, como_json, http, limpio, log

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


def comprobar_descarga(url):
    """Prueba el enlace SIN ninguna llave, como lo hará Buffer.
    OBLIGATORIA: pedir el primer byte (GET) debe responder video/mp4; si no, no se envía.
    Solo ADVERTENCIA: HEAD (qué tipo de archivo es). Si responde otra cosa se anota en el log y se envía igual."""
    def pedir(metodo, cabeceras):
        peticion = urllib.request.Request(url, method=metodo, headers={"User-Agent": "publicador", **cabeceras})
        try:
            with urllib.request.urlopen(peticion, timeout=60) as r:
                return r.status, r.headers.get("Content-Type", "")
        except urllib.error.HTTPError as e:
            raise ErrorDropbox(f"El enlace temporal respondió HTTP {e.code} a {metodo}.") from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise ErrorRed(limpio(f"No pude probar el enlace temporal ({metodo}): {e}")) from None

    estado, tipo = pedir("GET", {"Range": "bytes=0-0"})
    if estado not in (200, 206) or tipo.split(";")[0].strip().lower() != "video/mp4":
        raise ErrorDropbox(f"El enlace temporal no entrega el video (GET: HTTP {estado}, tipo '{tipo or 'ninguno'}'). "
                           "No se envía a Buffer.")

    try:
        estado, tipo = pedir("HEAD", {})
        if estado not in (200, 206) or tipo.split(";")[0].strip().lower() != "video/mp4":
            log(f"ADVERTENCIA: el enlace temporal responde a HEAD HTTP {estado}, tipo '{tipo or 'ninguno'}' "
                "(no video/mp4). Se envía a Buffer igual.")
    except Exception as e:
        log(f"ADVERTENCIA: no pude probar HEAD en el enlace temporal ({limpio(e)}). Se envía a Buffer igual.")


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

    def listar(self, carpeta):
        """Solo archivos (no subcarpetas) de la carpeta."""
        r = self._rpc("files/list_folder", {"path": carpeta})
        entradas = list(r["entries"])
        while r.get("has_more"):
            r = self._rpc("files/list_folder/continue", {"cursor": r["cursor"]})
            entradas += r["entries"]
        return [e for e in entradas if e.get(".tag") == "file"]

    def descargar(self, ruta):
        estado, _, c = http("POST", "https://content.dropboxapi.com/2/files/download",
                            {**self._cab(), "Dropbox-API-Arg": json.dumps({"path": ruta})})
        if estado != 200:
            raise ErrorDropbox(limpio(f"Dropbox descargar {ruta}: {como_json(c).get('error_summary') or estado}"))
        return c

    def enlace_temporal(self, ruta):
        return self._rpc("files/get_temporary_link", {"path": ruta})["link"]

    # --- enlace para Buffer: temporal (dura 4 horas), se prueba antes de enviarlo ---
    def enlace_para_buffer(self, ruta):
        enlace = self.enlace_temporal(ruta)
        comprobar_descarga(enlace)
        return enlace

    def mover(self, desde, hasta):
        r = self._rpc("files/move_v2", {"from_path": desde, "to_path": hasta, "autorename": True})
        return r["metadata"]["path_lower"]

    def borrar(self, ruta):
        if ".." in ruta or not ruta.lower().startswith(CARPETAS_BORRABLES):
            raise ErrorDropbox(f"Borrado bloqueado: {ruta} no está dentro de una carpeta 'publicados'.")
        self._rpc("files/delete_v2", {"path": ruta})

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
