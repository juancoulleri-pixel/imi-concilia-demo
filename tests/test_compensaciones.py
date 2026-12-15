"""Pruebas sintéticas: no se asume que un crédito es devolución."""
from datetime import date,timedelta
from decimal import Decimal
from core import Movimiento
from compensaciones import (
    referencia_confiable, detectar_compensaciones,
    compensaciones_de_grupos, hoja_compensaciones)
from reportes import preparar_hojas, exportar_pdf


def m(id,monto,ref="",fecha=None):
    return Movimiento(id,fecha or date(2026,7,22),
                     Decimal(str(monto)),"Operación ficticia",None,ref)


def test_par_unico_65000_solo_monto_fecha_sin_reference_confiable():
    movimientos=[
        m("B01",-65000,"0"),m("B02",65000,"0"),
        m("B03",-750000,"0"),m("B04",-450000,"0")]
    result=detectar_compensaciones(movimientos)
    assert len(result)==1
    assert result[0]["debito_id"]=="B01"
    assert result[0]["credito_id"]=="B02"
    assert result[0]["nivel"]=="Solo fecha e importe"
    assert result[0]["requiere_verificacion"] is True
    assert result[0]["ambiguo"] is False


def test_referencia_significativa_distinto_dia():
    movimientos=[
        m("B01",-65000,"TX-98765-R02"),
        m("B02",65000,"TX98765R02",date(2026,7,23))]
    result=detectar_compensaciones(movimientos)
    assert len(result)==1
    assert result[0]["nivel"]=="Referencia coincidente"
    assert result[0]["dias_diferencia"]==1
    assert result[0]["requiere_verificacion"]


def test_referencia_incompatible_impide_unir_y_fecha_futura_no():
    assert detectar_compensaciones([
        m("B01",-65000,"TX98765R02"),
        m("B02",65000,"AB99112S03")])==[]
    assert detectar_compensaciones([
        m("B01",-65000,"TX98765R02"),
        m("B02",65000,"TX98765R02",date(2026,8,1))])==[]


def test_multiples_debitos_igual_importe_se_muestran_ambiguos():
    result=detectar_compensaciones([
        m("B01",-65000),m("B02",-65000),m("B03",65000)])
    assert len(result)==2
    assert all(x["ambiguo"] for x in result)
    assert all("varias" in x["mensaje"] for x in result)


def test_casi_iguales_no_compensan_y_refs_triviales():
    assert referencia_confiable("00000")==""
    assert referencia_confiable("0")==""
    assert referencia_confiable("TX-AB2345")=="TXAB2345"
    assert detectar_compensaciones([m("B01",-65001),m("B02",65000)])==[]


def test_se_muestran_en_grupo_y_excel_sin_modificar_movimientos():
    bs=[m("B01",-65000),m("B02",65000),m("B03",-300000)]
    pares=[{"banco":x} for x in bs]
    grupo={"libro_id":"L001","fecha_banco":"2026-07-22",
           "importe_banco":"-300000",
           "ids_movimientos_banco":[x.id for x in bs]}
    propuestas=compensaciones_de_grupos(pares,[grupo])
    assert len(propuestas)==1
    assert propuestas[0]["asiento_libro"]=="L001"
    rows=hoja_compensaciones(propuestas)
    assert len(rows)==2 and rows[1][6]==65000.0
    assert all(p["banco"].importe==bs[i].importe
               for i,p in enumerate(pares))
