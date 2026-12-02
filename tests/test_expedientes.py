"""Pruebas del procesamiento de expedientes ficticios y libro banco auditable."""
from io import BytesIO

import pytest

from core import leer_libro_xlsx
from expedientes import (
    extraer_candidato, exportar_libro_banco, procesar_archivos, leer_documento,
)
from generar_demo import generar_expedientes_ficticios


def _documentos():
    return list(generar_expedientes_ficticios().items())


def test_documentos_ficticios_y_estados():
    registros, avisos = procesar_archivos(_documentos())
    assert not avisos
    assert len(registros) == 3
    ejecutados = [r for r in registros if r["estado"] == "Respaldo de pago"]
    assert len(ejecutados) == 2
    assert {r["importe"] for r in ejecutados} == {"-75000.00", "-23000.00"}
    assert all(r["validar"] is False for r in registros)
    assert any(r["estado"] == "No acredita ejecución" for r in registros)


def test_excel_borrador_compatible_con_concilia():
    registros, avisos = procesar_archivos(_documentos())
    for r in registros:
        if r["estado"] == "Respaldo de pago":
            r["validar"] = True
    libro = exportar_libro_banco(registros, "09900013142201607", "1.200.000,00", 5, 2026)
    movimientos, meta = leer_libro_xlsx(libro)
    assert len(movimientos) == 2
    assert meta["saldo_coherente"] is True
    assert meta["cuenta"] == "09900013142201607"
    assert str(meta["saldo_final"]) == "1102000.00"
    from openpyxl import load_workbook
    wb = load_workbook(BytesIO(libro), data_only=True)
    assert "Trazabilidad" in wb.sheetnames
    assert wb["Trazabilidad"].max_row == 3


def test_no_exportar_factura_aunque_se_marque():
    registros, _ = procesar_archivos(_documentos())
    factura = [r for r in registros if r["estado"] != "Respaldo de pago"][0]
    factura["validar"] = True
    with pytest.raises(ValueError, match="no ejecutados"):
        exportar_libro_banco([factura], "09900013142201607", "0", 5, 2026)


def test_falta_fecha_no_inventa_operacion():
    r = extraer_candidato("TRANSFERENCIA REALIZADA\nImporte: $ 1.000,00",
                         "a.txt", 1, "hash")
    assert r["fecha"] == ""
    r["validar"] = True
    with pytest.raises(ValueError, match="fecha"):
        exportar_libro_banco([r], "09900013142201607", "0", 5, 2026)


def test_no_exportar_duplicados():
    pdf = _documentos()[0]
    registros, _ = procesar_archivos([pdf, pdf])
    assert len(registros) == 2
    assert registros[1]["duplicado"] is True
    registros[1]["validar"] = True
    with pytest.raises(ValueError, match="duplicados"):
        exportar_libro_banco([registros[1]], "09900013142201607", "0", 5, 2026)


def test_imagen_necesita_ocr():
    from PIL import Image
    imagen = Image.new("RGB", (150, 80), "white")
    mem = BytesIO()
    imagen.save(mem, format="PNG")
    salida = leer_documento("ficticia.png", mem.getvalue(), usar_ocr=False)
    assert salida[0]["texto"] == ""


def test_cuenta_distinta_no_exporta():
    registros, _ = procesar_archivos(_documentos())
    r = registros[0]
    r["validar"] = True
    with pytest.raises(ValueError, match="cuenta"):
        exportar_libro_banco([r], "09900013142209999", "0", 5, 2026)
