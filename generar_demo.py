"""Generación de 5 juegos completamente ficticios para probar IMI Concilia."""
from decimal import Decimal
from io import BytesIO
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from openpyxl import Workbook

def _dinero(x):
    n = f"{abs(Decimal(str(x))):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return ("-" if Decimal(str(x)) < 0 else "") + n

def _pdf(cuenta, movimientos, inicial):
    buffer = BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    c.setFont("Courier-Bold", 15)
    c.drawString(35, 800, "EXTRACTO FICTICIO - IMI CONCILIA")
    c.setFont("Courier", 9)
    lines = [
        "BANCO DE CORRIENTES - EJEMPLO SIN VALIDEZ BANCARIA",
        "CUIT: 00000000000 CC $ " + cuenta,
        "Fecha Desde: 01/05/2026 Fecha Hasta: 31/05/2026",
        "Fecha       Importe         Ref   Concepto                  Saldo",
    ]
    saldo = Decimal(str(inicial))
    for f, amount, ref, descr in movimientos:
        saldo += Decimal(str(amount))
        lines.append(f"{f}  $ {_dinero(amount):>12}  {ref:>5}  {descr:<22}  $ {_dinero(saldo)}")
    y = 780
    for line in lines:
        c.drawString(35, y, line)
        y -= 24
    c.setFont("Courier", 8)
    c.drawString(35, 65, "SIMULACION. SIN VALIDEZ COMO DOCUMENTO BANCARIO.")
    c.save()
    return buffer.getvalue()

def _libro(cuenta, movimientos, inicial):
    wb = Workbook()
    ws = wb.active
    ws.title = "Libro Banco"
    ws["A1"] = "GOBIERNO DE CORRIENTES - IMI - FICTICIO"
    ws["A2"] = "LIBRO BANCO CTA. " + cuenta
    ws["A3"] = "MAYO 2026 - SOLO DEMOSTRACION"
    cols = ["Fecha", "Cheque", "Concepto", "Concepto", "Programa",
            "EXPEDIENT", "SUBPROG", "PERIODO", "Debe", "Haber", "Sdo s/libro"]
    for i, name in enumerate(cols, 1):
        ws.cell(row=6, column=i, value=name)
    saldo = Decimal(str(inicial))
    ws.append(["01/05/2026", None, "SALDO INICIAL", None, None, None, None,
               "MAYO", None, None, float(saldo)])
    for f, amount, ref, descr in movimientos:
        monto = Decimal(str(amount))
        saldo += monto
        ws.append([f, ref, descr, None, None, None, None, "MAYO",
                   float(monto) if monto > 0 else None,
                   float(-monto) if monto < 0 else None, float(saldo)])
    ws.append(["31/05/2026", None, "SALDO FINAL", None, None, None, None, "MAYO",
               None, None, float(saldo)])
    out = BytesIO()
    wb.save(out)
    return out.getvalue()

def crear_casos():
    # fecha, monto firmado, comprobante, concepto
    caso1 = [
        ("02/05/2026", 250000, "1001", "ACRED PROGRAMA A"),
        ("05/05/2026", -75000, "1002", "PAGO PROVEEDOR UNO"),
        ("08/05/2026", "-32450.50", "1003", "PAGO SERVICIOS"),
        ("12/05/2026", -120000, "1004", "TRANSFERENCIA DOS"),
        ("17/05/2026", 15000, "1005", "REINTEGRO CAJA"),
        ("21/05/2026", -8600, "1006", "COMISIONES VARIAS"),
    ]
    banco2 = [
        ("02/05/2026", 500000, "2001", "ACRED FONDOS"),
        ("04/05/2026", -1775, "2002", "PAGO INSUMO MENOR"),
        ("08/05/2026", -23000, "2003", "PAGO PROVEEDOR B"),
        ("12/05/2026", -56000, "2004", "HONORARIOS"),
        ("20/05/2026", 3500, "2005", "REINTEGRO MOVILIDAD"),
        ("28/05/2026", -9800, "2006", "MANTENIMIENTO"),
    ]
    libro2 = [
        banco2[0],
        ("04/05/2026", -1757, "2002", "PAGO INSUMO MENOR"),
        ("09/05/2026", -23000, "2003", "PAGO PROVEEDOR B"),
        banco2[3], banco2[4],
        ("27/05/2026", -4200, "2007", "PAGO DIFERIDO"),
    ]
    banco3 = [
        ("03/05/2026", 300000, "3001", "ACRED BECAS"),
        ("07/05/2026", -45000, "3002", "PAGO BECA UNO"),
        ("10/05/2026", -12000, "3003", "PAGO BECA DOS"),
        ("16/05/2026", 7800, "3004", "REINTEGRO BECA"),
        ("26/05/2026", -25000, "3005", "PAGO PASANTIA"),
    ]
    libro3 = [
        banco3[0], banco3[1],
        ("10/05/2026", -11900, "3003", "PAGO BECA DOS"),
        banco3[4],
        ("29/05/2026", -5000, "3006", "AJUSTE INTERNO"),
    ]
    caso4 = [
        ("04/05/2026", 180000, "4001", "ACRED FONDOS"),
        ("11/05/2026", -28000, "4002", "PAGO SERVICIO X"),
        ("19/05/2026", -12000, "4003", "PAGO SERVICIO Y"),
        ("23/05/2026", 5000, "4004", "REINTEGRO CAJA"),
    ]
    # Caso adicional: un débito del banco compite con dos movimientos del libro.
    # El motor de reglas no debe elegir arbitrariamente: queda para JEV + revisión.
    banco_jev = [
        ("03/05/2026", 200000, "6001", "ACRED PROGRAMA PRUEBA"),
        ("10/05/2026", -75000, "6002", "PAGO MANTENIMIENTO"),
    ]
    libro_jev = [
        banco_jev[0],
        ("11/05/2026", -75000, "6002", "SERV MANTENIMIENTO"),
        ("11/05/2026", -75000, "6003", "OTRO PAGO SIMULADO"),
    ]
    specs = [
        ("Caso 1 - Exacto - Cuenta 15", "09900013142201507", "09900013142201507", 950000, caso1, caso1),
        ("Caso 2 - Diferencias - Cuenta 16", "09900013142201607", "09900013142201607", 1200000, banco2, libro2),
        ("Caso 3 - Pendientes - Cuenta 17", "09900013142201707", "09900013142201707", 780000, banco3, libro3),
        ("Caso 4 - Bloqueo por cuenta distinta", "09900013142201607", "09900013142201507", 640000, caso4, caso4),
        ("Caso 5 - JEV - Ambiguedad ficticia", "09900013142201607", "09900013142201607",
         600000, banco_jev, libro_jev),
    ]
    result = {}
    for label, cb, cl, initial, bancos, libros in specs:
        result[label] = (_pdf(cb, bancos, initial), _libro(cl, libros, initial))
    return result


def generar_expedientes_ficticios():
    """Documentos de demostración para construir el libro banco sin datos reales."""
    from docx import Document

    pdf = BytesIO()
    c = canvas.Canvas(pdf, pagesize=A4)
    lineas = [
        "COMPROBANTE FICTICIO - TRANSFERENCIA REALIZADA",
        "Fecha de operacion: 04/05/2026",
        "Importe: $ 75.000,00",
        "Referencia: TRANSFER-0001",
        "Expediente: 1000-2026-0001",
        "Concepto: Insumos de oficina",
        "Cuenta: 09900013142201607",
        "SIN VALIDEZ BANCARIA",
    ]
    for i, texto in enumerate(lineas):
        c.drawString(36, 790-i*28, texto)
    c.save()
    doc = Document()
    doc.add_heading("COMPROBANTE FICTICIO - PAGO EFECTUADO", level=1)
    for line in [
        "Fecha de pago: 09/05/2026",
        "Monto: $ 23.000,00",
        "Referencia: TRANSFER-0002",
        "Expediente: 1000-2026-0002",
        "Concepto: Servicio de mantenimiento",
        "Cuenta: 09900013142201607",
        "SIN VALIDEZ BANCARIA",
    ]:
        doc.add_paragraph(line)
    word = BytesIO()
    doc.save(word)
    factura = (
        "FACTURA FICTICIA - ORDEN DE PAGO PENDIENTE\n"
        "Fecha de emisión: 11/05/2026\n"
        "Importe: $ 34.000,00\n"
        "Expediente: 1000-2026-0003\n"
        "Concepto: Servicios pendientes\n"
        "NO ACREDITA PAGO EJECUTADO\n"
    )
    return {
        "Comprobante_pago_1_FICTICIO.pdf": pdf.getvalue(),
        "Comprobante_pago_2_FICTICIO.docx": word.getvalue(),
        "Orden_pendiente_FICTICIA.txt": factura.encode("utf-8"),
    }
