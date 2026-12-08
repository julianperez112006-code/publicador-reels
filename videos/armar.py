"""Convierte un guion (dict, ver GUIONES.md) en un .mp4 vertical con voz, música y subtítulos."""
import hashlib
import os
import subprocess
import tempfile

import numpy as np
from PIL import ImageDraw

import estilos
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


def armar_video(guion, clave_marca, salida, carpeta_tmp=None, prueba=False):
    """Crea el video en 'salida'. Devuelve {'segundos': .., 'con_voz': bool}.
    prueba=True permite estilos que aún no están aprobados (solo para cartas/pruebas)."""
    validar(guion)
    nombre_estilo, est = estilos.de(guion, permitir_pruebas=prueba)
    tema = TEMAS[clave_marca]
    voz_tts = guion.get("voz_tts") or tema["voz"]
    velocidad = guion.get("velocidad", "+8%")
    # voz clonada de Julian si hay grabación en Dropbox /voz/ (el guion puede apagarla con "voz_clonada": false)
    referencia = motor.REFERENCIAS.get(clave_marca) if guion.get("voz_clonada", True) else None
    destacadas = {p.upper() for p in guion.get("destacar", [])}
    tmp = carpeta_tmp or tempfile.mkdtemp(prefix="video-")

    # 0) Fotos de fondo con IA (todas de una vez, en paralelo)
    pedidas = [(i, p) for i, e in enumerate(guion["escenas"]) for p in (e["fotos"] if isinstance(e.get("fotos"), list) else [])][:MAXIMO_FOTOS_GUION]
    semilla = int(hashlib.sha1(str(guion.get("fecha", "")).encode()).hexdigest()[:6], 16) % 100000
    fotos_ok = imagenes.varias([p for _, p in pedidas], clave_marca, guion.get("estilo", ""),
                               guion.get("personajes"), semilla, guion.get("visual", "real"))
    fotos_escena = {}
    for (i, _), img in zip(pedidas, fotos_ok):
        if img is not None:
            fotos_escena.setdefault(i, []).append(estilos.tono(img, est["tono"]))
    total_fotos = sum(len(v) for v in fotos_escena.values())
    if pedidas:
        print(f"  fotos: {total_fotos} de {len(pedidas)} ({imagenes.resumen()['modelo'].split('/')[-1]})", flush=True)

    # 1) Voz y duración de cada escena
    escenas, inicio, palabras, trozos_voz, con_voz = [], 0.0, [], [], False
    for e in guion["escenas"]:
        texto_voz = (e.get("voz") or "").strip()
        muestras, tiempos = motor.generar_voz(texto_voz, voz_tts, velocidad, referencia) if texto_voz else (None, None)
        if muestras is not None:
            con_voz = True
            dur = len(muestras) / SR + 0.3
            if not tiempos:  # la voz salió sin tiempos por palabra (voz clonada): se reparten según lo largo
                ps = texto_voz.split()  # de cada palabra, con una pausa extra tras . , ? !
                pesos = [len(p) + 2 + (4 if p[-1] in ".,?!…:;" else 0) for p in ps]
                escala, t, tiempos = (dur - 0.3) / max(1, sum(pesos)), 0.0, []
                for p, w in zip(ps, pesos):
                    tiempos.append((t, t + w * escala, p))
                    t += w * escala
        else:
            tiempos = motor.tiempos_sin_voz(texto_voz)
            dur = (tiempos[-1][1] + 0.5) if tiempos else 2.0
        dur = max(dur, float(e.get("min", 1.8)))
        trozos_voz.append((inicio, muestras))
        palabras += [(inicio + a, inicio + b, p) for a, b, p in tiempos]
        dibujar, ev, golpes, sacudidas = PLANTILLAS[e["tipo"]](e, dur, tema)
        fotos = fotos_escena.get(len(escenas), [])
        cortes = max(len(fotos), round(dur / est["corte"])) if fotos else 0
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

    # 2) Momentos globales de efectos
    eventos, golpes, sacudidas, destellos = [], [], [], []
    for i, s in enumerate(escenas):
        o = s["inicio"]
        if i > 0:
            destellos.append(o); eventos.append((o, "whoosh"))
        eventos += [(o + t, k) for t, k in s["ev"]]
        golpes += [o + t for t in s["golpes"]]
        if est["sacudidas"]:
            sacudidas += [o + t for t in s["sacudidas"]]
    grupos = motor.grupos_subtitulos(palabras, est["palabras"])
    cortes_foto = [s["inicio"] + k * s["dur"] / s["cortes"] for s in escenas for k in range(1, s["cortes"])]
    fondo = motor.degradado(hexc(tema["fondo"][0]), hexc(tema["fondo"][1]))
    color_barra = hexc(tema["acento"])

    def fotograma(t):
        idx = max(i for i, s in enumerate(escenas) if s["inicio"] <= t + 1e-6)
        s = escenas[idx]
        tl = t - s["inicio"]
        if s["fotos"]:
            largo = s["dur"] / s["cortes"]
            k = min(s["cortes"] - 1, int(tl / largo))
            n = len(s["fotos"])
            variante = "abierta" if (k // n) % 2 == 0 else "cerca"
            img = motor.fondo_foto(s["fotos"][k % n], (tl - k * largo) / largo, variante, 1 if (k + idx) % 2 else -1)
        else:
            img = fondo.copy()
        d = ImageDraw.Draw(img)
        s["dibujar"](img, d, t - s["inicio"])
        if not estilos.subtitulos(d, t, grupos, destacadas, est["subtitulos"], tema["acento"]):
            motor.dibujar_subtitulos(d, t, grupos, destacadas)
        img = motor.camara(img, t, golpes, sacudidas)
        if est["transicion"] == "fundido":
            img = estilos.fundido(img, t, destellos + (cortes_foto if est.get("fundir_cortes") else []))
        else:
            img = motor.destello(img, t, destellos)
        if s["fotos"]:
            img = estilos.franjas(img, est["franjas"])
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
    motor.mezclar_audio(wav, total, eventos, voz)

    temporal = salida[:-4] + ".tmp.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", solo_imagen, "-i", wav, "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", temporal],
                   check=True)
    os.replace(temporal, salida)
    return {"segundos": round(total, 1), "con_voz": con_voz, "fotos": total_fotos, "fotos_pedidas": len(pedidas),
            "estilo": nombre_estilo}


if __name__ == "__main__":
    # Prueba local:  python3 videos/armar.py guion.json cartas salida.mp4
    import json
    import sys
    g = json.load(open(sys.argv[1], encoding="utf-8"))
    print(armar_video(g, sys.argv[2], sys.argv[3]))
