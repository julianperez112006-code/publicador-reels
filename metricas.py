"""Métricas diarias: lee cómo le va a cada Reel (Facebook + Instagram) y deja un resumen
por marca en Dropbox: /metricas/cafe.md y /metricas/cartas.md.

Solo LEE de Meta. No publica, no mueve ni borra nada de la cola.
Las tareas diarias de Claude leen esos archivos para mejorar los videos.

Las vistas, alcance, guardados, compartidos y tiempo visto necesitan dos permisos extra en el
token de Meta: read_insights e instagram_manage_insights (ver RENOVAR-META.md). Sin ellos igual
se guardan me gusta y comentarios, y el archivo avisa qué falta.
"""
import os
import sys
from datetime import datetime, timedelta, timezone

import meta
from comun import MARCAS, ZONA_COLOMBIA, ErrorApi, log
from dropbox_api import Dropbox

DIAS = 21  # videos de las últimas 3 semanas
IG_METRICAS = ["views", "reach", "saved", "shares", "ig_reels_avg_watch_time"]
FB_METRICAS = ["blue_reels_play_count", "post_video_avg_time_watched"]


def _fecha(texto):
    # Meta manda "2026-12-02T22:00:12+0000"
    return datetime.strptime(texto, "%Y-%m-%dT%H:%M:%S%z")


def _titulo(texto):
    for linea in (texto or "").split("\n"):
        linea = linea.strip()
        if linea:
            return linea[:90].replace("|", "/")
    return "(sin copy)"


def _valor_insight(dato):
    valores = dato.get("values") or []
    if valores:
        return valores[0].get("value")
    return dato.get("total_value", {}).get("value")


def _insights(ruta, token, metricas, faltan):
    """Pide las métricas una por una: si una no está permitida, las otras siguen."""
    salida = {}
    for m in metricas:
        if any(x.startswith(f"{m}:") for x in faltan):
            continue  # ya falló en otro video (casi siempre por permiso): no gastar consultas
        try:
            r = meta._llamar("GET", ruta, token, params={"metric": m})
            for dato in r.get("data", []):
                salida[dato.get("name", m)] = _valor_insight(dato)
        except ErrorApi as e:
            faltan.add(f"{m}: {str(e)[:140]}")
    return salida


def instagram(cfg, token, desde, faltan):
    r = meta._llamar("GET", f"{cfg['ig_id']}/media", token, params={
        "fields": "id,caption,timestamp,permalink,media_product_type,like_count,comments_count",
        "limit": 40})
    filas = []
    for m in r.get("data", []):
        cuando = _fecha(m["timestamp"])
        if cuando < desde or m.get("media_product_type") != "REELS":
            continue
        ins = _insights(f"{m['id']}/insights", token, IG_METRICAS, faltan)
        media_ms = ins.get("ig_reels_avg_watch_time")
        filas.append({
            "red": "IG", "cuando": cuando, "titulo": _titulo(m.get("caption")),
            "vistas": ins.get("views"), "alcance": ins.get("reach"),
            "likes": m.get("like_count"), "coment": m.get("comments_count"),
            "guardados": ins.get("saved"), "compartidos": ins.get("shares"),
            "seg_vistos": round(media_ms / 1000, 1) if isinstance(media_ms, (int, float)) else None,
        })
    return filas


def facebook(cfg, token, desde, faltan):
    r = meta._llamar("GET", f"{cfg['page_id']}/video_reels", token, params={
        "fields": "id,description,created_time,likes.summary(true).limit(0),comments.summary(true).limit(0)",
        "limit": 40})
    filas = []
    for v in r.get("data", []):
        cuando = _fecha(v["created_time"])
        if cuando < desde:
            continue
        ins = _insights(f"{v['id']}/video_insights", token, FB_METRICAS, faltan)
        media_ms = ins.get("post_video_avg_time_watched")
        filas.append({
            "red": "FB", "cuando": cuando, "titulo": _titulo(v.get("description")),
            "vistas": ins.get("blue_reels_play_count"), "alcance": None,
            "likes": (v.get("likes") or {}).get("summary", {}).get("total_count"),
            "coment": (v.get("comments") or {}).get("summary", {}).get("total_count"),
            "guardados": None, "compartidos": None,
            "seg_vistos": round(media_ms / 1000, 1) if isinstance(media_ms, (int, float)) else None,
        })
    return filas


def _c(x):
    return "-" if x is None else str(x)


def armar_texto(nombre, filas, faltan, errores, ahora):
    lineas = [
        f"# Métricas {nombre}",
        f"Actualizado: {ahora.astimezone(ZONA_COLOMBIA):%Y-%m-%d %H:%M} (hora Colombia). Videos de los últimos {DIAS} días.",
        "Un video necesita ~48 h para mostrar cómo le fue: no juzgar los de menos de 48 h.",
        "",
        "| Publicado | Horas | Red | Título (1ª línea del copy) | Vistas | Alcance | Likes | Coment. | Guardados | Compartidos | Seg. vistos promedio |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for f in sorted(filas, key=lambda f: f["cuando"], reverse=True):
        horas = int((ahora - f["cuando"]).total_seconds() // 3600)
        lineas.append(
            f"| {f['cuando'].astimezone(ZONA_COLOMBIA):%Y-%m-%d %H:%M} | {horas} | {f['red']} | {f['titulo']} | "
            f"{_c(f['vistas'])} | {_c(f['alcance'])} | {_c(f['likes'])} | {_c(f['coment'])} | "
            f"{_c(f['guardados'])} | {_c(f['compartidos'])} | {_c(f['seg_vistos'])} |")
    if not filas:
        lineas.append("| (sin videos en este periodo) |||||||||||")
    lineas += ["", "TikTok y YouTube: todavía no se leen (salen por Buffer)."]
    if faltan:
        lineas += ["", "## Datos que Meta no entregó",
                   "Casi siempre es porque al token le faltan los permisos read_insights e instagram_manage_insights (ver RENOVAR-META.md)."]
        lineas += [f"- {x}" for x in sorted(faltan)[:12]]
    if errores:
        lineas += ["", "## Errores"] + [f"- {x}" for x in errores]
    return "\ufeff" + "\n".join(lineas) + "\n"  # marca UTF-8 para que las tildes se lean bien


def main():
    ahora = datetime.now(timezone.utc)
    desde = ahora - timedelta(days=DIAS)
    db = Dropbox()
    hubo_error = False
    for clave, cfg in MARCAS.items():
        token = os.environ.get(cfg["token_env"])
        filas, faltan, errores = [], set(), []
        if not token:
            errores.append(f"Falta el secreto {cfg['token_env']}.")
        else:
            for nombre_red, funcion in (("Instagram", instagram), ("Facebook", facebook)):
                try:
                    filas += funcion(cfg, token, desde, faltan)
                except ErrorApi as e:
                    errores.append(f"{nombre_red}: {str(e)[:200]}")
        if errores:
            hubo_error = True
        db.guardar_metricas(f"{clave}.md", armar_texto(cfg["nombre"], filas, faltan, errores, ahora))
        log(f"[{clave}] {len(filas)} videos guardados en /metricas/{clave}.md "
            f"({len(faltan)} datos faltantes, {len(errores)} errores)")
        for x in sorted(faltan)[:8]:
            log(f"[{clave}]   falta: {x[:150]}")
    try:  # estudio de la competencia: si falla, no daña las métricas propias
        import competencia
        competencia.correr(db)
    except Exception as e:
        log(f"Competencia: no se pudo estudiar ({type(e).__name__}: {str(e)[:200]})")
    return 1 if hubo_error else 0


if __name__ == "__main__":
    sys.exit(main())
