"""Pruebas lector de extractos tabulares exportados por bancos."""
from io import BytesIO

import pytest
from openpyxl import Workbook
from extractos_tabulares import leer_extracto_tabular, cabecera_extracto
from catalogo_bancos import detectar_banco


def test_extracto_csv_por_debito_credito():
    data = (
        "BANCO DE CORRIENTES\n"
        "Cuenta: 09900013142201607\n"
        "Fecha;Concepto;Debito;Credito;Saldo;Referencia\n"
        "04/05/2026;Pago proveedor;75.000,00;;925.000,00;R100\n"
        "09/05/2026;Ingreso;;20.000,00;945.000,00;R101\n"
    ).encode("utf-8")
    movimientos, meta = leer_extracto_tabular("extracto.csv", data)
    assert len(movimientos) == 2
    assert [str(m.importe) for m in movimientos] == ["-75000.00", "20000.00"]
    assert str(movimientos[-1].saldo) == "945000.00"
    assert meta["cuenta"] == "09900013142201607"
    assert detectar_banco(cabecera_extracto("extracto.csv", data))["codigo"] == "094"


def test_extracto_xlsx_importe_firmado():
    wb = Workbook()
    ws = wb.active
    ws.append(["BANCO DE LA NACION ARGENTINA"])
    ws.append(["Fecha", "Descripción", "Importe", "Saldo"])
    ws.append(["02/05/2026", "Acreditación", 1000.50, 5000.50])
    ws.append(["03/05/2026", "Transferencia", -120.25, 4880.25])
    out = BytesIO()
    wb.save(out)
    movimientos, meta = leer_extracto_tabular("extracto.xlsx", out.getvalue())
    assert [str(m.importe) for m in movimientos] == ["1000.50", "-120.25"]
    assert detectar_banco(cabecera_extracto("extracto.xlsx", out.getvalue()))["codigo"] == "011"


def test_rechaza_csv_no_reconocible():
    with pytest.raises(ValueError, match="faltan columnas"):
        leer_extracto_tabular("mal.csv", b"a;b;c\n1;2;3\n")
