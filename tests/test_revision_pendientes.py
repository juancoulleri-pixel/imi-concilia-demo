"""Pruebas de casos de agosto con datos totalmente sintéticos."""
from datetime import date,datetime,timezone
from decimal import Decimal
from io import BytesIO
import pytest
from openpyxl import load_workbook

from core import Movimiento,conciliar
from revision_pendientes import (
    proponer_casos,clave_caso,guardar_casos,estado_complementario,
    pendientes_efectivos,RevisionComplementariaError,
    ESTADO_LOTE,ESTADO_FECHA)
from reportes import preparar_hojas,exportar_pdf,exportar_xlsx

DOCUMENTOS="b"*64


def mov(i,f,v,ref="0"):
    return Movimiento(i,date.fromisoformat(f),Decimal(str(v)),
                      "Movimiento ficticio",None,ref)


def escenario():
    banco=[
        mov("B001","2026-08-18",-1100000),
        mov("B002","2026-08-18",-1100000),
        mov("B003","2026-08-18",-1200000),
        mov("B004","2026-08-18",-1200000),
        mov("B005","2026-08-19",-188953.22),
        mov("B006","2026-08-18",-1148378.11),
        mov("B007","2026-08-17",3000000),
    ]
    libro=[
        mov("L001","2026-08-18",-1100000,"EXP-A"),
        mov("L002","2026-08-18",-1100000,"EXP-B"),
        mov("L003","2026-08-18",-1200000,"EXP-C"),
        mov("L004","2026-08-18",-1200000,"EXP-D"),
        mov("L005","2026-08-18",-188953.22,"EXP-E"),
        mov("L006","2026-08-17",3000000,"EXP-F"),
    ]
    pares=conciliar(banco,libro)
    candidatos=proponer_casos(pares)
    return pares,candidatos


def test_detectar_multiplicidades_sin_asignar_beneficiarios():
    pares,casos=escenario()
    assert len(casos)==3
    assert [c["tipo"] for c in casos].count("Bloque N:N mismo importe")==2
    assert sum(c["tipo"]=="Desfase de fecha" for c in casos)==1
    for c in casos:
        assert c["cantidad_banco"]==c["cantidad_libro"]
        assert c["importe"]==str(Decimal(c["importe"]))
        if c["tipo"]=="Bloque N:N mismo importe":
            assert c["cantidad_banco"]==2
            assert c["asignacion_individual"] is False
            assert "NO identifica" in c["evidencia"]
    assert sum(p["estado"]=="Conciliado exacto" for p in pares)==1
    assert sum(p["estado"]=="Pendiente banco" for p in pares)==5
    assert sum(p["estado"]=="Pendiente libro" for p in pares)==4


def test_revisión_bloqueada_por_saldos_e_intercalados():
    pares,casos=escenario()
    evento=[{"clave":clave_caso(casos[0]),
             "decision":"Verificado por operador",
             "observaciones":"Cotejo con libro y extracto sintéticos"}]
    with pytest.raises(RevisionComplementariaError,match="saldos o períodos"):
        guardar_casos(casos,pares,{},evento,revisor="Operador test",
                     documentos_sha256=DOCUMENTOS,
                     evidencia_verificada=True,puede_confirmar=False)
    with pytest.raises(RevisionComplementariaError,match="cotejo"):
        guardar_casos(casos,pares,{},evento,revisor="Operador test",
                     documentos_sha256=DOCUMENTOS,
                     evidencia_verificada=False)


def test_registro_reversible_no_muta_motor_y_exporta_estados():
    pares,casos=escenario()
    cambios=[{"clave":clave_caso(c),"decision":"Verificado por operador",
              "observaciones":"Verificados por valores y fechas, sin atribuir personas"}
             for c in casos]
    anteriores=[dict(p) for p in pares]
    rev,hist=guardar_casos(
        casos,pares,{},cambios,revisor="Operador ficticio",
        documentos_sha256=DOCUMENTOS,evidencia_verificada=True,
        ahora=datetime(2026,8,20,tzinfo=timezone.utc))
    assert len(hist)==3
    assert len(rev)==3
    ajustado=estado_complementario(pares,casos,rev)
    assert sum(p["estado"]==ESTADO_LOTE for p in ajustado)==8
    assert sum(p["estado"]==ESTADO_FECHA for p in ajustado)==1
    pendientes=pendientes_efectivos(ajustado)
    assert [p["ID"] for p in pendientes["banco"]]==["B006"]
    assert pendientes["libro"]==[]
    assert pares==anteriores
    hojas=preparar_hojas(
        pares,{},{"periodo":"08/2026"},agrupaciones=[],
        revisiones_agrupadas={},casos_complementarios=casos,
        revisiones_casos=rev,historial_casos=hist)
    estados={x[1] for x in hojas["Movimientos"][1:]}
    assert estados=={"Conciliado exacto",ESTADO_LOTE,ESTADO_FECHA,
                     "Pendiente banco"}
    assert len(hojas["Por_revisar"])==2
    assert "Casos_complementarios" in hojas
    assert "Historial_complementarios" in hojas
    x=load_workbook(BytesIO(exportar_xlsx(hojas)))
    assert x["Por_revisar"].max_row==2
    assert x["Casos_complementarios"].max_row==4
    assert exportar_pdf(pares,{},{"periodo":"08/2026"},agrupaciones=[],
                       casos_complementarios=casos,revisiones_casos=rev).startswith(b"%PDF")
    # Revocar un caso recupera movimientos pendientes.
    clave=clave_caso(next(c for c in casos if c["tipo"]=="Desfase de fecha"))
    rev2,ev=guardar_casos(
        casos,pares,rev,
        [{"clave":clave,"decision":"Pendiente","observaciones":"Revocado"}],
        revisor="Operador ficticio",documentos_sha256=DOCUMENTOS)
    assert len(ev)==1
    final=estado_complementario(pares,casos,rev2)
    assert sum(p["estado"]=="Revisar fecha" for p in final)==1


def test_ambiguedad_no_resuelve_cantidad_desigual():
    banco=[mov("B1","2026-08-18",-500),
           mov("B2","2026-08-18",-500),
           mov("B3","2026-08-18",-500)]
    libro=[mov("L1","2026-08-18",-500),
           mov("L2","2026-08-18",-500)]
    assert proponer_casos(conciliar(banco,libro))==[]


def test_grupo_1_n_tiene_prioridad_sin_duplicar_cobertura():
    banco=[mov("B1","2026-08-05",-200),mov("B2","2026-08-05",-200),
           mov("B3","2026-08-05",-300)]
    libro=[mov("L1","2026-08-05",-700),
           mov("L2","2026-08-05",-200),
           mov("L3","2026-08-05",-200)]
    pares=conciliar(banco,libro)
    propuesta=[{"ids_movimientos_banco":["B1","B2","B3"],
                "libro_id":"L1"}]
    assert proponer_casos(pares,propuesta)==[]


def test_mismo_monto_solo_unica_fecha_del_motor_no_se_aprueba_sola():
    pares,casos=escenario()
    pareja=next(c for c in casos if c["tipo"]=="Desfase de fecha")
    final=estado_complementario(pares,casos,{})
    assert any(p["estado"]=="Revisar fecha" for p in final)
    with pytest.raises(RevisionComplementariaError):
        guardar_casos(casos,pares,{},
                    [{"clave":clave_caso(pareja),"decision":"Verificado por operador",
                      "observaciones":""}],
                     revisor="Ficticio",documentos_sha256=DOCUMENTOS,
                     evidencia_verificada=True)
