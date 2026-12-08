"""Director de efectos: para cada escena elige movimiento de cámara, transición, entrada de los
textos, color, partículas y fondo animado, según el ánimo de la escena. Cada video sale distinto
(la mezcla depende del guion) y nunca se repite el mismo efecto dos escenas seguidas.

El guion puede forzar cualquier cosa por escena (ver GUIONES.md):
  "animo": tension | triste | alegre | solucion | comico | dato | calma
  "movimiento", "transicion", "texto_entra", "particulas": un nombre de las listas de abajo.
"""
import hashlib
import math
import random

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

W, H = 1080, 1920

ANIMOS = ("tension", "triste", "alegre", "solucion", "comico", "dato", "calma")

# Movimientos de cámara sobre las fotos
MOVIMIENTOS = ("acercar", "alejar", "paneo_izq", "paneo_der", "subir", "bajar", "empuje", "mano", "diagonal", "giro")
# Cómo se pasa de una escena a la otra
TRANSICIONES = ("destello", "barrido", "barrido_vertical", "zoom", "glitch", "negro", "cortina", "circulo",
                "deslizar", "desenfoque")
# Cómo aparecen los textos grandes
ENTRADAS = ("pop", "caer", "deslizar", "maquina", "estirar", "sacudir")
# Lo que flota encima de la imagen
PARTICULAS = ("nada", "polvo", "chispas", "confeti", "bokeh", "lluvia")
# Fondos que se mueven (escenas sin foto)
FONDOS = ("manchas", "rayas", "puntos", "rayos")
# Estilo de los subtítulos (uno por video)
SUBTITULOS = ("pop", "caja", "rebote", "subrayado")

POR_ANIMO = {
    "tension": {"mov": ["empuje", "mano", "acercar", "giro"], "trans": ["glitch", "barrido", "zoom", "destello"],
                "texto": ["estirar", "sacudir", "pop"], "part": ["polvo", "nada"], "grado": "frio", "vineta": 0.75,
                "corte": "seco"},
    "triste": {"mov": ["alejar", "bajar", "paneo_izq", "paneo_der"], "trans": ["negro", "desenfoque"],
               "texto": ["maquina", "deslizar"], "part": ["lluvia", "polvo"], "grado": "gris", "vineta": 0.85,
               "corte": "fundido"},
    "alegre": {"mov": ["subir", "diagonal", "giro", "acercar"], "trans": ["circulo", "deslizar", "zoom", "destello"],
               "texto": ["caer", "pop", "estirar"], "part": ["confeti", "bokeh", "chispas"], "grado": "calido",
               "vineta": 0.35, "corte": "seco"},
    "solucion": {"mov": ["acercar", "subir", "diagonal", "empuje"], "trans": ["circulo", "zoom", "cortina", "desenfoque"],
                 "texto": ["deslizar", "pop", "caer"], "part": ["bokeh", "chispas"], "grado": "brillante",
                 "vineta": 0.3, "corte": "fundido"},
    "comico": {"mov": ["empuje", "mano", "giro", "diagonal"], "trans": ["barrido", "zoom", "glitch", "deslizar"],
               "texto": ["caer", "sacudir", "pop"], "part": ["nada", "bokeh"], "grado": "vivo", "vineta": 0.4,
               "corte": "seco"},
    "dato": {"mov": ["paneo_izq", "paneo_der", "acercar", "alejar"], "trans": ["cortina", "deslizar", "barrido_vertical"],
             "texto": ["maquina", "deslizar", "pop"], "part": ["nada", "polvo"], "grado": "neutro", "vineta": 0.5,
             "corte": "seco"},
    "calma": {"mov": ["paneo_izq", "paneo_der", "acercar", "alejar", "subir"], "trans": ["desenfoque", "deslizar", "negro"],
              "texto": ["deslizar", "maquina", "pop"], "part": ["polvo", "bokeh"], "grado": "neutro", "vineta": 0.5,
              "corte": "fundido"},
}

PALABRAS = {
    "tension": ["esper", "minuto", "nunca", "perd", "caro", "error", "problema", "rabia", "grit", "cobr", "deud",
                "debe", "miedo", "susto", "urgente", "furios", "bravo", "peor", "pelea", "tacha", "subió"],
    "triste": ["solo", "sola", "vací", "triste", "nadie", "se fue", "cerr", "quiebra", "llor", "no le pagó",
               "no queda", "no quedó", "nada"],
    "alegre": ["feliz", "sonr", "celebr", "fiesta", "risa", "lleno", "llena", "vendiendo", "pide dos", "volvió",
               "contento", "felic"],
    "solucion": ["solución", "con mi", "app", "carta digital", "qr", "en segundos", "fácil", "listo", "cuaderno",
                 "escane", "panel", "sin imprimir", "escrib"],
    "comico": ["jaja", "gallin", "pluma", "parlante", "escoba", "lupa", "gafas", "chism", "mono", "ni se enteró"],
    "dato": ["cuánto", "$", "pesos", "mil", "%", "cuentas", "gastos", "total"],
}

POR_TIPO = {"cta": "solucion", "chulos": "solucion", "telefono": "solucion", "precio": "solucion",
            "numero": "dato", "gancho": "tension", "burbuja": "comico"}


def adivinar_animo(e):
    if e.get("animo") in ANIMOS:
        return e["animo"]
    tipo = e.get("tipo")
    if tipo == "lista":
        return "tension" if e.get("color", "rojo") == "rojo" else "solucion"
    texto = " ".join(str(e.get(k, "")) for k in ("voz", "arriba", "centro", "texto", "nota", "titulo")).lower()
    puntos = {a: sum(texto.count(p) for p in ps) for a, ps in PALABRAS.items()}
    mejor = max(puntos, key=puntos.get)
    if puntos[mejor] > 0:
        return mejor
    return POR_TIPO.get(tipo, "calma")


def _semilla(guion):
    base = str(guion.get("fecha", "")) + str(guion.get("copy", ""))[:200] + str(len(guion.get("escenas", [])))
    return int(hashlib.sha1(base.encode("utf-8")).hexdigest()[:8], 16)


def _elegir(rng, opciones, evitar, validas):
    ops = [o for o in opciones if o in validas] or list(validas)
    libres = [o for o in ops if o not in evitar] or ops
    return rng.choice(libres)


def planear(guion):
    """Devuelve (plan_video, [plan_escena]) con todo lo que se va a usar."""
    rng = random.Random(_semilla(guion))
    video = {
        "subtitulos": guion.get("subtitulos") if guion.get("subtitulos") in SUBTITULOS else rng.choice(SUBTITULOS),
        "musica": {"bpm": rng.choice([96, 102, 108, 112, 118, 124]), "raiz": rng.choice([45, 47, 48, 50, 52, 53]),
                   "prog": rng.randrange(4)},
        "fondo": rng.choice(FONDOS),
    }
    planes, usados = [], {"mov": [], "trans": [], "texto": [], "part": [], "fondo": []}
    for e in guion["escenas"]:
        animo = adivinar_animo(e)
        pool = POR_ANIMO[animo]
        p = {"animo": animo, "grado": pool["grado"], "vineta": pool["vineta"], "corte": pool["corte"]}
        p["mov"] = e.get("movimiento") if e.get("movimiento") in MOVIMIENTOS else \
            _elegir(rng, pool["mov"], usados["mov"][-2:], MOVIMIENTOS)
        p["trans"] = e.get("transicion") if e.get("transicion") in TRANSICIONES else \
            _elegir(rng, pool["trans"], usados["trans"][-2:], TRANSICIONES)
        p["texto"] = e.get("texto_entra") if e.get("texto_entra") in ENTRADAS else \
            _elegir(rng, pool["texto"], usados["texto"][-1:], ENTRADAS)
        p["part"] = e.get("particulas") if e.get("particulas") in PARTICULAS else \
            _elegir(rng, pool["part"], usados["part"][-1:], PARTICULAS)
        p["fondo"] = _elegir(rng, FONDOS, usados["fondo"][-1:], FONDOS)
        p["sentido"] = rng.choice([-1, 1])
        p["semilla"] = rng.randrange(10 ** 6)
        for k in usados:
            usados[k].append(p[k])
        planes.append(p)
    return video, planes


def resumen(planes):
    return ", ".join(f"{p['animo']}/{p['mov']}/{p['trans']}" for p in planes)


# ------------------------------------------------------------------ utilidades
def suave(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def suave2(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def _hexc(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def desenfocar_rapido(img, f=10):
    """Desenfoque barato: se achica y se vuelve a agrandar."""
    return img.resize((max(1, W // f), max(1, H // f)), Image.BILINEAR).resize((W, H), Image.BILINEAR)


def zoom_centro(img, z, cx=W / 2, cy=H / 2):
    if z <= 1.001:
        return img
    cw, ch = W / z, H / z
    x0 = max(0, min(W - cw, cx - cw / 2)); y0 = max(0, min(H - ch, cy - ch / 2))
    return img.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch))).resize((W, H), Image.BILINEAR)


# ------------------------------------------------------------------ color de las fotos
_GRADOS = {
    # (multiplicador R, G, B), saturación, contraste, brillo
    "frio": ((0.92, 1.0, 1.12), 0.85, 1.15, 0.97),
    "gris": ((0.95, 0.98, 1.05), 0.45, 1.05, 0.88),
    "calido": ((1.1, 1.02, 0.88), 1.2, 1.05, 1.04),
    "brillante": ((1.06, 1.04, 0.95), 1.15, 1.08, 1.1),
    "vivo": ((1.03, 1.0, 1.0), 1.35, 1.1, 1.03),
    "neutro": ((1.0, 1.0, 1.0), 1.05, 1.03, 1.0),
}
_cache_grado = {}


def limpiar_caches():
    """Se llama al empezar cada video: libera memoria y evita confundir fotos de otro video."""
    _cache_grado.clear(); _prep.clear()


def colorear(img, grado):
    k = (id(img), grado)
    if k in _cache_grado and _cache_grado[k][0] is img:
        return _cache_grado[k][1]
    mult, sat, con, bri = _GRADOS.get(grado, _GRADOS["neutro"])
    a = np.asarray(img).astype(np.float32)
    gris = a.mean(axis=2, keepdims=True)
    a = gris + (a - gris) * sat
    a = (a - 128) * con + 128
    a = a * np.array(mult, dtype=np.float32) * bri
    out = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    _cache_grado[k] = (img, out)
    return out


# ------------------------------------------------------------------ movimiento de cámara sobre la foto
LADO = 2208
_prep = {}


def _foto_grande(img):
    k = id(img)
    if k not in _prep or _prep[k][0] is not img:
        _prep[k] = (img, img.resize((LADO, LADO), Image.LANCZOS))
    return _prep[k][1]


def mover_foto(img, x, mov, sentido=1, cerca=False):
    """Recorta una ventana 9:16 de la foto que se mueve según 'mov'. x: avance 0..1 dentro de la toma."""
    src = _foto_grande(img)
    x = max(0.0, min(1.0, x))
    e = suave2(x)
    base = 1.38 if cerca else 1.0
    cx, cy, z, ang = LADO / 2, LADO / 2 - (120 if cerca else 0), base, 0.0
    if mov == "acercar":
        z = base + 0.22 * e
    elif mov == "alejar":
        z = base + 0.22 * (1 - e)
    elif mov in ("paneo_izq", "paneo_der"):
        s = -1 if mov == "paneo_izq" else 1
        z = base + 0.08
        cx += s * 330 * (e - 0.5)
    elif mov == "subir":
        z = base + 0.18
        cy += 260 * (0.5 - e)
    elif mov == "bajar":
        z = base + 0.18
        cy += 260 * (e - 0.5)
    elif mov == "empuje":
        z = base + 0.35 * suave(x * 1.6)
    elif mov == "mano":
        z = base + 0.1 + 0.03 * math.sin(x * 5)
        cx += 26 * math.sin(x * 7.3 + sentido) + 10 * math.sin(x * 23)
        cy += 22 * math.cos(x * 6.1) + 8 * math.sin(x * 19 + 1)
    elif mov == "diagonal":
        z = base + 0.15 + 0.05 * e
        cx += sentido * 240 * (e - 0.5)
        cy += 180 * (0.5 - e)
    elif mov == "giro":
        z = base + 0.25 + 0.06 * e
        ang = sentido * (-2.5 + 5 * e)
    w, h = 1242 / z, 2208 / z
    x0 = max(0, min(LADO - w, cx - w / 2)); y0 = max(0, min(LADO - h, cy - h / 2))
    if ang:
        # se recorta algo más grande, se gira y se vuelve a recortar (sin bordes negros)
        m = 1.12
        w2, h2 = w * m, h * m
        x1 = max(0, min(LADO - w2, cx - w2 / 2)); y1 = max(0, min(LADO - h2, cy - h2 / 2))
        tmp = src.crop((int(x1), int(y1), int(x1 + w2), int(y1 + h2))).resize((int(W * m), int(H * m)), Image.BILINEAR)
        tmp = tmp.rotate(ang, resample=Image.BILINEAR)
        ox, oy = (tmp.width - W) // 2, (tmp.height - H) // 2
        return tmp.crop((ox, oy, ox + W, oy + H))
    return src.crop((int(x0), int(y0), int(x0 + w), int(y0 + h))).resize((W, H), Image.BILINEAR)


# ------------------------------------------------------------------ fondos animados (escenas sin foto)
_cache_fondo = {}


def _lienzo_fondo(estilo, c1, c2, acento, semilla):
    k = (estilo, c1, c2, acento, semilla)
    if k in _cache_fondo:
        return _cache_fondo[k]
    LW, LH = 1400, 2400
    a = np.linspace(0, 1, LH)[:, None, None]
    arr = np.array(c1)[None, None, :] * (1 - a) + np.array(c2)[None, None, :] * a
    img = Image.fromarray(np.repeat(arr, LW, axis=1).astype(np.uint8))
    capa = Image.new("RGB", (LW, LH), (0, 0, 0))
    d = ImageDraw.Draw(capa)
    rng = random.Random(semilla)
    ac = tuple(int(v * 0.55) for v in acento)
    if estilo == "manchas":
        for _ in range(7):
            x, y, r = rng.randint(0, LW), rng.randint(0, LH), rng.randint(220, 520)
            d.ellipse((x - r, y - r, x + r, y + r), fill=ac)
        capa = capa.filter(ImageFilter.GaussianBlur(160))
    elif estilo == "rayas":
        for i in range(-LH, LW + LH, 140):
            d.line((i, 0, i + LH * 0.6, LH), fill=tuple(int(v * 0.35) for v in acento), width=46)
        capa = capa.filter(ImageFilter.GaussianBlur(14))
    elif estilo == "puntos":
        for yy in range(0, LH, 70):
            for xx in range(0, LW, 70):
                r = 7 + 5 * math.sin(xx * 0.01 + yy * 0.013)
                d.ellipse((xx - r, yy - r, xx + r, yy + r), fill=tuple(int(v * 0.4) for v in acento))
        capa = capa.filter(ImageFilter.GaussianBlur(2))
    else:  # rayos de luz desde abajo
        cx, cy = LW / 2, LH * 0.62
        for i in range(18):
            a0 = i * 2 * math.pi / 18
            pts = [(cx, cy), (cx + 3000 * math.cos(a0), cy + 3000 * math.sin(a0)),
                   (cx + 3000 * math.cos(a0 + 0.13), cy + 3000 * math.sin(a0 + 0.13))]
            d.polygon(pts, fill=tuple(int(v * 0.3) for v in acento))
        capa = capa.filter(ImageFilter.GaussianBlur(30))
    from PIL import ImageChops
    img = ImageChops.add(img, capa)
    _cache_fondo[k] = img
    return img


def fondo_animado(estilo, c1, c2, acento, t, semilla=1):
    """Fondo de color que nunca se queda quieto: se desplaza y respira."""
    lienzo = _lienzo_fondo(estilo, c1, c2, acento, semilla % 3)
    LW, LH = lienzo.size
    z = 1.0 + 0.05 * math.sin(t * 0.7)
    w, h = W / z, H / z
    cx = LW / 2 + 140 * math.sin(t * 0.35 + semilla)
    cy = LH / 2 + 200 * math.cos(t * 0.27 + semilla)
    x0 = max(0, min(LW - w, cx - w / 2)); y0 = max(0, min(LH - h, cy - h / 2))
    return lienzo.crop((int(x0), int(y0), int(x0 + w), int(y0 + h))).resize((W, H), Image.BILINEAR)


# ------------------------------------------------------------------ viñeta
_vinetas = {}


def vineta(img, fuerza):
    if fuerza <= 0:
        return img
    k = round(fuerza, 2)
    if k not in _vinetas:
        y, x = np.mgrid[0:H, 0:W]
        r = np.sqrt(((x - W / 2) / (W * 0.62)) ** 2 + ((y - H / 2) / (H * 0.6)) ** 2)
        a = np.clip((r - 0.55) / 0.6, 0, 1) ** 1.6 * 255 * k
        _vinetas[k] = Image.fromarray(a.astype(np.uint8), "L")
    img.paste((0, 0, 0), (0, 0, W, H), _vinetas[k])
    return img


# ------------------------------------------------------------------ partículas
def particulas(d, t, estilo, acento, semilla):
    if estilo == "nada":
        return
    rng = random.Random(semilla)
    if estilo == "polvo":
        for _ in range(38):
            x0, y0, v, r = rng.uniform(0, W), rng.uniform(0, H), rng.uniform(15, 45), rng.uniform(2, 5)
            x = (x0 + 30 * math.sin(t * 0.8 + y0)) % W
            y = (y0 - v * t) % H
            c = 160 + int(70 * math.sin(t * 2 + x0))
            d.ellipse((x - r, y - r, x + r, y + r), fill=(c, c - 10, c - 40))
    elif estilo == "chispas":
        for _ in range(30):
            x0, v, r, fase = rng.uniform(0, W), rng.uniform(120, 300), rng.uniform(3, 7), rng.uniform(0, H)
            y = H - ((fase + v * t) % H)
            x = x0 + 25 * math.sin(t * 3 + x0)
            b = 0.5 + 0.5 * math.sin(t * 9 + x0)
            col = tuple(int(255 * (0.6 + 0.4 * b) if i < 2 else 120 * b) for i in range(3))
            d.ellipse((x - r, y - r, x + r, y + r), fill=col)
    elif estilo == "confeti":
        colores = [acento, (255, 212, 59), (37, 211, 102), (255, 255, 255), (255, 90, 120), (80, 170, 255)]
        for i in range(46):
            x0, v, fase = rng.uniform(0, W), rng.uniform(160, 380), rng.uniform(0, H)
            y = (fase + v * t) % (H + 60) - 30
            x = x0 + 40 * math.sin(t * 2.4 + i)
            a = t * 4 + i
            s1, s2 = 16 * abs(math.cos(a)) + 3, 9
            d.rectangle((x - s1, y - s2, x + s1, y + s2), fill=colores[i % len(colores)])
    elif estilo == "bokeh":
        for i in range(14):
            x0, y0, r = rng.uniform(0, W), rng.uniform(0, H), rng.uniform(30, 80)
            x = x0 + 60 * math.sin(t * 0.5 + i)
            y = (y0 - 25 * t) % H
            col = tuple(min(255, int(v * 0.5 + 90)) for v in acento)
            d.ellipse((x - r, y - r, x + r, y + r), outline=col, width=3)
    elif estilo == "lluvia":
        for _ in range(60):
            x0, v, fase = rng.uniform(0, W + 200), rng.uniform(900, 1400), rng.uniform(0, H)
            y = (fase + v * t) % H
            x = x0 - 0.18 * y
            d.line((x, y, x - 10, y + 46), fill=(150, 160, 175), width=2)


# ------------------------------------------------------------------ transiciones entre escenas
DURACION_TRANS = {"negro": 0.5, "desenfoque": 0.45, "circulo": 0.45, "cortina": 0.45, "zoom": 0.4, "glitch": 0.35,
                  "destello": 0.16, "barrido": 0.32, "barrido_vertical": 0.32, "deslizar": 0.38}
SONIDO_TRANS = {"destello": "whoosh", "barrido": "whoosh", "barrido_vertical": "whoosh", "zoom": "swish",
                "glitch": "glitch", "negro": None, "cortina": "swish", "circulo": "brillo", "deslizar": "whoosh",
                "desenfoque": "swish"}


def _borroso_horizontal(img, f=12):
    return img.resize((max(1, W // f), H), Image.BILINEAR).resize((W, H), Image.BILINEAR)


def _borroso_vertical(img, f=12):
    return img.resize((W, max(1, H // f)), Image.BILINEAR).resize((W, H), Image.BILINEAR)


def transicion(estilo, viejo, nuevo, p, acento=(255, 255, 255), sentido=1):
    """Mezcla el final de la escena anterior (viejo) con el inicio de la nueva. p: 0..1."""
    p = max(0.0, min(1.0, p))
    if estilo == "destello":
        return Image.blend(nuevo, Image.new("RGB", (W, H), (255, 255, 255)), 0.7 * (1 - p))
    if estilo in ("barrido", "deslizar"):
        e = suave2(p)
        off = int(W * e) * sentido
        lienzo = Image.new("RGB", (W, H))
        lienzo.paste(viejo, (-off, 0))
        lienzo.paste(nuevo, (W * sentido - off, 0))
        if estilo == "barrido" and 0.1 < p < 0.9:
            lienzo = _borroso_horizontal(lienzo, 14)
        return lienzo
    if estilo == "barrido_vertical":
        e = suave2(p)
        off = int(H * e)
        lienzo = Image.new("RGB", (W, H))
        lienzo.paste(viejo, (0, -off))
        lienzo.paste(nuevo, (0, H - off))
        if 0.1 < p < 0.9:
            lienzo = _borroso_vertical(lienzo, 14)
        return lienzo
    if estilo == "zoom":
        if p < 0.5:
            q = p / 0.5
            img = zoom_centro(viejo, 1 + 0.8 * q * q)
            return desenfocar_rapido(img, 2 + int(8 * q)) if q > 0.3 else img
        q = (p - 0.5) / 0.5
        img = zoom_centro(nuevo, 1.6 - 0.6 * suave(q))
        return desenfocar_rapido(img, 2 + int(8 * (1 - q))) if q < 0.7 else img
    if estilo == "glitch":
        base = viejo if p < 0.35 else nuevo
        a = np.asarray(base).copy()
        fuerza = 1 - p
        rng = np.random.default_rng(int(p * 1000))
        desp = int(40 * fuerza) + 2
        a[:, :, 0] = np.roll(a[:, :, 0], desp, axis=1)
        a[:, :, 2] = np.roll(a[:, :, 2], -desp, axis=1)
        for _ in range(int(10 * fuerza) + 2):
            y = int(rng.integers(0, H - 60)); hh = int(rng.integers(20, 120))
            a[y:y + hh] = np.roll(a[y:y + hh], int(rng.integers(-120, 120)), axis=1)
        return Image.fromarray(a)
    if estilo == "negro":
        if p < 0.45:
            return Image.blend(viejo, Image.new("RGB", (W, H)), suave2(p / 0.45))
        return Image.blend(Image.new("RGB", (W, H)), nuevo, suave2((p - 0.45) / 0.55))
    if estilo == "cortina":
        e = suave2(p)
        borde = int(-200 + (W + 400) * e)
        lienzo = viejo.copy()
        lienzo.paste(nuevo.crop((0, 0, max(0, borde), H)), (0, 0))
        ImageDraw.Draw(lienzo).rectangle((borde - 70, 0, borde + 70, H), fill=acento)
        return lienzo
    if estilo == "circulo":
        r = suave(p) * math.hypot(W, H) * 0.55
        m = Image.new("L", (W, H), 0)
        ImageDraw.Draw(m).ellipse((W / 2 - r, H / 2 - r, W / 2 + r, H / 2 + r), fill=255)
        out = Image.composite(nuevo, viejo, m)
        if 0.05 < p < 0.95:
            ImageDraw.Draw(out).ellipse((W / 2 - r, H / 2 - r, W / 2 + r, H / 2 + r), outline=acento, width=14)
        return out
    if estilo == "desenfoque":
        b = 1 - abs(p - 0.5) * 2
        f = 2 + int(10 * b)
        mezcla = Image.blend(viejo, nuevo, suave2(p))
        return desenfocar_rapido(mezcla, f) if f > 3 else mezcla
    return nuevo


# ------------------------------------------------------------------ entrada de textos grandes
# plantillas.py dibuja los textos con k (0 antes, sube con rebote hasta ~1). Aquí se interpreta ese k
# según el estilo de entrada de la escena. ESTADO lo llena armar.py antes de dibujar cada escena.
ESTADO = {"texto": "pop", "t": 0.0, "fase": 0}


def entrada(s, cx, y, tam, k):
    """Devuelve (texto, cx, y, tam) ya animados, o None si todavía no se ve."""
    if k <= 0:
        return None
    estilo, t = ESTADO["texto"], ESTADO["t"]
    x = max(0.0, min(1.0, (k - 0.3) / 0.7))  # avance lineal aproximado 0..1
    flota = 6 * math.sin(t * 2.2 + ESTADO["fase"] + y * 0.01)  # nunca quieto del todo
    if estilo == "pop":
        return s, cx, y + flota, tam * min(k, 1.15)
    if estilo == "caer":
        return s, cx, y - (1 - suave(x)) * 420 + flota, tam * min(1.05, 0.9 + 0.1 * k)
    if estilo == "deslizar":
        return s, cx + (1 - suave(x)) * 900 * (1 if int(y) % 2 else -1), y + flota, tam
    if estilo == "maquina":
        n = max(1, int(round(len(s) * min(1.0, x * 1.4))))
        return s[:n], cx, y + flota, tam
    if estilo == "estirar":
        return s, cx, y + flota, tam * (1 + 0.9 * (1 - suave(x)))
    if estilo == "sacudir":
        a = 14 * (1 - x) + 3
        return s, cx + a * math.sin(t * 61 + y), y + a * math.cos(t * 47) + flota, tam * min(k, 1.1)
    return s, cx, y, tam * min(k, 1.15)
