"""Convierte un guion (dict, ver GUIONES.md) en un .mp4 vertical con voz, música y subtítulos."""
import hashlib
import os
import subprocess
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

import efectos
import imagenes
import motor
from motor import FPS, H, SR, TEMAS, W, hexc
from plantillas import PLANTILLAS

DURACION_MAXIMA = 90  # segundos; los Reels cortos funcionan mejor
SEGUNDOS_POR_CORTE = 1.4  # con fotos: cambio de toma cada ~1,4 s
MAXIMO_FOTOS_GUION = 45


class ErrorGuion(ValueError):
    pass


def validar(guion):
    if not isinstance(guion, dict):
        raise ErrorGuion("El guion debe ser un objeto JSON { ... }.")
    escenas = guion.get("escenas")
    if not isinstance(escenas, list) or not escenas:
        raise ErrorGuion("Falta la lista 'escenas'.")
    for i, e in enumerate(escenas, 1):
        if not isinstance(e, dict) or e.get("tipo") not in PLANTILLAS:
            raise ErrorGuion(f"Escena {i}: 'tipo' debe ser uno de: {', '.join(PLANTILLAS)}.")


def armar_video(guion, clave_marca, salida, carpeta_tmp=None):
    """Crea el video en 'salida'. Devuelve {'segundos': .., 'con_voz': bool}."""
    validar(guion)
    tema = TEMAS[clave_marca]
    voz_tts = guion.get("voz_tts") or tema["voz"]
    velocidad = guion.get("velocidad", "+8%")
    destacadas = {p.upper() for p in guion.get("destacar", [])}
    tmp = carpeta_tmp or tempfile.mkdtemp(prefix="video-")
    # Efectos de cada escena según su ánimo (cambian de un video a otro; ver efectos.py)
    efectos.limpiar_caches(); _cache_borrosa.clear()
    plan_video, planes = efectos.planear(guion)
    guion = {**guion, "escenas": [{**e, "_animo": p["animo"]} for e, p in zip(guion["escenas"], planes)]}
    print(f"  efectos: subtítulos {plan_video['subtitulos']} | {efectos.resumen(planes)}", flush=True)

    # 0) Fotos de fondo con IA (todas de una vez, en paralelo)
    pedidas = [(i, p) for i, e in enumerate(guion["escenas"]) for p in (e["fotos"] if isinstance(e.get("fotos"), list) else [])][:MAXIMO_FOTOS_GUION]
    semilla = int(hashlib.sha1(str(guion.get("fecha", "")).encode()).hexdigest()[:6], 16) % 100000
    fotos_ok = imagenes.varias([p for _, p in pedidas], clave_marca, guion.get("estilo", ""),
                               guion.get("personajes"), semilla, guion.get("visual", "real"))
    fotos_escena = {}
    for (i, _), img in zip(pedidas, fotos_ok):
        if img is not None:
            fotos_escena.setdefault(i, []).append(img)
    total_fotos = sum(len(v) for v in fotos_escena.values())
    if pedidas:
        print(f"  fotos: {total_fotos} de {len(pedidas)} ({imagenes.resumen()['modelo'].split('/')[-1]})", flush=True)

    # 1) Voz y duración de cada escena
    escenas, inicio, palabras, trozos_voz, con_voz = [], 0.0, [], [], False
    for e in guion["escenas"]:
        texto_voz = (e.get("voz") or "").strip()
        muestras, tiempos = motor.generar_voz(texto_voz, voz_tts, velocidad) if texto_voz else (None, None)
        if muestras is not None:
            con_voz = True
            dur = len(muestras) / SR + 0.3
            if not tiempos:  # la voz salió pero sin tiempos por palabra: se reparten
                paso = (dur - 0.3) / max(1, len(texto_voz.split()))
                tiempos = [(i * paso, (i + 1) * paso, p) for i, p in enumerate(texto_voz.split())]
        else:
            tiempos = motor.tiempos_sin_voz(texto_voz)
            dur = (tiempos[-1][1] + 0.5) if tiempos else 2.0
        dur = max(dur, float(e.get("min", 1.8)))
        trozos_voz.append((inicio, muestras))
        palabras += [(inicio + a, inicio + b, p) for a, b, p in tiempos]
        dibujar, ev, golpes, sacudidas = PLANTILLAS[e["tipo"]](e, dur, tema)
        fotos = fotos_escena.get(len(escenas), [])
        cortes = max(len(fotos), round(dur / SEGUNDOS_POR_CORTE)) if fotos else 0
        if cortes > 1:
            golpes = golpes + [k * dur / cortes for k in range(1, cortes)]
        escenas.append({"inicio": inicio, "dur": dur, "dibujar": dibujar, "ev": ev,
                        "golpes": golpes, "sacudidas": sacudidas, "fotos": fotos, "cortes": cortes})
        inicio += dur
    total = inicio
    faltantes = [i for i, (o, m) in enumerate(trozos_voz, 1) if m is None and (guion["escenas"][i - 1].get("voz") or "").strip()]
    if con_voz and faltantes:
        # Unas escenas con voz y otras sin ella se ve mal: mejor reintentar en la próxima ejecución.
        raise RuntimeError(f"La voz falló en las escenas {faltantes}; se reintenta luego.")
    if total > DURACION_MAXIMA:
        raise ErrorGuion(f"El video dura {total:.0f} s; el máximo es {DURACION_MAXIMA} s. Acorta la voz.")

    # 1b) Escenas sin foto dentro de un video con fotos: llevan de fondo una foto vecina desenfocada
    #     (así ninguna escena queda en un fondo plano). Corte "fundido": sin zoom de golpe en cada cambio.
    con_fotos = [i for i, s in enumerate(escenas) if s["fotos"]]
    for i, s in enumerate(escenas):
        if not s["fotos"] and con_fotos:
            j = min(con_fotos, key=lambda c: (abs(c - i), c > i))
            s["fotos"] = [_desenfocada(escenas[j]["fotos"][-1 if j < i else 0])]
            s["cortes"] = 1
            s["prestada"] = True
        if planes[i]["corte"] == "fundido" and s["cortes"] > 1:
            cortes_t = [k * s["dur"] / s["cortes"] for k in range(1, s["cortes"])]
            s["golpes"] = [g for g in s["golpes"] if not any(abs(g - c) < 1e-6 for c in cortes_t)]

    # 2) Momentos globales de efectos
    eventos, golpes, sacudidas = [], [], []
    for i, s in enumerate(escenas):
        o = s["inicio"]
        if i > 0:
            sonido = efectos.SONIDO_TRANS.get(planes[i]["trans"])
            if sonido:
                eventos.append((o, sonido))
        eventos += [(o + t, k) for t, k in s["ev"]]
        golpes += [o + t for t in s["golpes"]]
        sacudidas += [o + t for t in s["sacudidas"]]
    grupos = motor.grupos_subtitulos(palabras)
    c1, c2 = hexc(tema["fondo"][0]), hexc(tema["fondo"][1])
    color_barra = hexc(tema["acento"])

    def toma(s, p, k, tl, largo, idx):
        """Una toma de foto: cada corte cambia de foto, de encuadre y de movimiento."""
        n = len(s["fotos"])
        foto = efectos.colorear(s["fotos"][k % n], p["grado"])
        x = (tl - k * largo) / largo
        if s.get("prestada"):
            img = efectos.mover_foto(foto, x * 0.6, "mano" if p["animo"] in ("tension", "comico") else "acercar")
        else:
            movs = efectos.POR_ANIMO[p["animo"]]["mov"]
            mov = p["mov"] if k == 0 else movs[(movs.index(p["mov"]) + k if p["mov"] in movs else k) % len(movs)]
            img = efectos.mover_foto(foto, x, mov, p["sentido"] * (1 if k % 2 == 0 else -1), cerca=(k // n) % 2 == 1)
        img.paste((0, 0, 0), (0, 0, motor.W, motor.H), motor._mascara_oscura())
        return efectos.vineta(img, p["vineta"] * 0.6)

    def pintar(idx, t):
        s, p = escenas[idx], planes[idx]
        tl = t - s["inicio"]
        efectos.ESTADO.update(texto=p["texto"], t=tl, fase=idx)
        if s["fotos"]:
            largo = s["dur"] / s["cortes"]
            k = max(0, min(s["cortes"] - 1, int(tl / largo)))
            img = toma(s, p, k, tl, largo, idx)
            dentro = tl - k * largo
            if p["corte"] == "fundido" and k > 0 and dentro < 0.25:
                img = Image.blend(toma(s, p, k - 1, tl, largo, idx), img, dentro / 0.25)
        else:
            img = efectos.fondo_animado(p["fondo"], c1, c2, color_barra, t, p["semilla"])
        d = ImageDraw.Draw(img)
        efectos.particulas(d, t, p["part"], color_barra, p["semilla"])
        s["dibujar"](img, d, tl)
        return img

    def fotograma(t):
        idx = max(i for i, s in enumerate(escenas) if s["inicio"] <= t + 1e-6)
        img = pintar(idx, t)
        if idx > 0:
            p = planes[idx]
            dt = efectos.DURACION_TRANS.get(p["trans"], 0.3)
            tl = t - escenas[idx]["inicio"]
            if tl < dt:
                img = efectos.transicion(p["trans"], pintar(idx - 1, t), img, tl / dt, color_barra, p["sentido"])
        d = ImageDraw.Draw(img)
        motor.dibujar_subtitulos(d, t, grupos, destacadas, estilo=plan_video["subtitulos"], acento=color_barra)
        img = motor.camara(img, t, golpes, sacudidas, respira=0.03)
        ImageDraw.Draw(img).rectangle((0, 0, W * t / total, 12), fill=color_barra)
        return img

    # 3) Imagen: un archivo cada 5 s, luego se unen sin recodificar
    n = int(round(total * FPS))
    partes = []
    for ci, desde in enumerate(range(0, n, 150)):
        parte = os.path.join(tmp, f"parte{ci:03d}.mp4")
        temporal = parte[:-4] + ".tmp.mp4"
        pr = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                               "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
                               "-crf", "20", "-pix_fmt", "yuv420p", temporal], stdin=subprocess.PIPE)
        for i in range(desde, min(n, desde + 150)):
            pr.stdin.write(fotograma(i / FPS).tobytes())
        pr.stdin.close()
        if pr.wait() != 0:
            raise RuntimeError("ffmpeg no pudo codificar el video")
        os.replace(temporal, parte)
        partes.append(parte)
    lista = os.path.join(tmp, "partes.txt")
    with open(lista, "w") as f:
        f.write("".join(f"file '{p}'\n" for p in partes))
    solo_imagen = os.path.join(tmp, "imagen.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lista,
                    "-c", "copy", solo_imagen], check=True)

    # 4) Sonido: voz + música (que baja cuando habla) + efectos
    voz = None
    if con_voz:
        voz = np.zeros(int(total * SR) + SR)
        for o, m in trozos_voz:
            if m is not None:
                i = int(o * SR)
                voz[i:i + len(m)] += m[:len(voz) - i]
        voz = voz[:int(total * SR)]
    wav = os.path.join(tmp, "audio.wav")
    motor.mezclar_audio(wav, total, eventos, voz, plan_video["musica"])

    temporal = salida[:-4] + ".tmp.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", solo_imagen, "-i", wav, "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", temporal],
                   check=True)
    os.replace(temporal, salida)
    return {"segundos": round(total, 1), "con_voz": con_voz, "fotos": total_fotos, "fotos_pedidas": len(pedidas),
            "efectos": efectos.resumen(planes)}


_cache_borrosa = {}


def _desenfocada(img):
    """Versión desenfocada y más oscura de una foto, para fondo de tarjetas y textos."""
    k = id(img)
    if k not in _cache_borrosa or _cache_borrosa[k][0] is not img:
        b = img.filter(ImageFilter.GaussianBlur(14))
        _cache_borrosa[k] = (img, Image.eval(b, lambda v: int(v * 0.72)))
    return _cache_borrosa[k][1]


if __name__ == "__main__":
    # Prueba local:  python3 videos/armar.py guion.json cartas salida.mp4
    import json
    import sys
    g = json.load(open(sys.argv[1], encoding="utf-8"))
    print(armar_video(g, sys.argv[2], sys.argv[3]))
