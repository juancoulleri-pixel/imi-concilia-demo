"""Pruebas sintéticas: honorarios multi-fecha y propuesta al libro sin autorizar."""
from datetime import date
from decimal import Decimal
from io import BytesIO
import pandas as pd
import pytest

from core import Movimiento,conciliar
from revision_pendientes import proponer_casos,clave_caso,guardar_casos
from altas_libro import (
    AltaLibroError,pendientes_del_banco,asientos_similares,validar_propuesta,
    registrar_propuesta,preparar_hojas_propuestas,construir_libro_ensayo,
    marcar_altas_no_aprobadas, ESTADO_ALTA_PENDIENTE)
from reportes import exportar_xlsx,preparar_hojas
from formatos_reales import leer_libro_auto

DOC_ID="d"*64


def mov(id,d,m,concepto,ref=""):
    return Movimiento(id,date.fromisoformat(d),Decimal(str(m)),concepto,
                      None,ref)


def test_honorarios_gutierrez_mismo_dia_libro_dos_dias_banco():
    banco=[
        mov("B062","2026-08-18",-1200000,"TRF:99999999999 EJEMPLO LUC"),
        mov("B069","2026-08-19",-1200000,"TRF:99999999999 EJEMPLO LUC"),
    ]
    libro=[
        mov("L013","2026-08-18",-1200000,"EJEMPLO LUCO AYELEN",
            "EXP-FICTICIO-130"),
        mov("L019","2026-08-18",-1200000,"EJEMPLO LUCO AYELEN",
            "EXP-FICTICIO-148"),
    ]
    pares=conciliar(banco,libro)
    casos=proponer_casos(pares)
    assert len(casos)==1
    c=casos[0]
    assert c["tipo"]=="Bloque N:N con desfase de ejecución"
    assert c["ids_banco"]==["B062","B069"]
    assert c["ids_libro"]==["L013","L019"]
    assert c["cantidad_banco"]==c["cantidad_libro"]==2
    assert c["dias_desfase"]==1
    assert not c["asignacion_individual"]


def test_honorarios_dias_diferentes_no_proponen_grupo_si_destinatarios_difieren():
    banco=[
        mov("B1","2026-08-18",-1200000,"TRF:111 EJEMPLO LUC"),
        mov("B2","2026-08-19",-1200000,"TRF:112 OTRA PERSONA"),
    ]
    libro=[
        mov("L1","2026-08-18",-1200000,"EJEMPLO LUCO AYELEN"),
        mov("L2","2026-08-18",-1200000,"EJEMPLO LUCO AYELEN"),
    ]
    assert proponer_casos(conciliar(banco,libro))==[]


def test_un_pago_ajeno_adicional_es_ambiguedad_no_se_agrega_al_bloque():
    banco=[
        mov("B1","2026-08-18",-1200000,"TRF:111 EJEMPLO LUC"),
        mov("B2","2026-08-19",-1200000,"TRF:112 EJEMPLO LUC"),
        mov("B3","2026-08-19",-1200000,"TRF:113 OTRA PERSONA"),
    ]
    libro=[
        mov("L1","2026-08-18",-1200000,"EJEMPLO LUCO AYELEN"),
        mov("L2","2026-08-18",-1200000,"EJEMPLO LUCO AYELEN"),
    ]
    assert proponer_casos(conciliar(banco,libro))==[]


def libro_ficticio():
    filas=[
        ["LIBRO BANCO"],
        ["EJEMPLO FICTICIO SIN VALOR INSTITUCIONAL"],
        ["CTA CTE. N° 99-000000000016/07 - Banco Ficticio"],
        ["Fondo de prueba"],
        [None],
        ["Fecha","Cheque / Transf.","Beneficiario","Debitos",
         "Creditos","RETENCIONES","Saldo","EXPEDIENTE",
         "Comp. Contable","Fecha contable","Tipo Comp."],
        [date(2026,8,5),"Transf.","APORTE FICTICIO",
         None,3000000,None,3000000,"EXP-1"],
        [date(2026,8,18),"Transf.","GASTO FICTICIO",
         1100000,None,None,1900000,"EXP-2"],
        [date(2026,8,19),"Transf.","ACREDITACION DE PRUEBA",
         None,100000,None,2000000,"EXP-3"],
    ]
    buf=BytesIO()
    pd.DataFrame([(r+[None]*11)[:11] for r in filas]).to_excel(
        buf,sheet_name="LIBRO BANCO",index=False,header=False)
    return buf.getvalue()


def caso_bosco():
    m=mov("B068","2026-08-18",-1148378.11,
          "TRF:99900011122 PERSONA DE PRUEBA","0")
    pares=[{"banco":m,"libro":None,"estado":"Pendiente banco"}]
    return m,pares


def test_bosco_propuesta_sin_expediente_solo_exportable_como_pendiente():
    m,pares=caso_bosco()
    p=validar_propuesta(
        m,beneficiario="PERSONA DE PRUEBA",expediente="",
        observaciones="No hay asiento en libro y falta expediente.",
        revisor="Operador prueba",documentos_id=DOC_ID,
        cuenta="990000000001607",respaldo_confirmado=False)
    assert p["estado"]=="Propuesta pendiente de respaldo"
    res=registrar_propuesta(pares,{},p)
    assert res["B068"]==p
    hojas=preparar_hojas_propuestas(list(res.values()))
    assert hojas["Resumen"][1][1]==1
    assert exportar_xlsx(hojas).startswith(b"PK")
    with pytest.raises(AltaLibroError,match="sin expediente"):
        construir_libro_ensayo(libro_ficticio(),[p],
                              meta_l={"saldo_coherente":True},
                              documentos_id=DOC_ID)
    with pytest.raises(AltaLibroError,match="expediente"):
        validar_propuesta(
            m,beneficiario="PERSONA DE PRUEBA",expediente="",
            observaciones="Se revisó el gasto administrativo.",
            revisor="Operador prueba",documentos_id=DOC_ID,
            cuenta="990000000001607",respaldo_confirmado=True)


def test_bosco_integracion_de_trabajo_respeta_original_y_saldos():
    from openpyxl import load_workbook
    source=libro_ficticio()
    m,pares=caso_bosco()
    p=validar_propuesta(
        m,beneficiario="PERSONA DE PRUEBA",expediente="EXP-FICTICIO-004",
        observaciones="Obligación pagada y autorizada, ausente en la fuente.",
        revisor="Operador prueba",documentos_id=DOC_ID,
        cuenta="990000000001607",respaldo_confirmado=True)
    hojas=construir_libro_ensayo(
        source,[p],
        meta_l={"saldo_coherente":True,
                "asientos_fuera_periodo_intercalados":[]},
        documentos_id=DOC_ID)
    assert len(hojas["LIBRO BANCO"])==10
    row=hojas["LIBRO BANCO"][8]
    assert row[2]=="PERSONA DE PRUEBA"
    assert row[3]==1148378.11
    assert row[7]=="EXP-FICTICIO-004"
    assert abs(row[6]-751621.89)<0.01
    assert abs(hojas["LIBRO BANCO"][9][6]-851621.89)<0.01
    assert hojas["Fuente_original_A_K"][-1][7]==2000000
    original=load_workbook(BytesIO(source),data_only=True)
    assert original["LIBRO BANCO"]["G9"].value==2000000
    assert original["LIBRO BANCO"]["C9"].value=="ACREDITACION DE PRUEBA"
    # La función no alteró el archivo fuente en memoria.
    archivo=exportar_xlsx(hojas)
    wb=load_workbook(BytesIO(archivo),data_only=True)
    assert wb.sheetnames[0]=="LIBRO BANCO"
    assert wb["LIBRO BANCO"]["C9"].value=="PERSONA DE PRUEBA"
    assert wb["LIBRO BANCO"]["G10"].value==pytest.approx(851621.89)
    nuevos,meta=leer_libro_auto(archivo,periodo=(2026,8))
    assert meta["saldo_coherente"]
    assert any(x.importe==Decimal("-1148378.11") for x in nuevos)


def test_nueva_propuesta_no_se_agrega_si_ya_no_es_pendiente():
    m,pares=caso_bosco()
    p=validar_propuesta(
        m,beneficiario="PERSONA DE PRUEBA",expediente="EXP-4",
        observaciones="Pago verificado contra documento ficticio.",
        revisor="Operador prueba",documentos_id=DOC_ID,
        cuenta="990000000001607")
    pares[0]["estado"]="Conciliado exacto"
    with pytest.raises(AltaLibroError,match="ya no está pendiente"):
        registrar_propuesta(pares,{},p)


def test_borrador_bloquea_fuente_inconsistente():
    m,pares=caso_bosco()
    p=validar_propuesta(
        m,beneficiario="PERSONA DE PRUEBA",expediente="EXP-4",
        observaciones="Pago verificado contra documento ficticio.",
        revisor="Operador prueba",documentos_id=DOC_ID,
        cuenta="990000000001607",respaldo_confirmado=True)
    for meta in (
        {"saldo_coherente":False},
        {"saldo_coherente":True,
         "asientos_fuera_periodo_intercalados":[16]},
    ):
        with pytest.raises(AltaLibroError):
            construir_libro_ensayo(libro_ficticio(),[p],
                                  meta_l=meta,documentos_id=DOC_ID)



def test_alta_duplicada_por_fecha_cercana_se_detecta_antes_de_ofrecerla():
    m,_=caso_bosco()
    similar=mov("L002","2026-08-19",-1148378.11,
                "PROVEEDOR FICTICIO")
    lejana=mov("L003","2026-07-01",-1148378.11,
                "OTRO PROVEEDOR")
    assert [x.id for x in asientos_similares(m,[similar,lejana])]==["L002"]
    assert asientos_similares(m,[lejana])==[]



def test_bosco_sin_expediente_puede_crear_borrador_sin_fingir_conciliacion():
    from controles_parciales import estado_cierre_mensual,evaluar_operacion
    m,pares=caso_bosco()
    p=validar_propuesta(
        m,beneficiario="PERSONA DE PRUEBA",expediente="",
        observaciones="Movimiento bancario real en el ejemplo ficticio, "
                      "expediente administrativo todavía no localizado.",
        revisor="Operador prueba",documentos_id=DOC_ID,
        cuenta="990000000001607",respaldo_confirmado=False)
    fuente=libro_ficticio()
    hojas=construir_libro_ensayo(
        fuente,[p],
        meta_l={"saldo_coherente":True,
                "asientos_fuera_periodo_intercalados":[]},
        documentos_id=DOC_ID,permitir_sin_respaldo=True)
    assert hojas["Advertencias"][6][1] == 1
    assert "SIN RESPALDO" in hojas["LIBRO BANCO"][8][10]
    assert not hojas["LIBRO BANCO"][8][7]  # No se inventa expediente.
    resultado=exportar_xlsx(hojas)
    movimientos,meta=leer_libro_auto(resultado,periodo=(2026,8))
    assert any(x.importe==Decimal("-1148378.11") for x in movimientos)
    assert len(meta["altas_sin_aprobacion"])==1
    assert meta["altas_sin_respaldo"]==1
    assert meta["altas_sin_aprobacion"][0]["libro_id"]
    borrador_pares=conciliar([m],movimientos)
    assert any(p["estado"]=="Conciliado exacto" for p in borrador_pares)
    borrador_protegido=marcar_altas_no_aprobadas(borrador_pares,meta)
    assert sum(p["estado"]==ESTADO_ALTA_PENDIENTE
               for p in borrador_protegido)==1
    assert not any(p["estado"]=="Conciliado exacto"
                   for p in borrador_protegido)
    from revision_pendientes import pendientes_efectivos
    detalles=pendientes_efectivos(borrador_protegido)
    assert detalles["banco"][0]["ID"]=="B068"
    assert "PENDIENTE" in detalles["banco"][0]["Situación"]
    hojas_reporte=preparar_hojas(
        borrador_protegido,{},{"periodo":"08/2026"})
    assert len(hojas_reporte["Por_revisar"])>1
    assert not estado_cierre_mensual(meta)["habilitado"]
    assert not evaluar_operacion(meta,"2026-08-18","2026-08-18")["permitido"]
    assert any("NO constituyen" in a for a in meta["advertencias"])
    # El libro original permanece intacto: ninguna escritura al archivo.
    from openpyxl import load_workbook
    original=load_workbook(BytesIO(fuente),data_only=True)
    assert original["LIBRO BANCO"]["C9"].value=="ACREDITACION DE PRUEBA"
