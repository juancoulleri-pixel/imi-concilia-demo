"""Contratos de revisión 1:N: solo evidencia artificial, nunca contabilidad real."""
from datetime import date, datetime, timezone
from decimal import Decimal
from io import BytesIO
from openpyxl import load_workbook
import pytest

from core import Movimiento, conciliar
from formatos_reales import sugerir_agrupaciones
from revision_agrupaciones import (RevisionAgrupacionError, clave_grupo,
    guardar_revisiones, cobertura, pendientes_detallados, estados_conciliados,
    ESTADO_GRUPO_CONCILIADO)
from reportes import preparar_hojas, exportar_pdf, exportar_xlsx

DOC_ID = "a" * 64


def ejemplo():
    banco = [
        Movimiento("B001", date(2026, 5, 2), Decimal("-1000"),
                   "Pago ficticio 1", None, "REF1"),
        Movimiento("B002", date(2026, 5, 2), Decimal("-2000"),
                   "Pago ficticio 2", None, "REF2"),
        Movimiento("B003", date(2026, 5, 3), Decimal("6000"),
                   "Aporte ficticio", None, "REF3"),
    ]
    libro = [
        Movimiento("L001", date(2026, 5, 2), Decimal("-3000"),
                   "Pago conjunto ficticio", None, "EXP-FICT"),
        Movimiento("L002", date(2026, 5, 3), Decimal("6000"),
                   "Aporte ficticio", None, "EXP-FICT"),
    ]
    pares = conciliar(banco, libro)
    grupos = sugerir_agrupaciones(pares)
    assert len(grupos) == 1
    return pares, grupos


def cambio(grupos, decision="Validada por operador", observaciones="Comprobantes verificados"):
    return [{"clave": clave_grupo(grupos[0]),
             "decision": decision, "observaciones": observaciones}]


def guardar(pares, grupos, cambios=None, **kwargs):
    return guardar_revisiones(
        grupos, pares, {}, cambio(grupos) if cambios is None else cambios,
        revisor="Revisor de prueba", documento_id=DOC_ID,
        evidencia_verificada=True,
        ahora=datetime(2026, 5, 4, 12, tzinfo=timezone.utc),
        **kwargs)


def test_flujo_confirmacion_y_cobertura_no_muta_conciliacion():
    pares, grupos = ejemplo()
    copia = [dict(p) for p in pares]
    cero = cobertura(pares, grupos, {})
    assert cero["pendientes_banco_ajustados"] == 2
    assert cero["pendientes_libro_ajustados"] == 1
    estado, eventos = guardar(pares, grupos)
    assert len(eventos) == 1
    assert eventos[0]["identidad_autenticada"] == "No"
    assert eventos[0]["documentos_sha256"] == DOC_ID
    assert eventos[0]["decision_anterior"] == "Pendiente"
    assert estado[clave_grupo(grupos[0])]["decision"] == "Validada por operador"
    ajuste = cobertura(pares, grupos, estado)
    assert ajuste["grupos_validados"] == 1
    assert ajuste["movimientos_banco_vinculados"] == 2
    assert ajuste["pendientes_banco_ajustados"] == 0
    assert ajuste["pendientes_libro_ajustados"] == 0
    assert sum(x["estado"] == "Conciliado exacto" for x in pares) == 1
    assert pares == copia


def test_confirmar_requiere_evidencia_declarada():
    pares, grupos = ejemplo()
    with pytest.raises(RevisionAgrupacionError, match="evidencia"):
        guardar_revisiones(
            grupos, pares, {}, cambio(grupos), revisor="Prueba",
            documento_id=DOC_ID, evidencia_verificada=False)


def test_confirmar_requiere_observacion_y_cuenta_saldos_validos():
    pares, grupos = ejemplo()
    with pytest.raises(RevisionAgrupacionError, match="Observaciones"):
        guardar(pares, grupos, cambio(grupos, observaciones=""))
    with pytest.raises(RevisionAgrupacionError, match="advertencias"):
        guardar(pares, grupos, cambio(grupos), puede_confirmar=False)


def test_rechazar_no_reduce_pendientes():
    pares, grupos = ejemplo()
    estado, eventos = guardar(pares, grupos,
                              cambio(grupos, "Rechazada", "No hay respaldo"))
    assert eventos[0]["decision_nueva"] == "Rechazada"
    assert cobertura(pares, grupos, estado)["pendientes_banco_ajustados"] == 2


def test_conflicto_impide_confirmar():
    pares, grupos = ejemplo()
    grupos[0]["conflicto"] = True
    with pytest.raises(RevisionAgrupacionError, match="superpuestas"):
        guardar(pares, grupos)


def test_sugerencia_desactualizada_no_se_puede_validar():
    pares, grupos = ejemplo()
    grupos[0]["ids_movimientos_banco"].append("B999")
    with pytest.raises(RevisionAgrupacionError, match="pendientes"):
        guardar(pares, grupos)


def test_dato_de_importe_modificado_no_se_valida():
    pares, grupos = ejemplo()
    grupos[0]["importe_libro"] = "-3200"
    with pytest.raises(RevisionAgrupacionError, match="suma"):
        guardar(pares, grupos)


def test_guardar_es_idempotente_y_reversion_genera_evento():
    pares, grupos = ejemplo()
    estado, eventos = guardar(pares, grupos)
    mismas, repetidos = guardar_revisiones(
        grupos, pares, estado, cambio(grupos), revisor="Revisor prueba",
        documento_id=DOC_ID, evidencia_verificada=True)
    assert mismas == estado and repetidos == []
    revertido, historial = guardar_revisiones(
        grupos, pares, estado, cambio(grupos, "Pendiente", "Anulación de la prueba"),
        revisor="Revisor prueba", documento_id=DOC_ID)
    assert historial[0]["decision_anterior"] == "Validada por operador"
    assert cobertura(pares, grupos, revertido)["grupos_validados"] == 0


def test_exportacion_resumen_detalle_historial_y_pdf():
    pares, grupos = ejemplo()
    estado, eventos = guardar(pares, grupos)
    meta = {"periodo": "05/2026", "banco": "Banco ficticio",
            "cuenta_oculta": "****0000", "extracto": "ficticio.pdf",
            "libro": "ficticio.xlsx"}
    hojas = preparar_hojas(
        pares, {}, meta, agrupaciones=grupos,
        revisiones_agrupadas=estado, historial_agrupaciones=eventos)
    assert set(hojas) == {"Resumen", "Movimientos", "Por_revisar",
                          "Agrupaciones", "Detalle_grupos", "Historial_grupos"}
    assert len(hojas["Agrupaciones"]) == 2
    assert len(hojas["Detalle_grupos"]) == 3
    assert len(hojas["Historial_grupos"]) == 2
    assert ["Grupos validados por operador (experimental)", 1] in hojas["Resumen"]
    xlsx = exportar_xlsx(hojas)
    w = load_workbook(BytesIO(xlsx))
    assert len(w["Detalle_grupos"]["A"]) == 3
    assert "Validada por operador" in str(w["Agrupaciones"]["J2"].value)
    pdf = exportar_pdf(
        pares, {}, meta, agrupaciones=grupos, revisiones_agrupadas=estado)
    assert pdf.startswith(b"%PDF")


def test_no_inyectar_formula_en_excel():
    datos = {"FICTICIO": [["Concepto"], ["=1+1"]]}
    w = load_workbook(BytesIO(exportar_xlsx(datos)))
    assert w["FICTICIO"]["A2"].data_type != "f"



def test_identificar_pendientes_tras_confirmar_y_revocar_grupo():
    pares, grupos = ejemplo()
    base = pendientes_detallados(pares, grupos, {})
    assert [x["ID"] for x in base["banco"]] == ["B001", "B002"]
    assert [x["ID"] for x in base["libro"]] == ["L001"]
    decision, _ = guardar(pares, grupos)
    despues = pendientes_detallados(pares, grupos, decision)
    assert despues == {"banco": [], "libro": []}
    assert sum(x["estado"] == "Conciliado exacto" for x in pares) == 1
    revertido, _ = guardar_revisiones(
        grupos, pares, decision,
        cambio(grupos, "Pendiente", "Revocación de prueba"),
        revisor="Operador de prueba", documento_id=DOC_ID)
    nuevamente = pendientes_detallados(pares, grupos, revertido)
    assert len(nuevamente["banco"]) == 2
    assert len(nuevamente["libro"]) == 1



def test_becas_ficticias_con_compensacion_se_sugieren_sin_aprobar():
    """Tres movimientos del día y un asiento neto, datos artificiales."""
    banco = [
        Movimiento("B010", date(2026, 7, 22), Decimal("-900"),
                   "Beca de prueba A", None, "REFERENCIA-A"),
        Movimiento("B011", date(2026, 7, 22), Decimal("-200"),
                   "Beca de prueba B", None, "REFERENCIA-B"),
        Movimiento("B012", date(2026, 7, 22), Decimal("100"),
                   "Crédito sin clasificar", None, "REFERENCIA-C"),
    ]
    libro = [
        Movimiento("L010", date(2026, 7, 21), Decimal("-1000"),
                   "Becas netas ficticias", None, "EXP-TEST-BECAS")
    ]
    pares = conciliar(banco, libro)
    grupos = sugerir_agrupaciones(pares)
    assert len(grupos) == 1
    grupo = grupos[0]
    assert grupo["tipo"] == "Neto con créditos compensatorios"
    assert grupo["cantidad_debitos"] == 2
    assert grupo["cantidad_creditos"] == 1
    assert Decimal(grupo["total_debitos"]) == -1100
    assert Decimal(grupo["total_creditos"]) == 100
    assert Decimal(grupo["importe_banco"]) == -1000
    assert grupo["conflicto"] is False
    assert grupo["advertencia"]
    # La detección no aprueba nada ni reduce pendientes.
    assert cobertura(pares, grupos, {})["pendientes_banco_ajustados"] == 3
    assert cobertura(pares, grupos, {})["pendientes_libro_ajustados"] == 1
    with pytest.raises(RevisionAgrupacionError, match="evidencia"):
        guardar_revisiones(
            grupos, pares, {}, cambio(grupos), revisor="Operador prueba",
            documento_id=DOC_ID, evidencia_verificada=False)
    estado, eventos = guardar_revisiones(
        grupos, pares, {}, cambio(grupos), revisor="Operador prueba",
        documento_id=DOC_ID, evidencia_verificada=True)
    assert len(eventos) == 1
    cover = cobertura(pares, grupos, estado)
    assert cover["pendientes_banco_ajustados"] == 0
    assert cover["pendientes_libro_ajustados"] == 0
    assert len(pendientes_detallados(pares, grupos, estado)["banco"]) == 0
    assert all(p["estado"] != "Conciliado exacto" for p in pares)


def test_compensacion_no_valida_si_cambia_credito():
    banco = [
        Movimiento("B020", date(2026, 7, 22), Decimal("-1300"),
                   "Pago ficticio", None, "AAA"),
        Movimiento("B021", date(2026, 7, 22), Decimal("300"),
                   "Crédito ficticio", None, "BBB"),
    ]
    libro = [
        Movimiento("L020", date(2026, 7, 21), Decimal("-1000"),
                   "Becas ficticias", None, "CCC"),
    ]
    pares = conciliar(banco, libro)
    grupos = sugerir_agrupaciones(pares)
    assert len(grupos) == 1
    grupos[0]["total_creditos"] = "301.00"
    with pytest.raises(RevisionAgrupacionError, match="subtotales"):
        guardar_revisiones(
            grupos, pares, {}, cambio(grupos), revisor="Prueba",
            documento_id=DOC_ID, evidencia_verificada=True)


def test_becas_mixtas_no_sugieren_netos_sin_coincidencia():
    banco = [
        Movimiento("B030", date(2026, 7, 22), Decimal("-1300"),
                   "Pago ficticio", None, "AAA"),
        Movimiento("B031", date(2026, 7, 22), Decimal("299"),
                   "Crédito ficticio", None, "BBB"),
    ]
    libro = [
        Movimiento("L030", date(2026, 7, 21), Decimal("-1000"),
                   "Becas ficticias", None, "CCC"),
    ]
    assert sugerir_agrupaciones(conciliar(banco, libro)) == []



def test_estado_actual_en_excel_no_muestra_pendientes_ya_conciliados():
    """El defecto denunciado: movimientos validados seguían en Por_revisar."""
    pares, grupos = ejemplo()
    guardadas, eventos = guardar(pares, grupos)
    finales = estados_conciliados(pares, grupos, guardadas)
    assert sum(p["estado"] == "Conciliado exacto" for p in finales) == 1
    assert sum(p["estado"] == ESTADO_GRUPO_CONCILIADO for p in finales) == 3
    assert sum(p["estado"] == "Pendiente banco" for p in finales) == 0
    assert sum(p["estado"] == "Pendiente libro" for p in finales) == 0
    assert sum(p["estado"] == "Pendiente banco" for p in pares) == 2
    # Conciliación automática permanece intacta para trazabilidad.
    assert next(p for p in finales if p["id"] == "B001-_")["estado_automatico"] == "Pendiente banco"
    meta = {"periodo": "05/2026", "banco": "Banco Ficticio",
            "cuenta_oculta": "****0000", "extracto": "ejemplo.pdf",
            "libro": "ejemplo.xlsx"}
    hojas = preparar_hojas(
        pares, {}, meta, agrupaciones=grupos,
        revisiones_agrupadas=guardadas, historial_agrupaciones=eventos)
    assert len(hojas["Por_revisar"]) == 1  # Encabezado, 0 movimientos.
    assert {r[1] for r in hojas["Movimientos"][1:]} == {
        "Conciliado exacto", ESTADO_GRUPO_CONCILIADO}
    assert all("Pendiente banco" != r[1] for r in hojas["Movimientos"][1:])
    assert ["Solo en extracto (pendientes)", 0] in hojas["Resumen"]
    assert ["Solo en libro (pendientes)", 0] in hojas["Resumen"]
    # Los 2 movimientos + 1 asiento grupal constan conciliados; auditoría se conserva.
    xlsx = exportar_xlsx(hojas)
    w = load_workbook(BytesIO(xlsx))
    assert w["Por_revisar"].max_row == 1
    assert w["Movimientos"]["M3"].value == "Pendiente banco"
    assert w["Movimientos"]["B3"].value == ESTADO_GRUPO_CONCILIADO
    assert exportar_pdf(
        pares, {}, meta, agrupaciones=grupos,
        revisiones_agrupadas=guardadas).startswith(b"%PDF")


def test_revocacion_restituye_estado_pendiente_en_tablas_y_reportes():
    pares, grupos = ejemplo()
    aprobadas, _ = guardar(pares, grupos)
    revocadas, eventos = guardar_revisiones(
        grupos, pares, aprobadas, cambio(grupos, "Pendiente", "Revocación"),
        revisor="Operador prueba", documento_id=DOC_ID)
    finales = estados_conciliados(pares, grupos, revocadas)
    assert sum(x["estado"] == "Pendiente banco" for x in finales) == 2
    assert sum(x["estado"] == "Pendiente libro" for x in finales) == 1
    hojas = preparar_hojas(
        pares, {}, {"periodo": "05/2026"}, agrupaciones=grupos,
        revisiones_agrupadas=revocadas, historial_agrupaciones=eventos)
    assert len(hojas["Por_revisar"]) == 4


def test_dos_grupos_mas_exactos_reconcilian_106_movimientos_ficticios():
    """Modelo sintético de 52+50 movimientos y 4 exactos, sin datos reales."""
    banco = [
        Movimiento("B" + str(i).zfill(3), date(2026, 7, 22),
                   Decimal("-100"), "Beca ficticia", None, str(i))
        for i in range(1, 52)
    ] + [
        Movimiento("B052", date(2026, 7, 22),
                   Decimal("100"), "Crédito ficticio", None, "REV")
    ] + [
        Movimiento("B" + str(i).zfill(3), date(2026, 7, 27),
                   Decimal("-200"), "Beca ficticia", None, str(i))
        for i in range(53, 103)
    ] + [
        Movimiento("B" + str(i).zfill(3), date(2026, 7, 30),
                   Decimal(1000 * (i - 102)), "Aporte ficticio", None, str(i))
        for i in range(103, 107)
    ]
    libro = [
        Movimiento("L001", date(2026, 7, 21),
                   Decimal("-5000"), "Pago de bolsillo ficticio", None, "EXP-A"),
        Movimiento("L002", date(2026, 7, 27),
                   Decimal("-10000"), "Pago de bolsillo ficticio", None, "EXP-B"),
    ] + [
        Movimiento("L" + str(i-100).zfill(3), date(2026, 7, 30),
                   Decimal(1000*(i-102)), "Aporte ficticio", None, str(i))
        for i in range(103, 107)
    ]
    pares = conciliar(banco, libro)
    grupos = sugerir_agrupaciones(pares)
    assert len(banco) == 106
    assert len(libro) == 6
    assert len(grupos) == 2
    assert sum(p["estado"] == "Conciliado exacto" for p in pares) == 4
    pendientes_banco = sum(p["estado"] == "Pendiente banco" for p in pares)
    assert pendientes_banco == 102
    estado, eventos = guardar_revisiones(
        grupos, pares, {}, [{
            "clave": clave_grupo(g),
            "decision": "Validada por operador",
            "observaciones": "Evidencia de prueba revisada",
        } for g in grupos], revisor="Operador ficticio", documento_id=DOC_ID,
        evidencia_verificada=True)
    assert len(eventos) == 2
    final = estados_conciliados(pares, grupos, estado)
    assert sum(p["estado"] == "Conciliado exacto" for p in final) == 4
    assert sum(p["estado"] == ESTADO_GRUPO_CONCILIADO for p in final) == 104
    assert all(p["estado"] not in ("Pendiente banco", "Pendiente libro")
               for p in final)
    hojas = preparar_hojas(
        pares, {}, {"periodo": "07/2026"}, agrupaciones=grupos,
        revisiones_agrupadas=estado, historial_agrupaciones=eventos)
    assert ["Movimientos banco conciliados por agrupación", 102] in hojas["Resumen"]
    assert ["Asientos del libro conciliados por agrupación", 2] in hojas["Resumen"]
    assert len(hojas["Por_revisar"]) == 1
