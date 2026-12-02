"""Utilidades compartidas: HTTP sin dependencias, registro sin secretos, avisos en GitHub."""
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta, timezone

# Colombia no cambia de hora en todo el año: siempre UTC-5.
ZONA_COLOMBIA = timezone(timedelta(hours=-5), "Colombia")

GRAPH = "https://graph.facebook.com/v23.0"

# Cada marca tiene SU Página, SU Instagram y SU token. Nunca se mezclan.
MARCAS = {
    "cafe": {
        "nombre": "Café (Mi Cuaderno Cafetero)",
        "page_id": "542061275657670",
        "ig_id": "17841420506767582",
        "token_env": "META_TOKEN_CAFE",
        "buffer_env": "BUFFER_KEY_CAFE",
    },
    "cartas": {
        "nombre": "Cartas (Julián Cartas Digitales)",
        "page_id": "1479659885225740",
        "ig_id": "17841411991235928",
        "token_env": "META_TOKEN_CARTAS",
        "buffer_env": "BUFFER_KEY_CARTAS",
    },
}

# Llaves de Buffer: su API no informa la fecha, así que se anota aquí. Ver RENOVAR-BUFFER.md.
BUFFER_VENCE = date(2027, 11, 30)
BUFFER_AVISAR_DESDE = date(2027, 11, 15)
# Máximo que se espera la confirmación de Buffer; mientras tanto la limpieza no borra el video.
RETENCION_BUFFER = 24 * 3600

META_APP_ID = os.environ.get("META_APP_ID") or "1888657825463547"

_NOMBRES_SECRETOS = (
    "META_TOKEN_CAFE", "META_TOKEN_CARTAS", "META_APP_SECRET",
    "DROPBOX_APP_KEY", "DROPBOX_APP_SECRET", "DROPBOX_REFRESH_TOKEN",
    "BUFFER_KEY_CAFE", "BUFFER_KEY_CARTAS",
    "R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_PUBLIC_URL",
    "GITHUB_TOKEN",
)


class ErrorApi(Exception):
    """Error al hablar con Dropbox, Meta, Buffer o GitHub."""


class ErrorRed(ErrorApi):
    """No hubo respuesta (sin internet, tiempo agotado)."""


def limpio(texto):
    """Quita secretos y enlaces de videos de cualquier texto antes de imprimirlo."""
    texto = str(texto)
    for nombre in _NOMBRES_SECRETOS:
        valor = os.environ.get(nombre, "")
        if len(valor) >= 6:
            texto = texto.replace(valor, "***")
    texto = re.sub(r"https://[^\s\"']*dropboxusercontent[^\s\"']*", "[enlace-dropbox]", texto)
    texto = re.sub(r"https://(?:www\.)?dropbox\.com/(?:scl|s)/[^\s\"']*", "[enlace-dropbox]", texto)
    texto = re.sub(r"https://[^\s\"']*\.r2\.dev[^\s\"']*", "[enlace-r2]", texto)
    texto = re.sub(r"(access_token|client_secret|refresh_token)=[^&\s\"']+", r"\1=***", texto)
    return texto


def log(mensaje):
    print(limpio(mensaje), flush=True)


def http(metodo, url, headers=None, form=None, json_body=None, raw=None, timeout=60):
    """Devuelve (estado_http, cabeceras, cuerpo_en_bytes). No lanza error por 4xx/5xx."""
    headers = dict(headers or {})
    datos = None
    if form is not None:
        datos = urllib.parse.urlencode(form).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    elif json_body is not None:
        datos = json.dumps(json_body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    elif raw is not None:
        datos = raw
    peticion = urllib.request.Request(url, data=datos, headers=headers, method=metodo)
    try:
        with urllib.request.urlopen(peticion, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ErrorRed(limpio(f"Sin respuesta de {urllib.parse.urlparse(url).netloc}: {e}")) from None


def como_json(cuerpo):
    try:
        return json.loads(cuerpo.decode("utf-8"))
    except Exception:
        return {"_texto": cuerpo[:300].decode("utf-8", errors="replace")}


def abrir_issue(titulo, cuerpo, prefijo_dedup=None):
    """Abre una Issue en GitHub (te llega por correo). No repite si ya hay una abierta
    cuyo título empieza igual."""
    titulo, cuerpo = limpio(titulo), limpio(cuerpo)
    token = os.environ.get("GITHUB_TOKEN")
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not token or not repo:
        log(f"[AVISO, sin GitHub] {titulo}\n{cuerpo}")
        return
    cabeceras = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "publicador",
    }
    prefijo = prefijo_dedup or titulo
    try:
        estado, _, c = http("GET", f"https://api.github.com/repos/{repo}/issues?state=open&per_page=100", cabeceras)
        if estado == 200:
            for it in json.loads(c.decode("utf-8")):
                if "pull_request" not in it and it.get("title", "").startswith(prefijo):
                    log(f"[AVISO ya abierto en GitHub] {titulo}")
                    return
        estado, _, c = http("POST", f"https://api.github.com/repos/{repo}/issues", cabeceras,
                            json_body={"title": titulo, "body": cuerpo})
        if estado >= 300:
            log(f"No se pudo abrir la Issue (HTTP {estado}). Aviso: {titulo}\n{cuerpo}")
        else:
            log(f"[AVISO enviado a GitHub] {titulo}")
    except Exception as e:
        log(f"No se pudo abrir la Issue ({e}). Aviso: {titulo}\n{cuerpo}")
