"""Imágenes de fondo con IA (Cloudflare Workers AI, modelo FLUX.1 Schnell: gratis hasta
10.000 "neuronas" al día, unas 100 imágenes con 8 pasos). Si no hay llaves o falla, devuelve None y el
video sale con el fondo de color de siempre.

Secretos en GitHub: CLOUDFLARE_ACCOUNT_ID y CLOUDFLARE_API_TOKEN.
"""
import base64
import hashlib
import io
import json
import os
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

MODELO = "@cf/black-forest-labs/flux-1-schnell"
MAXIMO_POR_EJECUCION = int(os.environ.get("MAXIMO_IMAGENES", "100"))  # con 8 pasos el cupo gratis da ~100 al día
PASOS = 8  # máximo del modelo: más detalle y realismo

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

_contador = {"pedidas": 0, "fallidas": 0}
_candado = threading.Lock()
_cache = {}
_apagado = []  # si las llaves fallan, no se insiste en cada imagen


def disponible():
    return bool(os.environ.get("CLOUDFLARE_ACCOUNT_ID") and os.environ.get("CLOUDFLARE_API_TOKEN")) and not _apagado


def _pedir(prompt, semilla):
    cuenta = os.environ["CLOUDFLARE_ACCOUNT_ID"].strip()
    url = f"https://api.cloudflare.com/client/v4/accounts/{cuenta}/ai/run/{MODELO}"
    # Este modelo solo acepta "prompt" y "steps" (no "seed"): la semilla va dentro del texto
    # para que dos tomas iguales no salgan idénticas.
    cuerpo = json.dumps({"prompt": f"{prompt[:1990]} #{semilla}", "steps": PASOS}).encode("utf-8")
    req = urllib.request.Request(url, data=cuerpo, method="POST", headers={
        "Authorization": "Bearer " + os.environ["CLOUDFLARE_API_TOKEN"].strip(),
        "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=90) as r:
        datos = json.loads(r.read().decode("utf-8"))
    b64 = (datos.get("result") or {}).get("image")
    if not b64:
        raise RuntimeError(f"respuesta sin imagen: {str(datos)[:200]}")
    return Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB")


def una(prompt, semilla):
    """Una imagen (PIL) o None."""
    if not disponible():
        return None
    clave = hashlib.sha1(f"{prompt}|{semilla}".encode()).hexdigest()
    if clave in _cache:
        return _cache[clave]
    with _candado:
        if _contador["pedidas"] >= MAXIMO_POR_EJECUCION:
            return None
        _contador["pedidas"] += 1
    for intento in range(3):
        try:
            img = _pedir(prompt, semilla)
            _cache[clave] = img
            return img
        except urllib.error.HTTPError as e:
            texto = e.read()[:300].decode("utf-8", errors="replace")
            if e.code in (401, 403):
                print(f"  (imágenes: Cloudflare rechazó las llaves [{e.code}]; sigo sin imágenes)", flush=True)
                _apagado.append(True)
                return None
            if e.code == 429 or "neuron" in texto.lower() or "limit" in texto.lower():
                print(f"  (imágenes: se acabó el cupo de hoy [{e.code}]; sigo sin imágenes)", flush=True)
                _apagado.append(True)
                return None
            error = f"HTTP {e.code}: {texto}"
            if e.code == 400:  # pedido mal hecho: reintentar no sirve
                break
        except Exception as e:  # red, respuesta rara
            error = f"{type(e).__name__}: {str(e)[:150]}"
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
        return list(ex.map(lambda ip: una(completo(ip[1]), semilla_base + ip[0]), enumerate(prompts)))


def resumen():
    return dict(_contador)
