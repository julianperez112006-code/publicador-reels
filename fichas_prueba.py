"""Prueba de fotos con personajes fijos (FLUX.2 klein + imágenes de referencia).

1. Crea una "ficha" de Don Ricardo, de Camila y del restaurante (sin gente).
2. Pide 3 tomas de una misma escena pasando esas fichas como referencia (input_image_0..2),
   para que salgan las mismas caras, la misma ropa y el mismo lugar.
Lo hace en dos estilos (realista y dibujado) y sube todo a /cartas/pruebas/ (no publica nada).
Se lanza desde crear_videos.py con el input "guiones" = "fichas".
"""
import base64
import hashlib
import io
import json
import os
import urllib.error
import urllib.request

from PIL import Image

from comun import log

MODELO = "@cf/black-forest-labs/flux-2-klein-4b"

RICARDO = ("a Colombian restaurant owner in his fifties, grey temples, short neat grey beard, black linen shirt "
           "with rolled-up sleeves, gold watch on his left wrist")
CAMILA = ("a Colombian waitress in her twenties, black hair in a bun, dark brown apron over a white shirt, small "
          "notebook in the apron pocket")
LUGAR = ("an elegant Bogotá restaurant at night, exposed brick walls, warm hanging bulbs, dark wooden tables, "
         "plants, a bar in the background")

ESTILOS = {
    "real": "photorealistic cinematic photograph, shot on 35mm lens, shallow depth of field, warm natural light, "
            "film grain, highly detailed",
    "dibujo": "warm hand-drawn digital illustration, clean confident line art, soft painterly shading, rich warm "
              "colors, expressive faces, graphic novel style",
}
SIEMPRE = "no text, no letters, no words, no watermark, no logo"


def pedir(prompt, refs=(), semilla=11):
    cuenta = os.environ["CLOUDFLARE_ACCOUNT_ID"].strip()
    url = f"https://api.cloudflare.com/client/v4/accounts/{cuenta}/ai/run/{MODELO}"
    frontera = "----fichas" + hashlib.sha1(prompt.encode()).hexdigest()[:16]
    cuerpo = b""
    for nombre, valor in (("prompt", f"{prompt[:1990]} #{semilla}"), ("width", "1024"), ("height", "1024")):
        cuerpo += f'--{frontera}\r\nContent-Disposition: form-data; name="{nombre}"\r\n\r\n{valor}\r\n'.encode()
    for i, img in enumerate(refs):
        chica = img.copy()
        chica.thumbnail((500, 500))  # el modelo pide referencias de menos de 512x512
        b = io.BytesIO()
        chica.save(b, "PNG")
        cuerpo += (f'--{frontera}\r\nContent-Disposition: form-data; name="input_image_{i}"; filename="r{i}.png"\r\n'
                   f"Content-Type: image/png\r\n\r\n").encode() + b.getvalue() + b"\r\n"
    cuerpo += f"--{frontera}--\r\n".encode()
    req = urllib.request.Request(url, data=cuerpo, method="POST", headers={
        "Authorization": "Bearer " + os.environ["CLOUDFLARE_API_TOKEN"].strip(),
        "Content-Type": f"multipart/form-data; boundary={frontera}"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            datos = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Cloudflare {e.code}: {e.read()[:300].decode('utf-8', 'replace')}") from None
    return Image.open(io.BytesIO(base64.b64decode(datos["result"]["image"]))).convert("RGB")


def hoja(imgs, etiquetas):
    lado = 360
    out = Image.new("RGB", (lado * len(imgs), lado), (0, 0, 0))
    for i, im in enumerate(imgs):
        out.paste(im.resize((lado, lado)), (i * lado, 0))
    return out


def correr(db):
    for estilo, texto in ESTILOS.items():
        e = f"{texto}, {SIEMPRE}"
        log(f"[fichas] Estilo {estilo}: creando fichas ...")
        ricardo = pedir(f"character reference sheet portrait, waist-up, facing camera, {RICARDO}, standing in {LUGAR}. {e}")
        camila = pedir(f"character reference sheet portrait, waist-up, facing camera, {CAMILA}, standing in {LUGAR}. {e}")
        lugar = pedir(f"wide establishing shot of {LUGAR}, empty, no people. {e}")
        refs = [ricardo, camila, lugar]
        tomas = [
            "Wide shot: the waitress from image 1 rushes between crowded tables carrying several plates, stressed, "
            "inside the restaurant from image 2, full of customers on a busy saturday night",
            "Medium shot: the owner from image 0 stands behind the bar of the restaurant from image 2, watching the "
            "chaos with worried eyes, hand on his forehead",
            "Close-up: the owner from image 0 and the waitress from image 1 talk at the bar of the restaurant from "
            "image 2, she shows him her small notebook, both tired",
        ]
        fotos = []
        for i, t in enumerate(tomas, 1):
            log(f"[fichas] Estilo {estilo}: toma {i} ...")
            fotos.append(pedir(f"{t}. Keep the same faces, hair, clothes and place as the reference images. {e}",
                               refs, semilla=20 + i))
        todo = refs + fotos
        nombres = ["ficha-ricardo", "ficha-camila", "ficha-lugar", "toma-1", "toma-2", "toma-3"]
        for im, n in zip(todo, nombres):
            b = io.BytesIO()
            im.save(b, "JPEG", quality=90)
            db.subir_a_cola("cartas", f"fotos-{estilo}-{n}.jpg", b.getvalue(), carpeta="pruebas")
        b = io.BytesIO()
        hoja(todo, nombres).save(b, "JPEG", quality=88)
        final = db.subir_a_cola("cartas", f"fotos-{estilo}-RESUMEN.jpg", b.getvalue(), carpeta="pruebas")
        log(f"[fichas] Estilo {estilo} listo -> /cartas/pruebas/{final}")
