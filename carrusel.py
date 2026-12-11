"""Carruseles: /<marca>/cola/<carpeta>/ -> Instagram (carrusel) + Facebook (varias fotos).

La carpeta lleva 01.jpg, 02.jpg ... y texto.txt:

    FECHA: 2026-12-12 15:00
    LAMINAS: 9
    El resto es el texto de la publicación.

Se espera hasta que estén las 9. Cualquier otro archivo (revision.jpg, caption.txt) se ignora.
Mismo cuidado que con los videos: candado, nunca se publica dos veces y, ante la duda, a /revisar.
No se envía a TikTok ni a YouTube.
"""
import json
import re
import time
import traceback
import uuid

import meta
from comun import ErrorRed, abrir_issue, limpio, log
from dropbox_api import ErrorDropbox, ruta_candado

MINIMO_LAMINAS = 2             # Instagram no admite un carrusel de una sola imagen
MAXIMO_LAMINAS = 10
LIMITE_BYTES = 8 * 1024 * 1024  # por imagen (límite de Instagram)
MAX_INTENTOS = 3               # igual que los videos
MINUTOS_CANDADO = 45           # igual que los videos
HORAS_AVISO_INCOMPLETO = 3     # pasada la hora y aún sin todas las láminas, avisar

_LAMINA = re.compile(r"^(\d{1,3})\.(jpe?g|png)$", re.I)
# Solo cuenta si lo que sigue es un número: así "Láminas: desliza" puede ir en el texto.
_LINEA_LAMINAS = re.compile(r"^\s*l[aá]minas\s*[:=]\s*(\d+)\s*$", re.I)


# ---------------------------------------------------------------- leer la carpeta
def leer_texto(contenido, leer_txt):
    """Devuelve (fecha_hora, total_de_laminas, copy). Lanza ValueError si texto.txt está mal."""
    try:
        texto = contenido.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = contenido.decode("latin-1")
    lineas = texto.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for i, linea in enumerate(lineas):
        m = _LINEA_LAMINAS.match(linea)
        if m:
            total = int(m.group(1))
            resto = "\n".join(lineas[:i] + lineas[i + 1:])
            break
    else:
        raise ValueError("Falta la línea de láminas, por ejemplo: LAMINAS: 9")
    if not MINIMO_LAMINAS <= total <= MAXIMO_LAMINAS:
        raise ValueError(f"LAMINAS: {total}. Un carrusel lleva entre {MINIMO_LAMINAS} y {MAXIMO_LAMINAS}.")
    fecha, copy = leer_txt(resto.encode("utf-8"))
    return fecha, total, copy


def ordenar_laminas(archivos, total):
    """(láminas en orden, []) si están todas; (None, números que faltan) si aún no.
    Lanza ValueError si sobran láminas o alguna no sirve."""
    numeradas = {}
    for e in archivos:
        m = _LAMINA.match(e["name"])
        if not m:
            continue
        n = int(m.group(1))
        if m.group(2).lower() == "png":
            raise ValueError(f"{e['name']} es PNG. Instagram solo acepta JPG por programa.")
        if n in numeradas:
            raise ValueError(f"Hay dos láminas con el número {n}: {numeradas[n]['name']} y {e['name']}.")
        if e.get("size", 0) > LIMITE_BYTES:
            raise ValueError(f"{e['name']} pesa más de 8 MB.")
        numeradas[n] = e
    sobran = sorted(n for n in numeradas if not 1 <= n <= total)
    if sobran:
        raise ValueError(f"texto.txt dice LAMINAS: {total}, pero hay láminas con los números {sobran}.")
    faltan = [n for n in range(1, total + 1) if n not in numeradas]
    if faltan:
        return None, faltan
    return [numeradas[n] for n in range(1, total + 1)], []


def evaluar(db, ruta, ahora, leer_txt):
    """Mira una carpeta de carrusel. Devuelve un dict con 'estado':
    'sin_texto', 'mal' (motivo), 'incompleto' (fecha, faltan), 'programado' (fecha) o
    'listo' (fecha, laminas, copy)."""
    archivos = db.listar(ruta)
    texto = next((e for e in archivos if e["name"].lower() == "texto.txt"), None)
    if not texto:
        return {"estado": "sin_texto"}
    try:
        fecha, total, copy = leer_texto(db.descargar(texto["path_lower"]), leer_txt)
        laminas, faltan = ordenar_laminas(archivos, total)
    except ValueError as e:
        return {"estado": "mal", "motivo": str(e)}
    if faltan:
        return {"estado": "incompleto", "fecha": fecha, "total": total, "faltan": faltan}
    if fecha > ahora:
        return {"estado": "programado", "fecha": fecha, "total": total}
    return {"estado": "listo", "fecha": fecha, "total": total, "laminas": laminas, "copy": copy}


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

    # 1) Instagram prepara (todavía NO publica).
    try:
        enlaces = [db.enlace_temporal(e["path_lower"]) for e in laminas]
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

    listos = []
    for carpeta in sorted(carpetas, key=lambda c: c["name"].lower()):
        ruta, nombre = carpeta["path_lower"], carpeta["name"]
        if ruta in memoria["pendientes"]:
            continue
        r = evaluar(db, ruta, ahora, leer_txt)
        if r["estado"] == "sin_texto":
            log(f"[{clave}] {nombre}: falta texto.txt, se espera.")
        elif r["estado"] == "mal":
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
        elif r["estado"] == "programado":
            log(f"[{clave}] {nombre}: carrusel de {r['total']} láminas programado para "
                f"{r['fecha']:%Y-%m-%d %H:%M}, todavía no.")
        else:
            listos.append((r["fecha"], carpeta, r))

    if not listos:
        return
    listos.sort(key=lambda x: x[0])
    if simulacro:
        for fecha, carpeta, r in listos:
            log(f"[{clave}] (simulacro) se publicaría ahora: carrusel {carpeta['name']} "
                f"({r['total']} láminas, programado {fecha:%Y-%m-%d %H:%M})")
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
