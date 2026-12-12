"""Carruseles: /<marca>/cola/<carpeta>/ -> Instagram (carrusel) + Facebook (varias fotos).

La carpeta lleva 01.jpg, 02.jpg ... (o .png) y texto.txt:

    FECHA: 2026-12-12 15:00
    LAMINAS: 9
    El resto es el texto de la publicación.

Se espera hasta que estén las 9.

Si no hay texto.txt se usa caption.txt (lo que entrega la skill replica-carruseles). Ahí también hace
falta la línea FECHA; LAMINAS es opcional: sin ella son las láminas que haya, seguidas desde la 1, y se
espera a que la carpeta lleve unos minutos sin cambios para no publicar una subida a medias.

Las láminas en PNG se pasan a JPG (en la subcarpeta _jpg) antes de enviarlas. Si hay JPG y PNG con el
mismo número, se usa el JPG. Cualquier otro archivo (revision.jpg) se ignora.

Mismo cuidado que con los videos: candado, nunca se publica dos veces y, ante la duda, a /revisar.
No se envía a TikTok ni a YouTube.
"""
import io
import json
import re
import time
import traceback
import uuid
from datetime import datetime, timezone

import meta
from comun import ErrorRed, abrir_issue, http, limpio, log
from dropbox_api import ErrorDropbox, ruta_candado

MINIMO_LAMINAS = 2             # Instagram no admite un carrusel de una sola imagen
MAXIMO_LAMINAS = 10
LIMITE_BYTES = 8 * 1024 * 1024  # por imagen (límite de Instagram)
MAX_INTENTOS = 3               # igual que los videos
MINUTOS_CANDADO = 45           # igual que los videos
HORAS_AVISO_INCOMPLETO = 3     # pasada la hora y aún sin todas las láminas, avisar
HORAS_AVISO_SIN_TEXTO = 3      # carpeta sin texto (o sin FECHA) durante este tiempo: avisar
MINUTOS_SIN_CAMBIOS = 10       # solo cuando caption.txt no dice LAMINAS
CALIDAD_JPG = 90

_LAMINA = re.compile(r"^(\d{1,3})\.(jpe?g|png)$", re.I)
# Solo cuenta si lo que sigue es un número: así "Láminas: desliza" puede ir en el texto.
_LINEA_LAMINAS = re.compile(r"^\s*l[aá]minas\s*[:=]\s*(\d+)\s*$", re.I)
_LINEA_FECHA = re.compile(r"^\s*fecha(\s+y\s+hora)?\s*[:=]\s*\S", re.I)  # la misma que lee publicar.py


# ---------------------------------------------------------------- leer la carpeta
def leer_texto(contenido, leer_txt, de_skill=False):
    """Devuelve (fecha_hora, total_de_laminas, copy). Lanza ValueError si el archivo está mal.
    Con de_skill=True (caption.txt), el total es None si no dice LAMINAS y la fecha es None si no dice FECHA."""
    try:
        texto = contenido.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = contenido.decode("latin-1")
    lineas = texto.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    total = None
    for i, linea in enumerate(lineas):
        m = _LINEA_LAMINAS.match(linea)
        if m:
            total = int(m.group(1))
            del lineas[i]
            break
    if total is None and not de_skill:
        raise ValueError("Falta la línea de láminas, por ejemplo: LAMINAS: 9")
    if total is not None and not MINIMO_LAMINAS <= total <= MAXIMO_LAMINAS:
        raise ValueError(f"LAMINAS: {total}. Un carrusel lleva entre {MINIMO_LAMINAS} y {MAXIMO_LAMINAS}.")
    if de_skill and not any(_LINEA_FECHA.match(linea) for linea in lineas):
        return None, total, None
    fecha, copy = leer_txt("\n".join(lineas).encode("utf-8"))
    return fecha, total, copy


def es_png(entrada):
    return entrada["name"].lower().endswith(".png")


def ordenar_laminas(archivos, total):
    """(láminas en orden, [], total) si están todas; (None, números que faltan, total) si aún no.
    Con total=None son las que haya, seguidas desde la 1. Si hay JPG y PNG con el mismo número, se usa
    el JPG. Lanza ValueError si sobran láminas o alguna no sirve."""
    formatos = {}  # número -> {"jpg": entrada, "png": entrada}
    for e in archivos:
        m = _LAMINA.match(e["name"])
        if not m:
            continue
        n = int(m.group(1))
        tipo = "png" if m.group(2).lower() == "png" else "jpg"
        ya = formatos.setdefault(n, {})
        if tipo in ya:
            raise ValueError(f"Hay dos láminas con el número {n}: {ya[tipo]['name']} y {e['name']}.")
        ya[tipo] = e
    numeradas = {n: f.get("jpg") or f["png"] for n, f in formatos.items()}
    for e in numeradas.values():
        if not es_png(e) and e.get("size", 0) > LIMITE_BYTES:  # un PNG se mide ya convertido
            raise ValueError(f"{e['name']} pesa más de 8 MB.")
    declarado = total
    if total is None:
        total = max([MINIMO_LAMINAS, *numeradas])
        if total > MAXIMO_LAMINAS:
            raise ValueError(f"Hay una lámina con el número {total}. Un carrusel lleva entre "
                             f"{MINIMO_LAMINAS} y {MAXIMO_LAMINAS}.")
    sobran = sorted(n for n in numeradas if not 1 <= n <= total)
    if sobran:
        inicio = f"El texto dice LAMINAS: {declarado}" if declarado else "Las láminas se numeran desde 1"
        raise ValueError(f"{inicio}, pero hay láminas con los números {sobran}.")
    faltan = [n for n in range(1, total + 1) if n not in numeradas]
    if faltan:
        return None, faltan, total
    return [numeradas[n] for n in range(1, total + 1)], [], total


def _quieta(archivos, ahora):
    """True si hace MINUTOS_SIN_CAMBIOS que no llega ni cambia ningún archivo."""
    marcas = [e["server_modified"] for e in archivos if e.get("server_modified")]
    if not marcas:
        return True
    ultima = datetime.strptime(max(marcas), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return (ahora - ultima).total_seconds() >= MINUTOS_SIN_CAMBIOS * 60


def evaluar(db, ruta, ahora, leer_txt):
    """Mira una carpeta de carrusel. Devuelve un dict con 'estado':
    'sin_texto', 'sin_fecha' (caption.txt sin FECHA), 'mal' (motivo), 'incompleto' (faltan),
    'programado' (laminas), 'subiendo' (acaba de cambiar) o 'listo' (laminas)."""
    archivos = db.listar(ruta)
    por_nombre = {e["name"].lower(): e for e in archivos}
    texto = por_nombre.get("texto.txt") or por_nombre.get("caption.txt")
    if not texto:
        return {"estado": "sin_texto"}
    de_skill = texto["name"].lower() == "caption.txt"
    try:
        fecha, declarado, copy = leer_texto(db.descargar(texto["path_lower"]), leer_txt, de_skill)
        if fecha is None:
            return {"estado": "sin_fecha"}
        laminas, faltan, total = ordenar_laminas(archivos, declarado)
    except ValueError as e:
        return {"estado": "mal", "motivo": str(e)}
    base = {"fecha": fecha, "total": total, "copy": copy, "fuente": texto["name"]}
    if faltan:
        return {"estado": "incompleto", "faltan": faltan, **base}
    if fecha > ahora:
        return {"estado": "programado", "laminas": laminas, **base}
    if declarado is None and not _quieta(archivos, ahora):
        return {"estado": "subiendo", **base}
    return {"estado": "listo", "laminas": laminas, **base}


# ---------------------------------------------------------------- imágenes
def a_jpg(datos):
    """PNG -> JPG de calidad 90. Lo transparente queda blanco."""
    from PIL import Image  # solo lo necesitan los carruseles (publicar.yml lo instala)

    with Image.open(io.BytesIO(datos)) as original:
        perfil = original.info.get("icc_profile") if original.mode in ("RGB", "RGBA") else None
        imagen = original.convert("RGBA")
    fondo = Image.new("RGB", imagen.size, (255, 255, 255))
    fondo.paste(imagen, mask=imagen.getchannel("A"))
    salida = io.BytesIO()
    fondo.save(salida, "JPEG", quality=CALIDAD_JPG, icc_profile=perfil)
    return salida.getvalue()


def preparar_enlaces(db, ruta, laminas):
    """Un enlace temporal por lámina. Las PNG se convierten y se guardan en <carpeta>/_jpg/."""
    enlaces = []
    for numero, e in enumerate(laminas, 1):
        origen = e["path_lower"]
        if es_png(e):
            datos = a_jpg(db.descargar(origen))
            if len(datos) > LIMITE_BYTES:
                raise ValueError(f"{e['name']} pesa más de 8 MB incluso en JPG.")
            origen = db.subir_convertida(ruta, numero, datos)
        enlaces.append(db.enlace_temporal(origen))
    return enlaces


def probar_imagenes(db, clave, ruta, nombre, laminas):
    """Para el simulacro: hace todo lo previo a Meta (convertir, subir, abrir cada enlace) y recoge."""
    de_png = sum(es_png(e) for e in laminas)
    try:
        from PIL import Image

        for numero, enlace in enumerate(preparar_enlaces(db, ruta, laminas), 1):
            estado, _, cuerpo = http("GET", enlace)
            if estado != 200 or cuerpo[:2] != b"\xff\xd8":
                raise ValueError(f"el enlace de la lámina {numero} no entrega un JPG (HTTP {estado})")
            with Image.open(io.BytesIO(cuerpo)) as imagen:
                ancho, alto = imagen.size
                esquina = imagen.convert("RGB").getpixel((2, 2))
            log(f"[{clave}] (simulacro)   lámina {numero}: {laminas[numero - 1]['name']} -> JPG {ancho}x{alto}, "
                f"{len(cuerpo) // 1024} KB, color de la esquina {esquina}")
        log(f"[{clave}] (simulacro) {nombre}: imágenes OK ({len(laminas)} láminas, {de_png} pasadas de PNG a JPG)")
    except Exception as e:
        log(f"[{clave}] (simulacro) {nombre}: PROBLEMA con las imágenes. {limpio(e)}")
    finally:
        if de_png:
            try:
                db.borrar_convertidas(ruta)
            except Exception as e:
                log(f"[{clave}] (simulacro) no pude borrar la carpeta _jpg de prueba: {limpio(e)}")


# ---------------------------------------------------------------- preparar en Meta (nada visible)
def preparar_instagram(cfg, token, enlaces, copy):
    """Crea y espera los contenedores. NO publica. Devuelve el contenedor del carrusel."""
    hijos = [meta.ig_crear_item(cfg, token, enlace) for enlace in enlaces]
    for hijo in hijos:
        meta.ig_esperar(token, hijo, "una lámina")
    contenedor = meta.ig_crear_carrusel(cfg, token, hijos, copy)
    meta.ig_esperar(token, contenedor, "el carrusel")
    return contenedor


def subir_fotos_facebook(cfg, token, enlaces, subidas):
    """Sube las fotos OCULTAS a la Página y las va anotando en 'subidas'."""
    for enlace in enlaces:
        subidas.append(meta.fb_subir_foto(cfg, token, enlace))
    return subidas


def borrar_de_facebook(token, ids):
    """Borra lo que quedó oculto. Si no se puede, no importa: nadie lo ve."""
    for objeto in ids:
        try:
            meta.borrar(token, objeto)
        except Exception as e:
            log(f"No pude borrar de Facebook un elemento oculto: {limpio(e)}")


# ---------------------------------------------------------------- mover / candado
def _soltar(db, candado):
    if not candado:
        return
    try:
        db.soltar_candado(candado)
    except Exception as e:
        log(f"No pude soltar un candado de Dropbox: {limpio(e)}")


def _mover(db, estado, guardar, clave, ruta, datos):
    try:
        db.mover(ruta, f"/{clave}/{datos['destino']}/{datos['nombre']}")
    except ErrorDropbox as e:
        if "not_found" not in str(e):  # "no encontrado" = ya se había movido
            raise
    estado["carruseles"]["pendientes"].pop(ruta, None)
    estado["carruseles"]["intentos"].pop(ruta, None)
    guardar()
    _soltar(db, datos.get("candado"))


def _sacar_de_la_cola(db, estado, guardar, clave, carpeta, destino):
    ruta = carpeta["path_lower"]
    datos = {"destino": destino, "nombre": carpeta["name"], "candado": ruta_candado(clave, carpeta)}
    estado["carruseles"]["pendientes"][ruta] = datos
    guardar()  # primero se anota; así, si algo falla, NO se vuelve a publicar
    _mover(db, estado, guardar, clave, ruta, datos)


def _avisar_revisar(clave, cfg, nombre, detalle):
    abrir_issue(
        f"Revisar carrusel ({clave}): {nombre}",
        f"Marca: {cfg['nombre']}\nCarpeta: {nombre}\n\n{detalle}\n\n"
        f"La carpeta está en Dropbox, en /{clave}/revisar. Esa carpeta no se limpia sola. "
        "Cierra esta Issue cuando lo hayas resuelto.",
        prefijo_dedup=f"Revisar carrusel ({clave}): {nombre}",
    )


def _vigilar_sin_texto(memoria, guardar, clave, ruta, nombre, falta):
    """Anota desde cuándo le falta el texto y, pasadas 3 horas, avisa."""
    if ruta not in memoria:
        memoria[ruta] = time.time()
        guardar()
    elif time.time() - memoria[ruta] >= HORAS_AVISO_SIN_TEXTO * 3600:
        abrir_issue(f"Carrusel sin texto ({clave}): {nombre}",
                    f"Hace más de {HORAS_AVISO_SIN_TEXTO} horas que a la carpeta le falta {falta}. "
                    f"Sigue en /{clave}/cola y no se publicará hasta que lo tenga.",
                    prefijo_dedup=f"Carrusel sin texto ({clave}): {nombre}")


def _reservar(db, estado, guardar, clave, cfg, carpeta):
    """True solo si ESTA ejecución puede publicar la carpeta."""
    ruta, nombre = carpeta["path_lower"], carpeta["name"]
    candado = ruta_candado(clave, carpeta)
    if db.tomar_candado(candado, {"carrusel": nombre, "desde": time.time(), "dueno": uuid.uuid4().hex}):
        if db.sigue_en(ruta, carpeta["id"]):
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
        log(f"[{clave}] {nombre}: otra ejecución lo tiene reservado (o se cortó hace poco). No se publica.")
        return False
    if db.sigue_en(ruta, carpeta["id"]):
        _avisar_revisar(clave, cfg, nombre,
                        "Una ejecución anterior se interrumpió mientras publicaba este carrusel, así que NO SE SABE "
                        "si salió. No se republica solo. Mira Facebook e Instagram antes de volver a subirlo.")
        _sacar_de_la_cola(db, estado, guardar, clave, carpeta, "revisar")
    else:
        _soltar(db, candado)
    return False


# ---------------------------------------------------------------- publicar
def publicar(db, estado, guardar, clave, cfg, token, carpeta, laminas, copy):
    ruta, nombre = carpeta["path_lower"], carpeta["name"]
    if not _reservar(db, estado, guardar, clave, cfg, carpeta):
        return
    log(f"[{clave}] Publicando carrusel {nombre} ({len(laminas)} láminas) ...")
    intentos = estado["carruseles"]["intentos"]

    def _fallo_sin_publicar(motivo):
        n = intentos.get(ruta, 0) + 1
        if n >= MAX_INTENTOS:
            _avisar_revisar(clave, cfg, nombre, f"Falló {n} veces seguidas sin publicar nada. Último motivo: {motivo}")
            _sacar_de_la_cola(db, estado, guardar, clave, carpeta, "revisar")
        else:
            intentos[ruta] = n
            guardar()
            _soltar(db, ruta_candado(clave, carpeta))
            log(f"[{clave}] {nombre}: fallo {n} de {MAX_INTENTOS} (no se publicó nada). Se reintenta luego. {motivo}")

    # 0) Imágenes: lo que venga en PNG se pasa a JPG.
    try:
        enlaces = preparar_enlaces(db, ruta, laminas)
    except Exception as e:
        _fallo_sin_publicar(f"No se pudieron preparar las imágenes: {limpio(e)}")
        return

    # 1) Instagram prepara (todavía NO publica).
    try:
        contenedor = preparar_instagram(cfg, token, enlaces, copy)
    except Exception as e:
        _fallo_sin_publicar(f"Instagram no pudo preparar las láminas: {limpio(e)}")
        return

    # 2) Facebook recibe las fotos, ocultas (todavía NO publica).
    fotos = []
    try:
        subir_fotos_facebook(cfg, token, enlaces, fotos)
    except Exception as e:
        borrar_de_facebook(token, fotos)
        _fallo_sin_publicar(f"Facebook no pudo recibir las láminas: {limpio(e)}")
        return

    # 3) Facebook publica. Desde aquí, cualquier fallo es "no se sabe": no se reintenta.
    try:
        meta.fb_publicar_fotos(cfg, token, fotos, copy)
    except Exception as e:
        _avisar_revisar(clave, cfg, nombre,
                        f"Facebook: no se sabe si salió: {limpio(e)}\nInstagram: no se intentó.\n\n"
                        "Mira la Página antes de volver a subirlo.")
        _sacar_de_la_cola(db, estado, guardar, clave, carpeta, "revisar")
        return

    # 4) Instagram publica.
    try:
        meta.ig_publicar(cfg, token, contenedor)
    except Exception as e:
        _avisar_revisar(clave, cfg, nombre,
                        f"Facebook: salió bien.\nInstagram: no se sabe si salió: {limpio(e)}\n\n"
                        "Mira el Instagram antes de volver a subirlo.")
        _sacar_de_la_cola(db, estado, guardar, clave, carpeta, "revisar")
        return

    log(f"[{clave}] {nombre}: carrusel publicado en Facebook e Instagram.")
    _sacar_de_la_cola(db, estado, guardar, clave, carpeta, "publicados")


# ---------------------------------------------------------------- una marca
def procesar_marca(db, estado, guardar, clave, cfg, ahora, simulacro, comprobar_meta, leer_txt, tope):
    """'comprobar_meta' y 'leer_txt' son los del publicador. 'tope': hora (time.time) a partir de la
    cual no se empiezan carruseles nuevos."""
    memoria = estado.setdefault("carruseles", {})
    memoria.setdefault("intentos", {})
    memoria.setdefault("pendientes", {})
    sin_texto = memoria.setdefault("sin_texto", {})  # carpeta -> desde cuándo se la ve sin texto
    cola = f"/{clave}/cola"

    # Movimientos que quedaron a medias (nunca se republican).
    carpetas = db.listar(cola, "folder")
    rutas = {c["path_lower"] for c in carpetas}
    for ruta, datos in list(memoria["pendientes"].items()):
        if not ruta.startswith(cola + "/") or simulacro:
            continue
        if ruta in rutas:
            log(f"[{clave}] Reintentando mover {datos['nombre']} -> {datos['destino']}")
            _mover(db, estado, guardar, clave, ruta, datos)
            carpetas = [c for c in carpetas if c["path_lower"] != ruta]
        else:
            memoria["pendientes"].pop(ruta)
            guardar()
    for ruta in [r for r in sin_texto if r.startswith(cola + "/") and r not in rutas]:
        if not simulacro:  # la carpeta ya no está
            del sin_texto[ruta]
            guardar()

    listos = []
    for carpeta in sorted(carpetas, key=lambda c: c["name"].lower()):
        ruta, nombre = carpeta["path_lower"], carpeta["name"]
        if ruta in memoria["pendientes"]:
            continue
        r = evaluar(db, ruta, ahora, leer_txt)
        if r["estado"] in ("sin_texto", "sin_fecha"):
            falta = ("texto.txt o caption.txt" if r["estado"] == "sin_texto"
                     else "la línea FECHA en caption.txt")
            log(f"[{clave}] {nombre}: falta {falta}, se espera.")
            if not simulacro:
                _vigilar_sin_texto(sin_texto, guardar, clave, ruta, nombre, falta)
            continue
        if not simulacro and sin_texto.pop(ruta, None) is not None:
            guardar()
        if r["estado"] == "mal":
            log(f"[{clave}] {nombre}: {r['motivo']}")
            if not simulacro:
                _avisar_revisar(clave, cfg, nombre, r["motivo"])
                _sacar_de_la_cola(db, estado, guardar, clave, carpeta, "revisar")
        elif r["estado"] == "incompleto":
            hay = r["total"] - len(r["faltan"])
            log(f"[{clave}] {nombre}: hay {hay} de {r['total']} láminas (faltan {r['faltan']}), se espera.")
            if not simulacro and (ahora - r["fecha"]).total_seconds() > HORAS_AVISO_INCOMPLETO * 3600:
                abrir_issue(f"Carrusel incompleto ({clave}): {nombre}",
                            f"Estaba programado para {r['fecha']:%Y-%m-%d %H:%M} y faltan las láminas "
                            f"{r['faltan']}. Sigue en /{clave}/cola esperando.",
                            prefijo_dedup=f"Carrusel incompleto ({clave}): {nombre}")
        elif r["estado"] == "subiendo":
            log(f"[{clave}] {nombre}: acaba de cambiar y no dice LAMINAS; se espera a que lleve "
                f"{MINUTOS_SIN_CAMBIOS} minutos sin cambios.")
        elif r["estado"] == "programado":
            log(f"[{clave}] {nombre}: carrusel de {r['total']} láminas programado para "
                f"{r['fecha']:%Y-%m-%d %H:%M}, todavía no.")
            if simulacro:
                probar_imagenes(db, clave, ruta, nombre, r["laminas"])
        else:
            listos.append((r["fecha"], carpeta, r))

    if not listos:
        return
    listos.sort(key=lambda x: x[0])
    if simulacro:
        for fecha, carpeta, r in listos:
            log(f"[{clave}] (simulacro) se publicaría ahora: carrusel {carpeta['name']} "
                f"({r['total']} láminas, programado {fecha:%Y-%m-%d %H:%M}, texto de {r['fuente']} "
                f"con {len(r['copy'])} caracteres)")
            probar_imagenes(db, clave, carpeta["path_lower"], carpeta["name"], r["laminas"])
        return

    token = comprobar_meta(clave, cfg)
    if not token:
        log(f"[{clave}] Hay {len(listos)} carrusel(es) por publicar, pero Meta no está disponible.")
        return
    for _, carpeta, r in listos:
        if time.time() > tope:
            log(f"[{clave}] No queda tiempo en esta revisión; {carpeta['name']} sale en la próxima hora.")
            break
        try:
            publicar(db, estado, guardar, clave, cfg, token, carpeta, r["laminas"], r["copy"])
        except ErrorRed as e:
            log(f"[{clave}] Sin conexión durante {carpeta['name']}: {e}")
        except Exception:
            log(f"[{clave}] Error inesperado con {carpeta['name']}:\n{limpio(traceback.format_exc())}")
            abrir_issue(f"Error inesperado en el publicador ({clave})",
                        f"Carrusel: {carpeta['name']}\n\n```\n{limpio(traceback.format_exc())[-1500:]}\n```",
                        prefijo_dedup=f"Error inesperado en el publicador ({clave})")
