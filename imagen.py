"""Imágenes sueltas: /<marca>/imagenes/ -> Instagram + Facebook.

Se dejan dos archivos con el mismo nombre, por ejemplo:

    promo-qr.jpg   (o .png)
    promo-qr.txt   (igual que el de los videos: la línea FECHA y el texto)

Si falta uno de los dos, o el .txt no tiene FECHA, se espera (y pasadas 3 horas se avisa).
Como mucho se publica UNA imagen por marca en cada revisión; las demás salen en las siguientes.
Los PNG se pasan a JPG (en la subcarpeta _jpg). Si hay .jpg y .png con el mismo nombre, se usa el JPG.

Mismo cuidado que con los videos: candado, nunca se publica dos veces y, ante la duda, a /revisar.
No se envía a TikTok ni a YouTube.
"""
import io
import json
import time
import traceback
import uuid

import carrusel
import meta
from comun import ErrorRed, abrir_issue, http, limpio, log
from dropbox_api import ErrorDropbox, ruta_candado

MAXIMO_POR_REVISION = 1     # imágenes que se publican por marca en cada revisión
MAX_INTENTOS = 3            # igual que los videos
MINUTOS_CANDADO = 45        # igual que los videos
HORAS_AVISO_INCOMPLETA = 3  # sin imagen, sin .txt o sin FECHA durante este tiempo: avisar
EXTENSIONES_IMAGEN = ("jpg", "jpeg", "png")


# ---------------------------------------------------------------- leer la carpeta
def agrupar(archivos):
    """{nombre_sin_extensión_en_minúsculas: {"imagenes": [...], "txt": entrada o None}}"""
    grupos = {}
    for e in archivos:
        base, _, ext = e["name"].rpartition(".")
        ext = ext.lower()
        if not base or ext not in (*EXTENSIONES_IMAGEN, "txt"):
            continue
        grupo = grupos.setdefault(base.lower(), {"imagenes": [], "txt": None})
        if ext == "txt":
            grupo["txt"] = e
        else:
            grupo["imagenes"].append(e)
    return grupos


def elegir(imagenes):
    """El JPG si lo hay; si no, el PNG. ValueError si hay dos iguales o el JPG pesa demasiado."""
    jpgs = [e for e in imagenes if not carrusel.es_png(e)]
    pngs = [e for e in imagenes if carrusel.es_png(e)]
    for mismos in (jpgs, pngs):
        if len(mismos) > 1:
            raise ValueError(f"Hay dos imágenes con el mismo nombre: {mismos[0]['name']} y {mismos[1]['name']}.")
    imagen = (jpgs or pngs)[0]
    if jpgs and imagen.get("size", 0) > carrusel.LIMITE_BYTES:  # un PNG se mide ya convertido
        raise ValueError(f"{imagen['name']} pesa más de 8 MB.")
    return imagen


def _tiene_fecha(contenido):
    try:
        texto = contenido.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = contenido.decode("latin-1")
    return any(carrusel._LINEA_FECHA.match(linea) for linea in texto.splitlines())


def evaluar(db, grupo, ahora, leer_txt):
    """Devuelve un dict con 'estado': 'incompleta' (falta), 'mal' (motivo),
    'programada' o 'lista' (con fecha, copy e imagen)."""
    if not grupo["imagenes"]:
        return {"estado": "incompleta", "falta": "la imagen (.jpg o .png)"}
    if not grupo["txt"]:
        return {"estado": "incompleta", "falta": "el .txt"}
    contenido = db.descargar(grupo["txt"]["path_lower"])
    if not _tiene_fecha(contenido):
        return {"estado": "incompleta", "falta": "la línea FECHA en el .txt"}
    try:
        fecha, copy = leer_txt(contenido)
        imagen = elegir(grupo["imagenes"])
    except ValueError as e:
        return {"estado": "mal", "motivo": str(e)}
    return {"estado": "programada" if fecha > ahora else "lista", "fecha": fecha, "copy": copy, "imagen": imagen}


# ---------------------------------------------------------------- la imagen
def preparar_enlace(db, clave, imagen):
    """Enlace temporal de la imagen. Un PNG se convierte antes a JPG, en imagenes/_jpg/."""
    origen = imagen["path_lower"]
    if carrusel.es_png(imagen):
        datos = carrusel.a_jpg(db.descargar(origen))
        if len(datos) > carrusel.LIMITE_BYTES:
            raise ValueError(f"{imagen['name']} pesa más de 8 MB incluso en JPG.")
        origen = db.subir_jpg_imagen(clave, datos)
    return db.enlace_temporal(origen)


def _recoger_jpg(db, clave, imagen):
    if not carrusel.es_png(imagen):
        return
    try:
        db.borrar_jpg_imagenes(clave)
    except Exception as e:
        log(f"[{clave}] No pude borrar la carpeta _jpg de imagenes: {limpio(e)}")


def probar_imagen(db, clave, imagen):
    """Para el simulacro: hace todo lo previo a Meta (convertir, subir, abrir el enlace) y recoge."""
    try:
        from PIL import Image

        estado, _, cuerpo = http("GET", preparar_enlace(db, clave, imagen))
        if estado != 200 or cuerpo[:2] != b"\xff\xd8":
            raise ValueError(f"el enlace no entrega un JPG (HTTP {estado})")
        with Image.open(io.BytesIO(cuerpo)) as foto:
            ancho, alto = foto.size
            esquina = foto.convert("RGB").getpixel((2, 2))
        log(f"[{clave}] (simulacro)   {imagen['name']} -> JPG {ancho}x{alto}, {len(cuerpo) // 1024} KB, "
            f"color de la esquina {esquina}: imagen OK")
    except Exception as e:
        log(f"[{clave}] (simulacro)   {imagen['name']}: PROBLEMA con la imagen. {limpio(e)}")
    finally:
        _recoger_jpg(db, clave, imagen)


# ---------------------------------------------------------------- avisos
def _avisar_revisar(clave, cfg, nombre, detalle):
    abrir_issue(
        f"Revisar imagen ({clave}): {nombre}",
        f"Marca: {cfg['nombre']}\nImagen: {nombre}\n\n{detalle}\n\n"
        f"La imagen y su .txt están en Dropbox, en /{clave}/revisar. Esa carpeta no se limpia sola. "
        "Cierra esta Issue cuando lo hayas resuelto.",
        prefijo_dedup=f"Revisar imagen ({clave}): {nombre}",
    )


def _vigilar_incompleta(memoria, guardar, clave, llave, nombre, falta):
    """Anota desde cuándo está incompleta y, pasadas 3 horas, avisa."""
    if llave not in memoria:
        memoria[llave] = time.time()
        guardar()
    elif time.time() - memoria[llave] >= HORAS_AVISO_INCOMPLETA * 3600:
        abrir_issue(f"Imagen incompleta ({clave}): {nombre}",
                    f"Hace más de {HORAS_AVISO_INCOMPLETA} horas que a {nombre} le falta {falta}. "
                    f"Sigue en /{clave}/imagenes y no se publicará hasta que lo tenga.",
                    prefijo_dedup=f"Imagen incompleta ({clave}): {nombre}")


# ---------------------------------------------------------------- mover / candado
def _soltar(db, candado):
    try:
        db.soltar_candado(candado)
    except Exception as e:
        log(f"No pude soltar un candado de Dropbox: {limpio(e)}")


def _mover(db, estado, guardar, llave, datos):
    """Mueve la imagen y su .txt. Lo que ya no esté (o sea otro archivo) se deja como está."""
    for ruta, nombre, id_archivo in datos["archivos"]:
        if db.sigue_en(ruta, id_archivo):
            db.mover(ruta, f"/{datos['marca']}/{datos['destino']}/{nombre}")
    estado["imagenes"]["pendientes"].pop(llave, None)
    estado["imagenes"]["intentos"].pop(llave, None)
    guardar()
    _soltar(db, datos["candado"])


def _sacar(db, estado, guardar, clave, llave, grupo, imagen, destino):
    archivos = grupo["imagenes"] + ([grupo["txt"]] if grupo["txt"] else [])
    datos = {"marca": clave, "destino": destino, "candado": ruta_candado(clave, imagen),
             "archivos": [[e["path_lower"], e["name"], e["id"]] for e in archivos]}
    estado["imagenes"]["pendientes"][llave] = datos
    guardar()  # primero se anota; así, si algo falla, NO se vuelve a publicar
    _mover(db, estado, guardar, llave, datos)


def _reservar(db, estado, guardar, clave, cfg, llave, grupo, imagen):
    """True solo si ESTA ejecución puede publicar la imagen."""
    ruta, nombre = imagen["path_lower"], imagen["name"]
    candado = ruta_candado(clave, imagen)
    if db.tomar_candado(candado, {"imagen": nombre, "desde": time.time(), "dueno": uuid.uuid4().hex}):
        if db.sigue_en(ruta, imagen["id"]):
            return True
        _soltar(db, candado)
        return False
    try:
        desde = float(json.loads(db.descargar(candado).decode("utf-8"))["desde"])
    except ErrorDropbox as e:
        if "not_found" not in str(e):
            raise
        return False
    if time.time() - desde < MINUTOS_CANDADO * 60:
        log(f"[{clave}] {nombre}: otra ejecución la tiene reservada (o se cortó hace poco). No se publica.")
        return False
    if db.sigue_en(ruta, imagen["id"]):
        _avisar_revisar(clave, cfg, nombre,
                        "Una ejecución anterior se interrumpió mientras publicaba esta imagen, así que NO SE SABE "
                        "si salió. No se republica sola. Mira Facebook e Instagram antes de volver a subirla.")
        _sacar(db, estado, guardar, clave, llave, grupo, imagen, "revisar")
    else:
        _soltar(db, candado)
    return False


# ---------------------------------------------------------------- publicar
def publicar(db, estado, guardar, clave, cfg, token, llave, grupo, imagen, copy):
    nombre = imagen["name"]
    if not _reservar(db, estado, guardar, clave, cfg, llave, grupo, imagen):
        return
    log(f"[{clave}] Publicando imagen {nombre} ...")
    intentos = estado["imagenes"]["intentos"]

    def _fallo_sin_publicar(motivo):
        n = intentos.get(llave, 0) + 1
        if n >= MAX_INTENTOS:
            _avisar_revisar(clave, cfg, nombre, f"Falló {n} veces seguidas sin publicar nada. Último motivo: {motivo}")
            _sacar(db, estado, guardar, clave, llave, grupo, imagen, "revisar")
        else:
            intentos[llave] = n
            guardar()
            _soltar(db, ruta_candado(clave, imagen))
            log(f"[{clave}] {nombre}: fallo {n} de {MAX_INTENTOS} (no se publicó nada). Se reintenta luego. {motivo}")

    # 0) Si viene en PNG se pasa a JPG.
    try:
        enlace = preparar_enlace(db, clave, imagen)
    except Exception as e:
        _fallo_sin_publicar(f"No se pudo preparar la imagen: {limpio(e)}")
        return

    # 1) Instagram prepara (todavía NO publica).
    try:
        contenedor = meta.ig_crear_imagen(cfg, token, enlace, copy)
        meta.ig_esperar(token, contenedor, "la imagen")
    except Exception as e:
        _fallo_sin_publicar(f"Instagram no pudo preparar la imagen: {limpio(e)}")
        return

    # 2) Facebook recibe la foto, oculta (todavía NO publica).
    try:
        foto = meta.fb_subir_foto(cfg, token, enlace)
    except Exception as e:
        _fallo_sin_publicar(f"Facebook no pudo recibir la imagen: {limpio(e)}")
        return

    # 3) Facebook publica. Desde aquí, cualquier fallo es "no se sabe": no se reintenta.
    try:
        meta.fb_publicar_fotos(cfg, token, [foto], copy)
    except Exception as e:
        _avisar_revisar(clave, cfg, nombre,
                        f"Facebook: no se sabe si salió: {limpio(e)}\nInstagram: no se intentó.\n\n"
                        "Mira la Página antes de volver a subirla.")
        _sacar(db, estado, guardar, clave, llave, grupo, imagen, "revisar")
        return

    # 4) Instagram publica.
    try:
        meta.ig_publicar(cfg, token, contenedor)
    except Exception as e:
        _avisar_revisar(clave, cfg, nombre,
                        f"Facebook: salió bien.\nInstagram: no se sabe si salió: {limpio(e)}\n\n"
                        "Mira el Instagram antes de volver a subirla.")
        _sacar(db, estado, guardar, clave, llave, grupo, imagen, "revisar")
        return

    log(f"[{clave}] {nombre}: imagen publicada en Facebook e Instagram.")
    _sacar(db, estado, guardar, clave, llave, grupo, imagen, "publicados")


# ---------------------------------------------------------------- una marca
def procesar_marca(db, estado, guardar, clave, cfg, ahora, simulacro, comprobar_meta, leer_txt, tope):
    """'comprobar_meta' y 'leer_txt' son los del publicador. 'tope': hora (time.time) a partir de la
    cual no se empieza a publicar nada nuevo."""
    memoria = estado.setdefault("imagenes", {})
    for seccion in ("intentos", "pendientes", "incompletas"):
        memoria.setdefault(seccion, {})
    carpeta = f"/{clave}/imagenes"

    # Movimientos que quedaron a medias (nunca se republican).
    for llave, datos in list(memoria["pendientes"].items()):
        if datos["marca"] == clave and not simulacro:
            log(f"[{clave}] Reintentando mover {llave} -> {datos['destino']}")
            _mover(db, estado, guardar, llave, datos)

    try:
        archivos = db.listar(carpeta)
    except ErrorDropbox as e:
        if "not_found" not in str(e):
            raise
        return  # la carpeta no existe: no hay imágenes

    grupos = agrupar(archivos)
    if not simulacro:  # lo que ya no está se olvida
        vivas = {f"{carpeta}/{base}" for base in grupos}
        for seccion in ("incompletas", "intentos"):
            for llave in [l for l in memoria[seccion] if l.startswith(carpeta + "/") and l not in vivas]:
                del memoria[seccion][llave]
                guardar()

    listas = []
    for base, grupo in sorted(grupos.items()):
        llave = f"{carpeta}/{base}"
        if llave in memoria["pendientes"]:
            continue
        nombre = (grupo["imagenes"] or [grupo["txt"]])[0]["name"]
        r = evaluar(db, grupo, ahora, leer_txt)
        if r["estado"] == "incompleta":
            log(f"[{clave}] {nombre}: falta {r['falta']}, se espera.")
            if not simulacro:
                _vigilar_incompleta(memoria["incompletas"], guardar, clave, llave, nombre, r["falta"])
            continue
        if not simulacro and memoria["incompletas"].pop(llave, None) is not None:
            guardar()
        if r["estado"] == "mal":
            log(f"[{clave}] {nombre}: {r['motivo']}")
            if not simulacro:
                _avisar_revisar(clave, cfg, nombre, r["motivo"])
                _sacar(db, estado, guardar, clave, llave, grupo, grupo["imagenes"][0], "revisar")
        elif r["estado"] == "programada":
            log(f"[{clave}] {nombre}: imagen programada para {r['fecha']:%Y-%m-%d %H:%M}, todavía no.")
            if simulacro:
                probar_imagen(db, clave, r["imagen"])
        else:
            listas.append((r["fecha"], base, llave, grupo, r))

    if not listas:
        return
    listas.sort(key=lambda x: x[:2])  # primero la de fecha más antigua
    salen, esperan = listas[:MAXIMO_POR_REVISION], listas[MAXIMO_POR_REVISION:]
    if simulacro:
        for fecha, _, _, _, r in salen:
            log(f"[{clave}] (simulacro) se publicaría ahora: imagen {r['imagen']['name']} "
                f"(programada {fecha:%Y-%m-%d %H:%M}, texto con {len(r['copy'])} caracteres)")
            probar_imagen(db, clave, r["imagen"])
        for fecha, _, _, _, r in esperan:
            log(f"[{clave}] (simulacro) esperaría a otra revisión: imagen {r['imagen']['name']} "
                f"(programada {fecha:%Y-%m-%d %H:%M}; máximo {MAXIMO_POR_REVISION} por revisión)")
            probar_imagen(db, clave, r["imagen"])
        return
    if esperan:
        log(f"[{clave}] {len(esperan)} imagen(es) más esperan a las siguientes revisiones "
            f"(máximo {MAXIMO_POR_REVISION} por revisión).")

    token = comprobar_meta(clave, cfg)
    if not token:
        log(f"[{clave}] Hay {len(listas)} imagen(es) por publicar, pero Meta no está disponible.")
        return
    for _, _, llave, grupo, r in salen:
        imagen = r["imagen"]
        if time.time() > tope:
            log(f"[{clave}] No queda tiempo en esta revisión; {imagen['name']} sale en la próxima hora.")
            break
        try:
            publicar(db, estado, guardar, clave, cfg, token, llave, grupo, imagen, r["copy"])
        except ErrorRed as e:
            log(f"[{clave}] Sin conexión durante {imagen['name']}: {e}")
        except Exception:
            log(f"[{clave}] Error inesperado con {imagen['name']}:\n{limpio(traceback.format_exc())}")
            abrir_issue(f"Error inesperado en el publicador ({clave})",
                        f"Imagen: {imagen['name']}\n\n```\n{limpio(traceback.format_exc())[-1500:]}\n```",
                        prefijo_dedup=f"Error inesperado en el publicador ({clave})")
        finally:
            _recoger_jpg(db, clave, imagen)
