"""Estudio de la competencia en Instagram (Business Discovery de Meta).

Lee las cuentas de competencia.txt, trae sus últimas publicaciones (texto, me gusta, comentarios)
y deja en Dropbox /metricas/competencia-<marca>.md los videos que mejor les funcionaron, con su
gancho (primeras líneas del texto). Las tareas de Claude lo leen para escribir mejores guiones.

Solo LEE. Instagram no da las vistas de otras cuentas: se ordena por interacción
(me gusta + 3 x comentarios) dividida por seguidores, para comparar cuentas grandes y pequeñas.
"""
import os
from datetime import datetime, timezone

import meta
from comun import MARCAS, ZONA_COLOMBIA, ErrorApi, log

ARCHIVO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "competencia.txt")
POR_CUENTA = 25
TOP = 20


def leer_lista():
    """Devuelve {marca: [cuentas]} y {marca: [hashtags]} (líneas 'tag:palabra')."""
    cuentas, tags, actual = {k: [] for k in MARCAS}, {k: [] for k in MARCAS}, None
    if not os.path.exists(ARCHIVO):
        return cuentas, tags
    for linea in open(ARCHIVO, encoding="utf-8"):
        linea = linea.strip()
        if not linea or linea.startswith("#"):
            continue
        if linea.startswith("[") and linea.endswith("]"):
            actual = linea[1:-1].strip().lower()
            continue
        if actual in cuentas:
            if linea.lower().startswith("tag:"):
                tags[actual].append(linea[4:].strip().lstrip("#").replace(" ", "").lower())
            else:
                cuentas[actual].append(linea.lstrip("@").split("/")[-1].split("?")[0])
    return cuentas, tags


def por_hashtag(cfg, token, tag):
    """Publicaciones top de un hashtag (Instagram permite 30 hashtags distintos por semana)."""
    r = meta._llamar("GET", "ig_hashtag_search", token, params={"user_id": cfg["ig_id"], "q": tag})
    ids = [d["id"] for d in r.get("data", [])]
    if not ids:
        return []
    r = None
    for limite in (25, 10, 5):  # Meta a veces responde 500 "reduce the amount of data": se pide menos
        try:
            r = meta._llamar("GET", f"{ids[0]}/top_media", token, params={
                "user_id": cfg["ig_id"], "limit": limite,
                "fields": "caption,like_count,comments_count,timestamp,media_type,permalink"})
            break
        except ErrorApi as e:
            if "reduce the amount" not in str(e) or limite == 5:
                raise
    filas = []
    for m in r.get("data", []):
        likes, coment = m.get("like_count") or 0, m.get("comments_count") or 0
        filas.append({"tag": tag, "tipo": m.get("media_type") or "-", "fecha": (m.get("timestamp") or "")[:10],
                      "likes": likes, "coment": coment, "puntaje": likes + 3 * coment,
                      "gancho": _gancho(m.get("caption")), "link": m.get("permalink") or ""})
    return filas


def _gancho(texto):
    lineas = [l.strip() for l in (texto or "").split("\n") if l.strip() and not l.strip().startswith("#")]
    return " / ".join(lineas[:2])[:160].replace("|", "/") or "(sin texto)"


def estudiar(cfg, token, usuario):
    campos = (f"business_discovery.username({usuario}){{username,followers_count,media_count,"
              f"media.limit({POR_CUENTA}){{caption,like_count,comments_count,timestamp,media_product_type,permalink}}}}")
    r = meta._llamar("GET", cfg["ig_id"], token, params={"fields": campos})
    bd = r.get("business_discovery") or {}
    seguidores = bd.get("followers_count") or 0
    filas = []
    for m in (bd.get("media") or {}).get("data", []):
        likes, coment = m.get("like_count") or 0, m.get("comments_count") or 0
        filas.append({
            "cuenta": usuario, "seguidores": seguidores, "tipo": m.get("media_product_type") or "-",
            "fecha": (m.get("timestamp") or "")[:10], "likes": likes, "coment": coment,
            "puntaje": round((likes + 3 * coment) * 1000 / max(seguidores, 1), 1),
            "gancho": _gancho(m.get("caption")), "link": m.get("permalink") or "",
        })
    return seguidores, filas


def armar_texto(nombre, filas, resumen, errores, ahora, filas_tag=()):
    l = [f"# Competencia en Instagram — {nombre}",
         f"Actualizado: {ahora.astimezone(ZONA_COLOMBIA):%Y-%m-%d %H:%M} (hora Colombia).",
         "Puntaje = (me gusta + 3 x comentarios) por cada 1.000 seguidores. Más alto = le funcionó mejor a esa cuenta.",
         "Úsalo para copiar ESTRUCTURAS y tipos de gancho, nunca el contenido.", "",
         "## Cuentas estudiadas"]
    l += [f"- {c}: {s} seguidores" for c, s in resumen] or ["- (ninguna: agrega cuentas en competencia.txt)"]
    l += ["", f"## Las {TOP} publicaciones que mejor les funcionaron", "",
          "| Puntaje | Cuenta | Tipo | Fecha | Me gusta | Coment. | Gancho (primeras líneas) | Link |",
          "|---|---|---|---|---|---|---|---|"]
    for f in sorted(filas, key=lambda f: f["puntaje"], reverse=True)[:TOP]:
        l.append(f"| {f['puntaje']} | {f['cuenta']} | {f['tipo']} | {f['fecha']} | {f['likes']} | {f['coment']} | "
                 f"{f['gancho']} | {f['link']} |")
    if filas_tag:
        l += ["", f"## Lo que más pega por hashtag (top {TOP})", "Puntaje = me gusta + 3 x comentarios.", "",
              "| Puntaje | Hashtag | Tipo | Fecha | Me gusta | Coment. | Gancho (primeras líneas) | Link |",
              "|---|---|---|---|---|---|---|---|"]
        vistos, unicas = set(), []
        for f in sorted(filas_tag, key=lambda f: f["puntaje"], reverse=True):
            if f["link"] not in vistos:  # el mismo video puede salir en varios hashtags
                vistos.add(f["link"]); unicas.append(f)
        for f in unicas[:TOP]:
            l.append(f"| {f['puntaje']} | #{f['tag']} | {f['tipo']} | {f['fecha']} | {f['likes']} | {f['coment']} | "
                     f"{f['gancho']} | {f['link']} |")
    if errores:
        l += ["", "## Cuentas o hashtags que no se pudieron leer",
              "Casi siempre: la cuenta es personal (no de negocio/creador) o el nombre está mal escrito."]
        l += [f"- {e}" for e in errores]
    return "﻿" + "\n".join(l) + "\n"


def correr(db):
    ahora = datetime.now(timezone.utc)
    lista, tags = leer_lista()
    for clave, cfg in MARCAS.items():
        token = os.environ.get(cfg["token_env"])
        if not token:
            continue
        filas, resumen, errores = [], [], []
        for usuario in lista.get(clave, []):
            try:
                seg, f = estudiar(cfg, token, usuario)
                resumen.append((usuario, seg)); filas += f
            except ErrorApi as e:
                errores.append(f"{usuario}: {str(e)[:160]}")
        filas_tag = []
        for tag in tags.get(clave, []):
            try:
                filas_tag += por_hashtag(cfg, token, tag)
            except ErrorApi as e:
                errores.append(f"#{tag}: {str(e)[:160]}")
        db.guardar_metricas(f"competencia-{clave}.md",
                            armar_texto(cfg["nombre"], filas, resumen, errores, ahora, filas_tag))
        log(f"[{clave}] competencia: {len(resumen)} cuentas, {len(filas)} publicaciones, "
            f"{len(filas_tag)} por hashtag, {len(errores)} errores")
        for e in errores:
            log(f"[{clave}]   no se pudo: {e}")
