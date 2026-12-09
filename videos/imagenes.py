"""Imágenes de fondo. Cadena de respaldo (se pasa a la siguiente cuando una se queda sin cupo o falla):
  1. Cloudflare Workers AI (FLUX.2 klein 4B, o FLUX.1 Schnell): ~90 fotos gratis al día.
  2. ModelScope (Qwen-Image, IA gratis con cupo diario).
  3. Bancos de fotos gratis: Pexels y luego Pixabay (fotos reales buscadas por palabras clave).
Las fotos se bajan en el momento y viven solo en memoria: NO se guardan en Dropbox ni en el repo.
Si ninguna responde, devuelve None y el video sale con el fondo de color de siempre.

Secretos en GitHub (los que falten simplemente se saltan):
  CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_API_TOKEN, MODELSCOPE_TOKEN, PEXELS_API_KEY, PIXABAY_API_KEY
"""
import base64
import hashlib
import io
import json
import os
import random
import re
import threading
import time
import urllib.error
import urllib.request
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

MODELO_BUENO = "@cf/black-forest-labs/flux-2-klein-4b"
MODELO = "@cf/black-forest-labs/flux-1-schnell"  # respaldo
MAXIMO_POR_EJECUCION = int(os.environ.get("MAXIMO_IMAGENES", "90"))  # cuida el cupo gratis diario
PASOS = 8  # FLUX.1 Schnell: máximo del modelo

# "real" (por defecto): foto realista tipo cine. "3d": muñecos 3D tipo caricatura.
ESTILO = {
    ("cartas", "real"): ("photorealistic cinematic photograph, real people, Colombian restaurant, shot on 35mm lens, "
                         "shallow depth of field, natural warm lighting, film grain, highly detailed, authentic"),
    ("cafe", "real"): ("photorealistic cinematic photograph, real people, Colombian coffee farm in the Andes mountains, "
                       "shot on 35mm lens, shallow depth of field, golden hour light, film grain, highly detailed, authentic"),
    ("cartas", "3d"): ("stylized 3D animated cartoon, smooth matte clay-like characters with simple friendly faces, "
                       "warm cozy Colombian restaurant, soft cinematic lighting, vibrant warm colors"),
    ("cafe", "3d"): ("stylized 3D animated cartoon, smooth matte clay-like characters with simple friendly faces, "
                     "green Colombian coffee farm in the mountains, soft morning light, vibrant natural colors"),
}
SIEMPRE = "centered composition, main subject in the middle, no text, no letters, no words, no watermark, no logo"

MAXIMO_MODELSCOPE = int(os.environ.get("MAXIMO_IMAGENES_MODELSCOPE", "150"))
MODELO_MODELSCOPE = os.environ.get("MODELO_MODELSCOPE", "Qwen/Qwen-Image")
URL_MODELSCOPE = "https://api-inference.modelscope.cn/v1"
AGENTE = "publicador-reels/1.0"

_contador = {"pedidas": 0, "fallidas": 0}
_por_fuente = {}           # fuente -> fotos entregadas
_pedidas_fuente = {}       # fuente -> pedidos hechos en esta ejecución
_candado = threading.Lock()
_cache = {}
_apagadas = set()          # fuentes sin cupo o con llaves malas: no se insiste en esta ejecución
_sin_bueno = []            # si FLUX.2 falla por formato o no existe, se usa solo el respaldo
_busquedas = {}            # caché de resultados de los bancos de fotos (ahorra pedidos)
_usadas = set()            # fotos de banco ya usadas en esta ejecución (no repetir)


class SinCupo(Exception):
    """La fuente se quedó sin cupo o rechazó las llaves: pasar a la siguiente."""


def _env(nombre):
    return (os.environ.get(nombre) or "").strip()


def _cuadrada(img):
    img = img.convert("RGB")
    if img.width != img.height:  # el video espera fotos cuadradas
        lado = min(img.size)
        x, y = (img.width - lado) // 2, (img.height - lado) // 2
        img = img.crop((x, y, x + lado, y + lado))
    return img


def _bajar(url, cabeceras=None, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": AGENTE, **(cabeceras or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _json(url, cabeceras=None, datos=None, metodo=None, timeout=60):
    req = urllib.request.Request(url, data=datos, method=metodo,
                                 headers={"User-Agent": AGENTE, **(cabeceras or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _error_http(e):
    try:
        texto = e.read()[:300].decode("utf-8", errors="replace")
    except Exception:
        texto = ""
    return e.code, texto


def _imagen_de(cuerpo_respuesta):
    datos = json.loads(cuerpo_respuesta.decode("utf-8"))
    b64 = (datos.get("result") or {}).get("image")
    if not b64:
        raise RuntimeError(f"respuesta sin imagen: {str(datos)[:200]}")
    img = Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB")
    if img.width != img.height:  # el video espera fotos cuadradas
        lado = min(img.size)
        x, y = (img.width - lado) // 2, (img.height - lado) // 2
        img = img.crop((x, y, x + lado, y + lado))
    return img


def _pedir_bueno(prompt, semilla):
    """FLUX.2 klein 4B: pide los datos como formulario multipart."""
    cuenta = os.environ["CLOUDFLARE_ACCOUNT_ID"].strip()
    url = f"https://api.cloudflare.com/client/v4/accounts/{cuenta}/ai/run/{MODELO_BUENO}"
    frontera = "----publicador" + hashlib.sha1(prompt.encode()).hexdigest()[:16]
    partes = []
    for nombre, valor in (("prompt", f"{prompt[:1990]} #{semilla}"), ("width", "1024"), ("height", "1024")):
        partes.append(f'--{frontera}\r\nContent-Disposition: form-data; name="{nombre}"\r\n\r\n{valor}\r\n')
    cuerpo = ("".join(partes) + f"--{frontera}--\r\n").encode("utf-8")
    req = urllib.request.Request(url, data=cuerpo, method="POST", headers={
        "Authorization": "Bearer " + os.environ["CLOUDFLARE_API_TOKEN"].strip(),
        "Content-Type": f"multipart/form-data; boundary={frontera}"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return _imagen_de(r.read())


def _pedir(prompt, semilla):
    if not _sin_bueno:
        try:
            return _pedir_bueno(prompt, semilla)
        except urllib.error.HTTPError as e:
            texto = e.read()[:300].decode("utf-8", errors="replace")
            cupo = "neuron" in texto.lower() or "daily" in texto.lower() or "allocation" in texto.lower()
            if e.code in (401, 403) or cupo:
                raise urllib.error.HTTPError(e.url, e.code, texto, e.headers, io.BytesIO(texto.encode()))
            # un 429 sin hablar del cupo diario suele ser "modelo saturado": probar FLUX.1 Schnell antes de rendirse
            if not _sin_bueno:
                print(f"  (FLUX.2 no respondió bien [{e.code}: {texto[:160]}]; sigo con FLUX.1 Schnell)", flush=True)
                _sin_bueno.append(True)
        except (RuntimeError, ValueError, OSError) as e:
            if not _sin_bueno:
                print(f"  (FLUX.2 falló [{type(e).__name__}: {str(e)[:120]}]; sigo con FLUX.1 Schnell)", flush=True)
                _sin_bueno.append(True)
    cuenta = os.environ["CLOUDFLARE_ACCOUNT_ID"].strip()
    url = f"https://api.cloudflare.com/client/v4/accounts/{cuenta}/ai/run/{MODELO}"
    # Este modelo solo acepta "prompt" y "steps" (no "seed"): la semilla va dentro del texto
    # para que dos tomas iguales no salgan idénticas.
    cuerpo = json.dumps({"prompt": f"{prompt[:1990]} #{semilla}", "steps": PASOS}).encode("utf-8")
    req = urllib.request.Request(url, data=cuerpo, method="POST", headers={
        "Authorization": "Bearer " + os.environ["CLOUDFLARE_API_TOKEN"].strip(),
        "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return _imagen_de(r.read())



# ------------------------------------------------------------------ 1. Cloudflare
def _cloudflare(prompt, semilla, crudo):
    if not (_env("CLOUDFLARE_ACCOUNT_ID") and _env("CLOUDFLARE_API_TOKEN")):
        raise SinCupo("sin llaves")
    if _pedidas_fuente.get("cloudflare", 0) > MAXIMO_POR_EJECUCION:
        raise SinCupo(f"ya pedí {MAXIMO_POR_EJECUCION} en esta ejecución")
    try:
        return _pedir(prompt, semilla)
    except urllib.error.HTTPError as e:
        codigo, texto = _error_http(e)
        if codigo in (401, 403):
            raise SinCupo(f"rechazó las llaves [{codigo}]")
        if codigo == 429 or "neuron" in texto.lower() or "limit" in texto.lower():
            raise SinCupo(f"se acabó el cupo de hoy [{codigo}: {texto[:160]}]")
        raise RuntimeError(f"HTTP {codigo}: {texto[:150]}")


# ------------------------------------------------------------------ 2. ModelScope
def _modelscope(prompt, semilla, crudo):
    token = _env("MODELSCOPE_TOKEN")
    if not token:
        raise SinCupo("sin llave")
    if _pedidas_fuente.get("modelscope", 0) > MAXIMO_MODELSCOPE:
        raise SinCupo(f"ya pedí {MAXIMO_MODELSCOPE} en esta ejecución")
    cab = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
    cuerpo = json.dumps({"model": MODELO_MODELSCOPE, "prompt": f"{prompt[:1900]} #{semilla}",
                         "size": "1024x1024"}).encode("utf-8")
    try:
        tarea = _json(f"{URL_MODELSCOPE}/images/generations", {**cab, "X-ModelScope-Async-Mode": "true"},
                      cuerpo, "POST", 60)
        id_tarea = tarea.get("task_id")
        if not id_tarea:
            raise RuntimeError(f"respuesta sin task_id: {str(tarea)[:150]}")
        for _ in range(60):  # hasta ~3 min
            time.sleep(3)
            r = _json(f"{URL_MODELSCOPE}/tasks/{id_tarea}", {**cab, "X-ModelScope-Task-Type": "image_generation"})
            estado = str(r.get("task_status", "")).upper()
            if estado == "SUCCEED":
                urls = r.get("output_images") or []
                if not urls:
                    raise RuntimeError("terminó sin imagen")
                from PIL import Image as _I
                return _cuadrada(_I.open(io.BytesIO(_bajar(urls[0]))))
            if estado == "FAILED":
                raise RuntimeError(f"la tarea falló: {str(r)[:150]}")
        raise RuntimeError("se demoró demasiado")
    except urllib.error.HTTPError as e:
        codigo, texto = _error_http(e)
        if codigo in (401, 403, 429) or "quota" in texto.lower() or "limit" in texto.lower():
            raise SinCupo(f"[{codigo}] {texto[:120]}")
        raise RuntimeError(f"HTTP {codigo}: {texto[:150]}")


# ------------------------------------------------------------------ 3. Bancos de fotos (Pexels, Pixabay)
_VACIAS = set("""a an the of on in at to with and or but for from by over under above into onto his her their its
is are was were be very while who that this these those as one two three some no not text letters words watermark
logo cinematic vertical photo photograph realistic shot close up close-up extreme medium wide angle exaggerated face
comic background elegant night warm light lighting hanging bulbs exposed brick walls dark wooden tables plants bar
looking holding wearing seen through """.split())
_ROLES = [("waitress", "waitress"), ("waiter", "waiter"), ("owner", "restaurant owner"), ("chef", "chef"),
          ("farmer", "coffee farmer"), ("barista", "barista"), ("grandmother", "elderly woman"),
          ("sixties", "elderly woman"), ("woman", "woman"), ("man", "man"), ("girl", "girl"), ("boy", "boy")]
_CONTEXTO = {"cartas": "restaurant", "cafe": "coffee farm"}


def _rol(descripcion):
    d = descripcion.lower()
    for clave, rol in _ROLES:
        if re.search(r"\b" + clave + r"\b", d):
            return rol
    return "person"


def palabras_clave(crudo, personajes, clave_marca):
    """De 'close-up of {gloria} squinting at a menu, an elegant restaurant...' saca 'elderly woman squinting menu restaurant'."""
    texto = re.sub(r"\{(\w+)\}", lambda m: _rol((personajes or {}).get(m.group(1), m.group(1))), crudo)
    texto = texto.split(",")[0]  # lo principal va antes de la primera coma; el resto suele ser el escenario
    vistas, sale = set(), []
    for p in re.findall(r"[a-zA-Z]+", texto.lower()):
        if p in _VACIAS or len(p) < 3 or p in vistas:
            continue
        vistas.add(p)
        sale.append(p)
    contexto = _CONTEXTO.get(clave_marca, "")
    if contexto and contexto.split()[0] not in sale:
        sale.append(contexto)
    return sale


def _elegir(resultados, semilla):
    nuevos = [r for r in resultados if r[0] not in _usadas] or resultados
    return random.Random(semilla).choice(nuevos[:15])


def _buscar(fuente, consulta):
    clave = (fuente, consulta)
    if clave in _busquedas:
        return _busquedas[clave]
    with _candado:
        _pedidas_fuente[fuente + "-busquedas"] = _pedidas_fuente.get(fuente + "-busquedas", 0) + 1
    q = urllib.parse.quote(consulta)
    if fuente == "pexels":
        datos = _json(f"https://api.pexels.com/v1/search?query={q}&per_page=30&orientation=square",
                      {"Authorization": _env("PEXELS_API_KEY")})
        res = [(f"pexels-{f['id']}", f["src"].get("large2x") or f["src"]["large"]) for f in datos.get("photos", [])]
    else:
        datos = _json(f"https://pixabay.com/api/?key={urllib.parse.quote(_env('PIXABAY_API_KEY'))}&q={q}"
                      "&image_type=photo&per_page=30&safesearch=true")
        res = [(f"pixabay-{f['id']}", f.get("largeImageURL") or f["webformatURL"]) for f in datos.get("hits", [])]
    _busquedas[clave] = res
    return res


def _banco(fuente, semilla, crudo):
    if not _env("PEXELS_API_KEY" if fuente == "pexels" else "PIXABAY_API_KEY"):
        raise SinCupo("sin llave")
    palabras, personajes, marca = crudo
    try:
        # de lo más específico a lo más general, hasta encontrar fotos
        for n in (5, 3, 0):
            consulta = " ".join(palabras[:n] + ([] if n else [_CONTEXTO.get(marca, "restaurant")]))
            res = _buscar(fuente, consulta.strip() or "restaurant")
            if res:
                id_foto, url = _elegir(res, semilla)
                _usadas.add(id_foto)
                from PIL import Image as _I
                return _cuadrada(_I.open(io.BytesIO(_bajar(url))))
        raise RuntimeError("no encontró fotos")
    except urllib.error.HTTPError as e:
        codigo, texto = _error_http(e)
        if codigo in (401, 403, 429):
            raise SinCupo(f"[{codigo}] {texto[:120]}")
        raise RuntimeError(f"HTTP {codigo}: {texto[:150]}")


FUENTES = [
    ("cloudflare", _cloudflare, True),    # (nombre, función, es IA)
    ("modelscope", _modelscope, True),
    ("pexels", lambda p, s, c: _banco("pexels", s, c), False),
    ("pixabay", lambda p, s, c: _banco("pixabay", s, c), False),
]


def disponible():
    llaves = [("CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN"), ("MODELSCOPE_TOKEN",), ("PEXELS_API_KEY",),
              ("PIXABAY_API_KEY",)]
    return any(all(_env(n) for n in grupo) for grupo in llaves) and len(_apagadas) < len(FUENTES)


def una(prompt, semilla, crudo=None):
    """Una imagen (PIL) o None. Prueba las fuentes en orden; si una se queda sin cupo, pasa a la siguiente."""
    clave = hashlib.sha1(f"{prompt}|{semilla}".encode()).hexdigest()
    if clave in _cache:
        return _cache[clave]
    with _candado:
        _contador["pedidas"] += 1
    error = "ninguna fuente disponible"
    for nombre, funcion, _ in FUENTES:
        if nombre in _apagadas:
            continue
        for intento in range(2):
            with _candado:
                _pedidas_fuente[nombre] = _pedidas_fuente.get(nombre, 0) + 1
            try:
                img = funcion(prompt, semilla, crudo or ([], {}, "cartas"))
                with _candado:
                    _por_fuente[nombre] = _por_fuente.get(nombre, 0) + 1
                _cache[clave] = img
                return img
            except SinCupo as e:
                with _candado:
                    if nombre not in _apagadas:
                        _apagadas.add(nombre)
                        if str(e) not in ("sin llave", "sin llaves"):
                            print(f"  (fotos: {nombre} {e}; paso a la siguiente fuente)", flush=True)
                break
            except Exception as e:  # red, respuesta rara: reintenta una vez y luego prueba la siguiente fuente
                error = f"{nombre}: {type(e).__name__}: {str(e)[:150]}"
                time.sleep(2 + intento * 3)
    with _candado:
        _contador["fallidas"] += 1
    print(f"  (imagen fallida: {error})", flush=True)
    return None


def varias(prompts, clave_marca, estilo_extra="", personajes=None, semilla_base=7, visual="real"):
    """Genera varias en paralelo. prompts: lista de textos (pueden usar {nombre} de 'personajes').
    Devuelve lista del mismo largo con PIL o None."""
    personajes = personajes or {}
    estilo = ", ".join(x for x in (ESTILO.get((clave_marca, visual), ESTILO[(clave_marca, "real")]), estilo_extra) if x)

    def completo(p):
        try:
            p = p.format(**personajes)
        except (KeyError, IndexError, ValueError):
            pass
        return f"{p}. {estilo}. {SIEMPRE}"

    if not disponible() or not prompts:
        return [None] * len(prompts)
    with ThreadPoolExecutor(max_workers=4) as ex:
        return list(ex.map(lambda ip: una(completo(ip[1]), semilla_base + ip[0],
                                          (palabras_clave(ip[1], personajes, clave_marca), personajes, clave_marca)),
                           enumerate(prompts)))


def resumen():
    usadas = ", ".join(f"{k} {v}" for k, v in _por_fuente.items())
    modelo = MODELO if _sin_bueno else MODELO_BUENO
    return {**_contador, "por_fuente": dict(_por_fuente), "modelo": usadas or modelo}
