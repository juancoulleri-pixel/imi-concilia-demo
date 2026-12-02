"""Pruebas del catálogo BCRA y reconocimiento conservador de banco."""
from catalogo_bancos import catalogo_bancos, detectar_banco


def test_catalogo_tiene_60_bancos():
    bancos = catalogo_bancos()
    assert len(bancos) == 60
    assert len({b["codigo"] for b in bancos}) == 60
    assert any(b["codigo"] == "094" for b in bancos)
    assert any(b["nombre"] == "RCI Banque" for b in bancos)


def test_corrientes_por_cabecera():
    texto = "Extracto de Cuenta Corriente\nBANCO DE CORRIENTES S.A.\nPeriodo: 05/2026"
    salida = detectar_banco(texto)
    assert salida["estado"] == "identificado"
    assert salida["codigo"] == "094"


def test_nacion_por_cabecera():
    salida = detectar_banco("BANCO DE LA NACION ARGENTINA\nEXTRACTO DE CUENTA")
    assert salida["codigo"] == "011"


def test_banco_desconocido_requiere_revision():
    salida = detectar_banco("Extracto digital sin encabezado\nTransferencia: $ 50.000")
    assert salida["estado"] == "no_identificado"


def test_no_tomar_cbu_de_beneficiario():
    salida = detectar_banco("BANCO DE CORRIENTES\nCBU beneficiario: 0110000000000000000000")
    assert salida["codigo"] == "094"
