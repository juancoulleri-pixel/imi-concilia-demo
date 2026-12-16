"""Validación operativa parcial conservadora: todos los datos son ficticios."""
from datetime import date
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import load_workbook

from controles_parciales import evaluar_operacion, estado_cierre_mensual
from core import Movimiento, conciliar
from formatos_reales import sugerir_agrupaciones
from reportes import preparar_hojas, exportar_pdf, exportar_xlsx
from revision_agrupaciones import (
    RevisionAgrupacionError, clave_grupo, guardar_revisiones,
    cobertura, estados_conciliados,
)

DOC = "c" * 64


def meta_agosto_con_incidencias():
    return {
        "periodo": "08/2026",
        "saldo_coherente": False,
        "errores_saldo": [27, 52],
        "diagnostico_saldos": [
            {"fila": 27, "fecha": "2026-08-13", "diferencia": "19541.97"},
            {"fila": 52, "fecha": "2026-08-21", "diferencia": "3399.80"},
        ],
        "asientos_fuera_periodo_intercalados": [16],
        "asientos_intercalados_detalle": [
            {"fila": 16, "fecha": "2026-12-01",
             "fecha_contexto_previa": "2026-08-10",
             "fecha_contexto_siguiente": "2026-08-10"},
        ],
    }


def becas_sinteticas():
    banco = [
        Movimiento(f"B{i:03}", date(2026, 8, 5), Decimal("-467000"),
                   "Pago prueba sin datos personales", None, "0")
        for i in range(1, 51)
    ]
    libro = [Movimiento(
        "L002", date(2026, 8, 5), Decimal("-23350000"),
        "BECA DE PRUEBA", None, "EXP-FICTICIO")]
    pares = conciliar(banco, libro)
    grupos = sugerir_agrupaciones(pares)
    assert len(grupos) == 1
    assert len(grupos[0]["ids_movimientos_banco"]) == 50
    return pares, grupos


def test_primera_incidencia_usa_contexto_del_asiento_intercalado():
    meta = meta_agosto_con_incidencias()
    cierre = estado_cierre_mensual(meta)
    assert not cierre["habilitado"]
    # El asiento fechado diciembre está entre filas de agosto 10,
    # NO debe posponer el corte a diciembre.
    assert cierre["primera_fecha_riesgo"] == "2026-08-10"
    assert len(cierre["incidencias"]) == 3
    anterior = evaluar_operacion(meta, "2026-08-05", "2026-08-05")
    assert anterior["permitido"] is True
    assert anterior["parcial"] is True
    assert "cierre mensual" in anterior["motivo"].lower()
    for dia in (10, 13, 21, 31):
        caso = evaluar_operacion(meta, f"2026-08-{dia:02}",
                                f"2026-08-{dia:02}")
        assert not caso["permitido"]
        assert not caso["parcial"]


def test_cuentas_extracto_y_periodo_son_bloqueos_absolutos():
    meta = meta_agosto_con_incidencias()
    for kwargs in (
        {"cuentas_compatibles": False},
        {"errores": ["Documento incompatible"]},
        {"saldos_extracto_errores": ["Saldo bancario inconsistente"]},
    ):
        assert not evaluar_operacion(meta, "2026-08-05",
                                    "2026-08-05", **kwargs)["permitido"]
    assert not evaluar_operacion(meta, "2026-07-31", "2026-08-05")["permitido"]


def test_incidente_intercalado_sin_contexto_bloquea_todo():
    meta = meta_agosto_con_incidencias()
    meta["asientos_intercalados_detalle"][0].pop("fecha_contexto_previa")
    meta["asientos_intercalados_detalle"][0].pop("fecha_contexto_siguiente")
    evaluacion = evaluar_operacion(meta, "2026-08-05", "2026-08-05")
    assert not evaluacion["permitido"]
    assert evaluacion["cierre"]["incidencias_sin_fecha"]


def test_mes_sin_incidencias_conserva_comportamiento_ya_probado():
    libre = {"periodo": "07/2026", "saldo_coherente": True,
             "errores_saldo": [], "diagnostico_saldos": [],
             "asientos_fuera_periodo_intercalados": [],
             "asientos_intercalados_detalle": []}
    assert estado_cierre_mensual(libre)["habilitado"]
    resultado = evaluar_operacion(libre, "2026-07-27", "2026-07-27")
    assert resultado["permitido"] and not resultado["parcial"]


def test_grupo_becas_se_valida_parcial_sin_habilitar_cierre_mensual():
    pares, grupos = becas_sinteticas()
    meta = meta_agosto_con_incidencias()
    control = evaluar_operacion(meta, grupos[0]["fecha_banco"],
                               grupos[0]["fecha_libro"])
    clave = clave_grupo(grupos[0])
    cambios = [{
        "clave": clave,
        "decision": "Validada por operador",
        "observaciones": "Expediente ficticio y nómina ficticia cotejados.",
        "tipo_operacion": "Becas",
        "periodo_beneficio": "08/2026",
    }]
    with pytest.raises(RevisionAgrupacionError, match="advertencias"):
        guardar_revisiones(
            grupos, pares, {}, cambios, revisor="Operador de prueba",
            documento_id=DOC, evidencia_verificada=True,
            puede_confirmar=False)
    revisiones, historial = guardar_revisiones(
        grupos, pares, {}, cambios, revisor="Operador de prueba",
        documento_id=DOC, evidencia_verificada=True,
        puede_confirmar=control["permitido"],
        validacion_parcial=control["parcial"],
        salvedades_control=control["motivo"])
    assert revisiones[clave]["validacion_parcial"] is True
    assert "cierre mensual" in revisiones[clave]["salvedades_control"].lower()
    assert historial[0]["validacion_parcial"] is True
    assert revisiones[clave]["periodo_beneficio"] == "08/2026"
    assert cobertura(pares, grupos, revisiones)["movimientos_banco_vinculados"] == 50
    assert not estado_cierre_mensual(meta)["habilitado"]
    assert len([p for p in estados_conciliados(pares, grupos, revisiones)
                if p["estado"] == "Pendiente banco"]) == 0
    assert all(p["estado"] == "Pendiente banco" for p in pares
               if p["banco"] is not None)  # Core intacto

    meta_reporte = {
        "periodo": "08/2026",
        "cierre_mensual": "BLOQUEADO - salvedades pendientes",
        "razones_cierre": "2 saldos y 1 fecha intercalada",
        "primera_fecha_riesgo": "2026-08-10",
    }
    hojas = preparar_hojas(
        pares, {}, meta_reporte, agrupaciones=grupos,
        revisiones_agrupadas=revisiones, historial_agrupaciones=historial)
    assert ["Estado cierre mensual", "BLOQUEADO - salvedades pendientes"] in hojas["Resumen"]
    assert ["Grupos de validación operativa parcial", 1] in hojas["Resumen"]
    assert len(hojas["Por_revisar"]) == 1
    fila = hojas["Agrupaciones"][1]
    assert fila[-2] == "OPERATIVA PARCIAL - NO CIERRA MES"
    assert "cierre mensual" in fila[-1].lower()
    assert hojas["Historial_grupos"][1][-2] == "Sí"
    xl = load_workbook(BytesIO(exportar_xlsx(hojas)))
    assert xl["Agrupaciones"].max_row == 2
    assert xl["Por_revisar"].max_row == 1
    assert exportar_pdf(
        pares, {}, meta_reporte, agrupaciones=grupos,
        revisiones_agrupadas=revisiones).startswith(b"%PDF")

    # Reversión devuelve los 50 movimientos a "pendiente".
    rev, eventos = guardar_revisiones(
        grupos, pares, revisiones,
        [{"clave": clave, "decision": "Pendiente",
          "observaciones": "Revocación ficticia"}],
        revisor="Operador de prueba", documento_id=DOC)
    assert len(eventos) == 1
    assert cobertura(pares, grupos, rev)["pendientes_banco_ajustados"] == 50
    assert not rev[clave]["validacion_parcial"]


def test_parcial_exige_salvedad_y_evidencia():
    pares, grupos = becas_sinteticas()
    cambio = [{
        "clave": clave_grupo(grupos[0]),
        "decision": "Validada por operador",
        "observaciones": "Revisión ficticia",
    }]
    with pytest.raises(RevisionAgrupacionError, match="salvedades"):
        guardar_revisiones(
            grupos, pares, {}, cambio, revisor="Operador",
            documento_id=DOC, evidencia_verificada=True,
            validacion_parcial=True, salvedades_control="")
    with pytest.raises(RevisionAgrupacionError, match="evidencia"):
        guardar_revisiones(
            grupos, pares, {}, cambio, revisor="Operador",
            documento_id=DOC, evidencia_verificada=False,
            validacion_parcial=True,
            salvedades_control="Cierre mensual bloqueado.")
