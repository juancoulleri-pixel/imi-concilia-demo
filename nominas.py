"""Cotejo de pagos masivos por OCR local: solo importes y páginas.
No recolecta nombres, documentos, CUIT, CBU ni datos bancarios de terceros.
Los resultados OCR nunca implican conciliación o aprobación automática.
"""
from collections import Counter
from decimal import Decimal, InvalidOperation
import re

MAX_BYTES = 15 * 1024 * 1024
MAX_PAGES = 75
MAX_SELECTED_PAGES = 8
MAX_SIDE = 7000


class NominaError(ValueError):
    pass


def paginas_seleccionadas(texto, total):
    if not 1 <= total <= MAX_PAGES:
        raise NominaError(f"El expediente debe tener entre 1 y {MAX_PAGES} páginas.")
    if not texto or not str(texto).strip():
        raise NominaError("Indicá las páginas que contienen una misma nómina.")
    paginas = set()
    for parte in str(texto).replace(";", ",").split(","):
        m = re.fullmatch(r"\s*(\d{1,3})(?:\s*-\s*(\d{1,3}))?\s*", parte)
        if not m:
            raise NominaError("Usá números o rangos: por ejemplo, 27-28.")
        a, b = int(m.group(1)), int(m.group(2) or m.group(1))
        if a < 1 or b < a or b > total:
            raise NominaError("Alguna página está fuera del expediente.")
        paginas.update(range(a, b+1))
        if len(paginas) > MAX_SELECTED_PAGES:
            raise NominaError(f"Máximo {MAX_SELECTED_PAGES} páginas por nómina.")
    return sorted(paginas)


def leer_monto_manual(texto):
    """Entrada explícita del operador: 700000 o 700.000,00."""
    s = str(texto or "").strip().replace("$", "").replace(" ", "")
    if not s:
        return None
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d{2})?", s):
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d+(?:,\d{2})?", s):
        s = s.replace(",", ".")
    elif not re.fullmatch(r"\d+(?:\.\d{2})", s):
        raise NominaError(f"Importe inválido: {texto!r}. Usá 700000 o 700.000,00.")
    try:
        monto = Decimal(s)
        if not Decimal("0") < monto <= Decimal("50000000000"):
            raise NominaError("Los importes de la nómina deben ser positivos.")
        return monto.quantize(Decimal("0.01"))
    except InvalidOperation as e:
        raise NominaError("Importe ilegible.") from e


def _monto_por_ocr(texto):
    """Resultado provisorio: normaliza ruido de bordes, nunca lo da por cierto."""
    s = re.sub(r"\s+", "", str(texto or ""))
    s = re.sub(r"([.,]00)1$", r"\1", s)
    s = re.sub(r"([.,]0)$", r"\g<1>0", s)
    encontrados = re.findall(
        r"(?<!\d)\d{1,3}(?:[.,]\d{3})+[.,]\d{2}(?!\d)", s)
    for candidato in reversed(encontrados):
        if not re.search(r"[.,]00$", candidato):
            continue
        try:
            v = Decimal(re.sub(r"[.,]", "", candidato)[:-2]).quantize(Decimal("0.01"))
            if Decimal("1000") <= v < Decimal("5000000000"):
                return v
        except (InvalidOperation, ValueError):
            pass
    return None


def _extraer_pagina_scan(pagina, numero):
    """Localiza la última columna de una tabla con líneas horizontales.

    El análisis óptico solo retiene la columna monetaria; jamás nombres,
    identificaciones o números de cuenta.
    """
    import cv2
    import numpy as np
    import pytesseract
    from PIL import Image
    img = np.asarray(pagina.render(scale=3).to_pil().convert("L"))
    h, w = img.shape
    if max(w,h) > MAX_SIDE or w*h > 14_000_000:
        raise NominaError("Resolución de escaneo excesiva para el OCR.")
    bordes = cv2.Canny(img, 120, 180)
    segmentos = cv2.HoughLinesP(
        bordes, 1, np.pi/720, threshold=65,
        minLineLength=max(80, int(w*.24)), maxLineGap=60)
    pendientes = []
    if segmentos is not None:
        for x1,y1,x2,y2 in segmentos[:,0]:
            if x1 != x2 and .18*h < min(y1,y2) < .85*h:
                m = (y2-y1)/(x2-x1)
                if .005 <= abs(m) < .12:
                    pendientes.append(m)
    inclinacion = float(np.median(pendientes)) if len(pendientes)>=5 else 0.0
    inclinacion = max(-.1,min(.1,inclinacion))
    grados = float(np.degrees(np.arctan(inclinacion)))
    if abs(grados) > .3:
        img = cv2.warpAffine(
            img,cv2.getRotationMatrix2D((w/2,h/2),grados,1),
            (w,h),borderValue=255)
    bw = cv2.threshold(img,200,255,cv2.THRESH_BINARY_INV)[1]
    hk = cv2.getStructuringElement(cv2.MORPH_RECT,(max(8,int(w*.045)),1))
    horizontales = cv2.morphologyEx(bw,cv2.MORPH_OPEN,hk)
    xx1,xx2 = int(w*.78),int(w*.9)
    hist = np.count_nonzero(horizontales[:,xx1:xx2],axis=1)
    indices = np.where(hist > (xx2-xx1)*.35)[0]
    grupos = []
    for y in indices:
        if grupos and y <= grupos[-1][-1]+3:
            grupos[-1].append(int(y))
        else:
            grupos.append([int(y)])
    cortes = [int(np.median(g)) for g in grupos
              if h*.14 < np.median(g) < h*.85]
    if len(cortes)<8:
        raise NominaError(
            f"Página {numero}: tabla sin suficientes líneas detectables. "
            "Seleccioná las páginas originales de la nómina.")
    vk=cv2.getStructuringElement(cv2.MORPH_RECT,(1,70))
    verticales=cv2.morphologyEx(bw,cv2.MORPH_OPEN,vk)
    rango=verticales[max(0,cortes[0]):min(h,cortes[-1])]
    puntajes=np.count_nonzero(rango,axis=0).astype("float32")
    puntajes=cv2.blur(puntajes.reshape(1,-1),(1,11)).ravel()
    elegibles=np.arange(int(w*.68),int(w*.95))
    picos=[]
    for _ in range(5):
        x=int(elegibles[np.argmax(puntajes[elegibles])])
        if puntajes[x]<35:
            break
        picos.append(x)
        puntajes[max(0,x-65):min(w,x+65)]=0
    picos=sorted(picos)
    pares=[(a,b) for a,b in zip(picos,picos[1:])
           if .07*w < b-a < .2*w and b > .8*w]
    if not pares:
        raise NominaError(f"Página {numero}: no se identificó columna monetaria.")
    izq,der=max(pares,key=lambda x:x[1])
    alto_med=float(np.median(np.diff(cortes)))
    celdas=[]
    for idx,(a,b) in enumerate(zip(cortes,cortes[1:])):
        if b-a < .65*alto_med or b-a > 1.8*alto_med:
            continue
        celda=img[a+4:b-4,izq+7:der-6]
        if celda.size<100:
            continue
        celda=cv2.resize(celda,None,fx=2,fy=2,interpolation=cv2.INTER_CUBIC)
        celda=cv2.threshold(
            celda,0,255,cv2.THRESH_BINARY+cv2.THRESH_OTSU)[1]
        try:
            t=pytesseract.image_to_string(
                Image.fromarray(celda),lang="spa",
                config="--psm 7 -c tessedit_char_whitelist=0123456789.,$",
                timeout=5).strip()[:35]
        except (RuntimeError,pytesseract.TesseractError) as exc:
            raise NominaError("Falló el OCR local: comprobá Tesseract español.") from exc
        celdas.append({
            "pagina":numero,"n_fila_pdf":idx+1,
            "ocr":t,"importe":_monto_por_ocr(t)})
    if len(celdas)<6:
        raise NominaError(f"Página {numero}: muy pocas filas legibles.")
    if celdas and celdas[0]["importe"] is None:
        celdas=celdas[1:]
    montos=[r["importe"] for r in celdas[:-1] if r["importe"] is not None]
    if montos:
        mediana=sorted(montos)[len(montos)//2]
        ultimo=celdas[-1]
        total_legible=(ultimo["importe"] is not None and
                       ultimo["importe"]>8*mediana)
        total_truncado=any(
            int(n.replace(".","").replace(",",""))>8*mediana
            for n in re.findall(
                r"\d{1,3}(?:[.,]\d{3}){2,}",ultimo["ocr"]))
        if total_legible or total_truncado:
            celdas.pop()
    if len(celdas)>120:
        raise NominaError("Tabla demasiado extensa; separá las páginas.")
    for orden, celda in enumerate(celdas, 1):
        celda["n_fila_pdf"] = orden  # índice OCR en página, no N° de beneficiario
    return celdas


def extraer_nomina(pdf_bytes,paginas):
    import pypdfium2 as pdfium
    if len(pdf_bytes)>MAX_BYTES:
        raise NominaError("El expediente supera 15 MB.")
    try:
        pdf=pdfium.PdfDocument(pdf_bytes)
    except Exception as exc:
        raise NominaError("No pudo abrirse el PDF.") from exc
    try:
        nums=paginas_seleccionadas(paginas,len(pdf))
        rows=[]
        for n in nums:
            rows.extend(_extraer_pagina_scan(pdf[n-1],n))
        for i,row in enumerate(rows,1):
            row["id_fila"]=f"N{i:03}"
        return {
            "paginas":nums,"filas":rows,
            "identificados":sum(x["importe"] is not None for x in rows),
            "total_filas":len(rows),
            "total_ocr":str(sum(
                (x["importe"] or Decimal(0) for x in rows),Decimal(0))),
            "estado":"Extracción OCR sin revisar"}
    finally:
        pdf.close()


def buscar_paginas_candidatas(pdf_bytes):
    """Búsqueda opcional OCR de títulos, no de identidades."""
    import pypdfium2 as pdfium
    import pytesseract
    from PIL import ImageOps
    if len(pdf_bytes)>MAX_BYTES:
        raise NominaError("Expediente superior a 15 MB.")
    pdf=pdfium.PdfDocument(pdf_bytes)
    try:
        if len(pdf)>MAX_PAGES:
            raise NominaError(f"Máximo {MAX_PAGES} páginas por expediente.")
        encontradas=[]
        for i in range(len(pdf)):
            im=pdf[i].render(scale=1.25).to_pil().convert("L")
            im=ImageOps.autocontrast(im)
            try:
                t=pytesseract.image_to_string(
                    im,lang="spa",config="--psm 11",timeout=4).upper()
            except (RuntimeError,pytesseract.TesseractError):
                continue
            if (any(k in t for k in (
                    "ESTIMULO","ESTÍMULO","NÓMINA","NOMINA",
                    "ASIGNACI","BECARIOS","BENEFICIARIOS"))
                    and ("ANEXO" in t or "$" in t)):
                encontradas.append(i+1)
        return encontradas
    finally:
        pdf.close()


def comparar_grupo(grupo,pares,filas):
    """Cotejo de multiconjuntos; nunca equiparar importes con identidad."""
    if not grupo:
        raise NominaError("Seleccioná un grupo de transferencias.")
    por_id={p["banco"].id:p["banco"] for p in pares
            if p.get("banco") is not None}
    if any(x not in por_id for x in grupo["ids_movimientos_banco"]):
        raise NominaError("El grupo no coincide con los documentos cargados.")
    movimientos=[por_id[x] for x in grupo["ids_movimientos_banco"]]
    debitos=Counter(-b.importe for b in movimientos if b.importe<0)
    creditos=[b.importe for b in movimientos if b.importe>0]
    nomina,invalidas=[],[]
    for row in filas:
        try:
            v=leer_monto_manual(row.get("importe"))
        except NominaError:
            v=None
        if v is None:
            invalidas.append(row.get("id_fila",""))
        else:
            nomina.append(v)
    autorizados=Counter(nomina)
    comunes=debitos & autorizados
    faltantes=autorizados-debitos
    extras=debitos-autorizados
    sd=sum((-b.importe for b in movimientos if b.importe<0),Decimal(0))
    sc=sum(creditos,Decimal(0))
    sn=sum(nomina,Decimal(0))
    sb=sum((b.importe for b in movimientos),Decimal(0))
    estado=("OCR incompleto; NO verificable" if invalidas else
            "Distribución exacta de débitos" if not faltantes and not extras else
            "Distribución diferente / requiere revisión")
    return {
        "libro_id":grupo["libro_id"],"grupo_tipo":grupo.get("tipo","Mismo signo"),
        "cantidad_nomina":len(filas),"filas_ocr_pendientes":len(invalidas),
        "cantidad_debitos_banco":sum(debitos.values()),
        "cantidad_creditos_banco":len(creditos),
        "coincidencias_por_importe":sum(comunes.values()),
        "faltan_en_banco":sum(faltantes.values()),
        "extras_en_banco":sum(extras.values()),
        "total_nomina":sn,"total_debitos_banco":sd,
        "total_creditos_banco":sc,"neto_bancario":sb,
        "diferencia_nomina_vs_debitos":sn-sd,"estado":estado,
        "importes_nomina_sin_banco":[(str(k.quantize(Decimal("0.01"))),v)
                                    for k,v in sorted(faltantes.items())],
        "importes_banco_sin_nomina":[(str(k.quantize(Decimal("0.01"))),v)
                                    for k,v in sorted(extras.items())],
        "ajuste_credito_requiere_revision":bool(creditos)}



def preparar_hojas_cotejo(cotejo,filas,expediente,paginas,revisado=False,
                         total_autorizado=None):
    """Hojas de un cotejo exploratorio sin almacenar nombres de beneficiarios."""
    resumen=[
        ["IMI CONCILIA - COTEJO DOCUMENTAL / BORRADOR",""],
        ["Estado institucional","Sin aprobación / verificación de destino individual"],
        ["Expediente (archivo)",str(expediente)],
        ["Páginas de nómina",str(paginas)],
        ["Importes cotejados por operador","Sí" if revisado else "No - OCR preliminar"],
        ["Asiento del libro",cotejo["libro_id"]],
        ["Resultado del cotejo",cotejo["estado"]],
        ["Filas de nómina",cotejo["cantidad_nomina"]],
        ["Importes OCR pendientes de corregir",cotejo["filas_ocr_pendientes"]],
        ["Coincidencias de importe con débitos",cotejo["coincidencias_por_importe"]],
        ["Importes de nómina faltantes en débitos",cotejo["faltan_en_banco"]],
        ["Débitos sin valor correspondiente en nómina",cotejo["extras_en_banco"]],
        ["Suma valores de nómina (ARS)",float(cotejo["total_nomina"])],
        ["Débitos bancarios (ARS)",float(cotejo["total_debitos_banco"])],
        ["Créditos bancarios (ARS)",float(cotejo["total_creditos_banco"])],
        ["Neto bancario (ARS)",float(cotejo["neto_bancario"])],
        ["Advertencia","La igualdad de montos NO prueba identidad del beneficiario"],
    ]
    if total_autorizado is not None and str(total_autorizado).strip():
        revision_total=validar_total_autorizado(filas,total_autorizado)
        resumen.extend([
            ["Monto autorizado según resolución (declarado)",
             float(revision_total["total_autorizado"])],
            ["Diferencia nómina menos resolución",
             float(revision_total["diferencia"])],
            ["Coincidencia contra resolución (no verifica destinatario)",
             "Sí" if revision_total["coincide"] else "No"],
        ])
    encabezado=["Fila OCR","Página","N° celda","Importe (ARS)","Procedencia"]
    detalle=[]
    for row in filas:
        try:
            v=leer_monto_manual(row.get("importe"))
        except NominaError:
            v=None
        detalle.append([
            str(row.get("id_fila","")),int(row.get("pagina",0)),
            int(row.get("n_fila_pdf",0)),
            float(v) if v is not None else None,
            str(row.get("fuente","OCR provisional"))
        ])
    diferencias=[["Tipo","Importe (ARS)","Cantidad"]]
    for val,cnt in cotejo["importes_nomina_sin_banco"]:
        diferencias.append(["Nómina sin débito coincidente",float(val),cnt])
    for val,cnt in cotejo["importes_banco_sin_nomina"]:
        diferencias.append(["Débito sin valor en nómina",float(val),cnt])
    return {
        "Cotejo_nomina":resumen,
        "Importes_nomina":[encabezado]+detalle,
        "Diferencias_nomina":diferencias,
    }


def exportar_pdf_cotejo(cotejo,expediente,paginas,revisado=False,
                        total_autorizado=None):
    """PDF sin identidades personales; borrador de prueba, sin certificación."""
    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import A4
    from io import BytesIO
    b=BytesIO()
    doc=canvas.Canvas(b,pagesize=A4)
    width,height=A4
    doc.setTitle("IMI Concilia - Cotejo documental preliminar")
    doc.setFont("Helvetica-Bold",17)
    doc.drawString(45,height-60,"IMI Concilia")
    doc.setFont("Helvetica-Bold",11)
    doc.drawString(45,height-84,"COTEJO DOCUMENTAL - BORRADOR / NO APROBADO")
    doc.setFont("Helvetica",9)
    lineas=[
        ("Expediente",str(expediente)[:70]),
        ("Paginas de nomina",str(paginas)),
        ("Asiento de libro",str(cotejo["libro_id"])),
        ("Filas de nomina",str(cotejo["cantidad_nomina"])),
        ("Importes OCR sin verificar",str(cotejo["filas_ocr_pendientes"])),
        ("Coincidencias por importe",str(cotejo["coincidencias_por_importe"])),
        ("Valores de nomina no encontrados en debitos",str(cotejo["faltan_en_banco"])),
        ("Debitos no representados en nomina",str(cotejo["extras_en_banco"])),
        ("Suma de nomina (ARS)",str(cotejo["total_nomina"])),
        ("Total debitos (ARS)",str(cotejo["total_debitos_banco"])),
        ("Total creditos (ARS)",str(cotejo["total_creditos_banco"])),
        ("Neto bancario (ARS)",str(cotejo["neto_bancario"])),
        ("Revision de importes por operador","Si" if revisado else "No"),
        ("Resultado",str(cotejo["estado"])[:65]),
    ]
    if total_autorizado is not None and str(total_autorizado).strip():
        autorizado=leer_monto_manual(total_autorizado)
        lineas.append(("Monto autorizado de resolucion (ARS)",str(autorizado)))
        lineas.append(("Diferencia nomina-autorizado (ARS)",
                       str(cotejo["total_nomina"]-autorizado)))
    y=height-115
    for clave,valor in lineas:
        doc.setFont("Helvetica-Bold",9)
        doc.drawString(45,y,clave+":")
        doc.setFont("Helvetica",9)
        doc.drawString(285,y,str(valor)[:60].encode("latin-1","replace").decode("latin-1"))
        y-=25
    doc.setFont("Helvetica-Bold",9)
    doc.drawString(45,y-16,"LIMITACIONES")
    doc.setFont("Helvetica",8)
    for texto in [
        "No acredita identidad de cada beneficiario ni ejecucion de cada pago.",
        "Los creditos compensatorios requieren verificacion independiente.",
        "No genera pagos, asientos ni aprobaciones institucionales.",
        "La lectura OCR puede contener errores: contrastar con el PDF original."
    ]:
        doc.drawString(45,y-34,texto)
        y-=18
    doc.showPage()
    doc.save()
    return b.getvalue()



def validar_total_autorizado(filas, monto_resolucion):
    """Verifica suma de valores revisados contra la resolución declarada.

    Nunca confundir este control aritmético con verificación de identidad
    ni con ejecución bancaria de cada transferencia.
    """
    autorizado=leer_monto_manual(monto_resolucion)
    if autorizado is None:
        raise NominaError("Indicá el total autorizado en la resolución.")
    suma=Decimal(0)
    sin_importe=[]
    for fila in filas:
        valor=leer_monto_manual(fila.get("importe"))
        if valor is None:
            sin_importe.append(fila.get("id_fila",""))
        else:
            suma+=valor
    return {
        "total_autorizado": autorizado,
        "total_nomina": suma,
        "diferencia": suma-autorizado,
        "filas_incompletas": sin_importe,
        "coincide": not sin_importe and suma==autorizado,
    }
