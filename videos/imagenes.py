"""Imágenes de fondo con IA (Cloudflare Workers AI). Primero intenta FLUX.2 klein 4B (mejor
calidad, ~104 "neuronas" por foto de 1024x1024); si ese modelo no responde, usa FLUX.1 Schnell.
El cupo gratis es de 10.000 neuronas al día: unas 90 fotos. Si no hay llaves o falla, devuelve None y el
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

_contador = {"pedidas": 0, "fallidas": 0}
_candado = threading.Lock()
_cache = {}
_apagado = []  # si las llaves fallan, no se insiste en cada imagen


def disponible():
    return bool(os.environ.get("CLOUDFLARE_ACCOUNT_ID") and os.environ.get("CLOUDFLARE_API_TOKEN")) and not _apagado


_sin_bueno = []  # si FLUX.2 falla por formato o no existe, se usa solo el respaldo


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
            if e.code in (401, 403, 429) or "neuron" in texto.lower():
                raise urllib.error.HTTPError(e.url, e.code, texto, e.headers, io.BytesIO(texto.encode()))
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
    return {**_contador, "modelo": MODELO if _sin_bueno else MODELO_BUENO}
