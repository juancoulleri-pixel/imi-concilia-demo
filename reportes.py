"""Informes de conciliación. Todos los documentos son borradores no aprobados."""
from collections import Counter
from io import BytesIO
from xml.sax.saxutils import escape
from revision_agrupaciones import (clave_grupo, cobertura, estados_conciliados,
                                   ESTADO_GRUPO_CONCILIADO)
from compensaciones import hoja_compensaciones
from altas_libro import ESTADO_ALTA_PENDIENTE
from revision_pendientes import (estado_complementario, hoja_casos, clave_caso,
                                 ESTADO_LOTE, ESTADO_FECHA)

def preparar_hojas(pares, revisiones, metadatos, *, agrupaciones=None,
                   revisiones_agrupadas=None, historial_agrupaciones=None,
                   compensaciones=None, casos_complementarios=None,
                   revisiones_casos=None, historial_casos=None,
                   diagnostico_libro=None):
    # La tabla operativa muestra el ESTADO POSTERIOR a las validaciones.
    # El resultado automático se conserva solo para trazabilidad.
    if agrupaciones is not None:
        efectivos = estados_conciliados(
            pares, agrupaciones, revisiones_agrupadas or {})
        cob = cobertura(pares, agrupaciones, revisiones_agrupadas or {})
    else:
        efectivos = [dict(p, estado_automatico=p["estado"],
                          grupo_conciliacion="", asiento_vinculado="")
                     for p in pares]
        cob = None
    if casos_complementarios is not None:
        efectivos = estado_complementario(
            efectivos, casos_complementarios, revisiones_casos or {})
    cont = Counter(p["estado"] for p in efectivos)
    resumen = [
        ["IMI CONCILIA - BORRADOR / NO APROBADO", ""],
        ["Institución", "Gobierno de Corrientes · IMI · lab.IA"],
        ["Período", metadatos.get("periodo", "")],
        ["Banco", metadatos.get("banco", "")],
        ["Cuenta", metadatos.get("cuenta_oculta", "")],
        ["Extracto", metadatos.get("extracto", "")],
        ["Libro banco", metadatos.get("libro", "")],
        ["Estado", "Conciliación revisada por operador; aprobación institucional pendiente"],
    ]
    if "cierre_mensual" in metadatos:
        resumen.extend([
            ["Estado cierre mensual", metadatos["cierre_mensual"]],
            ["Observaciones pendientes de fuente",
             metadatos.get("razones_cierre","")],
            ["Primera fecha de incidencia de fuente",
             metadatos.get("primera_fecha_riesgo","")],
        ])
    if cob is None:
        resumen.extend([[k, v] for k, v in sorted(cont.items())])
    else:
        resumen.extend([
            ["Conciliaciones individuales exactas", cont["Conciliado exacto"]],
            ["Movimientos banco conciliados por agrupación",
             cob["movimientos_banco_vinculados"]],
            ["Asientos del libro conciliados por agrupación",
             cob["asientos_libro_vinculados"]],
            ["Solo en extracto (pendientes)", cont["Pendiente banco"]],
            ["Solo en libro (pendientes)", cont["Pendiente libro"]],
            ["Altas propuestas desde extracto (NO conciliadas)",
             cont[ESTADO_ALTA_PENDIENTE]],
            ["Diferencias por revisar",
             cont["Revisar fecha"] + cont["Revisar importe"]],
        ])
    headers = ["ID", "Estado actual", "Fecha banco", "Importe banco",
               "Concepto banco", "Fecha libro", "Importe libro",
               "Concepto libro", "Diferencia", "Motivo", "Revisión",
               "Observaciones", "Estado motor original", "ID agrupación",
               "Asiento vinculado"]
    filas = []
    for p in efectivos:
        b, l = p["banco"], p["libro"]
        r = revisiones.get(p["id"], {})
        es_grupo = p["estado"] == ESTADO_GRUPO_CONCILIADO
        filas.append([
            p["id"], p["estado"],
            b.fecha.strftime("%d/%m/%Y") if b else "",
            float(b.importe) if b else None, b.concepto if b else "",
            l.fecha.strftime("%d/%m/%Y") if l else "",
            float(l.importe) if l else None, l.concepto if l else "",
            float(p["diferencia"]) if p["diferencia"] is not None else None,
            p["observacion"],
            "Validada por operador" if es_grupo else (
                "Verificada por operador" if p["estado"] in (ESTADO_LOTE, ESTADO_FECHA)
                else r.get("decision", "Pendiente") if p["revision"] else "No requiere"),
            r.get("comentario", ""),
            p["estado_automatico"],
            p["grupo_conciliacion"],
            p["asiento_vinculado"],
        ])
    hojas = {
        "Resumen": resumen,
        "Movimientos": [headers] + filas,
        "Por_revisar": [headers] + [
            fila for fila in filas
            if fila[1] not in (
                "Conciliado exacto", ESTADO_GRUPO_CONCILIADO,
                ESTADO_LOTE, ESTADO_FECHA)
        ],
    }
    if agrupaciones is not None:
        agrupaciones = list(agrupaciones)
        revisiones_agrupadas = revisiones_agrupadas or {}
        cob = cobertura(pares, agrupaciones, revisiones_agrupadas)
        resumen.extend([
            ["Grupos validados por operador (experimental)", cob["grupos_validados"]],
            ["Movimientos bancarios vinculados en grupos",
             cob["movimientos_banco_vinculados"]],
            ["Asientos de libro vinculados en grupos",
             cob["asientos_libro_vinculados"]],
            ["Pendientes banco tras revisión de grupos",
             cob["pendientes_banco_ajustados"]],
            ["Pendientes libro tras revisión de grupos",
             cob["pendientes_libro_ajustados"]],
            ["ADVERTENCIA", "Grupos revisados no equivalen a aprobación contable"],
        ])
        grupos_cubiertos = {clave_grupo(g) for g in cob["grupos_validados_detalle"]}
        filas_grupos = [[
            "ID grupo", "Asiento libro", "Fecha libro", "Fecha banco",
            "Cantidad mov. banco", "Total banco", "Importe libro",
            "Diferencia", "Conflicto", "Decisión operador", "Revisor declarado",
            "Fecha UTC", "Observaciones", "Fuente SHA256", "Validez de cobertura",
            "Tipo de grupo", "Cantidad débitos", "Cantidad créditos",
            "Total débitos", "Total créditos",
            "Tipo de operación declarado", "Período beneficio declarado",
            "Alcance de validación", "Salvedades contables no resueltas"
        ]]
        detalles = [[
            "Grupo", "Asiento libro", "ID movimiento banco", "Fecha banco",
            "Fecha libro", "Importe grupo banco", "Importe asiento libro",
            "Estado revisión"
        ]]
        for grupo in agrupaciones:
            clave = clave_grupo(grupo)
            reg = revisiones_agrupadas.get(clave, {})
            estado = reg.get("decision", "Pendiente")
            filas_grupos.append([
                clave, grupo["libro_id"], grupo["fecha_libro"],
                grupo["fecha_banco"], grupo["cantidad_movimientos_banco"],
                float(grupo["importe_banco"]), float(grupo["importe_libro"]),
                float(grupo["diferencia"]),
                "Sí" if grupo["conflicto"] else "No", estado,
                reg.get("revisor_declarado", ""),
                reg.get("fecha_utc", ""), reg.get("observaciones", ""),
                reg.get("documentos_sha256", ""),
                "Contabilizada en métricas" if clave in grupos_cubiertos
                else "Sin cobertura validada",
                grupo.get("tipo", "Mismo signo"),
                grupo.get("cantidad_debitos", ""),
                grupo.get("cantidad_creditos", ""),
                float(grupo.get("total_debitos", 0)),
                float(grupo.get("total_creditos", 0)),
                reg.get("tipo_operacion",""),
                reg.get("periodo_beneficio",""),
                ("OPERATIVA PARCIAL - NO CIERRA MES"
                 if reg.get("validacion_parcial") else
                 "Operativa sin salvedad local"),
                reg.get("salvedades_control",""),
            ])
            for banco_id in grupo["ids_movimientos_banco"]:
                detalles.append([
                    clave, grupo["libro_id"], banco_id,
                    grupo["fecha_banco"], grupo["fecha_libro"],
                    float(grupo["importe_banco"]), float(grupo["importe_libro"]),
                    estado,
                ])
        historial = [[
            "Fecha UTC", "SHA256 documentos", "ID grupo", "Asiento libro",
            "IDs banco", "Decisión anterior", "Decisión nueva",
            "Observaciones", "Revisor declarado", "Identidad autenticada",
            "Tipo operación declarado", "Período beneficio declarado",
            "Validación parcial", "Salvedades contables"
        ]]
        for h in historial_agrupaciones or []:
            historial.append([
                h.get("fecha_utc", ""), h.get("documentos_sha256", ""),
                h.get("grupo", ""), h.get("libro_id", ""),
                h.get("movimientos_banco", ""),
                h.get("decision_anterior", ""), h.get("decision_nueva", ""),
                h.get("observaciones", ""), h.get("revisor_declarado", ""),
                h.get("identidad_autenticada", "No"),
                h.get("tipo_operacion",""),
                h.get("periodo_beneficio",""),
                "Sí" if h.get("validacion_parcial") else "No",
                h.get("salvedades_control",""),
            ])
        hojas["Agrupaciones"] = filas_grupos
        hojas["Detalle_grupos"] = detalles
        hojas["Historial_grupos"] = historial
        resumen.append([
            "Grupos de validación operativa parcial",
            sum(rev.get("decision") == "Validada por operador" and
                bool(rev.get("validacion_parcial"))
                for rev in revisiones_agrupadas.values())
        ])
    if compensaciones is not None:
        hojas["Compensaciones_posibles"] = hoja_compensaciones(compensaciones)
        resumen.append(["Reversos/compensaciones sugeridos (sin aprobar)",
                        len(compensaciones)])
    if casos_complementarios is not None:
        hojas.update(hoja_casos(casos_complementarios,
                                revisiones_casos or {},historial_casos or []))
        resumen.extend([
            ["Casos complementarios verificados",
             sum((revisiones_casos or {}).get(clave_caso(c),{})
                 .get("decision")=="Verificado por operador"
                 for c in casos_complementarios)],
            ["Movimientos bancarios conciliados por bloques N:N",
             sum(p["estado"]==ESTADO_LOTE and p["banco"] is not None
                 for p in efectivos)],
            ["Movimientos bancarios con fecha revisada",
             sum(p["estado"]==ESTADO_FECHA and p["banco"] is not None
                 for p in efectivos)],
            ["Cambios de fecha no verificados",cont["Revisar fecha"]],
        ])
    if diagnostico_libro:
        diagnostico=diagnostico_libro
        claves=[
            ("Saldos_observados","diagnostico_saldos",[
                "Fila Excel","Fecha","Saldo anterior","Créditos","Débitos",
                "Retenciones","Saldo esperado","Saldo registrado","Diferencia"]),
            ("Retenciones_aisladas","retenciones_detalle",[
                "Fila Excel","Fecha","Importe retención"]),
            ("Fechas_intercaladas","asientos_intercalados_detalle",[
                "Fila Excel","Fecha","Débitos","Créditos","Retenciones"]),
        ]
        for nombre,clave,encabezados in claves:
            rows=[encabezados]
            for item in diagnostico.get(clave,[]):
                if clave=="diagnostico_saldos":
                    rows.append([
                        item["fila"],item["fecha"],
                        float(item["saldo_previo"]),float(item["credito"]),
                        float(item["debito"]),float(item["retencion"]),
                        float(item["saldo_esperado"]),
                        float(item["saldo_informado"]),
                        float(item["diferencia"])])
                elif clave=="retenciones_detalle":
                    rows.append([item["fila"],item["fecha"],
                                 float(item["importe"])])
                else:
                    rows.append([
                        item["fila"],item["fecha"],float(item["debito"]),
                        float(item["credito"]),float(item["retencion"])])
            hojas[nombre]=rows
        resumen.extend([
            ["Diferencias de saldos del libro (diagnóstico)",
             len(diagnostico.get("diagnostico_saldos",[]))],
            ["Retenciones separadas del libro",
             len(diagnostico.get("retenciones_detalle",[]))],
            ["Fechas de otro período intercaladas",
             len(diagnostico.get("asientos_intercalados_detalle",[]))],
        ])
    return hojas

def exportar_xlsx(hojas):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    w = Workbook()
    w.remove(w.active)
    for title, rows in hojas.items():
        ws = w.create_sheet(title)
        for r in rows:
            # No permitir que conceptos u observaciones controlen fórmulas Excel.
            ws.append(["'" + c if isinstance(c, str) and c.lstrip().startswith("=")
                       else c for c in r])
        ws.freeze_panes = "A2"
        for c in ws[1]:
            c.fill = PatternFill("solid", fgColor="0B6265")
            c.font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
        for idx in range(1, len(rows[0])+1):
            width = min(48, max(14, max((len(str(row[idx-1])) if len(row) >= idx and row[idx-1] is not None else 0) for row in rows[:200])+2))
            ws.column_dimensions[get_column_letter(idx)].width = width
    buf = BytesIO()
    w.save(buf)
    return buf.getvalue()

def exportar_pdf(pares, revisiones, meta, *, agrupaciones=None,
                revisiones_agrupadas=None, cotejo_nomina=None,
                compensaciones=None, casos_complementarios=None,
                revisiones_casos=None, diagnostico_libro=None):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from pathlib import Path
    path = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    font = "Helvetica"
    if path.exists():
        try:
            pdfmetrics.registerFont(TTFont("DejaVu-IMI", str(path)))
            font = "DejaVu-IMI"
        except Exception:
            pass
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=18*mm,
                            leftMargin=18*mm, topMargin=18*mm, bottomMargin=17*mm)
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="IMIHeading", parent=styles["Heading1"],
                              fontName=font, fontSize=19, leading=24,
                              textColor=colors.HexColor("#075a63")))
    styles.add(ParagraphStyle(name="IMIBody", parent=styles["BodyText"],
                              fontName=font, fontSize=9, leading=14))
    styles.add(ParagraphStyle(name="IMISmall", parent=styles["BodyText"],
                              fontName=font, fontSize=7.8, leading=12))
    story = [
        Paragraph("Gobierno de Corrientes · IMI · lab.IA", styles["IMISmall"]),
        Paragraph("IMI Concilia", styles["IMIHeading"]),
        Paragraph("Informe preliminar de conciliación bancaria", styles["IMIBody"]),
        Spacer(1, 12),
        Paragraph("<b>BORRADOR DE TRABAJO — NO APROBADO.</b>", styles["IMIBody"]),
        Spacer(1, 8),
    ]
    for key, value in [
        ("Banco", meta.get("banco", "")),
        ("Período", meta.get("periodo", "")),
        ("Cuenta", meta.get("cuenta_oculta", "")),
        ("Extracto", meta.get("extracto", "")),
        ("Libro banco", meta.get("libro", "")),
    ]:
        story.append(Paragraph(f"<b>{escape(key)}:</b> {escape(str(value))}", styles["IMIBody"]))
    story.append(Spacer(1, 12))
    if "cierre_mensual" in meta:
        story.append(Paragraph(
            "<b>Estado de cierre mensual:</b> "
            + escape(str(meta.get("cierre_mensual","No verificado"))),
            styles["IMIBody"]))
        if meta.get("razones_cierre"):
            story.append(Paragraph(
                "Salvedades de fuente: "
                + escape(str(meta["razones_cierre"])),
                styles["IMISmall"]))
        story.append(Paragraph(
            "La validación operativa parcial de un lote NO habilita el "
            "cierre mensual ni certifica los saldos del libro.",
            styles["IMISmall"]))
        story.append(Spacer(1, 12))
    if agrupaciones is not None:
        efectivos = estados_conciliados(
            pares, agrupaciones, revisiones_agrupadas or {})
        if casos_complementarios is not None:
            efectivos = estado_complementario(
                efectivos,casos_complementarios,revisiones_casos or {})
        counts = Counter(p["estado"] for p in efectivos)
        c = cobertura(pares, agrupaciones, revisiones_agrupadas or {})
        data = [
            ["Estado actual de conciliación", "Cantidad"],
            ["Coincidencias individuales", str(counts["Conciliado exacto"])],
            ["Banco conciliado por agrupaciones",
             str(c["movimientos_banco_vinculados"])],
            ["Libro conciliado por agrupaciones",
             str(c["asientos_libro_vinculados"])],
            ["Solo en extracto", str(counts["Pendiente banco"])],
            ["Solo en libro", str(counts["Pendiente libro"])],
            ["Altas en borrador pendientes, NO conciliadas",
             str(counts[ESTADO_ALTA_PENDIENTE])],
            ["Diferencias de fecha/importe", str(
                counts["Revisar fecha"] + counts["Revisar importe"])],
            ["Bloques de importes verificados (mov. banco)",
             str(sum(p["estado"]==ESTADO_LOTE and p["banco"] is not None
                     for p in efectivos))],
            ["Desfases verificados (mov. banco)",
             str(sum(p["estado"]==ESTADO_FECHA and p["banco"] is not None
                     for p in efectivos))],
        ]
    else:
        efectivos = pares
        counts = Counter(p["estado"] for p in pares)
        data = [["Estado de conciliación", "Cantidad"]] + [
            [k, str(v)] for k, v in counts.items()]
    t = Table(data, colWidths=[116*mm, 43*mm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0,0),(-1,0),colors.HexColor("#0B6265")),
        ("TEXTCOLOR", (0,0),(-1,0),colors.white),
        ("ROWBACKGROUNDS", (0,1),(-1,-1),[colors.white, colors.HexColor("#EEF8F5")]),
        ("FONTNAME", (0,0),(-1,-1),font),
        ("FONTSIZE", (0,0),(-1,-1),9),
        ("TOPPADDING", (0,0),(-1,-1),7),
        ("BOTTOMPADDING", (0,0),(-1,-1),7),
    ]))
    story.append(t)
    story.append(Spacer(1, 12))
    if agrupaciones is not None:
        regs = revisiones_agrupadas or {}
        cov = cobertura(pares, agrupaciones, regs)
        story.append(Paragraph(
            "<b>Validación de agrupaciones (experimental)</b>", styles["IMIBody"]))
        story.append(Paragraph(
            f'Grupos confirmados por operador: {cov["grupos_validados"]}; '
            f'movimientos banco vinculados: {cov["movimientos_banco_vinculados"]}; '
            f'pendientes banco restantes: {cov["pendientes_banco_ajustados"]}; '
            f'pendientes libro restantes: {cov["pendientes_libro_ajustados"]}.',
            styles["IMISmall"]))
        story.append(Paragraph(
            "Las coincidencias exactas originales no incluyen grupos validados. "
            "Estas revisiones son declaraciones del operador y NO acreditan "
            "aprobación institucional.", styles["IMISmall"]))
        for g in agrupaciones[:20]:
            clave = clave_grupo(g)
            reg = regs.get(clave, {})
            msg = (
                f'{g["libro_id"]}: {g["cantidad_movimientos_banco"]} '
                f'movimientos, neto ARS {g["importe_banco"]}; '
                f'tipo: {g.get("tipo", "Mismo signo")}; '
                f'créditos ARS {g.get("total_creditos", "0")}; '
                f'estado: {reg.get("decision", "Pendiente")}; '
                f'revisor declarado: {reg.get("revisor_declarado", "-")}; '
                f'observaciones: {reg.get("observaciones", "")[:160]}'
            )
            story.append(Spacer(1, 4))
            story.append(Paragraph(escape(msg), styles["IMISmall"]))
        if len(agrupaciones) > 20:
            story.append(Paragraph(
                "Hay más agrupaciones: consultar detalle en Excel.",
                styles["IMISmall"]))
        story.append(Spacer(1, 12))
    if diagnostico_libro:
        dd=diagnostico_libro
        story.append(Paragraph(
            "<b>Observaciones sobre el libro banco (no corregidas)</b>",
            styles["IMIBody"]))
        story.append(Paragraph(
            f'Diferencias de saldo: {len(dd.get("diagnostico_saldos", []))}; '
            f'retenciones: {len(dd.get("retenciones_detalle", []))}; '
            f'filas de otro periodo: '
            f'{len(dd.get("asientos_intercalados_detalle", []))}. '
            "Ver detalle y fila original en el Excel. "
            "No son transferencias bancarias pendientes.",
            styles["IMISmall"]))
        story.append(Spacer(1, 12))
    if compensaciones is not None:
        validos = sum(not p["ambiguo"] for p in compensaciones)
        ambiguos = sum(p["ambiguo"] for p in compensaciones)
        story.append(Paragraph(
            "<b>Posibles compensaciones bancarias (sin verificar)</b>",
            styles["IMIBody"]))
        story.append(Paragraph(
            f"Se detectaron {validos} pares únicos sugeridos y "
            f"{ambiguos} propuestas ambiguas. "
            "No confirman devoluciones: analizar referencias, "
            "fecha, monto y respaldo del crédito.",
            styles["IMISmall"]))
        for r in compensaciones[:12]:
            texto = (f'Asiento {r["asiento_libro"]}: débito {r["debito_id"]}, '
                     f'crédito {r["credito_id"]}; ARS {r["importe"]}; '
                     f'evidencia {r["nivel"]}; ambiguo: {r["ambiguo"]}.')
            story.append(Paragraph(escape(texto), styles["IMISmall"]))
        story.append(Spacer(1, 12))
    if cotejo_nomina is not None:
        st_n = cotejo_nomina
        story.append(Paragraph(
            "<b>Cotejo documental de nómina (sin aprobación)</b>",
            styles["IMIBody"]))
        story.append(Paragraph(
            escape(
                f'Asiento {st_n.get("libro_id","")}; '
                f'filas nómina {st_n.get("cantidad_nomina",0)}; '
                f'importes coincidentes {st_n.get("coincidencias_por_importe",0)}; '
                f'OCR incompleto {st_n.get("filas_ocr_pendientes",0)}; '
                f'importes sin débito {st_n.get("faltan_en_banco",0)}; '
                f'débitos extra {st_n.get("extras_en_banco",0)}.'
            ),styles["IMISmall"]))
        story.append(Paragraph(
            "Coincidir en importes no prueba identidad de beneficiarios. "
            "Revisar expediente original y posibles créditos compensatorios.",
            styles["IMISmall"]))
        story.append(Spacer(1, 12))
    story.append(Paragraph("<b>Movimientos para revisar</b>", styles["IMIBody"]))
    sin_resolver = [x for x in efectivos if x["revision"]]
    if not sin_resolver:
        story.append(Paragraph(
            "Sin operaciones pendientes tras las revisiones registradas.",
            styles["IMISmall"]))
    for p in sin_resolver[:40]:
        r = revisiones.get(p["id"], {})
        msg = f'{p["id"]} · {p["estado"]}: {p["observacion"]} · {r.get("decision", "Pendiente")} · {r.get("comentario","")}'
        story.append(Spacer(1, 5))
        story.append(Paragraph(escape(msg), styles["IMISmall"]))
    story.append(Spacer(1, 16))
    story.append(Paragraph("El sistema no realiza pagos ni asientos. Todas las diferencias requieren validación humana; la aprobación definitiva es externa.", styles["IMIBody"]))
    doc.build(story)
    return buf.getvalue()
