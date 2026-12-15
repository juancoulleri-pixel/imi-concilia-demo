"""Pruebas sintéticas de formatos reales (SIN datos institucionales)."""
from io import BytesIO
from datetime import date
from decimal import Decimal

import pandas as pd
import pytest
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4

from core import conciliar, comprobar_cuentas
from formatos_reales import leer_extracto_pdf, leer_libro_auto, sugerir_agrupaciones

CUENTA = "09900000000001607"  # Cuenta de fantasía exclusiva de tests.


def _pdf(inverso=False):
    rows = [
        ("01/05/2026", "30.000,00", "0", "ACREDITACION DE PRUEBA", "30.000,00"),
        ("03/05/2026", "-1.000,00", "0", "TRANSFERENCIA UNO", "29.000,00"),
        ("03/05/2026", "-2.000,00", "0", "TRANSFERENCIA DOS", "27.000,00"),
    ]
    if inverso:
        rows.reverse()
    buf = BytesIO()
    pdf = canvas.Canvas(buf, pagesize=A4)
    lines = [
        "Ultimos movimientos",
        "CC $ " + CUENTA,
        "Fecha Desde: 01/05/2026 Fecha Hasta: 31/05/2026",
        "Fecha Monto N° de Comprobante Descripción Saldo",
    ] + [f"{d} $ {v} {ref} {name} $ {s}"
         for d, v, ref, name, s in rows]
    for i, line in enumerate(lines):
        pdf.drawString(30, 780 - i * 22, line)
    pdf.save()
    return buf.getvalue()


def _excel(error_saldo=False, fecha_fuera=False):
    rows = [
        ["LIBRO BANCO"],
        ["REGISTRO DE PRUEBA SIN VALOR CONTABLE"],
        ["CTA CTE. N° 99-000000000016/07 - Banco Ficticio"],
        ["Fondo de prueba"],
        [""],
        ["Fecha", "Cheque / Transf.", "Beneficiario", "Debitos",
         "Creditos", "RETENCIONES", "Saldo", "EXPEDIENTE",
         "Comp. Contable", "Fecha contable", "Tipo Comp."],
        [date(2026, 5, 1), "Transf.", "APORTE FICTICIO", None,
         30000, None, 30000, "EXP-TEST-1"],
        [date(2026, 5, 2), "Transf.", "PAGO AGRUPADO FICTICIO",
         3000, None, None, 27000, "EXP-TEST-2"],
        [date(2026, 6, 1) if fecha_fuera else date(2026, 5, 2),
         "Transf.", "RETENCION FICTICIA", None, None, 100,
         26800 if error_saldo else 26900, "EXP-TEST-2"],
        [date(2026, 5, 4), "Transf.", "AJUSTE FICTICIO", 100,
         None, None, 26700 if error_saldo else 26800, "EXP-TEST-3"],
    ]
    buf = BytesIO()
    pd.DataFrame([(r + [None] * 11)[:11] for r in rows]).to_excel(
        buf, sheet_name="LIBRO BANCO", index=False, header=False)
    return buf.getvalue()


def test_pdf_digital_cadena_y_periodo():
    movimientos, meta = leer_extracto_pdf(_pdf())
    assert len(movimientos) == 3
    assert not meta["advertencias"]
    assert meta["saldo_final"] == Decimal(27000)


def test_pdf_descendente_se_normaliza():
    movimientos, meta = leer_extracto_pdf(_pdf(inverso=True))
    assert [m.saldo for m in movimientos] == [
        Decimal(30000), Decimal(29000), Decimal(27000)]
    assert not meta["advertencias"]


def test_libro_retenciones_y_cuenta():
    banco, mb = leer_extracto_pdf(_pdf())
    libro, ml = leer_libro_auto(_excel(), periodo=(2026, 5))
    assert comprobar_cuentas(mb, ml)[0]
    assert len(libro) == 3
    assert ml["retenciones_cantidad"] == 1
    assert ml["retenciones_total"] == Decimal(100)
    assert ml["saldo_coherente"]
    # Hay otro débito legítimo de -100; lo importante es excluir el asiento
    # de retención por su naturaleza, no por su importe.
    assert not any("RETENCION FICTICIA" in m.concepto for m in libro)


def test_grupo_es_solo_sugerencia_no_muta_pares():
    banco, _ = leer_extracto_pdf(_pdf())
    libro, _ = leer_libro_auto(_excel(), periodo=(2026, 5))
    pares = conciliar(banco, libro)
    copia = [dict(p) for p in pares]
    grupos = sugerir_agrupaciones(pares)
    assert len(grupos) == 1
    assert grupos[0]["cantidad_movimientos_banco"] == 2
    assert grupos[0]["importe_libro"] == "-3000.00"
    assert grupos[0]["estado"] == "Sugerencia para revisión humana"
    assert pares == copia


def test_fecha_intercalada_fuera_de_periodo_se_alerta():
    _, meta = leer_libro_auto(_excel(fecha_fuera=True), periodo=(2026, 5))
    assert meta["asientos_fuera_periodo_intercalados"]


def test_saldo_inconsistente_no_se_silencia():
    _, meta = leer_libro_auto(_excel(error_saldo=True), periodo=(2026, 5))
    assert not meta["saldo_coherente"]
    assert meta["errores_saldo"]


def test_no_hay_periodo():
    with pytest.raises(ValueError, match="No hay operaciones"):
        leer_libro_auto(_excel(), periodo=(2026, 7))


def test_maqueta_original_compatibilidad():
    from generar_demo import crear_casos
    _, (pdf, libro) = list(crear_casos().items())[0]
    a, _ = leer_extracto_pdf(pdf)
    b, _ = leer_libro_auto(libro, periodo=(2026, 5))
    assert len(a) == len(b) == 6



def test_anomalias_de_otros_meses_no_invalidan_el_actual():
    # Un saldo erróneo en junio no debe invalidar el mes mayo.
    _, meta_mayo = leer_libro_auto(
        _excel(error_saldo=True, fecha_fuera=True), periodo=(2026, 5))
    assert meta_mayo["saldo_coherente"]
    assert meta_mayo["errores_saldo"] == []
    assert meta_mayo["errores_saldo_otros_periodos"]
    assert any("fuera del período" in aviso for aviso in meta_mayo["advertencias"])



def test_diagnostico_saldos_y_retenciones_sin_modificar_fuente():
    _,meta=leer_libro_auto(_excel(error_saldo=True),periodo=(2026,5))
    assert len(meta["diagnostico_saldos"])>=1
    fila=meta["diagnostico_saldos"][0]
    assert isinstance(fila["fila"],int)
    assert Decimal(fila["saldo_esperado"])-Decimal(fila["saldo_informado"]) != 0
    assert fila["fecha"].startswith("2026-05")
    assert len(meta["retenciones_detalle"])==1
    assert Decimal(meta["retenciones_detalle"][0]["importe"])==Decimal(100)


def test_fila_de_otro_periodo_es_explicitada_sin_corregir_fecha():
    _,meta=leer_libro_auto(_excel(fecha_fuera=True),periodo=(2026,5))
    assert len(meta["asientos_intercalados_detalle"])==1
    assert meta["asientos_intercalados_detalle"][0]["fecha"]=="2026-06-01"
    assert meta["asientos_intercalados_detalle"][0]["fecha_contexto_previa"]=="2026-05-02"
    assert meta["asientos_intercalados_detalle"][0]["fecha_contexto_siguiente"]=="2026-05-04"
    assert meta["retenciones_cantidad"]==0
