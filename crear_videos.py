"""Crea videos a partir de guiones y los deja en la cola del publicador.

Busca en Dropbox  /<marca>/guiones/*.json  (marca = cafe o cartas). Por cada guion:
  1. arma el video vertical con voz, música, efectos y subtítulos (carpeta videos/)
  2. sube a /<marca>/cola/ el .mp4 y luego su .txt (FECHA + copy)  -> el publicador lo saca a su hora
  3. mueve el guion a /<marca>/guiones/hechos/  (o a /revisar/ si está mal escrito, con una Issue)
  4. anota el video en /metricas/creados-<marca>.md para comparar después con las métricas

Formato de los guiones: GUIONES.md. No publica nada por sí mismo.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import traceback
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "videos"))

import motor  # noqa: E402
from armar import ErrorGuion, armar_video  # noqa: E402
from comun import MARCAS, ZONA_COLOMBIA, ErrorRed, abrir_issue, limpio, log  # noqa: E402
from dropbox_api import Dropbox, ErrorDropbox  # noqa: E402
from publicar import LIMITE_COPY_IG, interpretar_fecha  # noqa: E402

MINUTOS_MAXIMOS = 50   # no empezar guiones nuevos pasado este tiempo (el resto sale en la próxima ejecución)
LINEAS_REGISTRO = 120
INICIO = time.time()


def nombre_seguro(nombre):
    base = re.sub(r"[^A-Za-z0-9_-]+", "-", nombre.rsplit(".", 1)[0]).strip("-").lower()
    return base or "video"


def leer_guion(contenido):
    try:
        guion = json.loads(contenido.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ErrorGuion(f"El JSON está mal escrito: {e}") from None
    if not isinstance(guion, dict):
        raise ErrorGuion("El guion debe ser un objeto JSON { ... }.")
    if not guion.get("fecha"):
        raise ErrorGuion("Falta 'fecha', por ejemplo \"2026-12-08 15:00\".")
    fecha = interpretar_fecha(str(guion["fecha"]))
    copy = str(guion.get("copy", "")).strip()
    if len(copy) > LIMITE_COPY_IG:
        raise ErrorGuion(f"El copy tiene {len(copy)} caracteres; Instagram acepta máximo {LIMITE_COPY_IG}.")
    return guion, fecha, copy


VOCES = ("es-MX-JorgeNeural", "es-MX-DaliaNeural")  # se alternan: un video con una y el siguiente con la otra


def siguiente_voz(db, clave):
    """La voz contraria a la del último video anotado en metricas/creados-<marca>.md."""
    try:
        filas = [l for l in db.leer_metricas(f"creados-{clave}.md").splitlines() if l.startswith("| 20")]
    except Exception:
        filas = []
    ultima = filas[-1] if filas else ""
    return VOCES[0] if "| Dalia |" in ultima else VOCES[1] if "| Jorge |" in ultima else VOCES[0]


def anotar(db, clave, nombre_video, fecha, guion, info):
    archivo = f"creados-{clave}.md"
    previo = db.leer_metricas(archivo)
    lineas = [l for l in previo.splitlines() if l.startswith("| 20")]
    tipos = " > ".join(e.get("tipo", "?") for e in guion["escenas"])
    gancho = (guion["escenas"][0].get("voz") or "").replace("|", "/")[:90]
    primera = (guion.get("copy") or "").split("\n")[0].replace("|", "/")[:70]
    lineas.append(f"| {fecha:%Y-%m-%d %H:%M} | {nombre_video} | {info['segundos']} s | "
                  f"{info.get('voz', 'sí' if info['con_voz'] else 'no')} | {tipos} | {info.get('transicion', '?')} | {gancho} | {primera} |")
    lineas = lineas[-LINEAS_REGISTRO:]
    texto = ("# Videos creados automáticamente (" + MARCAS[clave]["nombre"] + ")\n\n"
             "Compara la primera línea del copy con métricas/" + clave + ".md para ver qué plantillas, ganchos y transiciones funcionan.\n\n"
             "| Publicación | Archivo | Duración | Voz | Escenas | Transición | Gancho (voz de la 1.ª escena) | 1.ª línea del copy |\n"
             "|---|---|---|---|---|---|---|---|\n" + "\n".join(lineas) + "\n")
    db.guardar_metricas(archivo, texto)


def procesar(db, clave, entrada):
    nombre = entrada["name"]
    ruta = entrada["path_lower"]
    carpeta = f"/{clave}/guiones"
    try:
        guion, fecha, copy = leer_guion(db.descargar(ruta))
        with tempfile.TemporaryDirectory(prefix="video-") as tmp:
            salida = os.path.join(tmp, "final.mp4")
            log(f"[{clave}] Armando {nombre} ...")
            if not guion.get("voz_tts") and not guion.get("voz_clonada"):
                guion["voz_tts"] = siguiente_voz(db, clave)
            info = armar_video(guion, clave, salida, tmp)
            with open(salida, "rb") as f:
                datos = f.read()
        base = nombre_seguro(nombre)
        final = db.subir_a_cola(clave, f"{base}.mp4", datos)            # primero el video
        base_final = final.rsplit(".", 1)[0]
        texto = f"FECHA: {fecha:%Y-%m-%d %H:%M}\n{copy}\n".encode("utf-8")
        db.subir_a_cola(clave, f"{base_final}.txt", texto, renombrar=False)  # luego el .txt
        db.mover(ruta, f"{carpeta}/hechos/{nombre}")
        log(f"[{clave}] {nombre}: listo en la cola como {final} ({info['segundos']} s, "
            f"{'con voz' if info['con_voz'] else 'SIN voz'}), sale el {fecha:%Y-%m-%d %H:%M}.")
        if info.get("fotos_pedidas") and not info.get("fotos"):
            abrir_issue(f"Video sin imágenes ({clave})",
                        f"El video {final} salió con fondo de color porque Cloudflare no entregó las imágenes "
                        "(revisa los secretos CLOUDFLARE_ACCOUNT_ID y CLOUDFLARE_API_TOKEN, o el cupo gratis del día).",
                        prefijo_dedup=f"Video sin imágenes ({clave})")
        if not info["con_voz"]:
            abrir_issue(f"Video sin voz ({clave})",
                        f"El video {final} se creó sin narración porque la voz (edge-tts) no respondió. "
                        "Igual quedó en la cola con subtítulos y música. Si prefieres que no salga así, "
                        f"bórralo de /{clave}/cola antes de su hora.",
                        prefijo_dedup=f"Video sin voz ({clave})")
        try:
            anotar(db, clave, final, fecha, guion, info)
        except Exception as e:
            log(f"[{clave}] No pude anotar {final} en el registro: {limpio(e)}")
    except (ErrorGuion, ValueError) as e:
        log(f"[{clave}] {nombre}: {e}")
        db.mover(ruta, f"{carpeta}/revisar/{nombre}")
        abrir_issue(f"Guion con problema ({clave}): {nombre}",
                    f"{e}\n\nEl guion quedó en Dropbox, en {carpeta}/revisar. Corrígelo y vuélvelo a poner en "
                    f"{carpeta}. Formato: GUIONES.md.", prefijo_dedup=f"Guion con problema ({clave}): {nombre}")


AUDIO = (".wav", ".mp3", ".m4a", ".ogg", ".opus", ".aac", ".mp4", ".webm")


def preparar_voz_clonada(db):
    """Si hay una grabación en Dropbox /voz/, la narración sale con esa voz (Chatterbox).
    /voz/cafe.* o /voz/cartas.* = solo esa marca; cualquier otro audio = las dos marcas.
    Para volver a la voz de antes, basta con quitar los audios de /voz/."""
    try:
        audios = [e for e in db.listar("/voz") if e["name"].lower().endswith(AUDIO)]
    except ErrorDropbox as e:
        if "not_found" not in str(e):
            log(f"No pude revisar /voz: {limpio(e)}")
        audios = []
    if not audios and os.environ.get("VOZ_REFERENCIA_PRUEBA"):  # solo para probar (input del workflow)
        ruta = os.environ["VOZ_REFERENCIA_PRUEBA"]
        audios = [{"name": os.path.basename(ruta), "path_lower": ruta.lower()}]
    if not audios:
        return
    tmp = tempfile.mkdtemp(prefix="voz-")
    general = None
    for e in sorted(audios, key=lambda e: e["name"]):
        base = os.path.splitext(e["name"])[0].lower()
        destino = os.path.join(tmp, f"{nombre_seguro(base)}.wav")
        try:
            crudo = os.path.join(tmp, "crudo" + os.path.splitext(e["name"])[1].lower())
            with open(crudo, "wb") as f:
                f.write(db.descargar(e["path_lower"]))
            # 24 kHz mono, máximo 20 s, sin silencios al inicio
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", crudo, "-af",
                            "silenceremove=start_periods=1:start_threshold=-45dB,loudnorm",
                            "-t", "20", "-ar", "24000", "-ac", "1", destino], check=True)
        except Exception as ex:
            log(f"No pude preparar la grabación {e['name']}: {limpio(ex)}")
            continue
        if base in MARCAS:
            motor.REFERENCIAS[base] = destino
        elif general is None:
            general = destino
    for clave in MARCAS:
        if general and clave not in motor.REFERENCIAS:
            motor.REFERENCIAS[clave] = general
    if motor.REFERENCIAS:
        log("Voz clonada activa para: " + ", ".join(sorted(motor.REFERENCIAS)))


def prueba(db):
    """Arma los guiones de videos/ejemplos/ y los deja en /<marca>/pruebas/ (NO se publican)."""
    carpeta = os.path.join(os.path.dirname(os.path.abspath(__file__)), "videos", "ejemplos")
    # input "guiones" del workflow, separados por coma: rutas de Dropbox (p. ej. /cartas/guiones/hechos/x.json)
    # o nombres de archivos de videos/ejemplos/ (p. ej. prueba-fichas-real.json)
    rutas = [r.strip() for r in os.environ.get("GUIONES_PRUEBA", "").split(",") if r.strip()]
    lista = rutas or [os.path.join(carpeta, a) for a in sorted(os.listdir(carpeta)) if a.endswith(".json")]
    for ruta in lista:
        archivo = os.path.basename(ruta)
        if not archivo.endswith(".json"):
            continue
        clave = "cartas" if "cartas" in ruta else "cafe"
        if not ruta.startswith("/"):  # nombre de un ejemplo de videos/ejemplos/
            ruta = os.path.join(carpeta, ruta)
            guion = json.load(open(ruta, encoding="utf-8"))
        else:
            guion = leer_guion(db.descargar(ruta))[0] if rutas else json.load(open(ruta, encoding="utf-8"))
        with tempfile.TemporaryDirectory(prefix="video-") as tmp:
            salida = os.path.join(tmp, "final.mp4")
            log(f"[prueba] Armando {archivo} ...")
            info = armar_video(guion, clave, salida, tmp)
            with open(salida, "rb") as f:
                final = db.subir_a_cola(clave, nombre_seguro(archivo) + ".mp4", f.read(), carpeta="pruebas")
        log(f"[prueba] {archivo} -> /{clave}/pruebas/{final} ({info['segundos']} s, "
            f"{'CON voz' if info['con_voz'] else 'SIN voz'}, fotos {info['fotos']}/{info['fotos_pedidas']})")


def convertir_mov(db, ruta):
    """Un video del celular (.mov) en /<marca>/cola/ -> .mp4 (H.264 + AAC) con el mismo nombre, para que
    el publicador lo empareje con su .txt. El .mov original pasa a /<marca>/pruebas/."""
    partes = ruta.strip("/").split("/")
    if len(partes) != 3 or partes[0] not in MARCAS or partes[1] != "cola" or not partes[2].lower().endswith(".mov"):
        log(f"convertir: ruta no válida {ruta} (debe ser /<marca>/cola/<video>.mov)")
        return
    clave, nombre = partes[0], partes[2]
    with tempfile.TemporaryDirectory(prefix="mov-") as tmp:
        entrada, salida = os.path.join(tmp, "entrada.mov"), os.path.join(tmp, "salida.mp4")
        with open(entrada, "wb") as f:
            f.write(db.descargar(ruta))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", entrada, "-c:v", "libx264", "-preset", "medium",
                        "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
                        "-movflags", "+faststart", salida], check=True)
        with open(salida, "rb") as f:
            final = db.subir_a_cola(clave, nombre[:-4] + ".mp4", f.read(), renombrar=False)
    db.mover(ruta, f"/{clave}/pruebas/{nombre}")
    log(f"convertir: {nombre} -> /{clave}/cola/{final} (el .mov quedó en /{clave}/pruebas)")


def main():
    log(f"Creación de videos {datetime.now(ZONA_COLOMBIA):%Y-%m-%d %H:%M} hora Colombia")
    try:
        db = Dropbox()
    except ErrorRed as e:
        log(f"Sin conexión con Dropbox: {e}")
        return
    except ErrorDropbox as e:
        abrir_issue("Dropbox no dio acceso al creador de videos", f"{e}\n\nRevisa los secretos DROPBOX_* en GitHub.")
        return
    if os.environ.get("MODO_PRUEBA") == "true" and os.environ.get("GUIONES_PRUEBA", "").startswith("convertir:"):
        convertir_mov(db, os.environ["GUIONES_PRUEBA"][len("convertir:"):].strip())
        return
    preparar_voz_clonada(db)
    if os.environ.get("MODO_PRUEBA") == "true":
        prueba(db)
        return
    for clave in MARCAS:
        try:
            archivos = [e for e in db.listar(f"/{clave}/guiones") if e["name"].lower().endswith(".json")]
        except ErrorDropbox as e:
            if "not_found" in str(e):
                log(f"[{clave}] No existe la carpeta /{clave}/guiones (créala en Dropbox para usarla).")
                continue
            raise
        if not archivos:
            log(f"[{clave}] No hay guiones nuevos.")
        for entrada in sorted(archivos, key=lambda e: e["name"]):
            if time.time() - INICIO > MINUTOS_MAXIMOS * 60:
                log("Se acabó el tiempo de esta ejecución; los guiones que faltan salen en la próxima.")
                return
            try:
                procesar(db, clave, entrada)
            except Exception:
                log(f"[{clave}] Error inesperado con {entrada['name']}:\n{limpio(traceback.format_exc())}")
                abrir_issue(f"Error inesperado al crear videos ({clave})",
                            f"Guion: {entrada['name']} (sigue en /{clave}/guiones; se reintenta en la próxima ejecución)"
                            f"\n\n```\n{limpio(traceback.format_exc())[-1500:]}\n```",
                            prefijo_dedup=f"Error inesperado al crear videos ({clave})")


if __name__ == "__main__":
    main()
    sys.exit(0)
