"""Lectura genérica y conservadora de exportaciones bancarias CSV/XLSX.
No convierte cualquier plantilla desconocida: exige encabezados verificables.
"""
from datetime import datetime
from decimal import Decimal
from io import BytesIO, StringIO
from pathlib import Path
import csv
import re
import unicodedata

from core import Movimiento, fecha, money


def _norm(valor):
    normal = unicodedata.normalize("NFKD", str(valor or "").lower())
    return " ".join("".join(c for c in normal if not unicodedata.combining(c)).split())


def _texto(data):
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _filas(nombre, data):
    ext = Path(nombre).suffix.lower()
    if len(data) > 12*1024*1024:
        raise ValueError("El extracto excede 12 MB.")
    if ext == ".csv":
        texto = _texto(data)
        primera = "\n".join(texto.splitlines()[:7])
        delimitador = ";" if primera.count(";") >= primera.count(",") else ","
        filas = list(csv.reader(StringIO(texto), delimiter=delimitador))[:2200]
        return filas
    if ext == ".xlsx":
        from openpyxl import load_workbook
        libro = load_workbook(BytesIO(data), read_only=True, data_only=True)
        try:
            hoja = libro.active
            filas = [list(row) for row in hoja.iter_rows(
                min_row=1, max_row=2200, max_col=30, values_only=True)]
        finally:
            libro.close()
        return filas
    raise ValueError("El lector tabular requiere CSV o XLSX.")


def cabecera_extracto(nombre, data):
    filas = _filas(nombre, data)
    return "\n".join(" ".join(str(v) for v in fila if v is not None)
                     for fila in filas[:18])


def leer_extracto_tabular(nombre, data):
    filas = _filas(nombre, data)
    cabecera = cabecera_extracto(nombre, data)
    indices = {}
    inicio = -1
    alias_fecha = {"fecha", "fecha movimiento", "fecha de movimiento",
                   "fecha operacion", "fecha de operacion"}
    alias_concepto = {"concepto", "descripcion", "detalle", "movimiento", "leyenda"}
    alias_egreso = {"debito", "debitos", "debe", "egreso", "egresos", "cargo", "cargos"}
    alias_ingreso = {"credito", "creditos", "haber", "ingreso", "ingresos", "abono"}
    alias_importe = {"importe", "monto", "valor", "importe ar", "monto ar"}
    alias_saldo = {"saldo", "saldo posterior", "saldo disponible"}
    alias_ref = {"referencia", "comprobante", "id operacion", "nro operacion", "numero operacion"}

    for idx, fila in enumerate(filas[:25]):
        nombres = [_norm(x) for x in fila]
        fecha_idx = next((i for i, h in enumerate(nombres) if h in alias_fecha), None)
        if fecha_idx is None:
            continue
        indices = {"fecha": fecha_idx}
        for key, alias in [("concepto", alias_concepto), ("egreso", alias_egreso),
                           ("ingreso", alias_ingreso), ("importe", alias_importe),
                           ("saldo", alias_saldo), ("ref", alias_ref)]:
            indices[key] = next((i for i, h in enumerate(nombres) if h in alias), None)
        if (indices["importe"] is not None or
                indices["egreso"] is not None or indices["ingreso"] is not None):
            inicio = idx+1
            break
    if inicio == -1:
        raise ValueError("Extracto CSV/XLSX: faltan columnas reconocibles de fecha e importe "
                         "(o débito/crédito).")
    def celda(fila, clave):
        col = indices.get(clave)
        return fila[col] if col is not None and col < len(fila) else None

    movimientos = []
    for fila in filas[inicio:]:
        f = fecha(celda(fila, "fecha"))
        if not f:
            continue
        if indices["importe"] is not None:
            valor = money(celda(fila, "importe"))
        else:
            ingreso = abs(money(celda(fila, "ingreso")))
            egreso = abs(money(celda(fila, "egreso")))
            if ingreso and egreso:
                raise ValueError("El extracto contiene débitos y créditos en una misma fila.")
            valor = ingreso - egreso
        if valor == 0:
            continue
        saldo_val = celda(fila, "saldo")
        saldo = money(saldo_val) if saldo_val not in (None, "") else None
        concepto = str(celda(fila, "concepto") or "Movimiento bancario")
        ref = str(celda(fila, "ref") or "")
        movimientos.append(Movimiento(
            id=f"B{len(movimientos)+1:03}", fecha=f, importe=valor,
            concepto=concepto[:250], saldo=saldo, referencia=ref[:80]))
        if len(movimientos) > 2000:
            raise ValueError("Superado el límite de 2000 movimientos por extracto.")
    if not movimientos:
        raise ValueError("El extracto no contiene movimientos válidos.")
    match = re.search(r"(?:CTA\.?|CUENTA)\s*(?:N[º°O.]?)?\s*[:\-]?\s*"
                      r"(\d[\d\s/-]{7,35})", cabecera, re.I)
    cuenta = re.sub(r"\D", "", match.group(1)) if match else None
    return movimientos, {"cuenta": cuenta, "fecha_desde": min(m.fecha for m in movimientos),
                          "fecha_hasta": max(m.fecha for m in movimientos)}
