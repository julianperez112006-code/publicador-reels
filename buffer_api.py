"""TikTok y YouTube (Shorts) con la API de Buffer (GraphQL, llave personal de cada marca).

Referencia: https://developers.buffer.com
Buffer no acepta subir el archivo: solo una dirección (URL) pública y directa del video.
"""
import re

from comun import ErrorApi, ErrorRed, como_json, http, limpio

URL_API = "https://api.buffer.com"
REDES = {"tiktok": "TikTok", "youtube": "YouTube"}  # valor de 'service' en Buffer -> nombre

CATEGORIA_YOUTUBE = "22"   # People & Blogs (YouTube exige una categoría)
LIMITE_TITULO = 100


class ErrorBuffer(ErrorApi):
    """incierto=True: no se puede saber si Buffer llegó a crear la publicación."""

    def __init__(self, mensaje, codigo=None, incierto=False):
        super().__init__(mensaje)
        self.codigo = codigo
        self.incierto = incierto

    @property
    def llave_rechazada(self):
        # La guía dice UNAUTHORIZED, pero la API real responde 401 UNAUTHENTICATED.
        return self.codigo in ("UNAUTHENTICATED", "UNAUTHORIZED", 401)


def _llamar(llave, consulta, variables=None):
    estado, cabeceras, c = http(
        "POST", URL_API,
        {"Authorization": f"Bearer {llave}", "Accept": "application/json", "User-Agent": "publicador"},
        json_body={"query": consulta, "variables": variables or {}})
    datos = como_json(c)
    errores = datos.get("errors")
    if estado >= 400 or errores or not isinstance(datos.get("data"), dict):
        primero = errores[0] if errores else {}
        codigo = (primero.get("extensions") or {}).get("code") or (estado if estado >= 400 else None)
        mensaje = f"Buffer (HTTP {estado}, {codigo}): {primero.get('message') or datos}"
        if estado == 429 or codigo == "RATE_LIMIT_EXCEEDED":
            espera = {k.lower(): v for k, v in cabeceras.items()}.get("retry-after")
            mensaje += f" (límite de consultas; Buffer pide esperar {espera or '?'} segundos)"
        raise ErrorBuffer(limpio(mensaje), codigo, incierto=estado >= 500 or codigo == "UNEXPECTED")
    return datos["data"]


# ---------- Canales ----------
_CONSULTA_ORGANIZACIONES = "query { account { organizations { id } } }"
_CONSULTA_CANALES = """
query Canales($organizationId: OrganizationId!) {
  channels(input: { organizationId: $organizationId }) {
    id name displayName service type isDisconnected isLocked
  }
}"""


def listar_canales(llave):
    """Todos los canales de la cuenta a la que pertenece la llave."""
    organizaciones = _llamar(llave, _CONSULTA_ORGANIZACIONES)["account"]["organizations"]
    canales = []
    for org in organizaciones:
        canales += _llamar(llave, _CONSULTA_CANALES, {"organizationId": org["id"]})["channels"]
    return canales


def nombre_canal(canal):
    return canal.get("displayName") or canal.get("name") or "(sin nombre)"


def elegir_canal(canales, servicio):
    """El único canal utilizable de ese servicio. Si hay 0 o varios, NO se adivina."""
    del_servicio = [c for c in canales if c.get("service") == servicio]
    if not del_servicio:
        raise ErrorBuffer(f"Esta cuenta de Buffer no tiene ningún canal de {REDES[servicio]}.")
    utiles = [c for c in del_servicio if not c.get("isDisconnected") and not c.get("isLocked")]
    if not utiles:
        raise ErrorBuffer(f"El canal de {REDES[servicio]} está desconectado o bloqueado en Buffer.")
    if len(utiles) > 1:
        nombres = ", ".join(nombre_canal(c) for c in utiles)
        raise ErrorBuffer(f"Hay varios canales de {REDES[servicio]} ({nombres}); no se publica para no equivocarse.")
    return utiles[0]


# ---------- Textos ----------
def _sin_angulos(texto):
    """YouTube no acepta < ni > en el título ni en la descripción."""
    return texto.replace("<", "‹").replace(">", "›")


def _largo(texto):
    """Buffer cuenta en unidades UTF-16 (muchos emojis valen 2)."""
    return len(texto.encode("utf-16-le")) // 2


def _recortar(texto, limite):
    if _largo(texto) <= limite:
        return texto
    corte = texto
    while _largo(corte) > limite:
        corte = corte[:-1]
    # Si quedó una palabra partida, se quita entera.
    if not texto[len(corte)].isspace() and " " in corte:
        corte = corte.rsplit(" ", 1)[0]
    return corte.rstrip(" ,;:-")


def _primera_frase(linea):
    for fin in re.finditer(r"[.!?…]+(?=\s|$)", linea):
        if any(ch.isalpha() for ch in linea[:fin.start()]):  # no cortar en "1." de una lista
            return linea[:fin.end()]
    return linea


def titulo_youtube(copy, respaldo):
    """Primera frase del copy, máximo 100 caracteres. Si el copy no tiene texto, usa 'respaldo'."""
    for linea in copy.split("\n"):
        frase = _primera_frase(linea.strip()).rstrip(". ")
        if any(ch.isalnum() for ch in frase):
            return _recortar(_sin_angulos(frase), LIMITE_TITULO)
    return _recortar(_sin_angulos(respaldo), LIMITE_TITULO)


# ---------- Publicar ----------
_MUTACION_CREAR = """
mutation Crear($input: CreatePostInput!) {
  createPost(input: $input) {
    __typename
    ... on PostActionSuccess { post { id status } }
    ... on MutationError { message }
  }
}"""


def datos_publicacion(servicio, canal_id, copy, url_video, titulo_respaldo):
    datos = {
        "channelId": canal_id,
        "text": copy,
        "schedulingType": "automatic",  # Buffer publica solo, sin recordatorio al celular
        "mode": "shareNow",             # YA: no entra en la cola (el plan Free solo deja 10)
        "assets": [{"video": {"url": url_video}}],
    }
    # TODO lo que va a TikTok y YouTube se declara SIEMPRE como generado con IA (isAiGenerated).
    if servicio == "tiktok":
        datos["metadata"] = {"tiktok": {"isAiGenerated": True}}
    if servicio == "youtube":
        datos["text"] = _sin_angulos(copy)
        datos["metadata"] = {"youtube": {
            "isAiGenerated": True,
            "title": titulo_youtube(copy, titulo_respaldo),
            "categoryId": CATEGORIA_YOUTUBE,
            "privacy": "public",
            "madeForKids": False,
            "type": "short",
        }}
    return datos


def crear_publicacion(llave, datos):
    """Devuelve el id de la publicación en Buffer. Aceptada NO significa publicada todavía."""
    try:
        r = _llamar(llave, _MUTACION_CREAR, {"input": datos}).get("createPost") or {}
    except ErrorRed as e:
        raise ErrorBuffer(f"{e}", incierto=True) from None
    post = r.get("post")
    if post and post.get("id"):
        return post["id"]
    tipo = r.get("__typename")
    raise ErrorBuffer(limpio(f"Buffer rechazó la publicación ({tipo}): {r.get('message') or r}"),
                      incierto=tipo in (None, "UnexpectedError", "RestProxyError"))


# ---------- Estado de lo enviado ----------
def consultar_publicaciones(llave, ids):
    """{id: {'status', 'externalLink', 'error'}} en una sola consulta (ahorra cupo)."""
    variables = {f"p{i}": post_id for i, post_id in enumerate(ids)}
    firma = ", ".join(f"${alias}: PostId!" for alias in variables)
    campos = " ".join(
        f"{alias}: post(input: {{ id: ${alias} }}) {{ status externalLink error {{ message }} }}"
        for alias in variables)
    r = _llamar(llave, f"query Estados({firma}) {{ {campos} }}", variables)
    return {post_id: r[alias] for alias, post_id in variables.items()}
