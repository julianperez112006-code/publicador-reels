"""Fotos con personajes fijos (FLUX.2 klein en Cloudflare + imágenes de referencia).

Se usa cuando el guion trae  "fichas": true.
1. Hace una "ficha" (retrato) de cada personaje que sale en las fotos y una del lugar vacío.
2. Cada foto de escena se pide pasando como referencia las fichas de los personajes que salen
   en ella + la del lugar (máximo 4), así las caras, la ropa y el restaurante son los mismos en todo el video.
Estilos: "real" (foto de cine) o "dibujo" (ilustración).
Tomas sin personajes: también con IA (con la ficha del lugar). Solo si Cloudflare se queda sin cupo,
esas tomas sin gente pasan al banco de fotos (Pixabay); las tomas CON personajes nunca usan banco.
Las imágenes viven solo en memoria.
"""
import base64
import hashlib
import io
import json
import os
import re
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

import imagenes

MODELO = "@cf/black-forest-labs/flux-2-klein-4b"
MAXIMO = int(os.environ.get("MAXIMO_IMAGENES", "90"))

LUGARES = {
    "cartas": ("an elegant Bogotá restaurant at night, exposed brick walls, warm hanging bulbs, dark wooden tables, "
               "plants, a bar in the background"),
    "cafe": ("a small Colombian coffee farm in the Andes mountains, wooden farmhouse with a red tin roof, "
             "coffee plants on steep green slopes, a covered patio with drying coffee beans"),
}
ESTILOS = {
    "real": ("photorealistic cinematic photograph, real people, shot on 35mm lens, shallow depth of field, "
             "warm natural light, film grain, highly detailed"),
    "dibujo": ("warm hand-drawn digital illustration, clean confident line art, soft painterly shading, rich warm "
               "colors, expressive faces, graphic novel style"),
}
SIEMPRE = "no text, no letters, no words, no watermark, no logo"

_candado = threading.Lock()
_pedidas = [0]
_sin_cupo = []


class SinCupo(Exception):
    pass


def _pedir(prompt, refs=(), semilla=11):
    if _sin_cupo:
        raise SinCupo("sin cupo")
    with _candado:
        _pedidas[0] += 1
        if _pedidas[0] > MAXIMO:
            raise SinCupo(f"ya pedí {MAXIMO} en esta ejecución")
    cuenta = os.environ["CLOUDFLARE_ACCOUNT_ID"].strip()
    url = f"https://api.cloudflare.com/client/v4/accounts/{cuenta}/ai/run/{MODELO}"
    frontera = "----fichas" + hashlib.sha1(f"{prompt}{semilla}".encode()).hexdigest()[:16]
    cuerpo = b""
    for nombre, valor in (("prompt", f"{prompt[:1990]} #{semilla}"), ("width", "1024"), ("height", "1024")):
        cuerpo += f'--{frontera}\r\nContent-Disposition: form-data; name="{nombre}"\r\n\r\n{valor}\r\n'.encode()
    for i, img in enumerate(refs):
        chica = img.copy()
        chica.thumbnail((500, 500))  # el modelo pide referencias de menos de 512x512
        b = io.BytesIO()
        chica.save(b, "PNG")
        cuerpo += (f'--{frontera}\r\nContent-Disposition: form-data; name="input_image_{i}"; filename="r{i}.png"\r\n'
                   "Content-Type: image/png\r\n\r\n").encode() + b.getvalue() + b"\r\n"
    cuerpo += f"--{frontera}--\r\n".encode()
    req = urllib.request.Request(url, data=cuerpo, method="POST", headers={
        "Authorization": "Bearer " + os.environ["CLOUDFLARE_API_TOKEN"].strip(),
        "Content-Type": f"multipart/form-data; boundary={frontera}"})
    for intento in range(2):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                datos = json.loads(r.read().decode("utf-8"))
            return Image.open(io.BytesIO(base64.b64decode(datos["result"]["image"]))).convert("RGB")
        except urllib.error.HTTPError as e:
            texto = e.read()[:300].decode("utf-8", "replace")
            if e.code in (401, 403, 429) or "neuron" in texto.lower():
                if not _sin_cupo:
                    _sin_cupo.append(True)
                    print(f"  (fichas: Cloudflare sin cupo o sin permiso [{e.code}: {texto[:160]}])", flush=True)
                raise SinCupo(texto) from None
            error = f"HTTP {e.code}: {texto[:150]}"
        except Exception as e:  # red o respuesta rara: un reintento
            error = f"{type(e).__name__}: {str(e)[:150]}"
    raise RuntimeError(error)


def _intento(f, *a, **k):
    try:
        return f(*a, **k)
    except SinCupo:
        return None
    except Exception as e:
        print(f"  (fichas: imagen fallida: {str(e)[:160]})", flush=True)
        return None


def varias(prompts, clave_marca, personajes=None, semilla=7, visual="real", lugar=None):
    """Como imagenes.varias, pero con personajes y lugar fijos. Devuelve lista de PIL o None."""
    personajes = personajes or {}
    if not prompts or not (os.environ.get("CLOUDFLARE_ACCOUNT_ID") and os.environ.get("CLOUDFLARE_API_TOKEN")):
        return [None] * len(prompts)
    estilo = f"{ESTILOS.get(visual, ESTILOS['real'])}, {SIEMPRE}"
    lugar = lugar or LUGARES.get(clave_marca, LUGARES["cartas"])

    usados = []
    for p in prompts:
        for n in re.findall(r"\{(\w+)\}", p):
            if n in personajes and n not in usados:
                usados.append(n)

    # 1) Fichas (en paralelo): un retrato por personaje y el lugar vacío
    def ficha(n):
        return _intento(_pedir, f"character reference portrait, waist-up, facing camera, neutral expression, "
                                f"{personajes[n]}, standing in {lugar}. {estilo}", (), semilla + 101 + usados.index(n))
    with ThreadPoolExecutor(max_workers=4) as ex:
        fut_lugar = ex.submit(_intento, _pedir, f"wide establishing shot of {lugar}, empty, no people. {estilo}",
                              (), semilla + 100)
        fichas = dict(zip(usados, ex.map(ficha, usados)))
        img_lugar = fut_lugar.result()
    print(f"  fichas: {sum(1 for v in fichas.values() if v)}/{len(usados)} personajes, "
          f"lugar {'sí' if img_lugar else 'no'}", flush=True)

    # 2) Tomas con referencias
    def toma(i, p):
        nombres = [n for n in dict.fromkeys(re.findall(r"\{(\w+)\}", p)) if n in personajes]
        refs, texto = [], p
        for n in nombres:
            if fichas.get(n) is not None and len(refs) < 3:
                texto = texto.replace("{" + n + "}", f"the person from image {len(refs)} ({personajes[n]})")
                refs.append(fichas[n])
            else:
                texto = texto.replace("{" + n + "}", personajes[n])
        extra = "Keep the same faces, hair and clothes as the reference images." if refs else ""
        if img_lugar is not None:
            texto += f", inside the place from image {len(refs)}"
            refs.append(img_lugar)
            extra += " Keep the same place, walls, lights and furniture as the place reference."
        img = _intento(_pedir, f"{texto}. {extra} {estilo}", refs, semilla + i)
        if img is None and not nombres:  # sin gente y sin cupo: banco de fotos
            img = imagenes.una(f"{p}. {estilo}", semilla + i,
                               (imagenes.palabras_clave(p, personajes, clave_marca), personajes, clave_marca))
        return img

    with ThreadPoolExecutor(max_workers=4) as ex:
        return list(ex.map(lambda ip: toma(*ip), enumerate(prompts)))
