"""PRUEBA: ¿Buffer lee el video desde R2 y lo marca como generado con IA? Solo crea BORRADORES:
no publica nada.

Usa un video de la carpeta /prueba de Dropbox (no lo mueve ni lo borra; nunca toca cola,
publicados, revisar ni la memoria del publicador). Pasos en PRUEBA-R2.md.

  1. Copia el video a R2 y comprueba el enlace público.
  2. Crea un borrador en TikTok y YouTube de cada marca, igual que el publicador.
  3. Pregunta a Buffer si leyó cada video y si quedó la marca de IA.
  4. Borra los borradores que creó.
"""
import sys
import time
from datetime import datetime

import buffer_api
import r2
import tiktok_youtube
from buffer_api import REDES, ErrorBuffer
from comun import MARCAS, ZONA_COLOMBIA, limpio, log
from dropbox_api import Dropbox, ErrorDropbox

CARPETA = "/prueba"
ESPERAS = (15, 30, 30, 45, 60)  # segundos entre consultas mientras Buffer procesa los videos

_BORRAR = """
mutation Borrar($input: DeletePostInput!) {
  deletePost(input: $input) {
    __typename
    ... on DeletePostSuccess { id }
    ... on MutationError { message }
  }
}"""
_ARCHIVOS = "query Archivos($id: PostId!) { post(input: { id: $id }) { assets { status type } } }"
_VIDEO = """
query Video($id: PostId!) {
  post(input: { id: $id }) {
    assets { ... on VideoAsset { video { durationMs width height } } }
  }
}"""


_MARCA_IA = """
query MarcaIA($id: PostId!) {
  post(input: { id: $id }) {
    metadata {
      __typename
      ... on TiktokPostMetadata { isAiGenerated }
      ... on YoutubePostMetadata { isAiGenerated }
    }
  }
}"""


class Peligro(Exception):
    """Algo no quedó como borrador: se detiene la prueba."""


def datos_borrador(servicio, canal_id, texto, url_video):
    datos = buffer_api.datos_publicacion(servicio, canal_id, texto, url_video, "Prueba")
    datos["mode"] = "addToQueue"  # el del ejemplo oficial de borradores. NUNCA "shareNow" aquí.
    datos["saveToDraft"] = True
    return datos


def borrar(llave, post_id):
    r = buffer_api._llamar(llave, _BORRAR, {"input": {"id": post_id}}).get("deletePost") or {}
    if r.get("__typename") != "DeletePostSuccess":
        raise ErrorBuffer(f"Buffer no borró la publicación: {r.get('message') or r}")


def crear_borrador(llave, datos, etiqueta):
    """Crea el borrador y comprueba que DE VERDAD sea borrador. Si no, lo borra y detiene todo."""
    if datos.get("saveToDraft") is not True or datos.get("mode") == "shareNow":
        raise Peligro("La petición no estaba marcada como borrador; no se envía.")
    try:
        post_id = buffer_api.crear_publicacion(llave, datos)
    except ErrorBuffer as e:
        if e.incierto:
            raise Peligro(f"{etiqueta}: no se sabe si Buffer creó algo ({e}). Mira publish.buffer.com "
                          "(Drafts y Queue) y borra lo que diga PRUEBA.") from None
        log(f"{etiqueta}: RECHAZADO. {e}")
        return None
    try:
        situacion = (buffer_api.consultar_publicaciones(llave, [post_id])[post_id] or {}).get("status")
    except Exception as e:
        situacion = f"desconocida ({limpio(e)})"
    if situacion != "draft":
        try:
            borrar(llave, post_id)
            resultado = "La borré."
        except Exception as e:
            resultado = f"NO PUDE BORRARLA ({limpio(e)}): bórrala YA en publish.buffer.com."
        raise Peligro(f"{etiqueta}: quedó en estado '{situacion}' y no como borrador. {resultado}")
    log(f"{etiqueta}: Buffer ACEPTÓ el borrador (id {post_id}).")
    return post_id


def revisar_video(llave, post_id):
    """(veredicto, detalle). veredicto: 'leido', 'fallo', 'procesando' o 'sin_datos'."""
    try:
        archivos = (buffer_api._llamar(llave, _ARCHIVOS, {"id": post_id})["post"] or {}).get("assets") or []
    except Exception as e:
        return "sin_datos", f"no pude consultar el archivo: {limpio(e)}"
    if not archivos:
        return "sin_datos", "el borrador no muestra ningún archivo"
    estados = [a.get("status") for a in archivos]
    if "failed" in estados:
        return "fallo", "Buffer marcó el archivo como 'failed' (no llegó o no pudo procesarlo)"
    if "processing" in estados:
        return "procesando", "Buffer todavía lo está procesando"
    try:
        video = buffer_api._llamar(llave, _VIDEO, {"id": post_id})["post"]["assets"][0]["video"]
        if video["width"] > 0 and video["height"] > 0:
            return "leido", f"{video['width']}x{video['height']}, duración informada: {video['durationMs']}"
        return "sin_datos", f"estado '{estados[0]}' pero sin medidas del video"
    except Exception as e:
        return "sin_datos", f"estado '{estados[0]}', sin datos del video: {limpio(e)}"


def esperar_videos(borradores):
    """borradores: lista de (etiqueta, llave, id). Devuelve {etiqueta: (veredicto, detalle)}."""
    resultados = {}
    for espera in ESPERAS:
        time.sleep(espera)
        for etiqueta, llave, post_id in borradores:
            if resultados.get(etiqueta, ("procesando",))[0] in ("procesando", "sin_datos"):
                resultados[etiqueta] = revisar_video(llave, post_id)
        if all(v in ("leido", "fallo") for v, _ in resultados.values()):
            break
    return resultados


def marca_ia(llave, post_id):
    """(True si Buffer guardó la marca de IA, detalle)."""
    try:
        datos = buffer_api._llamar(llave, _MARCA_IA, {"id": post_id})["post"]["metadata"] or {}
    except Exception as e:
        return False, f"no pude consultarla: {limpio(e)}"
    if datos.get("isAiGenerated") is True:
        return True, "marcado como generado con IA"
    return False, f"SIN marca de IA (isAiGenerated = {datos.get('isAiGenerated')})"


def video_de_prueba(db):
    try:
        archivos = db.listar(CARPETA)
    except ErrorDropbox as e:
        if "not_found" not in str(e):
            raise
        archivos = []
    videos = sorted((e for e in archivos if e["name"].lower().endswith(".mp4")), key=lambda e: e["name"])
    if not videos:
        raise ErrorDropbox(f"No hay ningún .mp4 en la carpeta {CARPETA} de Dropbox "
                           "(Aplicaciones/publicador-reels-julian/prueba). Copia uno ahí y vuelve a ejecutar.")
    return videos[0]


def probar():
    almacen = r2.R2()
    db = Dropbox()
    video = video_de_prueba(db)
    log(f"Video de prueba: {video['name']} ({video['size']} bytes)")

    # Primero las llaves y canales: si algo falta, que no se creen borradores a medias.
    cuentas = {}
    for clave, cfg in MARCAS.items():
        llave = tiktok_youtube._llave(cfg)
        canales = buffer_api.listar_canales(llave)
        cuentas[clave] = (llave, {s: buffer_api.elegir_canal(canales, s) for s in REDES})
        log(f"[{clave}] Canales: " + ", ".join(
            f"{REDES[s]} '{buffer_api.nombre_canal(c)}'" for s, c in cuentas[clave][1].items()))

    contenido = db.descargar(video["path_lower"])
    if len(contenido) != video["size"]:
        raise ErrorDropbox("La descarga desde Dropbox quedó incompleta.")
    enlace_r2 = almacen.subir(almacen.nombre_nuevo("pruebas"), contenido)
    log("Video copiado a R2.")
    r2.comprobar_publico(enlace_r2, len(contenido))
    log("Enlace público de R2: HEAD y GET responden video/mp4 con el tamaño correcto.")

    texto = f"PRUEBA BORRADOR - NO PUBLICAR ({datetime.now(ZONA_COLOMBIA):%d/%m %H:%M})."
    borradores, rechazados, etiquetas, marcas = [], [], [], {}
    try:
        for clave in MARCAS:
            llave, canales = cuentas[clave]
            for servicio in REDES:
                etiqueta = f"{clave}, {REDES[servicio]}"
                etiquetas.append(etiqueta)
                post_id = crear_borrador(llave, datos_borrador(servicio, canales[servicio]["id"],
                                                               f"{texto} {etiqueta}", enlace_r2), etiqueta)
                if post_id:
                    borradores.append((etiqueta, llave, post_id))
                else:
                    rechazados.append(etiqueta)

        log("Esperando a que Buffer procese los videos...")
        resultados = esperar_videos(borradores)
        for etiqueta, llave, post_id in borradores:
            marcas[etiqueta] = marca_ia(llave, post_id)
    finally:
        for etiqueta, llave, post_id in borradores:
            try:
                borrar(llave, post_id)
                log(f"{etiqueta}: borrador de prueba borrado.")
            except Exception as e:
                log(f"{etiqueta}: NO PUDE BORRAR el borrador ({limpio(e)}). Bórralo en publish.buffer.com, "
                    "sin publicarlo.")

    log("")
    log("================ RESULTADO ================")
    nombres = {"leido": "Buffer leyó el video", "fallo": "EL VIDEO FALLÓ",
               "procesando": "video sin terminar de procesar", "sin_datos": "video sin confirmar"}
    for etiqueta in etiquetas:
        if etiqueta in rechazados:
            log(f"{etiqueta}: RECHAZADO al crear el borrador.")
        else:
            veredicto, detalle = resultados[etiqueta]
            log(f"{etiqueta}: {nombres[veredicto]} ({detalle}); {marcas[etiqueta][1]}.")

    log("")
    if rechazados or any(v == "fallo" for v, _ in resultados.values()):
        log("CONCLUSIÓN: LA PRUEBA FALLÓ: Buffer rechazó el envío o el video.")
        return False
    if not all(marcada for marcada, _ in marcas.values()):
        log("CONCLUSIÓN: LA PRUEBA FALLÓ: no consta la marca de IA en todos los borradores.")
        return False
    if all(v == "leido" for v, _ in resultados.values()):
        log("CONCLUSIÓN: Buffer leyó el video y guardó la marca de IA en las 4 redes.")
    else:
        log("CONCLUSIÓN: la marca de IA quedó en las 4 redes; Buffer no terminó de confirmar algún video.")
    return True


def main():
    try:
        return 0 if probar() else 1
    except Exception as e:
        log(f"LA PRUEBA SE DETUVO: {limpio(e)}")
        log("Si alcanzó a crear borradores, bórralos en publish.buffer.com. No los publiques.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
