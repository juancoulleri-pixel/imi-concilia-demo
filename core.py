"""IMI Concilia: importación y conciliación asistida. Sin escritura contable."""
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
from typing import Optional
import re

CENT = Decimal("0.01")

def money(value):
    if isinstance(value, Decimal):
        return value.quantize(CENT)
    if value is None or str(value).strip().lower() in ("", "none", "nan", "nat"):
        return Decimal("0.00")
    s = str(value).strip().replace("$", "").replace(" ", "").replace("\u00a0", "")
    if s.endswith("-"):
        s = "-" + s[:-1]
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    return Decimal(s).quantize(CENT, rounding=ROUND_HALF_UP)

def fecha(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if value is None:
        return None
    if isinstance(value, (int, float)) and 35000 < value < 90000:
        return date(1899, 12, 30) + timedelta(days=int(value))
    s = str(value).strip().split(" ")[0]
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None

def cuenta_normalizada(value):
    return re.sub(r"\D", "", str(value or "")).lstrip("0")

@dataclass(frozen=True)
class Movimiento:
    id: str
    fecha: date
    importe: Decimal
    concepto: str
    saldo: Optional[Decimal] = None
    referencia: str = ""

PDF_ROW = re.compile(r"^\s*(\d{2}/\d{2}/\d{4})\s+\$\s*(-?[\d.]+,\d{2})\s+(\S+)\s+(.*?)\s+\$\s*([\d.]+,\d{2})\s*$")
PDF_PERIOD = re.compile(r"Fecha\s+Desde:\s*(\d{2}/\d{2}/\d{4})\s+Fecha\s+Hasta:\s*(\d{2}/\d{2}/\d{4})", re.I)
PDF_ACCOUNT = re.compile(r"CC\s*\$\s*(\d{10,})")

def extraer_pdf_texto(texto):
    rows = []
    for line in texto.splitlines():
        found = PDF_ROW.match(line)
        if found:
            ds, monto, referencia, concepto, saldo = found.groups()
            d = fecha(ds)
            if d:
                rows.append(Movimiento(f"B{len(rows)+1:03}", d, money(monto), concepto, money(saldo), referencia))
    if not rows:
        raise ValueError("No se reconocieron movimientos. El MVP solo acepta PDF digitales del formato de muestra.")
    period = PDF_PERIOD.search(texto)
    account = PDF_ACCOUNT.search(texto)
    return rows, {"cuenta": account.group(1) if account else None,
                  "fecha_desde": fecha(period.group(1)) if period else None,
                  "fecha_hasta": fecha(period.group(2)) if period else None}

def leer_pdf(data):
    import pdfplumber
    if len(data) > 12 * 1024 * 1024:
        raise ValueError("El extracto supera el límite de 12 MB.")
    with pdfplumber.open(BytesIO(data)) as doc:
        if len(doc.pages) > 30:
            raise ValueError("Máximo 30 páginas por extracto.")
        text = "\n".join(page.extract_text() or "" for page in doc.pages)
    return extraer_pdf_texto(text)

def leer_libro_xlsx(data):
    import pandas as pd
    if len(data) > 12 * 1024 * 1024:
        raise ValueError("El libro supera el límite de 12 MB.")
    intro = pd.read_excel(BytesIO(data), sheet_name=0, header=None, nrows=6)
    encabezado = " ".join(str(v) for v in intro.iloc[:5, 0] if pd.notna(v))
    match = re.search(r"(?:CTA\.?|CUENTA)\s*([0-9][0-9\s\-/]{10,})", encabezado, re.I)
    account = re.sub(r"\D", "", match.group(1)) if match else None
    df = pd.read_excel(BytesIO(data), sheet_name=0, header=5, nrows=1200)
    if df.shape[1] < 11:
        raise ValueError("Libro banco: se requieren 11 columnas con títulos en la fila 6.")
    cols = [str(x).strip().lower() for x in df.columns[:11]]
    if cols[0] != "fecha" or "debe" not in cols[8] or "haber" not in cols[9]:
        raise ValueError("Libro banco: la estructura de columnas no coincide con la plantilla.")
    rows, inicio, final = [], None, None
    for idx, r in df.iterrows():
        vals = list(r)
        concepto = str(vals[2]) if pd.notna(vals[2]) else ""
        if "SALDO INICIAL" in concepto.upper():
            inicio = money(vals[10]) if pd.notna(vals[10]) else None
            continue
        if "SALDO FINAL" in concepto.upper():
            final = money(vals[10]) if pd.notna(vals[10]) else None
            continue
        d = fecha(vals[0])
        debe = money(vals[8]) if pd.notna(vals[8]) else Decimal(0)
        haber = money(vals[9]) if pd.notna(vals[9]) else Decimal(0)
        if not d or (not debe and not haber):
            continue
        if debe < 0 or haber < 0 or (debe and haber):
            raise ValueError(f"Fila {idx+7}: valores incompatibles en Debe y Haber.")
        ref = str(vals[1]) if pd.notna(vals[1]) else ""
        rows.append(Movimiento(f"L{len(rows)+1:03}", d, debe-haber, concepto, None, ref))
    if inicio is None:
        raise ValueError("El libro no contiene un SALDO INICIAL.")
    calculado = inicio + sum((r.importe for r in rows), Decimal(0))
    return rows, {"cuenta": account, "saldo_inicial": inicio, "saldo_final": final,
                  "saldo_calculado": calculado, "saldo_coherente": final is None or final == calculado}

def comprobar_cuentas(meta_b, meta_l):
    a, b = cuenta_normalizada(meta_b.get("cuenta")), cuenta_normalizada(meta_l.get("cuenta"))
    if a and b and a != b:
        return False, "BLOQUEADO: extracto bancario y libro banco pertenecen a cuentas diferentes."
    if not a or not b:
        return True, "Cuenta no verificada: resultado exclusivamente preliminar."
    return True, "Las cuentas coinciden en ambos documentos."

def saldos_extracto(rows):
    if not rows or any(x.saldo is None for x in rows):
        return None, None, ["Cadena de saldos no disponible."]
    saldo = rows[0].saldo - rows[0].importe
    inicio = saldo
    errors = []
    for row in rows:
        saldo += row.importe
        if saldo != row.saldo:
            errors.append(row.id)
    return inicio, rows[-1].saldo, errors

def _fila(estado, b, l, nota):
    return {"id": f"{b.id if b else '_'}-{l.id if l else '_'}",
            "estado": estado, "banco": b, "libro": l, "observacion": nota,
            "diferencia": b.importe-l.importe if b and l else None,
            "revision": estado != "Conciliado exacto"}

def conciliar(banco, libro, dias_tolerancia=3):
    out, usados_b, usados_l = [], set(), set()
    def vincular(b, l, estado, nota):
        out.append(_fila(estado, b, l, nota))
        usados_b.add(b.id)
        usados_l.add(l.id)
    def pares_unicos(criterio, estado, nota):
        bs = [b for b in banco if b.id not in usados_b]
        ls = [l for l in libro if l.id not in usados_l]
        opt = {b.id: [l for l in ls if criterio(b, l)] for b in bs}
        for b in bs:
            matches = opt[b.id]
            if len(matches) == 1 and sum(matches[0] in cand for cand in opt.values()) == 1:
                vincular(b, matches[0], estado, nota(b, matches[0]))
    pares_unicos(lambda b,l: b.fecha == l.fecha and b.importe == l.importe,
                  "Conciliado exacto", lambda b,l: "Coincidencia única por fecha e importe.")
    pares_unicos(lambda b,l: b.importe == l.importe and abs((b.fecha-l.fecha).days) <= dias_tolerancia,
                  "Revisar fecha", lambda b,l: f"Mismo importe, fecha distinta por {abs((b.fecha-l.fecha).days)} día(s).")
    def monto_cercano(b,l):
        if (b.importe < 0) != (l.importe < 0) or b.importe == l.importe:
            return False
        if abs((b.fecha-l.fecha).days) > dias_tolerancia:
            return False
        max_diff = max(Decimal(25), min(abs(l.importe) * Decimal("0.03"), Decimal(100)))
        return abs(b.importe-l.importe) <= max_diff
    pares_unicos(monto_cercano, "Revisar importe",
                  lambda b,l: f"Revisar diferencia de importe: {b.importe-l.importe:+.2f} ARS.")
    for b in banco:
        if b.id not in usados_b:
            out.append(_fila("Pendiente banco", b, None, "Está en el extracto, no en el libro. Revisar comprobante."))
    for l in libro:
        if l.id not in usados_l:
            out.append(_fila("Pendiente libro", None, l, "Está en el libro, no en el extracto. Revisar registro."))
    orden = {"Conciliado exacto":0, "Revisar fecha":1, "Revisar importe":2,
             "Pendiente banco":3, "Pendiente libro":4}
    out.sort(key=lambda p: (orden.get(p["estado"],5), (p["banco"] or p["libro"]).fecha))
    return out
