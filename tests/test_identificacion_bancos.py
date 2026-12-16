"""Pruebas sintéticas; no se versionan cuentas institucionales reales."""
import json
from pathlib import Path
import pytest
from identificacion_bancos import (
    verificar_cbu, buscar_cbu_titular, identificar_banco,
    registrar_cuenta, leer_registro, detectar_marca_visual_pdf,
    IdentificacionError)


def cbu_prueba(banco="094"):
    pre=banco+"0001"
    cuenta="1234567890123"
    w1=[7,1,3,9,7,1,3]
    w2=[3,9,7,1,3,9,7,1,3,9,7,1,3]
    d1=(10-sum(int(n)*w for n,w in zip(pre,w1))%10)%10
    d2=(10-sum(int(n)*w for n,w in zip(cuenta,w2))%10)%10
    return pre+str(d1)+cuenta+str(d2)


def test_validacion_dos_digitos_cbu_y_codigo_oficial():
    cbu=cbu_prueba("094")
    assert len(cbu)==22
    assert verificar_cbu(cbu)
    assert verificar_cbu(" ".join([cbu[:8],cbu[8:]]))
    bad=cbu[:7]+str((int(cbu[7])+1)%10)+cbu[8:]
    assert not verificar_cbu(bad)
    bad2=cbu[:21]+str((int(cbu[21])+1)%10)
    assert not verificar_cbu(bad2)
    banco=identificar_banco("CBU: "+cbu)
    assert banco["codigo"]=="094"
    assert banco["estado"]=="identificado"
    assert banco["metodo"]=="CBU del titular validada"
    assert banco["confianza"]=="Alta"


def test_cbu_de_beneficiario_no_identifica_banco_titular():
    texto="Beneficiario CBU: "+cbu_prueba("011")+"\nMovimientos del extracto"
    assert buscar_cbu_titular(texto)[0]==set()
    assert identificar_banco(texto)["codigo"] is None


def test_cuenta_comun_no_se_confunde_con_cbu():
    # Cuenta de ejemplo: 099 no es el código oficial BCRA 094.
    result=identificar_banco(
        "Últimos movimientos - N° de Comprobante\nCUIT 30-00000000-1\n"
        "CC $ 099000428970016",
        cuenta_titular="099000428970016")
    assert result["codigo"] is None
    assert result["metodo"]=="Firma de formato insuficiente"


def test_registro_privado_persiste_y_detecta_cuenta_completa(tmp_path):
    path=tmp_path/"cuentas.json"
    assert leer_registro(path)=={}
    mascara=registrar_cuenta(
        "099000428970016","094",path=path)
    assert mascara.endswith("0016")
    assert leer_registro(path)=={"99000428970016":"094"}
    assert oct(path.stat().st_mode & 0o777)=="0o600"
    result=identificar_banco("Extracto sin marca",
                            cuenta_titular="099000428970016",
                            registro=leer_registro(path))
    assert result["codigo"]=="094"
    assert result["metodo"]=="Cuenta titular en registro institucional privado"
    # No se pisa un vínculo existente a otro banco.
    with pytest.raises(IdentificacionError,match="otro banco"):
        registrar_cuenta("099000428970016","011",path=path)


def test_contradiccion_cbu_vs_registro_no_se_elige_arbitrariamente():
    cbu=cbu_prueba("011")
    r=identificar_banco(
        "CBU: "+cbu,cuenta_titular="099000428970016",
        registro={"99000428970016":"094"})
    assert r["estado"]=="conflicto"
    assert r["codigo"] is None


def test_conflicto_textual_vs_registro():
    r=identificar_banco(
        "BANCO DE LA NACION ARGENTINA\nEstado de cuenta",
        cuenta_titular="099000428970016",
        registro={"99000428970016":"094"})
    assert r["estado"]=="conflicto"


def test_cbu_invalida_no_habilita_identificacion_automatica():
    cbu=cbu_prueba("094")
    invalid=cbu[:21]+str((int(cbu[21])+1)%10)
    r=identificar_banco("CBU: "+invalid)
    assert r["estado"]=="no_identificado"
    assert r["codigo"] is None


def test_registro_corrupto_o_enlace_no_se_usa(tmp_path):
    p=tmp_path/"cuentas.json"
    p.write_text('{"123456789012":"666"}')
    with pytest.raises(IdentificacionError):
        leer_registro(p)
    p.unlink()
    p.symlink_to(tmp_path/"target")
    with pytest.raises(IdentificacionError):
        registrar_cuenta("099000428970016","094",path=p)



def pdf_con_logotipo_como_imagen(texto_logo=None, texto_cuerpo=None):
    """PDF artificial: el logo raster NO aparece en extracción textual."""
    from io import BytesIO
    from PIL import Image, ImageDraw, ImageFont
    from reportlab.pdfgen import canvas
    from reportlab.lib.utils import ImageReader
    from reportlab.lib.pagesizes import landscape, A4
    buf = BytesIO()
    w,h = landscape(A4)
    doc = canvas.Canvas(buf,pagesize=(w,h))
    if texto_logo:
        imagen = Image.new("RGB",(660,160),"white")
        lapiz = ImageDraw.Draw(imagen)
        f1 = ImageFont.load_default(size=56)
        f2 = ImageFont.load_default(size=25)
        lapiz.text((28,10),"BanCo",font=f1,fill="black")
        lapiz.text((28,90),texto_logo,font=f2,fill="black")
        doc.drawImage(ImageReader(imagen),10,h-90,width=330,height=80)
    doc.setFont("Helvetica",11)
    doc.drawString(55,h-200,texto_cuerpo or "Últimos movimientos")
    doc.showPage()
    doc.save()
    return buf.getvalue()


def test_pdf_logotipo_vectorial_o_raster_se_identifica_con_ocr_local():
    data = pdf_con_logotipo_como_imagen("El Banco de Corrientes")
    import pdfplumber
    from io import BytesIO
    with pdfplumber.open(BytesIO(data)) as doc:
        cabecera = doc.pages[0].extract_text() or ""
    assert "Banco de Corrientes" not in cabecera
    marca = detectar_marca_visual_pdf(data)
    assert marca["estado"] == "identificado"
    assert marca["codigo"] == "094"
    result = identificar_banco(cabecera, marca_visual=marca)
    assert result["codigo"] == "094"
    assert result["metodo"] == "Logotipo/denominación mediante OCR local"
    assert result["confianza"] == "Media"


def test_marca_visual_no_se_infiere_de_texto_del_cuerpo():
    data = pdf_con_logotipo_como_imagen(
        texto_logo=None,
        texto_cuerpo="Transferencia a Banco de Corrientes")
    marca = detectar_marca_visual_pdf(data)
    assert marca.get("codigo") is None


def test_marca_visual_vs_registro_contradictorio_bloquea():
    marca = detectar_marca_visual_pdf(
        pdf_con_logotipo_como_imagen("El Banco de Corrientes"))
    result = identificar_banco(
        "Últimos movimientos",
        cuenta_titular="099000428970016",
        registro={"99000428970016":"011"},
        marca_visual=marca)
    assert result["estado"] == "conflicto"
    assert result["codigo"] is None


def test_pdf_invalido_falla_sin_interrumpir_conciliacion():
    marca = detectar_marca_visual_pdf(b"esto no es un PDF")
    assert marca["estado"] == "no_identificado"
    assert marca["codigo"] is None
