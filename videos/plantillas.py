"""Plantillas de escena. Cada una recibe (datos, duración, tema) y devuelve:
  dibujar(img, d, t)   -> pinta la escena en el tiempo t (segundos desde que empieza la escena)
  eventos              -> [(t, sonido)]   sonidos: whoosh pop ding caja golpe tic error
  golpes               -> [t]             zoom de golpe
  sacudidas            -> [t]             la imagen tiembla

Ver GUIONES.md para los campos de cada plantilla.
"""
import math

import efectos
from motor import (BLANCO, NEGRO, W, WHATSAPP, F, ajustar, avance, celular, chulo, equis, hexc,
                   mezclar, papelito, partir, pildora, pop, qr_dibujo, rebote, suave, texto_borde)


def _repartir(n, dur, desde=0.3, paso_max=0.65):
    """Momentos en que aparecen n elementos, dentro de la escena."""
    if n <= 0:
        return []
    fin = max(desde + 0.2, dur * 0.7)
    paso = min(paso_max, (fin - desde) / max(1, n - 1)) if n > 1 else 0
    return [desde + i * paso for i in range(n)]


def _col(tema, nombre):
    return hexc(tema[nombre])


def _texto_grande(d, cx, y, s, tam, color, k, borde=12, ancho=960):
    if not s or k <= 0:
        return
    tam = ajustar(d, s, tam, ancho)
    r = efectos.entrada(s, cx, y, tam, k)  # pop, caer, deslizar, máquina de escribir... (según la escena)
    if r and r[0]:
        texto_borde(d, (r[1], r[2]), r[0], r[3], color, borde)


# ------------------------------------------------------------------ gancho
def gancho(datos, dur, tema):
    ac, cl = _col(tema, "acento"), _col(tema, "acento2")

    def dibujar(img, d, t):
        bob = math.sin(t * 6) * 12
        _texto_grande(d, W / 2, 330, datos.get("arriba", ""), 90, ac, pop(t, 0.0), 9)
        _texto_grande(d, W / 2, 760 + bob, datos.get("grande", ""), 220, cl, pop(t, 0.35, 0.35), 14)
        _texto_grande(d, W / 2, 960 + bob, datos.get("abajo", ""), 66, ac, pop(t, 0.8), 8)
    return dibujar, [(0.0, "golpe"), (0.35, "pop"), (0.8, "pop")], [0.35], []


def numero(datos, dur, tema):
    ac, cl = _col(tema, "acento"), _col(tema, "acento2")

    def dibujar(img, d, t):
        bob = math.sin(t * 5) * 10
        _texto_grande(d, W / 2, 560 + bob, str(datos.get("numero", "3")), 420, ac, pop(t, 0.0, 0.35), 18)
        _texto_grande(d, W / 2, 900, datos.get("palabra", ""), 120, cl, pop(t, 0.6), 12)
        _texto_grande(d, W / 2, 1060, datos.get("abajo", ""), 70, (150, 155, 165), pop(t, 1.1), 6)
    return dibujar, [(0.0, "golpe"), (0.6, "pop"), (1.1, "pop")], [0.0, 0.6], []


def burbuja(datos, dur, tema):
    roj = _col(tema, "rojo"); cl = _col(tema, "acento2"); tinta = _col(tema, "tinta")
    t_nota = min(dur * 0.55, 1.0)

    def dibujar(img, d, t):
        _texto_grande(d, W / 2, 330, datos.get("quien", ""), 80, _col(tema, "acento"), pop(t, 0.0), 9)
        k = pop(t, 0.1, 0.3)
        if k:
            texto = datos.get("texto", "")
            tam = ajustar(d, texto, 92, 640) * k
            lineas = partir(d, texto, F(tam), 640 * k) or [""]
            alto = max(220, 60 + len(lineas) * tam * 1.15) * k
            bw = 760 * k
            d.rounded_rectangle((W / 2 - bw / 2, 640 - alto / 2, W / 2 + bw / 2, 640 + alto / 2), radius=60, fill=cl)
            d.polygon([(W / 2 - 120 * k, 640 + alto / 2 - 4), (W / 2 - 40 * k, 640 + alto / 2 - 4),
                       (W / 2 - 160 * k, 640 + alto / 2 + 90 * k)], fill=cl)
            y0 = 640 - (len(lineas) - 1) * tam * 0.575
            for i, ln in enumerate(lineas):
                d.text((W / 2, y0 + i * tam * 1.15), ln, font=F(tam), fill=tinta, anchor="mm")
        _texto_grande(d, W / 2, 1010, datos.get("nota", ""), 70, roj, pop(t, t_nota), 8)
    sonido = "error" if datos.get("_animo") in ("tension", "triste") else "pop"
    return dibujar, [(0.1, "pop"), (t_nota, sonido)], [0.1, t_nota], []


# ------------------------------------------------------------------ lista de gastos / cosas
def lista(datos, dur, tema):
    items = datos.get("items", [])[:6]
    tiempos = _repartir(len(items), dur - 0.6, 0.4, 0.55)
    t_total = (tiempos[-1] + 0.5) if tiempos else 0.5
    ac, roj = _col(tema, "acento"), _col(tema, "rojo")
    color_valor = roj if datos.get("color", "rojo") == "rojo" else _col(tema, "verde")

    def dibujar(img, d, t):
        _texto_grande(d, W / 2, 280, datos.get("titulo", ""), 80, ac, 1 if t > 0.05 else 0, 9)
        alto = 145 if len(items) <= 4 else 120
        paso = alto + 30
        for i, (it, ti) in enumerate(zip(items, tiempos)):
            k = suave(avance(t, ti, 0.22))
            if k <= 0:
                continue
            nombre, valor = (it + ["", ""])[:2] if isinstance(it, list) else (str(it), "")
            x = 90 + (1 - k) * 900; y = 400 + i * paso
            d.rounded_rectangle((x, y, x + 900, y + alto), radius=34, fill=BLANCO)
            d.text((x + 45, y + alto / 2), nombre, font=F(ajustar(d, nombre, 58, 470, "Medium"), "Medium"),
                   fill=(30, 20, 15), anchor="lm")
            d.text((x + 855, y + alto / 2), valor, font=F(ajustar(d, valor, 60, 360)), fill=color_valor, anchor="rm")
        total = datos.get("total")
        k = pop(t, t_total, 0.3)
        if total and k:
            _texto_grande(d, W / 2, 400 + len(items) * paso + 90, total, 120, color_valor, k, 12)
    ev = [(ti, "caja") for ti in tiempos] + ([(t_total, "golpe")] if datos.get("total") else [])
    return dibujar, ev, tiempos + [t_total], []


# ------------------------------------------------------------------ punto numerado con dibujo
def punto(datos, dur, tema):
    ac, roj = _col(tema, "acento"), _col(tema, "rojo")
    t_x = max(0.8, dur * 0.7)
    dibujo = datos.get("dibujo", "")

    def insignia(d, t):
        k = pop(t, 0.0, 0.25)
        if k and datos.get("n"):
            r = 85 * k
            d.ellipse((W / 2 - r, 300 - r, W / 2 + r, 300 + r), fill=ac)
            d.text((W / 2, 300), str(datos["n"]), font=F(110 * k), fill=BLANCO, anchor="mm")
            if datos.get("de"):
                texto_borde(d, (W / 2 + 190, 300), f"/{datos['de']}", 60 * k, (138, 143, 153), 0)

    def dibujar(img, d, t):
        if dibujo == "pdf":
            z = 1 + 0.45 * suave(avance(t, 0.6, 1.6))
            cx, cy = W / 2 + (z - 1) * 80, 850
            pw, ph = 420 * z, 580 * z
            d.rectangle((cx - pw / 2, cy - ph / 2, cx + pw / 2, cy + ph / 2), fill=hexc("#ECECE8"))
            d.text((cx, cy - ph / 2 + 50 * z), "MENÚ", font=F(34 * z), fill=hexc("#9A9A96"), anchor="mm")
            for i in range(13):
                yy = cy - ph / 2 + (100 + i * 34) * z
                L = (0.5 + 0.4 * ((i * 37) % 10) / 10) * (pw - 80 * z)
                d.rounded_rectangle((cx - pw / 2 + 40 * z, yy, cx - pw / 2 + 40 * z + L, yy + 10 * z), radius=4,
                                    fill=hexc("#C6C6C2"))
            _texto_grande(d, W / 2, 850, "PDF", 150, ac, pop(t, 0.4), 14)
        elif dibujo == "lapicero":
            k = pop(t, 0.1, 0.3)
            if k:
                plato = datos.get("plato", "Sancocho de gallina")
                d.rounded_rectangle((120, 560, 960, 980), radius=30, fill=hexc("#FFF8E7"))
                d.text((180, 640), plato, font=F(ajustar(d, plato, 56, 740, "Medium"), "Medium"), fill=(40, 40, 40), anchor="lm")
                d.text((180, 800), datos.get("antes", "$22.000"), font=F(110), fill=(40, 40, 40), anchor="lm")
                sk = suave(avance(t, 0.6, 0.4))
                if sk:
                    pts = [(170 + i * 22, 800 + (18 if i % 2 else -18)) for i in range(int(22 * sk) + 1)]
                    if len(pts) > 1:
                        d.line(pts, fill=hexc("#1F4DB8"), width=12, joint="curve")
                hk = pop(t, 1.1, 0.3)
                if hk:
                    d.text((760, 900), datos.get("despues", "24"), font=F(100 * hk, "BoldItalic"),
                           fill=hexc("#1F4DB8"), anchor="mm")
        elif dibujo == "sinfoto":
            nombres = datos.get("platos", ["Plato del día", "Especial", "Mixto", "Combo 3"])[:4]
            for i, n in enumerate(nombres):
                k = pop(t, 0.15 + i * 0.18, 0.25)
                if k <= 0:
                    continue
                x = 120 + (i % 2) * 440; y = 520 + (i // 2) * 420; s = min(1.08, k)
                d.rounded_rectangle((x, y, x + 400 * s, y + 380 * s), radius=28, fill=hexc("#2A2D3A"))
                d.rounded_rectangle((x + 25, y + 25, x + 375 * s, y + 255 * s), radius=20, fill=hexc("#3A3E4E"))
                d.text((x + 200 * s, y + 140 * s), "?", font=F(120 * s), fill=(138, 143, 153), anchor="mm")
                d.text((x + 200 * s, y + 320 * s), n, font=F(ajustar(d, n, 40, 340, "Medium") * s, "Medium"),
                       fill=BLANCO, anchor="mm")
        elif dibujo == "papelitos":
            notas = [(300, 650, -14, "#FFE680"), (760, 600, 11, "#FFC9DE"), (520, 890, -4, "#B9F0C8"),
                     (250, 1130, 9, "#C8E1FF"), (820, 1060, -18, "#FFE680"), (560, 1240, 15, "#FFD0A8")]
            for i, (x, y, a, c) in enumerate(notas):
                k = pop(t, 0.05 + i * 0.12, 0.25)
                if k > 0:
                    papelito(img, x, y + (1 - min(1, k)) * -500, a + math.sin(t * 3 + i) * 3, hexc(c))
        elif dibujo == "reloj":
            # Marcador de "ESPERANDO" que sube rápido (como el video viral del restaurante)
            hasta = datos.get("hasta", "30:05")
            try:
                mm, ss = [int(x) for x in hasta.split(":")]
            except ValueError:
                mm, ss = 30, 5
            seg = (mm * 60 + ss) * suave(avance(t, 0.2, max(0.6, dur * 0.6)))
            d.rounded_rectangle((W / 2 - 330, 500, W / 2 + 330, 760), radius=36, fill=(30, 26, 26), outline=roj, width=8)
            d.text((W / 2, 560), "ESPERANDO", font=F(52), fill=(190, 185, 180), anchor="mm")
            d.text((W / 2, 680), f"{int(seg) // 60:02d}:{int(seg) % 60:02d}", font=F(150), fill=roj, anchor="mm")
        y_titulo = {"papelitos": 470, "reloj": 930}.get(dibujo, 1230)
        _texto_grande(d, W / 2, y_titulo, datos.get("titulo", ""), 90,
                      _col(tema, "acento2"), pop(t, 0.3), 10)
        if datos.get("equis", True):
            k = pop(t, t_x, 0.25)
            if k:
                equis(d, W / 2 + 330, 520, 2.2 * k, roj)
        insignia(d, t)
    ev = [(0.0, "pop"), (t_x, "error")] if datos.get("equis", True) else [(0.0, "pop")]
    if dibujo == "reloj":
        ev += [(0.2 + i * 0.12, "tic") for i in range(int(dur * 0.6 / 0.12))]
    return dibujar, ev, [0.0, t_x], [t_x] if datos.get("equis", True) else []


# ------------------------------------------------------------------ celular con la app / la carta
def _dinero(n):
    return "$" + f"{int(n):,}".replace(",", ".")


def telefono(datos, dur, tema):
    filas = datos.get("filas", [])[:5]
    tiempos = _repartir(len(filas), dur - 0.8, 0.6, 0.35)
    t_boton = (tiempos[-1] + 0.4) if tiempos else 0.8
    total = datos.get("total")
    ac = _col(tema, "acento"); cab = _col(tema, "cabecera"); pant = _col(tema, "pantalla")
    tarj = _col(tema, "tarjeta"); tinta = _col(tema, "tinta")
    colores = ["#C9773D", "#E2B24A", "#D9894E", "#E8556B", "#7DB35A"]

    def dibujar(img, d, t):
        kk = suave(avance(t, 0.0, 0.35)); s = 1.5 - 0.5 * rebote(avance(t, 0.0, 0.4))
        pw, ph = 540 * s, 1080 * s
        sx0, sy0, sx1, sy1 = celular(d, W / 2 - pw / 2, 190 + (1 - kk) * 900, pw, ph, pant)
        if s > 1.05:
            return
        d.rounded_rectangle((sx0, sy0, sx1, sy0 + 190), radius=52, fill=cab)
        d.rectangle((sx0, sy0 + 140, sx1, sy0 + 190), fill=cab)
        titulo = datos.get("titulo", "")
        d.text(((sx0 + sx1) / 2, sy0 + 118), titulo, font=F(ajustar(d, titulo, 38, sx1 - sx0 - 40)), fill=BLANCO, anchor="mm")
        con_foto = datos.get("circulos", True)
        for i, (fila, ti) in enumerate(zip(filas, tiempos)):
            b = pop(t, ti, 0.25)
            if b <= 0:
                continue
            nombre, valor = (fila + ["", ""])[:2]
            y = sy0 + 215 + i * 150
            d.rounded_rectangle((sx0 + 24, y, sx1 - 24, y + 132), radius=24, fill=tarj)
            xt = sx0 + 60
            if con_foto:
                r = 48 * min(1.1, b)
                d.ellipse((sx0 + 94 - r, y + 66 - r, sx0 + 94 + r, y + 66 + r), fill=hexc(colores[i % 5]))
                d.ellipse((sx0 + 94 - r * .4, y + 66 - r * .4, sx0 + 94 + r * .4, y + 66 + r * .4), fill=hexc("#FFF1DD"))
                xt = sx0 + 165
            d.text((xt, y + 44), nombre, font=F(ajustar(d, nombre, 30, sx1 - xt - 40, "Medium"), "Medium"), fill=tinta, anchor="lm")
            col = _col(tema, "rojo") if str(valor).startswith("-") else (_col(tema, "verde") if str(valor).startswith("+") else ac)
            d.text((xt, y + 94), str(valor), font=F(38 * min(1.1, b)), fill=col, anchor="lm")
        b = pop(t, t_boton, 0.3)
        if b and total:
            y = sy1 - 280
            d.rounded_rectangle((sx0 + 30, y, sx1 - 30, y + 230), radius=32, fill=cab)
            d.text(((sx0 + sx1) / 2, y + 60), total.get("etiqueta", "TOTAL"), font=F(34), fill=BLANCO, anchor="mm")
            valor = round(float(total.get("valor", 0)) * suave(avance(t, t_boton + 0.1, 1.3)) / 1000) * 1000
            d.text(((sx0 + sx1) / 2, y + 150), _dinero(valor), font=F(68 * min(1.15, b)), fill=BLANCO, anchor="mm")
        elif b and datos.get("boton"):
            pul = 1 + 0.04 * math.sin((t - t_boton) * 7)
            pildora(d, (sx0 + sx1) / 2, sy1 - 80, 430 * b * pul, 96 * b * pul, WHATSAPP)
            d.text(((sx0 + sx1) / 2, sy1 - 80), datos["boton"], font=F(30 * b * pul), fill=BLANCO, anchor="mm")
    ev = [(0.0, "whoosh")] + [(ti, "pop") for ti in tiempos] + [(t_boton, "ding")]
    if total:
        ev += [(t_boton + 0.1 + i * 0.1, "tic") for i in range(13)]
    return dibujar, ev, [0.35, t_boton], []


# ------------------------------------------------------------------ cambio de precio
def precio(datos, dur, tema):
    ac = _col(tema, "acento"); gris = (138, 143, 153); fondo_t = hexc("#2A2D3A")
    t_cambio = min(0.9, dur * 0.4)

    def dibujar(img, d, t):
        _texto_grande(d, W / 2, 380, datos.get("titulo", ""), 90, ac, pop(t, 0.05), 10)
        d.rounded_rectangle((140, 560, 940, 900), radius=36, fill=fondo_t)
        plato = datos.get("plato", "")
        d.text((210, 650), plato, font=F(ajustar(d, plato, 52, 560, "Medium"), "Medium"), fill=BLANCO, anchor="lm")
        k = avance(t, t_cambio, 0.3)
        if k < 1:
            d.text((210, 790 - suave(k) * 40), datos.get("antes", ""), font=F(100), fill=mezclar(gris, fondo_t, k), anchor="lm")
        if k > 0:
            d.text((210, 790 + (1 - suave(k)) * 40), datos.get("despues", ""), font=F(100), fill=mezclar(fondo_t, ac, k), anchor="lm")
        b = pop(t, t_cambio + 0.3, 0.25)
        if b:
            d.ellipse((800 - 60 * b, 600 - 60 * b, 800 + 60 * b, 600 + 60 * b), fill=WHATSAPP)
            chulo(d, 800, 603, 1.1 * min(b, 1.1), BLANCO)
    return dibujar, [(t_cambio, "pop"), (t_cambio + 0.3, "ding")], [t_cambio], []


# ------------------------------------------------------------------ lista de chulitos
def chulos(datos, dur, tema):
    items = datos.get("items", [])[:4]
    tiempos = _repartir(len(items), dur - 0.4, 0.25, 0.6)
    verde = _col(tema, "verde")

    def dibujar(img, d, t):
        _texto_grande(d, W / 2, 330, datos.get("titulo", ""), 88, _col(tema, "acento"), 1, 9)
        for i, (s, ti) in enumerate(zip(items, tiempos)):
            k = pop(t, ti, 0.28)
            if k <= 0:
                continue
            y = 560 + i * 210; e = min(k, 1.1)
            d.rounded_rectangle((120, y - 80, 960, y + 80), radius=40, fill=BLANCO)
            d.ellipse((150, y - 55, 260, y + 55), fill=verde)
            chulo(d, 205, y + 3, e, BLANCO)
            d.text((300, y), s, font=F(ajustar(d, s, 70, 620) * e), fill=(30, 20, 15), anchor="lm")
    return dibujar, [(ti, "pop") for ti in tiempos], tiempos, []


# ------------------------------------------------------------------ texto libre
def texto(datos, dur, tema):
    """lineas: lista de textos. Si una empieza con * sale en color de acento."""
    lineas = datos.get("lineas", [])[:5]
    tiempos = _repartir(len(lineas), dur - 0.4, 0.05, 0.5)
    y0 = 760 - (len(lineas) - 1) * 75

    def dibujar(img, d, t):
        for i, (s, ti) in enumerate(zip(lineas, tiempos)):
            color = _col(tema, "acento") if s.startswith("*") else _col(tema, "acento2")
            _texto_grande(d, W / 2, y0 + i * 150, s.lstrip("*"), 120, color, pop(t, ti, 0.3), 12)
    return dibujar, [(ti, "pop") for ti in tiempos], tiempos, []


# ------------------------------------------------------------------ cierre
def cta(datos, dur, tema):
    ac, cl = _col(tema, "acento"), _col(tema, "acento2")
    con_qr = datos.get("qr", False)

    def dibujar(img, d, t):
        if con_qr:
            a = pop(t, 0.0, 0.35)
            if a:
                qr_dibujo(d, W / 2, 470, 360 * min(a, 1.1))
            base = 830
        else:
            k = pop(t, 0.0, 0.35)
            _texto_grande(d, W / 2, 450, datos.get("grande", ""), 200, ac, k, 16)
            _texto_grande(d, W / 2, 650, datos.get("medio", ""), 170, cl, k, 16)
            base = 900
        if con_qr:
            _texto_grande(d, W / 2, base - 20, datos.get("grande", ""), 100, cl, pop(t, 0.3), 12)
            base += 170
        k = pop(t, 0.6, 0.3)
        if k and datos.get("boton"):
            pul = 1 + 0.04 * math.sin((t - 0.6) * 7)
            pildora(d, W / 2, base, 840 * k * pul, 160 * k * pul, WHATSAPP)
            b = datos["boton"]
            d.text((W / 2, base), b, font=F(ajustar(d, b, 52, 760) * k * pul), fill=BLANCO, anchor="mm")
        k = pop(t, 1.0, 0.3)
        _texto_grande(d, W / 2, base + 160, datos.get("abajo", ""), 56, BLANCO, k, 7)
        _texto_grande(d, W / 2, base + 260, datos.get("marca", ""), 58, ac, pop(t, 1.3, 0.3), 7)
    return dibujar, [(0.0, "golpe"), (0.6, "ding")], [0.0, 0.6], [0.0]


# ------------------------------------------------------------------ etiquetas (stickers)
ESTILOS_ETIQUETA = ("sello", "cinta", "globo", "neon")
_PALABRAS_TIEMPO = ("esper", "minuto", "hora", "tarde", "demora", "reloj", "tiempo", "segundo", "llevo", "lleva")


def es_reloj(marc, voz=""):
    """El cronómetro solo tiene sentido si la historia habla de tiempo/espera y trae tiempos tipo 'mm:ss'."""
    if not isinstance(marc, dict):
        return False
    if not all(":" in str(marc.get(k, "")) for k in ("desde", "hasta")):
        return False
    texto = (str(marc.get("texto", "")) + " " + voz).lower()
    return any(p in texto for p in _PALABRAS_TIEMPO)


def _estilo_etiqueta(texto, pedido=None):
    if pedido in ESTILOS_ETIQUETA:
        return pedido
    return ESTILOS_ETIQUETA[sum(map(ord, texto)) % len(ESTILOS_ETIQUETA)]


def etiqueta(img, t, texto, estilo, tema, y=300):
    """Sticker con una palabra clave. Cada estilo entra distinto y se sigue moviendo."""
    if not texto:
        return
    ac, roj, cl = _col(tema, "acento"), _col(tema, "rojo"), _col(tema, "acento2")
    from PIL import Image, ImageDraw
    tam = 74 if len(texto) <= 12 else 58
    fuente = F(tam)
    medida = ImageDraw.Draw(img).textlength(texto, font=fuente)
    if estilo == "sello":
        k = avance(t, 0.05, 0.22)
        if k <= 0:
            return
        esc = 2.4 - 1.4 * suave(k)
        ang = -9 + 1.5 * math.sin(t * 2)
        pw, ph = int(medida + 90), int(tam * 1.9)
        capa = Image.new("RGBA", (pw + 20, ph + 20), (0, 0, 0, 0))
        cd = ImageDraw.Draw(capa)
        cd.rounded_rectangle((10, 10, pw + 10, ph + 10), radius=18, outline=roj + (255,), width=10)
        cd.rounded_rectangle((26, 26, pw - 6, ph - 6), radius=12, outline=roj + (170,), width=4)
        cd.text(((pw + 20) / 2, (ph + 20) / 2), texto, font=fuente, fill=roj + (255,), anchor="mm")
        capa = capa.resize((max(1, int(capa.width * esc)), max(1, int(capa.height * esc))), Image.BILINEAR)
        capa = capa.rotate(ang, expand=True, resample=Image.BICUBIC)
        img.paste(capa, (int(W / 2 - capa.width / 2), int(y - capa.height / 2)), capa)
    elif estilo == "cinta":
        k = suave(avance(t, 0.0, 0.35))
        if k <= 0:
            return
        ang = 4 + 1.2 * math.sin(t * 1.7)
        pw, ph = int(medida + 140), int(tam * 1.7)
        capa = Image.new("RGBA", (pw, ph), ac + (255,))
        cd = ImageDraw.Draw(capa)
        for xx in range(-ph, pw, 46):
            cd.line((xx, ph, xx + ph, 0), fill=tuple(min(255, v + 25) for v in ac) + (255,), width=14)
        cd.text((pw / 2, ph / 2), texto, font=fuente, fill=NEGRO + (255,), anchor="mm")
        capa = capa.rotate(ang, expand=True, resample=Image.BICUBIC)
        x = W / 2 - capa.width / 2 + (1 - k) * -1100
        img.paste(capa, (int(x), int(y - capa.height / 2)), capa)
    elif estilo == "globo":
        k = pop(t, 0.05, 0.3)
        if k <= 0:
            return
        esc = min(k, 1.1) * (1 + 0.03 * math.sin(t * 5))
        d = ImageDraw.Draw(img)
        pw, ph = (medida + 100) * esc, tam * 1.7 * esc
        cy = y + 8 * math.sin(t * 3)
        d.rounded_rectangle((W / 2 - pw / 2 + 8, cy - ph / 2 + 10, W / 2 + pw / 2 + 8, cy + ph / 2 + 10),
                            radius=ph / 2, fill=NEGRO)
        d.rounded_rectangle((W / 2 - pw / 2, cy - ph / 2, W / 2 + pw / 2, cy + ph / 2), radius=ph / 2, fill=cl)
        d.text((W / 2, cy), texto, font=F(tam * esc), fill=_col(tema, "tinta"), anchor="mm")
    else:  # neon: letras que se encienden con parpadeo
        if t < 0.05:
            return
        d = ImageDraw.Draw(img)
        parpadeo = 0.35 if (t < 0.6 and int(t * 14) % 3 == 0) else 1.0
        brillo = (0.85 + 0.15 * math.sin(t * 9)) * parpadeo
        col = tuple(int(v * brillo) for v in ac)
        d.text((W / 2, y), texto, font=F(tam + 6), fill=col, anchor="mm", stroke_width=10,
               stroke_fill=tuple(int(v * 0.35 * brillo) for v in ac))
        d.text((W / 2, y), texto, font=F(tam + 6), fill=tuple(min(255, int(v * 0.4 + 160 * brillo)) for v in ac),
               anchor="mm")


def _reloj(d, t, marc, dur, roj):
    def seg(s, defecto):
        try:
            m, x = [int(v) for v in str(s).split(":")]
            return m * 60 + x
        except ValueError:
            return defecto
    a, b = seg(marc.get("desde", "00:00"), 0), seg(marc.get("hasta", "30:05"), 1805)
    v = a + (b - a) * suave(avance(t, 0.1, max(0.5, dur * 0.8)))
    k = pop(t, 0.0, 0.25)
    if k:
        d.rounded_rectangle((W / 2 - 250, 230, W / 2 + 250, 420), radius=30, fill=(25, 22, 22), outline=roj, width=7)
        d.text((W / 2, 275), marc.get("texto", "ESPERANDO"), font=F(40), fill=(200, 195, 190), anchor="mm")
        d.text((W / 2, 360), f"{int(v) // 60:02d}:{int(v) % 60:02d}", font=F(110), fill=roj, anchor="mm")


# ------------------------------------------------------------------ escena con fotos (historias)
def escena(datos, dur, tema):
    """Solo la(s) foto(s) de fondo + textos opcionales. Ideal para contar historias.
    arriba: texto grande arriba | centro: texto grande al medio |
    etiqueta: palabra clave como sticker (estilo_etiqueta: sello, cinta, globo, neon) |
    marcador: {"texto": "ESPERANDO", "desde": "00:00", "hasta": "30:05"} cronómetro, SOLO si la historia
    habla de esperar/tiempo; si no, se muestra como etiqueta."""
    ac, cl, roj = _col(tema, "acento"), _col(tema, "acento2"), _col(tema, "rojo")
    marc = datos.get("marcador")
    reloj = es_reloj(marc, datos.get("voz", ""))
    texto_et = str(datos.get("etiqueta") or (marc.get("texto", "") if isinstance(marc, dict) and not reloj else "")).strip()
    estilo_et = _estilo_etiqueta(texto_et, datos.get("estilo_etiqueta"))
    arriba_y = 560 if (reloj or texto_et) else 330

    def dibujar(img, d, t):
        if reloj:
            _reloj(d, t, marc, dur, roj)
        elif texto_et:
            etiqueta(img, t, texto_et, estilo_et, tema, 320)
            d = ImageDraw_(img)
        _texto_grande(d, W / 2, arriba_y, datos.get("arriba", ""), 96, cl, pop(t, 0.15), 11)
        _texto_grande(d, W / 2, 900, datos.get("centro", ""), 130, ac, pop(t, 0.35), 13)
    ev = [(0.15, "pop")] if datos.get("arriba") else []
    golpes = [0.35] if datos.get("centro") else []
    sacudidas = []
    if reloj:
        ev += [(0.1 + i * 0.12, "tic") for i in range(int(dur * 0.8 / 0.12))]
    elif texto_et:
        ev += [{"sello": (0.2, "golpe"), "cinta": (0.0, "swish"), "globo": (0.05, "pop"),
                "neon": (0.1, "brillo")}[estilo_et]]
        if estilo_et == "sello":
            golpes.append(0.2); sacudidas.append(0.2)
    return dibujar, ev, golpes, sacudidas


def ImageDraw_(img):
    from PIL import ImageDraw
    return ImageDraw.Draw(img)


PLANTILLAS = {
    "escena": escena,
    "gancho": gancho, "numero": numero, "burbuja": burbuja, "lista": lista, "punto": punto,
    "telefono": telefono, "precio": precio, "chulos": chulos, "texto": texto, "cta": cta,
}
