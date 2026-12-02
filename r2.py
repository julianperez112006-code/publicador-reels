"""Cloudflare R2 (API compatible con S3), solo con la biblioteca estándar.

El publicador usa SU PROPIO bucket (R2_BUCKET) con una llave limitada a ese bucket.
Por ahora solo lo usa la prueba de borradores (prueba_buffer.py).
"""
import hashlib
import hmac
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone

from comun import ErrorApi, ErrorRed, http, limpio

VARIABLES = ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET", "R2_PUBLIC_URL")


class ErrorR2(ErrorApi):
    pass


def _hmac(llave, texto):
    return hmac.new(llave, texto.encode("utf-8"), hashlib.sha256).digest()


def firmar(metodo, url, cabeceras, hash_cuerpo, llave_id, secreto, region, ahora):
    """Firma AWS Signature V4. Devuelve las cabeceras con las que hay que hacer la petición.
    'url' va sin parámetros y con la ruta ya codificada."""
    partes = urllib.parse.urlsplit(url)
    fecha_hora = ahora.strftime("%Y%m%dT%H%M%SZ")
    fecha = fecha_hora[:8]
    todas = {k.lower(): str(v).strip() for k, v in cabeceras.items()}
    todas.update({"host": partes.netloc, "x-amz-content-sha256": hash_cuerpo, "x-amz-date": fecha_hora})
    nombres = ";".join(sorted(todas))
    canonica = "\n".join([metodo, partes.path or "/", "",
                          "".join(f"{k}:{todas[k]}\n" for k in sorted(todas)), nombres, hash_cuerpo])
    ambito = f"{fecha}/{region}/s3/aws4_request"
    a_firmar = "\n".join(["AWS4-HMAC-SHA256", fecha_hora, ambito,
                          hashlib.sha256(canonica.encode("utf-8")).hexdigest()])
    llave = ("AWS4" + secreto).encode("utf-8")
    for trozo in (fecha, region, "s3", "aws4_request"):
        llave = _hmac(llave, trozo)
    firma = hmac.new(llave, a_firmar.encode("utf-8"), hashlib.sha256).hexdigest()
    todas["authorization"] = (f"AWS4-HMAC-SHA256 Credential={llave_id}/{ambito},"
                              f"SignedHeaders={nombres},Signature={firma}")
    del todas["host"]  # la pone urllib
    return todas


class R2:
    def __init__(self):
        valores = {v: os.environ.get(v, "").strip() for v in VARIABLES}
        faltan = [v for v, valor in valores.items() if not valor]
        if faltan:
            raise ErrorR2(f"Faltan estos secretos en GitHub: {', '.join(faltan)}.")

        cuenta = valores["R2_ACCOUNT_ID"]
        if cuenta.lower().startswith("https://"):  # pegaron la dirección completa de la API: también sirve
            servidor = urllib.parse.urlsplit(cuenta).netloc
            if not servidor.endswith(".r2.cloudflarestorage.com"):
                raise ErrorR2("R2_ACCOUNT_ID no es una dirección de R2.")
        elif re.fullmatch(r"[0-9a-fA-F]{32}", cuenta):
            servidor = f"{cuenta.lower()}.r2.cloudflarestorage.com"
        else:
            raise ErrorR2("R2_ACCOUNT_ID debe ser el Account ID: 32 letras y números.")

        bucket = valores["R2_BUCKET"]
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", bucket):
            raise ErrorR2("R2_BUCKET debe ser solo el nombre del bucket (minúsculas, números y guiones).")

        publica = valores["R2_PUBLIC_URL"].rstrip("/")
        partes = urllib.parse.urlsplit(publica)
        if partes.scheme != "https" or not partes.netloc or partes.netloc.endswith(".r2.cloudflarestorage.com"):
            raise ErrorR2("R2_PUBLIC_URL debe ser la dirección PÚBLICA del bucket (https://pub-....r2.dev), "
                          "no la de la API.")

        self._api = f"https://{servidor}/{bucket}"
        self._publica = publica
        self._llave_id = valores["R2_ACCESS_KEY_ID"]
        self._secreto = valores["R2_SECRET_ACCESS_KEY"]

    @staticmethod
    def nombre_nuevo(carpeta):
        """Nombre al azar (nadie puede adivinarlo), sin espacios y terminado en .mp4."""
        return f"{carpeta}/{uuid.uuid4().hex}.mp4"

    def subir(self, objeto, datos, tipo="video/mp4"):
        """Sube el archivo y devuelve su dirección pública."""
        ruta = urllib.parse.quote(objeto, safe="/-_.~")
        url = f"{self._api}/{ruta}"
        cabeceras = firmar("PUT", url, {"Content-Type": tipo}, hashlib.sha256(datos).hexdigest(),
                           self._llave_id, self._secreto, "auto", datetime.now(timezone.utc))
        estado, _, c = http("PUT", url, cabeceras, raw=datos, timeout=300)
        if estado != 200:
            texto = c.decode("utf-8", errors="replace")
            codigo = re.search(r"<Code>(.*?)</Code>", texto)
            mensaje = re.search(r"<Message>(.*?)</Message>", texto)
            raise ErrorR2(limpio(f"R2 no aceptó el archivo (HTTP {estado}, "
                                 f"{codigo.group(1) if codigo else 'sin código'}): "
                                 f"{mensaje.group(1) if mensaje else ''}"))
        return f"{self._publica}/{ruta}"


def comprobar_publico(url, tamano):
    """Prueba el enlace público SIN llaves. HEAD y GET de un byte deben responder video/mp4,
    sin redirecciones, y el HEAD debe informar el tamaño correcto."""
    for metodo, extra in (("HEAD", {}), ("GET", {"Range": "bytes=0-0"})):
        peticion = urllib.request.Request(url, method=metodo, headers={"User-Agent": "publicador", **extra})
        try:
            with urllib.request.urlopen(peticion, timeout=60) as r:
                estado, final = r.status, r.geturl()
                tipo = r.headers.get("Content-Type", "")
                largo = r.headers.get("Content-Length")
        except urllib.error.HTTPError as e:
            raise ErrorR2(f"El enlace público respondió HTTP {e.code} a {metodo}. Revisa que el bucket tenga "
                          "activada la 'Public Development URL' y que R2_PUBLIC_URL sea la de ESE bucket.") from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise ErrorRed(f"No pude abrir el enlace público ({metodo}): {limpio(e)}") from None
        if estado not in (200, 206) or tipo.split(";")[0].strip().lower() != "video/mp4":
            raise ErrorR2(f"El enlace público responde a {metodo} HTTP {estado}, tipo '{tipo or 'ninguno'}' "
                          "(se esperaba video/mp4).")
        if final != url:
            raise ErrorR2(f"El enlace público redirige a otra dirección ({metodo}).")
        if metodo == "HEAD" and largo != str(tamano):
            raise ErrorR2(f"El enlace público informa {largo} bytes y el video tiene {tamano}.")
