"""Identificación conservadora de entidades bancarias argentinas.

CBU: código de banco + verificación de los dos bloques (módulo 10, 9713).
Cuenta institucional: correspondencia exacta en un registro PRIVADO local.
Las firmas de formato y nombres mencionados son indicios, no sustituyen
una constancia verificable. Nunca usa CBU de contrapartes.
"""
from __future__ import annotations
import json
import os
from pathlib import Path
import re
import tempfile

from catalogo_bancos import DATOS, detectar_banco

BANCOS = {codigo: nombre for codigo, nombre, _ in DATOS}
RUTA_REGISTRO = "/app/private/cuentas_institucionales.json"
MAX_REGISTRY_BYTES = 65536
MAX_CUENTAS = 100


class IdentificacionError(ValueError):
    pass


def solo_digitos(value):
    return re.sub(r"\D", "", str(value or ""))


def normalizar_cuenta(value):
    numero = solo_digitos(value).lstrip("0")
    if not 8 <= len(numero) <= 24:
        return ""
    return numero


def enmascarar_cuenta(value):
    numero = solo_digitos(value)
    return "••••" + numero[-4:] if len(numero) >= 8 else "Cuenta no disponible"


def verificar_cbu(value):
    numero = solo_digitos(value)
    if len(numero) != 22:
        return False
    for data, control, weights in (
        (numero[:7], numero[7], (7, 1, 3, 9, 7, 1, 3)),
        (numero[8:21], numero[21], (3, 9, 7, 1, 3, 9, 7, 1, 3, 9, 7, 1, 3)),
    ):
        calculado = (10 - sum(int(c)*p for c,p in zip(data,weights)) % 10) % 10
        if int(control) != calculado:
            return False
    return True


def _es_contexto_destinatario(linea):
    return bool(re.search(
        r"\b(?:DESTINATARIO|DESTINO|BENEFICIARIO|CONTRAPARTE|RECEPTOR|TERCERO)"
        r"\b", linea, re.I))


def buscar_cbu_titular(texto):
    """Extrae CBU de cabecera rotulada; NO escanea líneas de transferencias."""
    lineas = str(texto or "").splitlines()[:45]
    validas = set()
    invalidas = 0
    for i,linea in enumerate(lineas):
        if not re.search(r"\bCBU\b", linea, re.I) or _es_contexto_destinatario(linea):
            continue
        # La etiqueta debe anteceder a los 22 dígitos, evitando números
        # de contrapartes de una misma línea de movimiento.
        m = re.search(r"\bCBU\b[\s:.\-]*(?:DEL?\s+TITULAR\s*)?"
                      r"((?:\d[ \-]?){22})\b",linea,re.I)
        if not m and i+1<len(lineas) and re.search(
                r"\bCBU\s*:?\s*$",linea,re.I):
            m = re.search(r"^\s*((?:\d[ \-]?){22})\b",lineas[i+1])
        if not m:
            continue
        num = solo_digitos(m.group(1))
        if verificar_cbu(num) and num[:3] in BANCOS:
            validas.add(num)
        else:
            invalidas += 1
    return validas,invalidas


def _verificar_registro(entries):
    if not isinstance(entries,dict):
        raise IdentificacionError("El registro privado debe ser un objeto JSON.")
    if len(entries)>MAX_CUENTAS:
        raise IdentificacionError("Registro de cuentas demasiado extenso.")
    clean={}
    for cuenta,codigo in entries.items():
        normalized=normalizar_cuenta(cuenta)
        if not normalized:
            raise IdentificacionError("Una cuenta del registro privado es inválida.")
        codigo=str(codigo).zfill(3)
        if codigo not in BANCOS:
            raise IdentificacionError("Registro privado con código BCRA desconocido.")
        if normalized in clean and clean[normalized] != codigo:
            raise IdentificacionError("Hay cuentas duplicadas con bancos distintos.")
        clean[normalized]=codigo
    return clean


def leer_registro(path=None):
    lugar=Path(path or os.environ.get("IMI_REGISTRO_CUENTAS_RUTA", RUTA_REGISTRO))
    if lugar.is_symlink():
        raise IdentificacionError("El registro bancario no puede ser un enlace.")
    if not lugar.exists():
        return {}
    if not lugar.is_file():
        raise IdentificacionError("Ruta de registro bancario inválida.")
    if lugar.stat().st_size>MAX_REGISTRY_BYTES:
        raise IdentificacionError("Registro bancario supera el límite de seguridad.")
    try:
        raw=json.loads(lugar.read_text(encoding="utf-8"))
        return _verificar_registro(raw)
    except (ValueError,UnicodeError) as exc:
        raise IdentificacionError("Registro bancario local corrupto.") from exc


def registrar_cuenta(cuenta,codigo,*,path=None):
    """Persistir solo por decisión EXPLÍCITA del operador en modo privado.

    El directorio es un volumen Docker local. No se cargan datos en GitHub.
    """
    numero=normalizar_cuenta(cuenta)
    codigo=str(codigo or "").zfill(3)
    if not numero or codigo not in BANCOS:
        raise IdentificacionError("Cuenta o código bancario inválido.")
    destino=Path(path or os.environ.get("IMI_REGISTRO_CUENTAS_RUTA", RUTA_REGISTRO))
    if destino.is_symlink():
        raise IdentificacionError("El registro local no puede ser un enlace.")
    registro=leer_registro(str(destino))
    if numero in registro and registro[numero]!=codigo:
        raise IdentificacionError(
            "La cuenta ya está asociada a otro banco. "
            "Corregila manualmente tras revisar la constancia.")
    registro[numero]=codigo
    _verificar_registro(registro)
    destino.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd,temporal=tempfile.mkstemp(prefix=".cuentas_",dir=str(destino.parent))
    try:
        os.fchmod(fd,0o600)
        with os.fdopen(fd,"w",encoding="utf-8") as salida:
            json.dump(registro,salida,ensure_ascii=False,sort_keys=True)
            salida.flush()
            os.fsync(salida.fileno())
        os.replace(temporal,destino)
        os.chmod(destino,0o600)
    finally:
        if os.path.exists(temporal):
            os.unlink(temporal)
    return enmascarar_cuenta(numero)


def detectar_marca_visual_pdf(pdf_bytes):
    """OCR EXCLUSIVAMENTE del margen superior izquierdo de la primera página.

    En algunos extractos el logotipo/denominación del banco es vectorial,
    por lo que no aparece en extract_text(). No intenta leer transacciones
    ni datos de terceros; no usa APIs externas. Reconoce un banco SOLO
    si el texto OCR contiene una denominación o alias suficientemente
    específico del catálogo. Un logo aislado e ilegible no basta.
    """
    if not pdf_bytes or len(pdf_bytes) > 12 * 1024 * 1024:
        return {"estado": "no_identificado", "codigo": None,
                "detalle": "PDF vacío o excesivo para OCR visual."}
    try:
        import pypdfium2 as pdfium
        import pytesseract
        doc = pdfium.PdfDocument(pdf_bytes)
        try:
            if not 1 <= len(doc) <= 30:
                return {"estado": "no_identificado", "codigo": None,
                        "detalle": "Cantidad de páginas fuera del límite."}
            pagina = doc[0]
            ancho, alto = pagina.get_size()
            # Sólo formato típico de un extracto. Evitar PDFs gigantes,
            # con geometría inusual o con un área de rasterización excesiva.
            if (not 180 <= ancho <= 1500 or not 180 <= alto <= 1500
                    or ancho * alto * (2.5 ** 2) > 9_000_000):
                return {"estado": "no_identificado", "codigo": None,
                        "detalle": "Dimensiones de página no aptas para OCR."}
            imagen = pagina.render(scale=2.5).to_pil().convert("RGB")
            region = imagen.crop((
                0, 0, max(1, int(imagen.width * .43)),
                max(1, int(imagen.height * .16))))
            texto = pytesseract.image_to_string(
                region, lang="spa", config="--psm 11", timeout=6)
        finally:
            doc.close()
    except Exception:
        # No bloquear la conciliación por fallo del motor OCR: otros
        # métodos (CBU, cuenta y denominación textual) siguen disponibles.
        return {"estado": "no_identificado", "codigo": None,
                "detalle": "No se pudo leer el logotipo mediante OCR local."}
    encontrado = detectar_banco(texto[:800])
    if encontrado["estado"] == "identificado":
        return {"estado": "identificado",
                "codigo": encontrado["codigo"],
                "nombre": encontrado["nombre"],
                "detalle": "Denominación bancaria leída del logotipo por OCR local."}
    return {"estado": encontrado["estado"], "codigo": None,
            "detalle": "No se encontró una marca bancaria inequívoca en el margen superior."}


def identificar_banco(texto,*,cuenta_titular=None,registro=None,
                     marca_visual=None):
    """Devuelve resultado explicable: identificado, conflicto, probable o desconocido.

    Prioridad: CBU válido del titular, registro privado de cuenta completa,
    denominación del banco en cabecera. Indicios de formato NO identifican.
    """
    por_cbu,invalidos=buscar_cbu_titular(texto)
    codigos_cbu={cbu[:3] for cbu in por_cbu}
    if len(codigos_cbu)>1:
        return {"estado":"conflicto","codigo":None,"nombre":None,
                "confianza":"No confirmada",
                "detalle":"Se encontraron CBU válidas de distintas entidades en cabecera.",
                "metodo":"CBU contradictorias"}
    registro=registro or {}
    cuenta=normalizar_cuenta(cuenta_titular)
    codigo_reg=registro.get(cuenta) if cuenta else None
    cabecera_sin_cbu="\n".join(line for line in str(texto or "").splitlines()[:45]
                                 if not re.search(r"\bCBU\b",line,re.I))
    por_nombre=detectar_banco(cabecera_sin_cbu)
    codigo_nombre=(por_nombre.get("codigo")
                   if por_nombre.get("estado")=="identificado" else None)
    fuentes=[]
    if codigos_cbu:
        fuentes.append(("CBU del titular validada",next(iter(codigos_cbu))))
    if codigo_reg:
        fuentes.append(("Cuenta titular en registro institucional privado",codigo_reg))
    if codigo_nombre:
        fuentes.append(("Denominación de cabecera",codigo_nombre))
    # OCR del margen de marca: aporta evidencia verificable cuando
    # el logotipo es vectorial y la extracción textual lo omite.
    if marca_visual and marca_visual.get("estado") == "identificado":
        fuentes.append(("Logotipo/denominación mediante OCR local",
                        marca_visual["codigo"]))
    codigos={x[1] for x in fuentes}
    if len(codigos)>1:
        return {"estado":"conflicto","codigo":None,"nombre":None,
                "confianza":"No confirmada",
                "detalle":"Contradicción entre CBU, registro, texto de cabecera y/o marca visual.",
                "metodo":"Evidencias contradictorias"}
    if invalidos and not (codigos_cbu or codigo_reg):
        # Los dígitos inválidos se muestran explícitamente en vez de
        # inferir banco desde una CBU incorrecta.
        return {"estado":"no_identificado","codigo":None,"nombre":None,
                "confianza":"No confirmada",
                "detalle":"La CBU de cabecera no supera sus dos dígitos verificadores.",
                "metodo":"CBU inválida"}
    if fuentes:
        fuente,codigo=fuentes[0]
        return {"estado":"identificado","codigo":codigo,"nombre":BANCOS[codigo],
                "confianza":("Alta" if fuente in (
                    "CBU del titular validada",
                    "Cuenta titular en registro institucional privado")
                else "Media"),
                "detalle":f"Identificación por {fuente.lower()}. Confirmar la cuenta.",
                "metodo":fuente}
    if por_nombre["estado"]=="ambiguo":
        return {"estado":"ambiguo","codigo":None,"nombre":None,
                "confianza":"No confirmada",
                "detalle":"Varios nombres de bancos en cabecera: elegí manualmente.",
                "metodo":"Denominación ambigua"}
    cabecera=str(texto or "").lower()
    firma=(("últimos movimientos" in cabecera or "ultimos movimientos" in cabecera)
           and ("comprobante" in cabecera or "comprobantes" in cabecera)
           and ("cc $" in cabecera or "cuenta corriente" in cabecera))
    return {"estado":"no_identificado","codigo":None,"nombre":None,
            "confianza":"No confirmada",
            "detalle":("Se detectó formato de movimientos bancarios, pero no "
                       "es exclusivo de un banco. Seleccioná manualmente "
                       "y registrá la cuenta titular verificada."
                       if firma else
                       "No se identificó la entidad de forma verificable."),
            "metodo":"Firma de formato insuficiente" if firma else "Sin evidencia"}
