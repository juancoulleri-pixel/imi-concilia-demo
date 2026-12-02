"""Extracción de expedientes y borrador del libro banco. Solo uso asistido.
Cada candidato conserva archivo, página, hash y fragmento de evidencia.
No se interpreta una orden de pago o una factura como pago efectivamente ejecutado.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import csv
import re
import zipfile

from core import fecha, money

EXTENSIONES = {".pdf", ".docx", ".xlsx", ".csv", ".txt", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}
MAX_ARCHIVO = 12 * 1024 * 1024
MAX_DESCOMPRIMIDO = 55 * 1024 * 1024

PAGO = re.compile(
    r"\b(?:TRANSFERENCIA\s+(?:REALIZADA|EFECTUADA|CONFIRMADA|EXITOSA)|"
    r"PAGO\s+(?:EFECTUADO|REALIZADO|CONFIRMADO)|"
    r"OPERACI[ÓO]N\s+(?:EXITOSA|APROBADA)|"
    r"DEBITO\s+EFECTUADO)\b", re.I)
INGRESO = re.compile(
    r"\b(?:ACREDITACI[ÓO]N\s+(?:REALIZADA|CONFIRMADA)|"
    r"DEP[ÓO]SITO\s+(?:EFECTUADO|CONFIRMADO)|INGRESO\s+ACREDITADO)\b", re.I)
NO_EJECUTADO = re.compile(
    r"\b(?:PENDIENTE|PROGRAMAD[OA]|RECHAZAD[OA]|ANULAD[OA]|"
    r"NO\s+(?:FUE\s+)?(?:REALIZAD[OA]|EFECTUAD[OA])|"
    r"ORDEN\s+DE\s+PAGO|FACTURA|PRESUPUESTO)\b", re.I)
RE_IMPORTE = re.compile(
    r"(?:IMPORTE|MONTO|TOTAL\s+(?:TRANSFERIDO|PAGADO|ACREDITADO)|"
    r"VALOR\s+TRANSFERIDO)\s*(?::|=|-)?\s*(?:ARS|AR\$|\$)?\s*"
    r"(-?\d{1,3}(?:\.\d{3})*(?:,\d{2})?|-?\d+(?:[,.]\d{2})?)\b", re.I)
RE_FECHA = re.compile(
    r"FECHA\s+(?:(?:DE|DE\s+LA)\s+)?"
    r"(?:OPERACI[ÓO]N|PAGO|TRANSFERENCIA|ACREDITACI[ÓO]N|EJECUCI[ÓO]N)"
    r"\s*(?::|-)?\s*(\d{2}[/-]\d{2}[/-]\d{4})", re.I)
RE_REFERENCIA = re.compile(
    r"(?:N[º°O.]?\s*(?:DE\s+)?(?:OPERACI[ÓO]N|COMPROBANTE|TRANSFERENCIA)"
    r"|REFERENCIA|ID\s+(?:OPERACI[ÓO]N|TRANSFERENCIA))"
    r"\s*(?::|#|-)?\s*([A-Z0-9][A-Z0-9/-]{2,40})", re.I)
RE_EXPEDIENTE = re.compile(
    r"(?:EXP(?:EDIENTE)?\.?\s*(?:N[º°O.]?)?)\s*(?::|-)?\s*"
    r"([0-9A-Z][0-9A-Z/\-.]{3,50})", re.I)
RE_CONCEPTO = re.compile(
    r"(?:CONCEPTO|DETALLE|MOTIVO)\s*(?::|-)\s*([^\r\n]{3,180})", re.I)
RE_CUENTA = re.compile(
    r"(?:CUENTA(?:\s+(?:N[º°O.]?|BANCARIA))?|CTA\.?\s*(?:N[º°O.]?)?)\s*"
    r"(?::|-)?\s*([0-9][0-9\-/ ]{6,35})", re.I)


def _zip_seguro(data):
    with zipfile.ZipFile(BytesIO(data)) as zf:
        if sum(i.file_size for i in zf.infolist()) > MAX_DESCOMPRIMIDO:
            raise ValueError("Documento comprimido demasiado grande para analizar.")


def leer_documento(nombre, data, usar_ocr=False):
    """Retorna una página lógica por página PDF/hoja de cálculo/archivo."""
    extension = Path(nombre).suffix.lower()
    if extension not in EXTENSIONES:
        raise ValueError("Formato no admitido. Convertir a PDF, DOCX, XLSX, CSV o imagen.")
    if not data or len(data) > MAX_ARCHIVO:
        raise ValueError("Archivo vacío o superior al límite de 12 MB.")
    paginas = []
    if extension == ".pdf":
        import pdfplumber
        with pdfplumber.open(BytesIO(data)) as doc:
            if len(doc.pages) > 30:
                raise ValueError("Se admiten como máximo 30 páginas por PDF.")
            for i, pagina in enumerate(doc.pages, 1):
                texto = pagina.extract_text() or ""
                metodo = "texto PDF"
                if len(texto.strip()) < 20 and usar_ocr:
                    try:
                        import pytesseract
                        imagen = pagina.to_image(resolution=150).original
                        texto = pytesseract.image_to_string(imagen, lang="spa", timeout=25)
                        metodo = "OCR"
                    except Exception as e:
                        raise ValueError(
                            "No fue posible realizar OCR. Se requiere Tesseract OCR "
                            "con idioma español y pytesseract instalado."
                        ) from e
                paginas.append({"pagina": i, "texto": texto, "metodo": metodo})
    elif extension == ".docx":
        _zip_seguro(data)
        from docx import Document
        documento = Document(BytesIO(data))
        bloques = [p.text for p in documento.paragraphs]
        for tabla in documento.tables:
            bloques.extend(" | ".join(c.text for c in fila.cells) for fila in tabla.rows)
        paginas.append({"pagina": 1, "texto": "\n".join(bloques), "metodo": "DOCX"})
    elif extension == ".xlsx":
        _zip_seguro(data)
        from openpyxl import load_workbook
        wb = load_workbook(BytesIO(data), read_only=True, data_only=True)
        try:
            for hoja in wb.worksheets[:8]:
                filas = []
                for fila in hoja.iter_rows(min_row=1, max_row=2000, max_col=25, values_only=True):
                    linea = " | ".join(str(c) if c is not None else "" for c in fila)
                    if linea.strip(" |"):
                        filas.append(linea)
                paginas.append({"pagina": hoja.title, "texto": "\n".join(filas), "metodo": "XLSX"})
        finally:
            wb.close()
    elif extension in {".png", ".jpg", ".jpeg", ".tif", ".tiff"}:
        if not usar_ocr:
            return [{"pagina": 1, "texto": "", "metodo": "imagen pendiente de OCR"}]
        try:
            from PIL import Image
            import pytesseract
            with Image.open(BytesIO(data)) as img:
                img.thumbnail((2800, 2800))
                texto = pytesseract.image_to_string(img.convert("RGB"), lang="spa", timeout=25)
        except Exception as e:
            raise ValueError("OCR de imagen no disponible. Instalar Tesseract OCR en español.") from e
        paginas.append({"pagina": 1, "texto": texto, "metodo": "OCR"})
    else:
        try:
            texto = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            texto = data.decode("cp1252", errors="replace")
        if extension == ".csv":
            texto = texto.replace(";", " | ").replace("\t", " | ")
        paginas.append({"pagina": 1, "texto": texto, "metodo": extension[1:].upper()})
    return paginas


def _encontrar(regex, texto):
    match = regex.search(texto)
    return match.group(1).strip() if match else ""


def extraer_candidato(texto, nombre, pagina, digest, metodo="texto"):
    """Extrae UNA sugerencia conservadora por página/comprobante.
    Un documento con varias operaciones requiere posterior parser de líneas.
    """
    texto = texto or ""
    bloqueado = bool(NO_EJECUTADO.search(texto))
    credito = bool(INGRESO.search(texto))
    debito = bool(PAGO.search(texto))
    estado = ("Respaldo de pago" if (credito or debito) and not bloqueado
              else "No acredita ejecución")
    monto_txt = _encontrar(RE_IMPORTE, texto)
    valor = None
    if monto_txt:
        try:
            valor = money(monto_txt)
            if valor == 0:
                valor = None
            elif not credito:
                valor = -abs(valor)
            else:
                valor = abs(valor)
        except Exception:
            valor = None
    d = fecha(_encontrar(RE_FECHA, texto))
    referencia = _encontrar(RE_REFERENCIA, texto)
    concepto = _encontrar(RE_CONCEPTO, texto)
    if not concepto:
        concepto = ("Ingreso documentado" if credito else "Pago documentado") if estado == "Respaldo de pago" else ""
    expediente = _encontrar(RE_EXPEDIENTE, texto)
    cuenta = _encontrar(RE_CUENTA, texto).replace(" ", "").replace("-", "").replace("/", "")
    evidencia = " ".join(texto.split())[:300]
    return {
        "archivo": nombre, "pagina": str(pagina), "hash": digest,
        "metodo": metodo, "estado": estado, "fecha": d.isoformat() if d else "",
        "importe": str(valor) if valor is not None else "",
        "referencia": referencia, "concepto": concepto,
        "expediente": expediente, "cuenta": cuenta,
        "evidencia": evidencia, "duplicado": False, "validar": False,
    }


def procesar_archivos(archivos, usar_ocr=False):
    """archivos: secuencia (nombre, bytes). Ningún registro se valida solo."""
    resultados, avisos, vistos_archivos, vistos_operaciones = [], [], set(), set()
    if len(archivos) > 15:
        raise ValueError("Se admiten como máximo 15 documentos por lote.")
    if sum(len(data) for _nombre, data in archivos) > 55 * 1024 * 1024:
        raise ValueError("El lote supera el límite de 55 MB.")
    for nombre, data in archivos:
        digest = sha256(data).hexdigest()
        repetido = digest in vistos_archivos
        vistos_archivos.add(digest)
        try:
            paginas = leer_documento(nombre, data, usar_ocr=usar_ocr)
        except Exception as e:
            avisos.append(f"{nombre}: {e}")
            continue
        for pagina in paginas:
            if not pagina["texto"].strip():
                avisos.append(f'{nombre}, página {pagina["pagina"]}: no hay texto extraíble.')
                continue
            c = extraer_candidato(pagina["texto"], nombre, pagina["pagina"], digest,
                                  pagina["metodo"])
            if c["estado"] != "Respaldo de pago" and not c["fecha"] and not c["importe"]:
                avisos.append(f'{nombre}, página {pagina["pagina"]}: no se encontró operación bancaria ejecutada.')
                continue
            firma = (c["referencia"], c["fecha"], c["importe"])
            similar = bool(all(firma) and firma in vistos_operaciones)
            if all(firma):
                vistos_operaciones.add(firma)
            c["duplicado"] = repetido or similar
            resultados.append(c)
    return resultados, avisos


def exportar_libro_banco(registros, cuenta, saldo_inicial, mes, anio):
    """Exporta al formato de la plantilla actual, sin considerar datos no validados."""
    from calendar import monthrange
    from openpyxl import Workbook

    cuenta = re.sub(r"\D", "", str(cuenta))
    if len(cuenta) < 8:
        raise ValueError("Indicá una cuenta bancaria válida (al menos 8 dígitos).")
    if not 1 <= int(mes) <= 12 or not 2020 <= int(anio) <= 2100:
        raise ValueError("Período incorrecto.")
    if not registros:
        raise ValueError("No hay registros validados para incluir.")
    monto_inicial = money(saldo_inicial)
    verificados, firmas = [], set()
    for r in registros:
        if not r.get("validar", False):
            continue
        if r.get("estado") != "Respaldo de pago" or r.get("duplicado", False):
            raise ValueError("No se pueden exportar documentos no ejecutados o duplicados.")
        d = fecha(r.get("fecha"))
        if not d or (d.month, d.year) != (int(mes), int(anio)):
            raise ValueError("La fecha ejecutada debe corresponder al período seleccionado.")
        monto = money(r.get("importe"))
        if monto == 0:
            raise ValueError("Todo movimiento requiere un importe distinto de cero.")
        if r.get("cuenta") and re.sub(r"\D", "", str(r["cuenta"])) != cuenta:
            raise ValueError("La cuenta del comprobante no coincide con la cuenta indicada.")
        firma = (r.get("referencia"), d, monto)
        if all(firma) and firma in firmas:
            raise ValueError("Hay operaciones repetidas entre los registros validados.")
        firmas.add(firma)
        verificados.append((d, monto, r))
    if not verificados:
        raise ValueError("Confirmá al menos una operación respaldada antes de exportar.")

    verificados.sort(key=lambda x: (x[0], str(x[2].get("referencia", ""))))
    wb = Workbook()
    ws = wb.active
    ws.title = "Libro Banco"
    ws["A1"] = "IMI CONCILIA - BORRADOR - NO APROBADO"
    ws["A2"] = "LIBRO BANCO CTA. " + cuenta
    ws["A3"] = f"PERÍODO {int(mes):02d}/{int(anio)} - SUJETO A VALIDACIÓN"
    cabeceras = ["Fecha", "Cheque", "Concepto", "Concepto", "Programa", "EXPEDIENT",
                 "SUBPROG", "PERIODO", "Debe", "Haber", "Sdo s/libro"]
    for i, header in enumerate(cabeceras, 1):
        ws.cell(6, i, header)
    desde = f"01/{int(mes):02d}/{int(anio)}"
    hasta = f'{monthrange(int(anio), int(mes))[1]:02d}/{int(mes):02d}/{int(anio)}'
    saldo = monto_inicial
    ws.append([desde, None, "SALDO INICIAL", None, None, None, None,
               f"{int(mes):02d}/{int(anio)}", None, None, float(saldo)])
    trazabilidad = wb.create_sheet("Trazabilidad")
    trazabilidad.append(["Fecha", "Importe", "Expediente", "Archivo", "Página",
                         "Hash SHA256", "Método", "Evidencia", "Referencia"])
    for d, monto, r in verificados:
        saldo += monto
        ws.append([d.strftime("%d/%m/%Y"), str(r.get("referencia", "")),
                   str(r.get("concepto", "Movimiento documentado")), None, None,
                   str(r.get("expediente", "")), None, f"{int(mes):02d}/{int(anio)}",
                   float(monto) if monto > 0 else None,
                   float(-monto) if monto < 0 else None, float(saldo)])
        trazabilidad.append([d.isoformat(), str(monto), str(r.get("expediente", "")),
                             str(r.get("archivo", "")), str(r.get("pagina", "")),
                             str(r.get("hash", "")), str(r.get("metodo", "")),
                             str(r.get("evidencia", "")), str(r.get("referencia", ""))])
    ws.append([hasta, None, "SALDO FINAL", None, None, None, None,
               f"{int(mes):02d}/{int(anio)}", None, None, float(saldo)])
    ws.freeze_panes = "A7"
    for key, width in {"A": 16, "B": 20, "C": 42, "F": 22, "I": 17, "J": 17, "K": 20}.items():
        ws.column_dimensions[key].width = width
    trazabilidad.column_dimensions["D"].width = 38
    trazabilidad.column_dimensions["H"].width = 60
    salida = BytesIO()
    wb.save(salida)
    return salida.getvalue()
