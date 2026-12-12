"""Manda a TikTok y YouTube (por Buffer) lo que YA salió en Facebook e Instagram.

Regla principal: nada de aquí puede afectar a Facebook ni a Instagram. Por eso las
funciones públicas nunca lanzan errores; si algo falla, abren una Issue.
Tampoco se reintenta un envío: así nunca se publica dos veces.

En estado["buffer"] queda anotado cada video hasta que Buffer confirma el resultado:
  {ruta_en_publicados: {marca, video, programada, creado, redes: {servicio: id_en_buffer}}}
Un id en None significa "se está enviando".

YouTube tiene tope diario: como mucho TOPE_YOUTUBE videos por marca en 24 horas. Los que pasan del
tope salen en las otras redes y se quedan sin YouTube, sin Issue. En estado["youtube"][marca] quedan
las horas de los envíos que cuentan.
"""
import os
import re
import time
import uuid

import buffer_api
import r2
from buffer_api import REDES, ErrorBuffer
from comun import BUFFER_AVISAR_DESDE, BUFFER_VENCE, MARCAS, RETENCION_BUFFER, abrir_issue, limpio, log

ESPERAS = (30, 30, 45, 60, 60)  # segundos entre consultas de confirmación (máx. ~4 min)

_canales = {}  # por marca, para no gastar cupo repitiendo la consulta en la misma revisión

TOPE_YOUTUBE = 2  # videos por marca en YouTube
# "Por día": YouTube no cuenta desde medianoche, cuenta las últimas 24 horas. Los 10 minutos de margen
# son para que el video de la misma hora del día siguiente sí entre.
VENTANA_YOUTUBE = 24 * 3600 - 10 * 60
# Los dos textos con los que Buffer dice que se llegó al tope diario del canal.
_TOPE_ALCANZADO = re.compile(r"daily posting limit|maximum number of posts\b.*\bin a day", re.I | re.S)


def _usos_youtube(estado, clave, ahora):
    """Horas de los envíos a YouTube de esta marca que todavía cuentan para el tope."""
    todos = estado.setdefault("youtube", {})
    todos[clave] = [t for t in todos.get(clave, []) if ahora - t < VENTANA_YOUTUBE]
    return todos[clave]


def redes_para(estado, clave, ahora):
    """Redes a las que va este video: YouTube solo si no se llegó al tope."""
    cabe = len(_usos_youtube(estado, clave, ahora)) < TOPE_YOUTUBE
    return [s for s in REDES if s != "youtube" or cabe]


def _llave(cfg):
    llave = os.environ.get(cfg["buffer_env"], "").strip()
    if not llave:
        raise ErrorBuffer(f"No existe el secreto {cfg['buffer_env']} en GitHub.")
    otras = [os.environ.get(m["buffer_env"], "").strip() for m in MARCAS.values() if m is not cfg]
    if llave in otras:
        raise ErrorBuffer("Las dos marcas tienen la MISMA llave de Buffer. No se envía nada, para no cruzar "
                          "cuentas. Revisa BUFFER_KEY_CAFE y BUFFER_KEY_CARTAS.")
    return llave


# ---------------------------------------------------------------- avisos
def _avisar(clave, video, programada, servicios, motivo, incierto=False):
    if not servicios:
        return
    redes = " y ".join(REDES[s] for s in servicios)
    cfg = MARCAS[clave]
    que_paso = ("NO SE SABE si salió. Revisa la red antes de subirlo a mano, para no repetirlo."
                if incierto else "NO se publicó.")
    log(f"[{clave}] {video}: Buffer falló en {redes}. {motivo}")
    abrir_issue(
        f"Buffer falló en {redes} ({clave}): {video} [{programada}]",
        f"Marca: {cfg['nombre']}\nRed: {redes}\nVideo: {video} (programado {programada})\n\n"
        f"{que_paso}\n\nMotivo: {motivo}\n\n"
        "Esto no afecta a Facebook ni a Instagram. El programa NO lo reintenta.\n"
        f"El video queda en Dropbox, en /{clave}/publicados, hasta la limpieza de las 4 a.m. "
        "Si quieres subirlo a mano, descárgalo antes.",
    )


def _motivo(e, cfg):
    texto = limpio(e)
    if isinstance(e, ErrorBuffer) and e.llave_rechazada:
        texto += (f"\n\nBuffer no aceptó la llave {cfg['buffer_env']}. Puede estar vencida o mal copiada: "
                  "sigue RENOVAR-BUFFER.md.")
    return texto


def avisar_no_enviado(clave, video, programada, motivo):
    """Para cuando el envío ni siquiera se puede intentar."""
    _avisar(clave, video, programada, list(REDES), motivo)


def avisar_renovacion(hoy):
    if hoy < BUFFER_AVISAR_DESDE:
        return
    vence = BUFFER_VENCE.strftime("%d/%m/%Y")
    abrir_issue(
        f"Aviso: renovar las llaves de Buffer (vencen el {vence})",
        f"Las llaves de Buffer de café y cartas vencen el {vence}. Cuando venzan dejará de publicarse en "
        "TikTok y YouTube (Facebook e Instagram siguen igual).\n\n"
        "Sigue los pasos de RENOVAR-BUFFER.md. Cambia la fecha en comun.py ANTES de cerrar esta Issue; "
        "si no, el aviso vuelve a abrirse.\n\n"
        "Renueva también el token de GitHub que usa cron-job.org: si le pusiste este mismo vencimiento "
        "y caduca, deja de correr el disparo de cada hora. Pasos en DISPARADOR.md.",
        prefijo_dedup="Aviso: renovar las llaves de Buffer",
    )


# ---------------------------------------------------------------- enviar
def _contar_youtube(estado, clave, entrada):
    entrada["youtube_en"] = time.time()
    estado["youtube"][clave].append(entrada["youtube_en"])


def _quitar_si_vacia(pendientes, ruta):
    if not pendientes.get(ruta, {}).get("redes"):
        pendientes.pop(ruta, None)


def _copiar_a_r2(db, entrada, guardar, clave, ruta):
    """Copia el video de Dropbox a R2 y devuelve el enlace público, ya probado. Buffer no puede
    leer los enlaces de Dropbox. La limpieza de las 4 a.m. borra la copia."""
    almacen = r2.R2()
    contenido = db.descargar(ruta)
    entrada["r2"] = almacen.nombre_nuevo(clave)
    guardar()  # anotado antes de subir: la limpieza no la borra mientras Buffer no confirme
    enlace = almacen.subir(entrada["r2"], contenido)
    r2.comprobar_publico(enlace, len(contenido))
    log(f"[{clave}] {entrada['video']}: copiado a R2 y enlace comprobado.")
    return enlace


def enviar(db, estado, guardar, clave, cfg, ruta, video, copy, programada):
    """Publica YA en TikTok y YouTube de esta marca. 'ruta' es el video dentro de /publicados."""
    cuando = f"{programada:%Y-%m-%d %H:%M}"
    redes = redes_para(estado, clave, time.time())
    if "youtube" not in redes:
        log(f"[{clave}] {video}: sin YouTube, ya van {TOPE_YOUTUBE} en las últimas 24 horas.")
    entrada = {"marca": clave, "video": video, "programada": cuando, "creado": time.time(),
               "redes": {servicio: None for servicio in redes}}
    try:
        estado["buffer"][ruta] = entrada
        guardar()  # anotado antes de enviar; además la limpieza de las 4 a.m. no lo borra aún

        llave = _llave(cfg)
        if clave not in _canales:
            _canales[clave] = buffer_api.listar_canales(llave)
        enlace = _copiar_a_r2(db, entrada, guardar, clave, ruta)

        for servicio in redes:
            try:
                canal = buffer_api.elegir_canal(_canales[clave], servicio)
                datos = buffer_api.datos_publicacion(
                    servicio, canal["id"], copy, enlace, video.rpartition(".")[0] or video)
                entrada["redes"][servicio] = buffer_api.crear_publicacion(llave, datos)
                if servicio == "youtube":
                    _contar_youtube(estado, clave, entrada)
                log(f"[{clave}] {video}: enviado a {REDES[servicio]} "
                    f"({buffer_api.nombre_canal(canal)}) por Buffer.")
            except Exception as e:
                incierto = e.incierto if isinstance(e, ErrorBuffer) else True
                if servicio == "youtube" and _TOPE_ALCANZADO.search(str(e)):
                    log(f"[{clave}] {video}: YouTube llegó a su tope diario; queda sin YouTube.")
                else:
                    if servicio == "youtube" and incierto:
                        _contar_youtube(estado, clave, entrada)  # pudo salir: cuenta
                    _avisar(clave, video, cuando, [servicio], _motivo(e, cfg), incierto)
                del entrada["redes"][servicio]
            guardar()
    except Exception as e:
        # Fallo antes de enviar (llave, canales, copia a R2) o al guardar la anotación.
        faltan = [s for s, post in entrada["redes"].items() if post is None]
        _avisar(clave, video, cuando, faltan, _motivo(e, cfg))
        for servicio in faltan:
            del entrada["redes"][servicio]

    try:
        _quitar_si_vacia(estado["buffer"], ruta)
        guardar()
    except Exception as e:
        log(f"[{clave}] No pude guardar la anotación de Buffer: {e}")


# ---------------------------------------------------------------- confirmar
def _consultar(estado):
    """Una consulta por marca. Quita lo que ya tiene resultado y avisa lo que falló."""
    pendientes = estado["buffer"]
    for clave, cfg in MARCAS.items():
        ids = [post for d in pendientes.values() if d["marca"] == clave for post in d["redes"].values()]
        if not ids:
            continue
        try:
            resultados = buffer_api.consultar_publicaciones(_llave(cfg), ids)
        except Exception as e:
            log(f"[{clave}] No pude consultar el estado en Buffer: {limpio(e)}")
            continue
        for ruta, d in list(pendientes.items()):
            if d["marca"] != clave:
                continue
            for servicio, post_id in list(d["redes"].items()):
                r = resultados.get(post_id) or {}
                situacion = r.get("status")
                if situacion == "sent":
                    log(f"[{clave}] {d['video']}: publicado en {REDES[servicio]}. {r.get('externalLink') or ''}")
                elif situacion in ("error", "draft", "needs_approval"):
                    detalle = (r.get("error") or {}).get("message") or f"quedó en estado '{situacion}'"
                    if servicio == "youtube" and situacion == "error":  # no salió: no cuenta para el tope
                        usos = estado.get("youtube", {}).get(clave, [])
                        if d.get("youtube_en") in usos:
                            usos.remove(d["youtube_en"])
                    if servicio == "youtube" and _TOPE_ALCANZADO.search(detalle):
                        log(f"[{clave}] {d['video']}: YouTube llegó a su tope diario; queda sin YouTube.")
                    else:
                        _avisar(clave, d["video"], d["programada"], [servicio], limpio(f"Buffer: {detalle}"))
                else:
                    continue  # scheduled / sending: todavía en camino
                del d["redes"][servicio]
            _quitar_si_vacia(pendientes, ruta)


def _confirmar(estado, guardar, inicio_revision):
    pendientes = estado["buffer"]
    if not pendientes:
        return

    # Envíos cortados a la mitad en una revisión anterior (no se reintentan).
    for ruta, d in list(pendientes.items()):
        cortadas = [s for s, post in d["redes"].items() if post is None]
        _avisar(d["marca"], d["video"], d["programada"], cortadas,
                "La revisión se interrumpió mientras se enviaba.", incierto=True)
        for servicio in cortadas:
            del d["redes"][servicio]
        _quitar_si_vacia(pendientes, ruta)

    def hay_nuevos():
        return any(d["creado"] >= inicio_revision for d in pendientes.values())

    if hay_nuevos():
        for espera in ESPERAS:
            time.sleep(espera)
            _consultar(estado)
            if not hay_nuevos():
                break
    else:
        _consultar(estado)

    for ruta, d in list(pendientes.items()):
        if time.time() - d["creado"] >= RETENCION_BUFFER:
            _avisar(d["marca"], d["video"], d["programada"], list(d["redes"]),
                    "Buffer no confirmó el resultado a tiempo. Míralo en publish.buffer.com.", incierto=True)
            del pendientes[ruta]
        else:
            log(f"[{d['marca']}] {d['video']}: Buffer todavía no confirma; se revisa en la próxima hora.")
    guardar()


def confirmar(estado, guardar, inicio_revision):
    """Buffer acepta el envío y publica después: aquí se comprueba si de verdad salió."""
    try:
        _confirmar(estado, guardar, inicio_revision)
    except Exception as e:
        log(f"No pude confirmar los envíos de Buffer: {limpio(e)}")


# ---------------------------------------------------------------- simulacro
def _probar_r2(clave):
    """Sube un archivo diminuto de prueba a R2, lo abre por el enlace público, lo busca y lo borra."""
    try:
        almacen = r2.R2()
        objeto = f"pruebas/simulacro-{clave}-{uuid.uuid4().hex}.mp4"
        contenido = b"prueba"
        enlace = almacen.subir(objeto, contenido)
        try:
            r2.comprobar_publico(enlace, len(contenido))
            if objeto not in almacen.listar("pruebas/"):
                raise r2.ErrorR2("El archivo de prueba no aparece en la lista del bucket.")
        finally:
            almacen.borrar(objeto)
        if objeto in almacen.listar("pruebas/"):
            raise r2.ErrorR2("El archivo de prueba sigue en el bucket después de borrarlo.")
        log(f"[{clave}] R2: OK (subir, abrir el enlace, listar y borrar).")
    except Exception as e:
        log(f"[{clave}] R2: PROBLEMA. {limpio(e)}")


def _ensayar_tope(clave, estado):
    """Muestra qué pasaría con varios videos seguidos, sin enviar nada ni tocar la memoria real."""
    ahora = time.time()
    copia = {"youtube": {clave: list(estado.get("youtube", {}).get(clave, []))}}
    van = len(_usos_youtube(copia, clave, ahora))
    pasos = []
    for numero in range(1, TOPE_YOUTUBE + 2):
        redes = redes_para(copia, clave, ahora)
        pasos.append(f"video {numero} -> {' y '.join(REDES[s] for s in redes)}")
        if "youtube" in redes:
            copia["youtube"][clave].append(ahora)
    log(f"[{clave}] Tope de YouTube: {TOPE_YOUTUBE} en 24 horas; contados ahora: {van}. "
        f"Ensayo de videos seguidos (además de Facebook e Instagram): {'; '.join(pasos)}.")


def comprobar_simulacro(clave, cfg, estado):
    """No publica nada: prueba R2, la llave de Buffer, muestra los canales y ensaya el tope de YouTube."""
    _ensayar_tope(clave, estado)
    _probar_r2(clave)
    try:
        canales = buffer_api.listar_canales(_llave(cfg))
    except Exception as e:
        log(f"[{clave}] Llave de Buffer: CON PROBLEMAS. {_motivo(e, cfg)}")
        return
    log(f"[{clave}] Llave de Buffer: OK. Canales encontrados: {len(canales)}")
    for c in canales:
        avisos = (" — DESCONECTADO" if c.get("isDisconnected") else "") + \
                 (" — BLOQUEADO" if c.get("isLocked") else "")
        log(f"[{clave}]    - nombre: {buffer_api.nombre_canal(c)} | usuario: {c.get('name')} | "
            f"red: {c.get('service')} | tipo: {c.get('type')}{avisos}")
    for servicio, red in REDES.items():
        try:
            canal = buffer_api.elegir_canal(canales, servicio)
            log(f"[{clave}] {red}: se publicaría en '{buffer_api.nombre_canal(canal)}'.")
        except ErrorBuffer as e:
            log(f"[{clave}] {red}: PROBLEMA. {e}")
