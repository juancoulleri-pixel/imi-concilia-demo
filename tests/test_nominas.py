"""Pruebas sintéticas de nóminas: prohibido introducir expedientes reales."""
from io import BytesIO
from decimal import Decimal

import pytest
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from nominas import (
    paginas_seleccionadas,leer_monto_manual,_monto_por_ocr,extraer_nomina,
    comparar_grupo,preparar_hojas_cotejo,exportar_pdf_cotejo,
    validar_total_autorizado,NominaError)
from reportes import exportar_xlsx


def pdf_tablas_ficticias():
    buf=BytesIO()
    pdf=canvas.Canvas(buf,pagesize=A4)
    w,h=A4
    total=Decimal(0)
    for pagina in (1,2):
        n=24 if pagina==1 else 26
        top=h-145 if pagina==1 else h-100
        alto=19
        left=w*.18
        right=w*.9
        col=w*.76
        pdf.setFont("Helvetica-Bold",10)
        pdf.drawString(left,top+18,"ANEXO DE IMPORTES FICTICIOS")
        filas=n+1
        for j in range(filas+1):
            y=top-j*alto
            pdf.line(left,y,right,y)
        for xx in (left,left+25,col,right):
            pdf.line(xx,top,xx,top-filas*alto)
        inicial=1 if pagina==1 else 0
        for i in range(n):
            val=Decimal(100000+(i+(0 if pagina==1 else 24))*10000)
            total+=val
            y=top-(i+inicial+.7)*alto
            pdf.setFont("Helvetica",8)
            pdf.drawString(left+5,y,str((i+1) if pagina==1 else (i+25)))
            pdf.drawRightString(
                right-7,y,"$ "+f"{val:,.2f}".replace(",","X").replace(".",",").replace("X","."))
        if pagina==2:
            pdf.setFont("Helvetica-Bold",8)
            pdf.drawString(left+30,top-(filas-.7)*alto,"TOTAL")
            pdf.drawRightString(
                right-7,top-(filas-.7)*alto,
                "$ "+f"{total:,.2f}".replace(",","X").replace(".",",").replace("X","."))
        pdf.showPage()
    pdf.save()
    return buf.getvalue()


def test_paginas_y_validaciones_monetarias():
    assert paginas_seleccionadas("1, 2-3",59)==[1,2,3]
    with pytest.raises(NominaError):
        paginas_seleccionadas("27-80",59)
    with pytest.raises(NominaError):
        paginas_seleccionadas("1-10",59)
    assert leer_monto_manual("$ 700.000,00")==Decimal("700000.00")
    assert leer_monto_manual("700000")==Decimal("700000.00")
    with pytest.raises(NominaError):
        leer_monto_manual("700,0")
    assert _monto_por_ocr("$ 700.000,00")==Decimal("700000.00")


def test_ocr_sintetico_dos_paginas_y_total_no_es_beneficiario():
    resultado=extraer_nomina(pdf_tablas_ficticias(),"1-2")
    assert resultado["paginas"]==[1,2]
    assert resultado["total_filas"]==50
    assert len(resultado["filas"])==50
    assert len({f["id_fila"] for f in resultado["filas"]})==50
    assert resultado["identificados"]>=35


def test_cotejo_diferencia_debitado_extra_y_credito():
    from dataclasses import dataclass
    @dataclass
    class M:
        id:str
        importe:Decimal
    montos=[Decimal(200000),Decimal(300000)]
    movs=[M("B1",-montos[0]),M("B2",-montos[1]),
          M("B3",Decimal(-65000)),M("B4",Decimal(65000))]
    pares=[{"banco":m} for m in movs]
    grupo={"libro_id":"L001","tipo":"Neto con créditos compensatorios",
           "ids_movimientos_banco":[m.id for m in movs]}
    nomina=[{"id_fila":f"N{i}","pagina":1,"n_fila_pdf":i,
             "importe":str(v)} for i,v in enumerate(montos)]
    cotejo=comparar_grupo(grupo,pares,nomina)
    assert cotejo["cantidad_nomina"]==2
    assert cotejo["coincidencias_por_importe"]==2
    assert cotejo["extras_en_banco"]==1
    assert cotejo["faltan_en_banco"]==0
    assert cotejo["total_creditos_banco"]==Decimal(65000)
    assert cotejo["ajuste_credito_requiere_revision"]
    hojas=preparar_hojas_cotejo(cotejo,nomina,"expediente_ficticio.pdf",[1],True)
    assert set(hojas)=={"Cotejo_nomina","Importes_nomina","Diferencias_nomina"}
    assert len(hojas["Importes_nomina"])==3
    assert exportar_xlsx(hojas).startswith(b"PK")
    assert exportar_pdf_cotejo(
        cotejo,"expediente_ficticio.pdf",[1],True).startswith(b"%PDF")
    nomina[0]["importe"]=""
    invalidado=comparar_grupo(grupo,pares,nomina)
    assert invalidado["estado"].startswith("OCR incompleto")
    assert invalidado["filas_ocr_pendientes"]==1


def test_importes_repetidos_no_sustituyen_identidad():
    from dataclasses import dataclass
    @dataclass
    class M:
        id:str
        importe:Decimal
    ms=[M("B1",Decimal(-100)),M("B2",Decimal(-100)),
        M("B3",Decimal(-200))]
    grupo={"libro_id":"L002","ids_movimientos_banco":[m.id for m in ms]}
    nomina=[{"importe":"100","id_fila":"N001"},{"importe":"200","id_fila":"N002"}]
    res=comparar_grupo(grupo,[{"banco":m} for m in ms],nomina)
    assert res["coincidencias_por_importe"]==2
    assert res["extras_en_banco"]==1
    assert res["importes_banco_sin_nomina"]==[("100.00",1)]



def test_total_resolucion_advierte_error_ocr_aun_con_filas_completas():
    filas=[
        {"id_fila":"N001","importe":"450000"},
        {"id_fila":"N002","importe":"800000"},
    ]
    sin_error=validar_total_autorizado(filas,"1250000")
    assert sin_error["coincide"]
    assert sin_error["diferencia"]==Decimal(0)
    filas[0]["importe"]="50000"  # Error OCR con número legible.
    inconsistente=validar_total_autorizado(filas,"1250000")
    assert not inconsistente["coincide"]
    assert inconsistente["diferencia"]==Decimal("-400000")
    assert not inconsistente["filas_incompletas"]
    filas[0]["importe"]=""
    sin_lectura=validar_total_autorizado(filas,"1250000")
    assert not sin_lectura["coincide"]
    assert sin_lectura["filas_incompletas"]==["N001"]
    with pytest.raises(NominaError,match="total autorizado"):
        validar_total_autorizado(filas,"")
