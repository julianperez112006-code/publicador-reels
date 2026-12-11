"""Motor de videos estilo TikTok: subtítulos palabra por palabra, zooms, sacudidas,
destellos, efectos de sonido, música y voz (edge-tts).

Se usa desde crear_videos.py:  armar_video(guion, clave_marca, ruta_salida)
No necesita modelos de video: todo se dibuja con Pillow y se une con ffmpeg.
"""
import asyncio
import math
import os
import shutil
import subprocess
import tempfile
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1080, 1920, 30
SR = 44100
AQUI = os.path.dirname(os.path.abspath(__file__))

# ------------------------------------------------------------------ marcas
TEMAS = {
    "cafe": {
        "fondo": ("#3B2316", "#140B07"), "acento": "#F2B24C", "acento2": "#FBF3E6",
        "rojo": "#FF5A4A", "verde": "#43B05C", "cabecera": "#3E6B30", "pantalla": "#FBF3E6",
        "tarjeta": "#EFE3D0", "tinta": "#28190F", "voz": "es-CO-SalomeNeural",
    },
    "cartas": {
        "fondo": ("#1E2030", "#0B0C12"), "acento": "#FF6B4A", "acento2": "#F4F4F2",
        "rojo": "#FF4D4D", "verde": "#25D366", "cabecera": "#FF6B4A", "pantalla": "#FFFFFF",
        "tarjeta": "#F3F1EE", "tinta": "#1C1C1C", "voz": "es-CO-GonzaloNeural",
    },
}
BLANCO = (255, 255, 255); NEGRO = (12, 12, 12); AMARILLO = (255, 212, 59); WHATSAPP = (37, 211, 102)


def hexc(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def mezclar(a, b, k):
    return tuple(int(a[i] + (b[i] - a[i]) * k) for i in range(3))


# ------------------------------------------------------------------ fuentes
_RUTAS_FUENTE = [
    os.path.join(AQUI, "fuentes"),
    "/usr/share/fonts/truetype/google-fonts",
]
_cache_fuentes = {}


def F(tam, peso="Bold"):
    tam = max(4, int(tam))
    clave = (tam, peso)
    if clave not in _cache_fuentes:
        f = None
        for carpeta in _RUTAS_FUENTE:
            ruta = os.path.join(carpeta, f"Poppins-{peso}.ttf")
            if os.path.exists(ruta):
                f = ImageFont.truetype(ruta, tam)
                break
        if f is None:  # respaldo: DejaVu viene en casi todo Linux
            nombre = "DejaVuSans-Bold.ttf" if "Bold" in peso else "DejaVuSans.ttf"
            f = ImageFont.truetype(f"/usr/share/fonts/truetype/dejavu/{nombre}", tam)
        _cache_fuentes[clave] = f
    return _cache_fuentes[clave]


# ------------------------------------------------------------------ animación
def lim(x):
    return max(0.0, min(1.0, x))


def suave(x):
    x = lim(x)
    return 1 - (1 - x) ** 3


def rebote(x):
    x = lim(x)
    c1 = 1.70158
    return 1 + (c1 + 1) * (x - 1) ** 3 + c1 * (x - 1) ** 2


def avance(t, inicio, dur=0.45):
    return lim((t - inicio) / dur)


def pop(t, inicio, dur=0.28):
    """0 antes de empezar; luego crece con un pequeño rebote hasta 1."""
    x = avance(t, inicio, dur)
    return 0 if x <= 0 else 0.3 + 0.7 * rebote(x)


def texto_borde(d, xy, s, tam, color=BLANCO, borde=9, anchor="mm", peso="Bold"):
    d.text(xy, s, font=F(tam, peso), fill=color, anchor=anchor, stroke_width=int(borde), stroke_fill=NEGRO)


def ajustar(d, s, tam_max, ancho, peso="Bold", tam_min=40):
    """El tamaño más grande (hasta tam_max) con el que la línea cabe en 'ancho'."""
    tam = tam_max
    while tam > tam_min and d.textlength(s, font=F(tam, peso)) > ancho:
        tam -= 4
    return tam


def partir(d, s, fuente, ancho):
    lineas, linea = [], ""
    for p in s.split():
        prueba = (linea + " " + p).strip()
        if d.textlength(prueba, font=fuente) <= ancho:
            linea = prueba
        else:
            if linea:
                lineas.append(linea)
            linea = p
    if linea:
        lineas.append(linea)
    return lineas


def pildora(d, cx, cy, w, h, color):
    d.rounded_rectangle((cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2), radius=h / 2, fill=color)


def celular(d, x, y, w, h, pantalla):
    d.rounded_rectangle((x, y, x + w, y + h), radius=int(70 * w / 580), fill=(10, 10, 10))
    m = 22 * w / 580
    d.rounded_rectangle((x + m, y + m, x + w - m, y + h - m), radius=int(52 * w / 580), fill=pantalla)
    return (x + m, y + m, x + w - m, y + h - m)


def chulo(d, cx, cy, s, color):
    d.line((cx - 30 * s, cy, cx - 8 * s, cy + 24 * s, cx + 34 * s, cy - 26 * s),
           fill=color, width=max(2, int(14 * s)), joint="curve")


def equis(d, cx, cy, s, color):
    w = max(2, int(14 * s))
    d.line((cx - 26 * s, cy - 26 * s, cx + 26 * s, cy + 26 * s), fill=color, width=w)
    d.line((cx + 26 * s, cy - 26 * s, cx - 26 * s, cy + 26 * s), fill=color, width=w)


def papelito(img, cx, cy, ang, color, escala=1.0):
    w = h = int(230 * escala)
    n = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    nd = ImageDraw.Draw(n)
    nd.rectangle((0, 0, w, h), fill=color + (255,))
    for i in range(5):
        yy = int((40 + i * 36) * escala)
        nd.line((int(20 * escala), yy, int((150 + (i * 31) % 60) * escala), yy + int(6 * escala)),
                fill=(70, 60, 50, 255), width=max(2, int(6 * escala)))
    n = n.rotate(ang, expand=True, resample=Image.BICUBIC)
    img.paste(n, (int(cx - n.width / 2), int(cy - n.height / 2)), n)


def qr_dibujo(d, cx, cy, tam):
    """Un QR de adorno (no se puede escanear)."""
    n = 21; c = tam / n; x0, y0 = cx - tam / 2, cy - tam / 2; osc = (15, 15, 20)
    d.rounded_rectangle((x0 - 30, y0 - 30, x0 + tam + 30, y0 + tam + 30), radius=30, fill=BLANCO)
    for i in range(n):
        for j in range(n):
            if (i < 8 and j < 8) or (i > 12 and j < 8) or (i < 8 and j > 12):
                continue
            if (i * 7 + j * 13 + i * j) % 5 < 2:
                d.rectangle((x0 + i * c, y0 + j * c, x0 + (i + 1) * c, y0 + (j + 1) * c), fill=osc)
    for fi, fj in ((0, 0), (14, 0), (0, 14)):
        d.rectangle((x0 + fi * c, y0 + fj * c, x0 + (fi + 7) * c, y0 + (fj + 7) * c), fill=osc)
        d.rectangle((x0 + (fi + 1) * c, y0 + (fj + 1) * c, x0 + (fi + 6) * c, y0 + (fj + 6) * c), fill=BLANCO)
        d.rectangle((x0 + (fi + 2) * c, y0 + (fj + 2) * c, x0 + (fi + 5) * c, y0 + (fj + 5) * c), fill=osc)


# ------------------------------------------------------------------ voz (edge-tts)
async def _voz_async(texto, voz, velocidad):
    import edge_tts
    try:
        com = edge_tts.Communicate(texto, voz, rate=velocidad, boundary="WordBoundary")
    except TypeError:  # versiones viejas de edge-tts ya mandan WordBoundary
        com = edge_tts.Communicate(texto, voz, rate=velocidad)
    audio, palabras = bytearray(), []
    async for trozo in com.stream():
        if trozo["type"] == "audio":
            audio += trozo["data"]
        elif trozo["type"] == "WordBoundary":
            palabras.append((trozo["offset"] / 1e7, (trozo["offset"] + trozo["duration"]) / 1e7, trozo["text"]))
    return bytes(audio), palabras


def mp3_a_muestras(datos_mp3):
    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
        f.write(datos_mp3)
        ruta = f.name
    try:
        r = subprocess.run(["ffmpeg", "-v", "error", "-i", ruta, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
                           capture_output=True, check=True)
    finally:
        os.unlink(ruta)
    return np.frombuffer(r.stdout, dtype=np.int16).astype(np.float64) / 32768


_sin_voz = []  # si la voz falla una vez por falta de edge-tts, no se reintenta en cada escena


# ------------------------------------------------------------------ voz clonada (Chatterbox, licencia MIT)
# Si existe una grabación de referencia (la baja crear_videos.py desde Dropbox /voz/), la narración sale
# con esa voz. Corre en la CPU de GitHub Actions (unos 15 s de cálculo por cada segundo de audio).
# Si algo falla, se usa edge-tts como siempre.
REFERENCIAS = {}  # {"cafe": "/ruta/ref.wav", "cartas": ...}
_clon = {}


def _modelo_clon():
    if "m" not in _clon:
        import torch
        cargar = torch.load
        torch.load = lambda *a, **k: cargar(*a, **{**k, "map_location": "cpu"})
        from chatterbox.mtl_tts import ChatterboxMultilingualTTS
        _clon["m"] = ChatterboxMultilingualTTS.from_pretrained(device="cpu")
    return _clon["m"]


def _frases(texto, maximo=220):
    """Corta en frases cortas: el modelo se enreda con textos largos."""
    import re
    trozos, actual = [], ""
    for f in re.split(r"(?<=[.!?¿¡…])\s+", texto.strip()):
        if actual and len(actual) + len(f) > maximo:
            trozos.append(actual)
            actual = f
        else:
            actual = f"{actual} {f}".strip()
    if actual:
        trozos.append(actual)
    return trozos


def _recortar_silencio(m, umbral=0.01, margen=0.06):
    fuerte = np.where(np.abs(m) > umbral * max(1e-9, np.abs(m).max()))[0]
    if not len(fuerte):
        return m
    a = max(0, fuerte[0] - int(margen * SR))
    b = min(len(m), fuerte[-1] + int(margen * SR))
    return m[a:b]


def _voz_clonada(texto, referencia, velocidad):
    import torch
    m = _modelo_clon()
    partes = []
    for frase in _frases(texto, maximo=1):  # una frase por vez, como en la prueba
        # cfg_weight=0 y exaggeration=0.4: así sonó menos argentino y más fluido (Julian eligió esta prueba)
        wav = m.generate(frase, language_id="es", audio_prompt_path=referencia,
                         exaggeration=0.4, cfg_weight=0.0)
        x = wav.squeeze().detach().cpu().numpy().astype(np.float64)
        x = np.interp(np.arange(0, len(x), m.sr / SR), np.arange(len(x)), x)  # 24 kHz -> 44.1 kHz
        partes += [_recortar_silencio(x), np.zeros(int(0.18 * SR))]
    muestras = np.concatenate(partes[:-1]) if partes else None
    factor = 1.0  # sin acelerar: Julian eligió la prueba a velocidad natural ('velocidad' es solo para edge-tts)
    if muestras is not None and abs(factor - 1) > 0.01:
        crudo = (np.clip(muestras, -1, 1) * 32767).astype(np.int16).tobytes()
        r = subprocess.run(["ffmpeg", "-v", "error", "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", "-",
                            "-filter:a", f"atempo={min(2.0, max(0.5, factor)):.3f}",
                            "-f", "s16le", "-ar", str(SR), "-ac", "1", "-"], input=crudo, capture_output=True, check=True)
        muestras = np.frombuffer(r.stdout, dtype=np.int16).astype(np.float64) / 32768
    return muestras


# Cómo debe sonar lo que la voz clonada lee mal (solo cambia el audio; los subtítulos quedan igual).
PRONUNCIAR = {"QR": "cu erre", "WHATSAPP": "guásap", "APP": "ap", "IA": "i a"}


def para_pronunciar(texto):
    """'escríbame CARTA' -> 'escríbame carta' (en mayúsculas la deletrea o dice cosas raras);
    'QR' -> 'cu erre'."""
    import re

    def cambio(m):
        w = m.group(0)
        if w.upper() in PRONUNCIAR:
            return PRONUNCIAR[w.upper()]
        return w.lower() if len(w) > 1 and w.isupper() else w
    return re.sub(r"[A-Za-zÁÉÍÓÚÑÜáéíóúñü]+", cambio, texto)


def generar_voz(texto, voz, velocidad="+8%", referencia=None):
    """Devuelve (muestras, [(inicio, fin, palabra)]) o (None, None) si no hay voz disponible.
    Con 'referencia' (grabación .wav) usa la voz clonada; los tiempos por palabra quedan en None
    y armar.py los reparte."""
    if not texto.strip():
        return None, None
    if referencia and "falla" not in _clon:
        try:
            muestras = _voz_clonada(para_pronunciar(texto), referencia, velocidad)
            if muestras is not None and len(muestras):
                return muestras, None
        except Exception as e:
            _clon["falla"] = True  # no se reintenta en cada escena; esta ejecución sigue con edge-tts
            print(f"  (voz clonada falló, sigo con edge-tts: {type(e).__name__}: {str(e)[:160]})", flush=True)
    if _sin_voz:
        return None, None
    try:
        audio, palabras = asyncio.run(_voz_async(texto, voz, velocidad))
        if not audio:
            return None, None
        return mp3_a_muestras(audio), palabras
    except Exception as e:  # sin internet o sin edge-tts: el video sale igual, sin narración
        if isinstance(e, ImportError):
            _sin_voz.append(True)
        print(f"  (sin voz: {type(e).__name__}: {str(e)[:120]})", flush=True)
        return None, None


def tiempos_sin_voz(texto, inicio=0.15, por_palabra=0.36):
    ps = texto.split()
    return [(inicio + i * por_palabra, inicio + (i + 1) * por_palabra, p) for i, p in enumerate(ps)]


# ------------------------------------------------------------------ subtítulos
def grupos_subtitulos(palabras, max_palabras=4):
    """Agrupa palabras en bloques cortos (como CapCut). Corta también en . , ? !"""
    grupos, actual = [], []
    for p in palabras:
        actual.append(p)
        if len(actual) >= max_palabras or p[2][-1:] in ".,?!:":
            grupos.append(actual)
            actual = []
    if actual:
        grupos.append(actual)
    return grupos


def dibujar_subtitulos(d, t, grupos, destacadas, y=1440):
    for i, g in enumerate(grupos):
        ini = g[0][0]
        fin = grupos[i + 1][0][0] if i + 1 < len(grupos) else g[-1][1] + 0.4
        if not (ini <= t < fin):
            continue
        f = F(84)
        espacio = d.textlength(" ", font=f)
        lineas, cur, ancho = [], [], 0
        for w in g:
            ww = d.textlength(w[2], font=f)
            if cur and ancho + espacio + ww > 960:
                lineas.append(cur); cur, ancho = [], 0
            cur.append((w, ww)); ancho += (espacio if len(cur) > 1 else 0) + ww
        if cur:
            lineas.append(cur)
        for li, ln in enumerate(lineas):
            total = sum(x[1] for x in ln) + espacio * (len(ln) - 1)
            x = W / 2 - total / 2
            for (w, ww) in ln:
                k = pop(t, w[0] - 0.05, 0.16)
                if k > 0:
                    limpia = w[2].strip(".,¿?¡!:\"'").upper()
                    hablando = w[0] <= t < w[1] + 0.05
                    color = AMARILLO if (limpia in destacadas or hablando) else BLANCO
                    texto_borde(d, (x + ww / 2, y + li * 105), w[2], 84 * (0.6 + 0.4 * min(k, 1.0)), color, 10)
                x += ww + espacio
        return


# ------------------------------------------------------------------ cámara y efectos
def camara(img, t, golpes, sacudidas):
    z = 1.0
    for tg in golpes:
        if t >= tg:
            z += 0.04 * math.exp(-(t - tg) * 5)  # empujoncito suave (antes 0.09: se veía brusco)
    dx = dy = 0.0
    for ts in sacudidas:
        if ts <= t < ts + 0.35:
            a = 10 * (1 - (t - ts) / 0.35)
            dx += a * math.sin(t * 97); dy += a * math.cos(t * 83)
    if z < 1.002 and dx == 0 and dy == 0:
        return img
    cw, ch = W / z, H / z
    x0 = max(0, min(W - cw, (W - cw) / 2 + dx)); y0 = max(0, min(H - ch, (H - ch) / 2 + dy))
    return img.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch))).resize((W, H), Image.BILINEAR)


def destello(img, t, destellos):
    for tf in destellos:
        if tf <= t < tf + 0.14:
            img = Image.blend(img, Image.new("RGB", (W, H), BLANCO), 0.7 * (1 - (t - tf) / 0.14))
    return img


def _borroso(img, f):
    if f <= 1.5:
        return img
    return img.resize((max(1, int(W / f)), max(1, int(H / f))), Image.BILINEAR).resize((W, H), Image.BILINEAR)


def _zoom(img, z):
    if z <= 1.001:
        return img
    cw, ch = W / z, H / z
    x0, y0 = (W - cw) / 2, (H - ch) / 2
    return img.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch))).resize((W, H), Image.BILINEAR)


def zoom_borroso(viejo, nuevo, p):
    """Transición "zoom in" de CapCut: la escena que se va se acerca y se desenfoca, y la nueva llega
    desde ese acercamiento hasta enfocarse. p: 0..1."""
    p = lim(p)
    if p < 0.5:
        q = p / 0.5
        e = q * q
        img = _borroso(_zoom(viejo, 1 + 0.35 * e), 1 + 9 * e)
        return Image.blend(img, nuevo, 0.0) if q < 0.8 else Image.blend(img, _borroso(_zoom(nuevo, 1.35), 10), (q - 0.8) / 0.2 * 0.5)
    q = (p - 0.5) / 0.5
    e = 1 - (1 - q) ** 3
    return _borroso(_zoom(nuevo, 1.35 - 0.35 * e), 1 + 9 * (1 - e))


def transicion(estilo, viejo, nuevo, p, n=0):
    """Paso suave de una escena a otra. p: 0..1. estilo: fundido | zoom | deslizar."""
    p = lim(p)
    if estilo == "zoom":
        return zoom_borroso(viejo, nuevo, p)
    if estilo == "deslizar":  # la nueva entra deslizándose de lado (alterna izquierda/derecha)
        e = p * p * (3 - 2 * p)
        lado = 1 if n % 2 else -1
        off = int(W * e)
        lienzo = Image.new("RGB", (W, H))
        lienzo.paste(viejo, (-off * lado, 0))
        lienzo.paste(nuevo, ((W - off) * lado, 0))
        return lienzo
    return Image.blend(viejo, nuevo, suave(p))


def degradado(arriba, abajo):
    a = np.linspace(0, 1, H)[:, None, None]
    arr = np.array(arriba)[None, None, :] * (1 - a) + np.array(abajo)[None, None, :] * a
    return Image.fromarray(np.repeat(arr, W, axis=1).astype(np.uint8))


# ------------------------------------------------------------------ fondos con foto (Ken Burns)
LADO = 2208  # la foto cuadrada se agranda a esto: deja espacio para zoom y paneo en 1080x1920
_prep = {}
_mascara = None


def preparar_foto(img):
    k = id(img)
    if k not in _prep:
        _prep[k] = img.resize((LADO, LADO), Image.LANCZOS)
    return _prep[k]


def _mascara_oscura():
    """Oscurece arriba y abajo para que se lean los textos y subtítulos."""
    global _mascara
    if _mascara is None:
        y = np.arange(H)[:, None]
        a = np.zeros((H, 1))
        a = np.where(y < 380, 150 * (1 - y / 380), a)
        a = np.where(y > 1100, 210 * np.clip((y - 1100) / 520, 0, 1), a)
        a = np.maximum(a, 45)
        _mascara = Image.fromarray(np.repeat(a, W, axis=1).astype(np.uint8), "L")
    return _mascara


def fondo_foto(img, x, variante, sentido):
    """x: 0..1 avance dentro del corte. variante: 'abierta' (paneo) o 'cerca' (primer plano)."""
    src = preparar_foto(img)
    x = max(0.0, min(1.0, x))
    if variante == "cerca":
        z = 1.45 + 0.12 * x
        cx = LADO / 2 + sentido * 60 * (x - 0.5)
        cy = LADO / 2 - 140
    else:
        z = 1.0 + 0.08 * x
        cx = LADO / 2 + sentido * 300 * (x - 0.5)
        cy = LADO / 2
    w, h = 1242 / z, 2208 / z  # ventana 9:16 dentro de la foto de 2208x2208
    x0 = max(0, min(LADO - w, cx - w / 2)); y0 = max(0, min(LADO - h, cy - h / 2))
    out = src.crop((int(x0), int(y0), int(x0 + w), int(y0 + h))).resize((W, H), Image.BILINEAR)
    out.paste((0, 0, 0), (0, 0, W, H), _mascara_oscura())
    return out


# ------------------------------------------------------------------ sonido
def efectos(segundos, eventos):
    n = int(segundos * SR); sal = np.zeros(n); rng = np.random.default_rng(3)

    def poner(t0, s):
        i = int(t0 * SR)
        if 0 <= i < n:
            j = min(n, i + len(s)); sal[i:j] += s[:j - i]

    for t0, tipo in eventos:
        if tipo == "whoosh":
            L = int(0.35 * SR); st = np.arange(L) / SR
            ruido = np.convolve(rng.standard_normal(L), np.ones(12) / 12, mode="same")
            poner(t0 - 0.2, ruido * np.sin(np.pi * st / 0.35) ** 2 * 0.5)
        elif tipo == "pop":
            L = int(0.09 * SR); st = np.arange(L) / SR
            poner(t0, 0.5 * np.exp(-st * 45) * np.sin(2 * np.pi * (900 - 4000 * st) * st))
        elif tipo == "ding":
            L = int(0.7 * SR); st = np.arange(L) / SR
            s = sum(a * np.sin(2 * np.pi * f * st) for f, a in ((1568, .5), (2349, .25), (3136, .15)))
            poner(t0, 0.35 * np.exp(-st * 6) * s)
        elif tipo == "caja":
            L = int(0.5 * SR); st = np.arange(L) / SR
            s = 0.3 * np.exp(-st * 30) * rng.standard_normal(L)
            s += 0.3 * np.exp(-st * 7) * (np.sin(2 * np.pi * 2093 * st) + np.sin(2 * np.pi * 2637 * st))
            poner(t0, s)
        elif tipo == "golpe":
            L = int(0.8 * SR); st = np.arange(L) / SR
            poner(t0, 0.9 * np.exp(-st * 5) * np.sin(2 * np.pi * (40 + 90 * np.exp(-st * 20)) * st))
        elif tipo == "tic":
            L = int(0.03 * SR); st = np.arange(L) / SR
            poner(t0, 0.25 * np.exp(-st * 200) * rng.standard_normal(L))
        elif tipo == "error":
            L = int(0.3 * SR); st = np.arange(L) / SR
            poner(t0, 0.35 * np.sin(2 * np.pi * (600 * np.sin(st * 40)) * st) * np.exp(-st * 6))
    return sal


def musica(segundos, bpm=112, raiz=50):
    n = int(segundos * SR); tt = np.arange(n) / SR; sal = np.zeros(n); rng = np.random.default_rng(1)
    pulso = 60 / bpm
    prog = [0, 0, 3, 5, 0, 0, 7, 5]
    for k in range(int(segundos / pulso) + 1):
        i = int(k * pulso * SR)
        if i >= n:
            break
        L = min(n - i, int(0.4 * SR)); st = np.arange(L) / SR
        if k % 2 == 0:
            sal[i:i + L] += 0.8 * np.exp(-st * 14) * np.sin(2 * np.pi * (48 + 80 * np.exp(-st * 30)) * st)
        else:
            sal[i:i + L] += 0.3 * np.exp(-st * 25) * rng.standard_normal(L)
        for h in (0.25, 0.75):
            j = i + int(h * pulso * SR)
            if j < n:
                L2 = min(n - j, int(0.04 * SR)); s2 = np.arange(L2) / SR
                sal[j:j + L2] += 0.08 * np.exp(-s2 * 90) * rng.standard_normal(L2)
        f = 440 * 2 ** ((raiz - 12 + prog[(k // 2) % 8] - 69) / 12)
        L3 = min(n - i, int(pulso * SR)); s3 = np.arange(L3) / SR
        cuadrada = np.convolve(np.sign(np.sin(2 * np.pi * f * s3)), np.ones(20) / 20, mode="same")
        sal[i:i + L3] += 0.12 * np.exp(-s3 * 6) * cuadrada
    return sal * np.clip(np.minimum(tt / 0.3, (segundos - tt) / 0.8), 0, 1)


def mezclar_audio(ruta_wav, segundos, eventos, voz):
    m = musica(segundos)
    m = m / (np.abs(m).max() + 1e-9)
    s = efectos(segundos, eventos)
    s = s / (np.abs(s).max() + 1e-9)
    if voz is not None and np.abs(voz).max() > 0:
        v = voz / (np.abs(voz).max() + 1e-9)
        # baja la música mientras habla (envolvente suavizada de la voz)
        env = np.convolve(np.abs(v), np.ones(4410) / 4410, mode="same")
        duck = 1 - 0.7 * np.clip(env * 6, 0, 1)
        total = 0.30 * m * duck + 0.35 * s + 0.95 * v
    else:
        total = 0.45 * m + 0.55 * s
    total = np.tanh(total * 1.1) * 0.9
    with wave.open(ruta_wav, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((total * 32767).astype(np.int16).tobytes())
