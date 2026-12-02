"""Cloudflare R2 (API compatible con S3), solo con la biblioteca estándar.

Aquí se copia cada video para que Buffer (TikTok y YouTube) lo pueda leer.
El publicador usa SU PROPIO bucket (R2_BUCKET) con una llave limitada a ese bucket.
"""
import hashlib
import hmac
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

from comun import ErrorApi, ErrorRed, http, limpio

VARIABLES = ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET", "R2_PUBLIC_URL")
# Lo ÚNICO que el programa puede borrar del bucket.
CARPETAS_BORRABLES = ("cafe/", "cartas/", "pruebas/")


class ErrorR2(ErrorApi):
    pass


def _hmac(llave, texto):
    return hmac.new(llave, texto.encode("utf-8"), hashlib.sha256).digest()


def _consulta(pares):
    """Parámetros de la dirección, codificados y ordenados como los exige la firma."""
    return "&".join(sorted(f"{urllib.parse.quote(k, safe='-_.~')}={urllib.parse.quote(v, safe='-_.~')}"
                           for k, v in pares))


def firmar(metodo, url, cabeceras, hash_cuerpo, llave_id, secreto, region, ahora):
    """Firma AWS Signature V4. Devuelve las cabeceras con las que hay que hacer la petición.
    'url' va con la ruta y los parámetros ya codificados."""
    partes = urllib.parse.urlsplit(url)
    fecha_hora = ahora.strftime("%Y%m%dT%H%M%SZ")
    fecha = fecha_hora[:8]
    todas = {k.lower(): str(v).strip() for k, v in cabeceras.items()}
    todas.update({"host": partes.netloc, "x-amz-content-sha256": hash_cuerpo, "x-amz-date": fecha_hora})
    nombres = ";".join(sorted(todas))
    parametros = _consulta(urllib.parse.parse_qsl(partes.query, keep_blank_values=True))
    canonica = "\n".join([metodo, partes.path or "/", parametros,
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

    def _pedir(self, metodo, url, cabeceras=None, datos=None, timeout=60):
        firmadas = firmar(metodo, url, cabeceras or {}, hashlib.sha256(datos or b"").hexdigest(),
                          self._llave_id, self._secreto, "auto", datetime.now(timezone.utc))
        estado, _, c = http(metodo, url, firmadas, raw=datos, timeout=timeout)
        return estado, c

    @staticmethod
    def _error(que, estado, cuerpo):
        texto = cuerpo.decode("utf-8", errors="replace")
        codigo = re.search(r"<Code>(.*?)</Code>", texto)
        mensaje = re.search(r"<Message>(.*?)</Message>", texto)
        return ErrorR2(limpio(f"R2 {que} (HTTP {estado}, {codigo.group(1) if codigo else 'sin código'}): "
                              f"{mensaje.group(1) if mensaje else ''}"))

    @staticmethod
    def _ruta(objeto):
        return urllib.parse.quote(objeto, safe="/-_.~")

    def subir(self, objeto, datos, tipo="video/mp4"):
        """Sube el archivo y devuelve su dirección pública."""
        estado, c = self._pedir("PUT", f"{self._api}/{self._ruta(objeto)}", {"Content-Type": tipo},
                                datos, timeout=300)
        if estado != 200:
            raise self._error("no aceptó el archivo", estado, c)
        return f"{self._publica}/{self._ruta(objeto)}"

    def listar(self, prefijo):
        """Nombres de todos los archivos del bucket que empiezan por 'prefijo'."""
        nombres, siguiente = [], None
        while True:
            pares = [("list-type", "2"), ("prefix", prefijo)]
            if siguiente:
                pares.append(("continuation-token", siguiente))
            estado, c = self._pedir("GET", f"{self._api}?{_consulta(pares)}")
            if estado != 200:
                raise self._error("no dejó ver los archivos", estado, c)
            try:
                raiz = ET.fromstring(c)
            except ET.ParseError:
                raise ErrorR2("R2 respondió algo que no entiendo al pedir la lista.") from None
            campos = {}
            for e in raiz.iter():
                campos.setdefault(e.tag.rpartition("}")[2], []).append(e.text or "")
            nombres += campos.get("Key", [])
            if campos.get("IsTruncated", ["false"])[0] != "true":
                return nombres
            siguiente = campos["NextContinuationToken"][0]

    def borrar(self, objeto):
        if ".." in objeto or not objeto.startswith(CARPETAS_BORRABLES) or not objeto.endswith(".mp4"):
            raise ErrorR2(f"Borrado bloqueado en R2: {objeto} no es un video del publicador.")
        estado, c = self._pedir("DELETE", f"{self._api}/{self._ruta(objeto)}")
        if estado not in (200, 204):
            raise self._error("no borró el archivo", estado, c)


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
