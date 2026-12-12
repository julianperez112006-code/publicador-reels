"""Facebook (Reels en Página) e Instagram (Reels) con la Graph API de Meta."""
import json
import time
import urllib.parse

from comun import GRAPH, META_APP_ID, ErrorApi, como_json, http, limpio
import os

ESPERA_ENTRE_CONSULTAS = 10  # segundos
LIMITE_ESPERA = 600          # segundos máximos esperando a Meta


class ErrorMeta(ErrorApi):
    def __init__(self, mensaje, codigo=None):
        super().__init__(mensaje)
        self.codigo = codigo

    @property
    def acceso_vencido(self):
        return self.codigo in (190, 102)


class ErrorConfig(ErrorApi):
    """Las llaves no coinciden con la marca (posible cruce). No se publica nada."""


class ErrorPublicacion(ErrorApi):
    """Falló una publicación. seguro=True: está garantizado que NO se publicó nada."""

    def __init__(self, mensaje, seguro):
        super().__init__(mensaje)
        self.seguro = seguro


def _llamar(metodo, ruta, token, form=None, params=None):
    url = f"{GRAPH}/{ruta}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    estado, _, c = http(metodo, url, {"Authorization": f"OAuth {token}"}, form=form)
    datos = como_json(c)
    if estado >= 400 or "error" in datos:
        e = datos.get("error", {}) if isinstance(datos.get("error"), dict) else {}
        raise ErrorMeta(limpio(f"Meta ({estado}): {e.get('message') or datos}"), e.get("code"))
    return datos


# ---------- Comprobaciones de seguridad ----------
def verificar_marca(cfg, token):
    """Comprueba que el token es de ESTA Página y que el Instagram es de ESTA Página.
    Devuelve (fecha_vencimiento_acceso_en_epoch o None)."""
    yo = _llamar("GET", "me", token, params={"fields": "id"})
    if yo.get("id") != cfg["page_id"]:
        raise ErrorConfig(f"El token de {cfg['nombre']} no pertenece a su Página (¿tokens cruzados?).")
    pagina = _llamar("GET", cfg["page_id"], token, params={"fields": "instagram_business_account"})
    ig = (pagina.get("instagram_business_account") or {}).get("id")
    if ig != cfg["ig_id"]:
        raise ErrorConfig(f"El Instagram de {cfg['nombre']} no está conectado a su Página.")
    secreto = os.environ.get("META_APP_SECRET")
    if not secreto:
        return None
    info = _llamar("GET", "debug_token", f"{META_APP_ID}|{secreto}", params={"input_token": token})["data"]
    if info.get("is_valid") is False:
        raise ErrorMeta("Meta dice que el token ya no es válido.", 190)
    return info.get("data_access_expires_at") or None


# ---------- Instagram ----------
def ig_crear_contenedor(cfg, token, link, copy):
    r = _llamar("POST", f"{cfg['ig_id']}/media", token, form={
        "media_type": "REELS", "video_url": link, "caption": copy, "share_to_feed": "true"})
    return r["id"]


def ig_esperar(token, contenedor, que="el video"):
    inicio = time.time()
    while True:
        r = _llamar("GET", contenedor, token, params={"fields": "status_code,status"})
        codigo = r.get("status_code")
        if codigo == "FINISHED":
            return
        if codigo in ("ERROR", "EXPIRED"):
            raise ErrorPublicacion(f"Instagram no pudo procesar {que} ({codigo}: {r.get('status', '')})", True)
        if time.time() - inicio > LIMITE_ESPERA:
            raise ErrorPublicacion(f"Instagram tardó demasiado en procesar {que}.", True)
        time.sleep(ESPERA_ENTRE_CONSULTAS)


def ig_publicar(cfg, token, contenedor):
    try:
        return _llamar("POST", f"{cfg['ig_id']}/media_publish", token, form={"creation_id": contenedor})["id"]
    except ErrorApi as e:
        raise ErrorPublicacion(f"Instagram: {e}", False) from None


# ---------- Imagen sola ----------
def ig_crear_imagen(cfg, token, link, copy):
    """Prepara una foto suelta. NO la publica: eso lo hace ig_publicar."""
    return _llamar("POST", f"{cfg['ig_id']}/media", token, form={"image_url": link, "caption": copy})["id"]


# ---------- Carruseles ----------
def ig_crear_item(cfg, token, link):
    return _llamar("POST", f"{cfg['ig_id']}/media", token, form={
        "image_url": link, "is_carousel_item": "true"})["id"]


def ig_crear_carrusel(cfg, token, hijos, copy):
    return _llamar("POST", f"{cfg['ig_id']}/media", token, form={
        "media_type": "CAROUSEL", "children": ",".join(hijos), "caption": copy})["id"]


def fb_subir_foto(cfg, token, link):
    """Sube una foto a la Página SIN publicarla."""
    return _llamar("POST", f"{cfg['page_id']}/photos", token, form={"url": link, "published": "false"})["id"]


def fb_publicar_fotos(cfg, token, fotos, copy, visible=True):
    """Una sola publicación con varias fotos. visible=False la deja oculta (solo para pruebas)."""
    form = {"message": copy, "published": "true" if visible else "false"}
    for i, foto in enumerate(fotos):
        form[f"attached_media[{i}]"] = json.dumps({"media_fbid": foto})
    return _llamar("POST", f"{cfg['page_id']}/feed", token, form=form)["id"]


def borrar(token, objeto):
    _llamar("DELETE", objeto, token)


# ---------- Facebook ----------
def _fase(estado_video, nombre):
    return (estado_video.get(nombre) or {}).get("status")


def fb_publicar(cfg, token, link, copy):
    """Sube el Reel a la Página y espera la confirmación de Meta."""
    # Antes de 'finish' nada queda publicado: cualquier fallo aquí es "seguro".
    try:
        ini = _llamar("POST", f"{cfg['page_id']}/video_reels", token, form={"upload_phase": "start"})
        video_id, url_subida = ini["video_id"], ini["upload_url"]
        estado, _, c = http("POST", url_subida, {"Authorization": f"OAuth {token}", "file_url": link})
        datos = como_json(c)
        if estado >= 400 or datos.get("success") is not True:
            raise ErrorMeta(limpio(f"Facebook no pudo bajar el video ({estado}): {datos}"))
        inicio = time.time()
        while True:
            st = _llamar("GET", video_id, token, params={"fields": "status"}).get("status", {})
            if _fase(st, "uploading_phase") == "complete":
                break
            if _fase(st, "uploading_phase") == "error":
                raise ErrorMeta("Facebook marcó error al subir el video.")
            if time.time() - inicio > LIMITE_ESPERA / 2:
                raise ErrorMeta("Facebook tardó demasiado en recibir el video.")
            time.sleep(ESPERA_ENTRE_CONSULTAS)
    except ErrorApi as e:
        raise ErrorPublicacion(f"Facebook: {e}", True) from None

    # Desde 'finish' puede haberse publicado aunque falle la respuesta: fallo "incierto".
    try:
        _llamar("POST", f"{cfg['page_id']}/video_reels", token, form={
            "upload_phase": "finish", "video_id": video_id,
            "video_state": "PUBLISHED", "description": copy})
        inicio = time.time()
        while True:
            st = _llamar("GET", video_id, token, params={"fields": "status"}).get("status", {})
            if _fase(st, "publishing_phase") == "complete":
                return video_id
            for fase in ("uploading_phase", "processing_phase", "publishing_phase"):
                if _fase(st, fase) == "error":
                    raise ErrorPublicacion(f"Facebook marcó error en {fase}.", True)
            if time.time() - inicio > LIMITE_ESPERA:
                raise ErrorPublicacion("Facebook no confirmó la publicación a tiempo.", False)
            time.sleep(ESPERA_ENTRE_CONSULTAS)
    except ErrorPublicacion:
        raise
    except ErrorApi as e:
        raise ErrorPublicacion(f"Facebook: {e}", False) from None
