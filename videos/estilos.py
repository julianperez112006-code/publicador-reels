"""Variantes de estilo para que los videos no salgan todos iguales en la semana.

Todas parten del estilo de Cartas que a Julian le gusta ("clasico"): mismas plantillas, mismas
letras, mismos colores de marca, mismos efectos de sonido. Cada variante cambia solo 2 o 3 cosas
(ritmo de los cortes, forma de los subtítulos, transición, tono de las fotos), inspiradas en lo que
le funciona a la competencia (metricas/competencia-cartas.md).

En el guion:  "estilo_video": "cine"   (si no se pone o no existe, sale "clasico", igual que siempre)
Una variante con "activo": False solo se usa en las pruebas (cartas/pruebas), nunca en la cola,
hasta que Julian la apruebe.
"""
from PIL import Image, ImageDraw, ImageEnhance

from motor import AMARILLO, BLANCO, F, H, W, hexc, pop, texto_borde

ESTILOS = {
    # El de siempre. No tocar.
    "clasico": {
        "activo": True,
        "descripcion": "El de siempre: cortes cada 1,4 s, subtítulos amarillos de 4 palabras, destello blanco.",
        "corte": 1.4, "palabras": 4, "subtitulos": "clasico", "transicion": "destello",
        "sacudidas": True, "franjas": 0, "tono": None,
    },
    # Inspirado en las series "Capítulo N" de CoverManager: más calma, más cine.
    "cine": {
        "activo": False,
        "descripcion": "Más pausado y de película: franjas negras finas, cortes cada 2,2 s, fundido en vez de "
                       "destello, sin sacudidas, fotos un poco más cálidas; la palabra que suena va en coral.",
        "corte": 2.2, "palabras": 4, "subtitulos": "acento", "transicion": "fundido",
        "sacudidas": False, "franjas": 96, "tono": "calido", "fundir_cortes": True,
    },
    # Inspirado en los "3 errores" / "tier list" de Anomalia: rápido y con golpe.
    "rapido": {
        "activo": False,
        "descripcion": "Más ritmo: cortes cada 0,9 s, subtítulos de 2 palabras más grandes, mismo destello.",
        "corte": 0.9, "palabras": 2, "subtitulos": "grande", "transicion": "destello",
        "sacudidas": True, "franjas": 0, "tono": "contraste",
    },
    # Inspirado en el reel más visto de la competencia ("¡Llevo media hora aquí y nadie me atiende!"):
    # texto en pantalla tipo TikTok, en cajita blanca.
    "caja": {
        "activo": False,
        "descripcion": "Subtítulos en cajita blanca con letra oscura (estilo texto de TikTok); la palabra que "
                       "suena en coral. Cortes cada 1,6 s y fundido corto.",
        "corte": 1.6, "palabras": 3, "subtitulos": "caja", "transicion": "fundido",
        "sacudidas": True, "franjas": 0, "tono": None,
    },
}


def de(guion, permitir_pruebas=False):
    nombre = str(guion.get("estilo_video") or "clasico").strip().lower()
    est = ESTILOS.get(nombre)
    if not est or (not est["activo"] and not permitir_pruebas):
        nombre, est = "clasico", ESTILOS["clasico"]
    return nombre, est


def activos():
    return [n for n, e in ESTILOS.items() if e["activo"]]


# ------------------------------------------------------------------ tono de las fotos (una vez por foto)
def tono(img, cual):
    if not cual:
        return img
    if cual == "calido":
        img = ImageEnhance.Color(img).enhance(1.08)
        capa = Image.new("RGB", img.size, (255, 170, 90))
        return Image.blend(img, capa, 0.07)
    if cual == "contraste":
        return ImageEnhance.Contrast(ImageEnhance.Color(img).enhance(1.12)).enhance(1.08)
    return img


# ------------------------------------------------------------------ subtítulos alternativos
def _lineas(d, g, f, ancho_max=960):
    espacio = d.textlength(" ", font=f)
    lineas, cur, ancho = [], [], 0
    for w in g:
        ww = d.textlength(w[2], font=f)
        if cur and ancho + espacio + ww > ancho_max:
            lineas.append(cur); cur, ancho = [], 0
        cur.append((w, ww)); ancho += (espacio if len(cur) > 1 else 0) + ww
    if cur:
        lineas.append(cur)
    return lineas, espacio


def subtitulos(d, t, grupos, destacadas, modo, acento, y=1440):
    if not modo or modo == "clasico":
        return False  # lo dibuja motor.dibujar_subtitulos, como siempre
    color_acento = hexc(acento)
    for i, g in enumerate(grupos):
        ini = g[0][0]
        fin = grupos[i + 1][0][0] if i + 1 < len(grupos) else g[-1][1] + 0.4
        if not (ini <= t < fin):
            continue
        tam = 104 if modo == "grande" else (70 if modo == "caja" else 84)
        f = F(tam)
        lineas, espacio = _lineas(d, g, f, 900 if modo == "caja" else 960)
        alto = tam * 1.25
        if modo == "caja":
            k = pop(t, ini - 0.05, 0.2)
            if k <= 0:
                return True
            for li, ln in enumerate(lineas):
                total = sum(x[1] for x in ln) + espacio * (len(ln) - 1)
                cy = y + li * (alto + 14)
                d.rounded_rectangle((W / 2 - total / 2 - 30, cy - alto / 2 - 8, W / 2 + total / 2 + 30, cy + alto / 2 + 8),
                                    radius=22, fill=(255, 255, 255))
                x = W / 2 - total / 2
                for (w, ww) in ln:
                    limpia = w[2].strip(".,¿?¡!:\"'").upper()
                    hablando = w[0] <= t < w[1] + 0.05
                    color = color_acento if (limpia in destacadas or hablando) else (20, 20, 22)
                    d.text((x + ww / 2, cy), w[2], font=f, fill=color, anchor="mm")
                    x += ww + espacio
            return True
        for li, ln in enumerate(lineas):
            total = sum(x[1] for x in ln) + espacio * (len(ln) - 1)
            x = W / 2 - total / 2
            for (w, ww) in ln:
                k = pop(t, w[0] - 0.05, 0.16)
                if k > 0:
                    limpia = w[2].strip(".,¿?¡!:\"'").upper()
                    hablando = w[0] <= t < w[1] + 0.05
                    if modo == "acento":
                        color = color_acento if hablando else (AMARILLO if limpia in destacadas else BLANCO)
                    else:
                        color = AMARILLO if (limpia in destacadas or hablando) else BLANCO
                    texto_borde(d, (x + ww / 2, y + li * alto), w[2], tam * (0.6 + 0.4 * min(k, 1.0)), color, 10)
                x += ww + espacio
        return True
    return True


# ------------------------------------------------------------------ transición y franjas
def fundido(img, t, cortes, dur=0.22):
    for tf in cortes:
        if tf <= t < tf + dur:
            return Image.blend(Image.new("RGB", (W, H), (0, 0, 0)), img, 0.35 + 0.65 * (t - tf) / dur)
    return img


def franjas(img, alto):
    if alto:
        d = ImageDraw.Draw(img)
        d.rectangle((0, 0, W, alto), fill=(0, 0, 0))
        d.rectangle((0, H - alto, W, H), fill=(0, 0, 0))
    return img
