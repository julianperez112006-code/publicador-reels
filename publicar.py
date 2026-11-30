"""Publicador de Reels: Dropbox (cola) -> Facebook + Instagram -> TikTok + YouTube, por marca.

Se ejecuta cada hora en GitHub Actions. Cada marca (cafe, cartas) usa SOLO su Página,
su Instagram, su token y su cuenta de Buffer. Con SIMULACRO=1 solo revisa, no publica ni mueve nada.
"""
import os
import re
import sys
import time
import traceback
from datetime import datetime

import meta
import tiktok_youtube
from comun import MARCAS, ZONA_COLOMBIA, ErrorRed, abrir_issue, limpio, log
from dropbox_api import PERMISOS_DE_ENLACES, Dropbox, ErrorDropbox
from meta import ErrorConfig, ErrorMeta, ErrorPublicacion

MAX_INTENTOS = 3        # intentos fallidos "sin publicar nada" antes de mandar a revisar
DIAS_AVISO = 14         # avisar este tiempo antes de que caduque el acceso a datos de Meta
LIMITE_COPY_IG = 2200   # máximo de caracteres de Instagram
MINUTOS_PARA_NUEVOS = 12  # pasado este tiempo no se empiezan videos nuevos (el resto sale en la próxima hora)
INICIO = time.time()

# ---------------------------------------------------------------- formato del .txt
_HORA = r"(\d{1,2}):(\d{2})(?:\s*([ap])\.?\s*m\.?)?"
_ISO = re.compile(rf"^(\d{{4}})-(\d{{1,2}})-(\d{{1,2}})[ T]+{_HORA}$", re.I)
_DMY = re.compile(rf"^(\d{{1,2}})/(\d{{1,2}})/(\d{{4}})[ T,]+{_HORA}$", re.I)
_LINEA_FECHA = re.compile(r"^\s*fecha(?:\s+y\s+hora)?\s*[:=]\s*(.+?)\s*$", re.I)


def interpretar_fecha(texto):
    texto = texto.strip()
    m = _ISO.match(texto)
    if m:
        anio, mes, dia, hora, minuto, ampm = m.groups()
    else:
        m = _DMY.match(texto)
        if not m:
            raise ValueError(f"No entiendo la fecha '{texto}'. Usa 2026-12-05 14:30 o 05/12/2026 14:30.")
        dia, mes, anio, hora, minuto, ampm = m.groups()
    hora = int(hora)
    if ampm:
        if not 1 <= hora <= 12:
            raise ValueError(f"Hora inválida en '{texto}'.")
        hora = (0 if hora == 12 else hora) + (12 if ampm.lower() == "p" else 0)
    try:
        return datetime(int(anio), int(mes), int(dia), hora, int(minuto), tzinfo=ZONA_COLOMBIA)
    except ValueError:
        raise ValueError(f"Fecha u hora inexistente: '{texto}'.") from None


def leer_txt(contenido):
    """Devuelve (fecha_hora_colombia, copy). Lanza ValueError si el .txt está mal."""
    try:
        texto = contenido.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = contenido.decode("latin-1")
    lineas = texto.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for i, linea in enumerate(lineas):
        m = _LINEA_FECHA.match(linea)
        if m:
            fecha = interpretar_fecha(m.group(1))
            copy = "\n".join(lineas[:i] + lineas[i + 1:]).strip()
            if len(copy) > LIMITE_COPY_IG:
                raise ValueError(f"El copy tiene {len(copy)} caracteres; Instagram acepta máximo {LIMITE_COPY_IG}.")
            return fecha, copy
    raise ValueError("Falta la línea de fecha, por ejemplo: FECHA: 2026-12-05 14:30")


def emparejar(archivos):
    """Une cada .mp4 con su .txt del mismo nombre. {nombre_en_minusculas: {'mp4': ..., 'txt': ...}}"""
    pares = {}
    for e in archivos:
        base, _, ext = e["name"].rpartition(".")
        if base and ext.lower() in ("mp4", "txt"):
            pares.setdefault(base.lower(), {})[ext.lower()] = e
    return pares


# ---------------------------------------------------------------- mover / borrar
def finalizar(db, estado, guardar, clave, ruta_video, datos):
    """Mueve video + txt a 'publicados' o a 'revisar'. Si algo falla, queda anotado como
    pendiente y se reintenta en la próxima revisión (nunca se republica).
    No borra nada: 'publicados' lo vacía la limpieza de las 4 a.m. (Buffer necesita el video).
    Devuelve la ruta nueva del video (None si ya se había movido antes)."""
    destino = datos["destino"]
    nuevas = {}
    for ruta, nombre in ((ruta_video, datos["video"]), (datos["txt"], datos["txt_nombre"])):
        try:
            nuevas[ruta] = db.mover(ruta, f"/{clave}/{destino}/{nombre}")
        except ErrorDropbox as e:
            if "not_found" not in str(e):  # "no encontrado" = ya se había movido
                raise
    estado["pendientes"].pop(ruta_video, None)
    estado["intentos"].pop(ruta_video, None)
    guardar()
    return nuevas.get(ruta_video)


def dejar_pendiente_y_finalizar(db, estado, guardar, clave, par, destino):
    video, txt = par["mp4"], par["txt"]
    ruta = video["path_lower"]
    estado["pendientes"][ruta] = {
        "destino": destino, "video": video["name"],
        "txt": txt["path_lower"], "txt_nombre": txt["name"],
    }
    guardar()  # primero se anota; así, si algo falla, NO se vuelve a publicar
    return finalizar(db, estado, guardar, clave, ruta, estado["pendientes"][ruta])


def avisar_revisar(clave, cfg, nombre, detalle):
    abrir_issue(
        f"Revisar video ({clave}): {nombre}",
        f"Marca: {cfg['nombre']}\nVideo: {nombre}\n\n{detalle}\n\n"
        f"El video y su .txt están en Dropbox, en /{clave}/revisar. "
        f"Esa carpeta no se limpia sola. Cierra esta Issue cuando lo hayas resuelto.",
        prefijo_dedup=f"Revisar video ({clave}): {nombre}",
    )


# ---------------------------------------------------------------- Meta
def comprobar_meta(clave, cfg):
    """Devuelve el token si se puede publicar con esta marca; si no, None."""
    token = os.environ.get(cfg["token_env"], "")
    if not token:
        abrir_issue(f"Falta la llave de {cfg['nombre']}",
                    f"No existe el secreto {cfg['token_env']} en GitHub.", prefijo_dedup=f"Falta la llave de {cfg['nombre']}")
        return None
    try:
        expira = meta.verificar_marca(cfg, token)
    except ErrorConfig as e:
        abrir_issue(f"Llaves de Meta no coinciden ({clave})",
                    f"{e}\n\nNo se publicó nada de esta marca. Revisa los secretos de GitHub.",
                    prefijo_dedup=f"Llaves de Meta no coinciden ({clave})")
        return None
    except ErrorMeta as e:
        if e.acceso_vencido:
            abrir_issue("RENOVAR ACCESO DE META",
                        f"Meta rechazó el acceso de {cfg['nombre']}: {e}\n\n"
                        "No se publica nada hasta renovarlo. Sigue los pasos de RENOVAR-META.md "
                        "y al terminar cierra esta Issue.")
        else:
            log(f"[{clave}] Meta respondió con un error al comprobar las llaves: {e}")
        return None

    if expira:
        faltan = expira - time.time()
        fecha = datetime.fromtimestamp(expira, ZONA_COLOMBIA).strftime("%d/%m/%Y")
        if faltan <= 0:
            abrir_issue("RENOVAR ACCESO DE META",
                        f"El acceso a datos de Meta venció el {fecha}. No se publica nada hasta renovarlo. "
                        "Sigue los pasos de RENOVAR-META.md y al terminar cierra esta Issue.")
            return None
        if faltan <= DIAS_AVISO * 86400:
            abrir_issue(f"Aviso: el acceso de Meta vence pronto ({fecha})",
                        f"El acceso a datos de Meta vence el {fecha}. Renuévalo antes con los pasos de "
                        "RENOVAR-META.md. Cierra esta Issue cuando lo hayas hecho.",
                        prefijo_dedup="Aviso: el acceso de Meta vence pronto")
    return token


def _texto_resultado(res):
    tipo, detalle = res
    return {"ok": "salió bien",
            "seguro": f"NO salió (no quedó nada publicado): {detalle}",
            "incierto": f"no se sabe si salió: {detalle}",
            "omitido": detalle}[tipo]


# ---------------------------------------------------------------- un video
def publicar_video(db, estado, guardar, clave, cfg, token, par, copy, programada):
    video, txt = par["mp4"], par["txt"]
    ruta = video["path_lower"]
    nombre = video["name"]
    log(f"[{clave}] Publicando {nombre} ...")

    def _fallo_sin_publicar(motivo):
        n = estado["intentos"].get(ruta, 0) + 1
        if n >= MAX_INTENTOS:
            log(f"[{clave}] {nombre}: {n} fallos seguidos, se manda a revisar.")
            avisar_revisar(clave, cfg, nombre, f"Falló {n} veces seguidas sin publicar nada. Último motivo: {motivo}")
            dejar_pendiente_y_finalizar(db, estado, guardar, clave, par, "revisar")
        else:
            estado["intentos"][ruta] = n
            guardar()
            log(f"[{clave}] {nombre}: fallo {n} de {MAX_INTENTOS} (no se publicó nada). Se reintenta luego. {motivo}")

    # 1) Instagram prepara y procesa el video (todavía NO publica).
    try:
        link = db.enlace_temporal(ruta)
        contenedor = meta.ig_crear_contenedor(cfg, token, link, copy)
        meta.ig_esperar(token, contenedor)
    except Exception as e:
        _fallo_sin_publicar(f"Instagram no pudo preparar el video: {limpio(e)}")
        return

    # 2) Facebook publica.
    try:
        meta.fb_publicar(cfg, token, link, copy)
        fb = ("ok", "")
    except ErrorPublicacion as e:
        fb = ("seguro" if e.seguro else "incierto", limpio(e))
    except Exception as e:
        fb = ("incierto", limpio(e))

    # 3) Instagram publica solo si Facebook salió bien.
    if fb[0] == "ok":
        try:
            meta.ig_publicar(cfg, token, contenedor)
            ig = ("ok", "")
        except ErrorPublicacion as e:
            ig = ("incierto", limpio(e))
        except Exception as e:
            ig = ("incierto", limpio(e))
    elif fb[0] == "seguro":
        ig = ("seguro", "no se intentó porque Facebook falló antes de publicar")
    else:
        ig = ("omitido", "no se intentó porque no se sabe si Facebook ya publicó")

    if fb[0] == "ok" and ig[0] == "ok":
        log(f"[{clave}] {nombre}: publicado en Facebook e Instagram.")
        # Primero se saca de la cola; solo después se toca Buffer.
        try:
            ruta_final = dejar_pendiente_y_finalizar(db, estado, guardar, clave, par, "publicados")
        except Exception as e:
            tiktok_youtube.avisar_no_enviado(
                clave, nombre, f"{programada:%Y-%m-%d %H:%M}",
                f"Dropbox falló al mover el video a 'publicados': {limpio(e)}")
            raise
        if ruta_final:
            tiktok_youtube.enviar(db, estado, guardar, clave, cfg, ruta_final, nombre, copy, programada)
        else:
            tiktok_youtube.avisar_no_enviado(
                clave, nombre, f"{programada:%Y-%m-%d %H:%M}",
                "El video ya no estaba en la cola al terminar de publicar.")
    elif fb[0] == "seguro" and ig[0] == "seguro":
        _fallo_sin_publicar(f"Facebook: {fb[1]}")
    else:
        log(f"[{clave}] {nombre}: resultado parcial, se manda a revisar.")
        avisar_revisar(clave, cfg, nombre,
                       f"Facebook: {_texto_resultado(fb)}\nInstagram: {_texto_resultado(ig)}\n"
                       "TikTok y YouTube: no se enviaron (solo se envían si Facebook e Instagram salen bien).\n\n"
                       "Entra a la Página y al Instagram para ver qué quedó publicado antes de volver a subirlo.")
        dejar_pendiente_y_finalizar(db, estado, guardar, clave, par, "revisar")


# ---------------------------------------------------------------- una marca
def procesar_marca(db, estado, guardar, clave, cfg, ahora, simulacro):
    token = comprobar_meta(clave, cfg)
    if simulacro:
        log(f"[{clave}] Llaves de Meta: {'OK' if token else 'CON PROBLEMAS (ver arriba)'}")
        tiktok_youtube.comprobar_simulacro(clave, cfg)

    cola = f"/{clave}/cola"
    archivos = db.listar(cola)

    # Movimientos que quedaron a medias en una revisión anterior (nunca se republican).
    rutas = {e["path_lower"] for e in archivos}
    hubo_cambios = False
    for ruta, datos in list(estado["pendientes"].items()):
        if not ruta.startswith(cola + "/"):
            continue
        if simulacro:
            log(f"[{clave}] (simulacro) movimiento pendiente: {datos['video']} -> {datos['destino']}")
        elif ruta in rutas:
            log(f"[{clave}] Reintentando mover {datos['video']} -> {datos['destino']}")
            finalizar(db, estado, guardar, clave, ruta, datos)
            hubo_cambios = True
        else:
            estado["pendientes"].pop(ruta, None)
            guardar()
    if hubo_cambios:
        archivos = db.listar(cola)

    pares = emparejar(archivos)
    if not pares:
        log(f"[{clave}] Cola vacía.")
        return

    debidos = []
    for base, par in sorted(pares.items()):
        if "mp4" not in par or "txt" not in par:
            log(f"[{clave}] {base}: falta el {'.txt' if 'mp4' in par else '.mp4'}, se espera.")
            continue
        if par["mp4"]["path_lower"] in estado["pendientes"]:
            continue
        try:
            programada, copy = leer_txt(db.descargar(par["txt"]["path_lower"]))
        except ValueError as e:
            log(f"[{clave}] {par['txt']['name']}: {e}")
            if not simulacro:
                avisar_revisar(clave, cfg, par["mp4"]["name"], f"El .txt tiene un problema: {e}")
                dejar_pendiente_y_finalizar(db, estado, guardar, clave, par, "revisar")
            continue
        if programada <= ahora:
            debidos.append((programada, par, copy))
        else:
            log(f"[{clave}] {par['mp4']['name']}: programado para {programada:%Y-%m-%d %H:%M}, todavía no.")

    debidos.sort(key=lambda x: x[0])
    if simulacro:
        for programada, par, _ in debidos:
            log(f"[{clave}] (simulacro) se publicaría ahora: {par['mp4']['name']} (programado {programada:%Y-%m-%d %H:%M})")
        return
    if not debidos:
        return
    if not token:
        log(f"[{clave}] Hay {len(debidos)} video(s) por publicar, pero Meta no está disponible. Quedan en la cola.")
        return

    for programada, par, copy in debidos:
        if time.time() - INICIO > MINUTOS_PARA_NUEVOS * 60:
            log(f"[{clave}] Ya pasaron {MINUTOS_PARA_NUEVOS} minutos en esta revisión; "
                f"{par['mp4']['name']} y los siguientes salen en la próxima hora.")
            break
        try:
            publicar_video(db, estado, guardar, clave, cfg, token, par, copy, programada)
        except ErrorRed as e:
            log(f"[{clave}] Sin conexión durante {par['mp4']['name']}: {e}")
        except Exception:
            log(f"[{clave}] Error inesperado con {par['mp4']['name']}:\n{limpio(traceback.format_exc())}")
            abrir_issue(f"Error inesperado en el publicador ({clave})",
                        f"Video: {par['mp4']['name']}\n\n```\n{limpio(traceback.format_exc())[-1500:]}\n```",
                        prefijo_dedup=f"Error inesperado en el publicador ({clave})")


def main():
    simulacro = os.environ.get("SIMULACRO", "0") == "1"
    ahora = datetime.now(ZONA_COLOMBIA)
    log(f"Revisión {ahora:%Y-%m-%d %H:%M} hora Colombia{' — SIMULACRO (no se publica ni se mueve nada)' if simulacro else ''}")
    tiktok_youtube.avisar_renovacion(ahora.date())
    try:
        db = Dropbox()
        estado = db.leer_estado()
    except ErrorRed as e:
        log(f"Sin conexión con Dropbox, se reintenta en la próxima revisión: {e}")
        return
    except ErrorDropbox as e:
        abrir_issue("Dropbox no dio acceso al publicador", f"{e}\n\nRevisa los secretos DROPBOX_* en GitHub.")
        return

    def guardar():
        if not simulacro:
            db.guardar_estado(estado)

    if simulacro:
        try:
            faltan = db.permisos_de_enlaces_faltantes()
            if faltan:
                log(f"Permiso de Dropbox para TikTok/YouTube: FALTA {' y '.join(faltan)}. {PERMISOS_DE_ENLACES}")
            else:
                log("Permiso de Dropbox para TikTok/YouTube (crear enlaces): OK")
        except Exception as e:
            log(f"No pude comprobar el permiso de enlaces de Dropbox: {limpio(e)}")

    for clave, cfg in MARCAS.items():
        try:
            procesar_marca(db, estado, guardar, clave, cfg, ahora, simulacro)
        except ErrorRed as e:
            log(f"[{clave}] Sin conexión: {e}")
        except Exception:
            log(f"[{clave}] Error inesperado:\n{limpio(traceback.format_exc())}")
            abrir_issue(f"Error inesperado en el publicador ({clave})",
                        f"```\n{limpio(traceback.format_exc())[-1500:]}\n```",
                        prefijo_dedup=f"Error inesperado en el publicador ({clave})")

    # Al final, para no retrasar ningún Facebook/Instagram mientras Buffer publica.
    if not simulacro:
        tiktok_youtube.confirmar(estado, guardar, INICIO)


if __name__ == "__main__":
    main()
    sys.exit(0)
