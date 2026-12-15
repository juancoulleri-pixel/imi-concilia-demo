"""IMI Concilia — demo web: todos los datos de ejemplo son ficticios."""
from pathlib import Path
from io import BytesIO
import hashlib
import os
import streamlit as st
import pandas as pd

from core import (leer_pdf, leer_libro_xlsx, conciliar, comprobar_cuentas,
                  saldos_extracto, cuenta_normalizada)
from generar_demo import crear_casos, generar_expedientes_ficticios
from catalogo_bancos import catalogo_bancos, detectar_banco
from expedientes import procesar_archivos, exportar_libro_banco, EXTENSIONES
from extractos_tabulares import leer_extracto_tabular, cabecera_extracto
from reportes import exportar_pdf, exportar_xlsx, preparar_hojas
from formatos_reales import leer_extracto_pdf, leer_libro_auto, sugerir_agrupaciones
from revision_agrupaciones import (RevisionAgrupacionError, clave_grupo,
                                  cobertura, guardar_revisiones,
                                  pendientes_detallados, estados_conciliados,
                                  ESTADO_GRUPO_CONCILIADO, ESTADOS)

ROOT = Path(__file__).resolve().parent
st.set_page_config(page_title="IMI Concilia | Demo", page_icon="🏦", layout="wide")
# Habilitación explícita: SOLO para una máquina o servicio privado ya protegido.
# Esta variable no reemplaza autenticación, HTTPS ni autorización institucional.
MODO_PRIVADO = os.getenv("IMI_ENTORNO_PRIVADO", "").lower() in {"1", "true", "yes"}

st.markdown("""<style>
.block-container{max-width:1250px;padding-top:1.2rem}
h1,h2,h3{color:#075a63}
[data-testid="stSidebar"]{background:#f0f8f6}
[data-testid="stMetric"]{border:1px solid #d9eae7;border-radius:12px;
padding:12px;background:#fafdfc}
.stTabs [data-baseweb="tab"]{background:#f2f8f7;border-radius:8px 8px 0 0}
.stTabs [aria-selected="true"]{background:#def3ed!important;color:#075a63!important}
.hero{background:linear-gradient(105deg,#064456,#087674 80%);color:white;
border-radius:14px;padding:18px 25px;margin:8px 0 13px}
.hero b{color:#d5ed49;font-size:14px;letter-spacing:1px}
.hero p{font-size:18px;color:#e6f4f1;margin:7px 0}
</style>""", unsafe_allow_html=True)

st.image(str(ROOT / "assets" / "logo.svg"), width=420)
st.markdown("""<div class="hero"><b>GOBIERNO DE CORRIENTES · IMI · lab.IA</b>
<p>Conciliación bancaria asistida · Prototipo de demostración</p></div>""",
unsafe_allow_html=True)
if MODO_PRIVADO:
    st.info("MODO DE VALIDACIÓN PRIVADA · Confirmá que esta instalación está aislada, "
            "autorizada y con acceso restringido. No equivale a una habilitación para producción.")
else:
    st.warning("DEMO PÚBLICA · Solo documentación ficticia. Los formatos reales "
               "están bloqueados; no cargues expedientes ni datos institucionales.")
st.caption("Identidad visual propuesta, no oficializada · Sin conexión a bancos o SIIF · Sin aprobación automática.")

@st.cache_data(show_spinner=False)
def ejemplos():
    return crear_casos()

casos = ejemplos()
if "revisiones" not in st.session_state:
    st.session_state.revisiones = {}
if "documentos_id" not in st.session_state:
    st.session_state.documentos_id = None
if "revisiones_grupos" not in st.session_state:
    st.session_state.revisiones_grupos = {}
if "historial_grupos" not in st.session_state:
    st.session_state.historial_grupos = []
if "revision_grupos_version" not in st.session_state:
    st.session_state.revision_grupos_version = 0

with st.sidebar:
    st.markdown("### Archivos ficticios para probar")
    st.caption("Descargá los dos archivos de un mismo caso y volvé a cargarlos en Documentos.")
    for n, (label, (pdf, xlsx)) in enumerate(casos.items(), 1):
        with st.expander(label):
            st.download_button("Descargar extracto PDF", pdf,
                file_name=f"Caso{n}_Extracto_FICTICIO.pdf",
                mime="application/pdf", key=f"dp{n}", use_container_width=True)
            st.download_button("Descargar libro Excel", xlsx,
                file_name=f"Caso{n}_Libro_FICTICIO.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key=f"dx{n}", use_container_width=True)
    st.divider()
    st.info("La rama v3 incorpora OCR opcional de documentos, sujeto a configuración de Tesseract.")

tab_inicio, tab_docs, tab_concilia, tab_informe, tab_expedientes = st.tabs(
    ["01 · Resumen", "02 · Documentos", "03 · Conciliación", "04 · Informe",
     "05 · Generar libro banco"])

with tab_docs:
    st.subheader("Importar extracto bancario y libro banco")
    st.write("Los documentos deben corresponder a la misma cuenta y mes. "
             "Se aceptan los ejemplos ficticios, CSV/XLSX tabulares y el formato digital "
             "de movimientos del Banco de Corrientes. El libro institucional se interpreta "
             "por su hoja principal, con retenciones separadas.")
    bancos_ar = catalogo_bancos()
    opciones_banco = ["Detectar automáticamente"] + [
        f'{b["codigo"]} · {b["nombre"]}' for b in bancos_ar
    ]
    banco_opcion = st.selectbox(
        "Entidad bancaria del extracto (padrón BCRA · agosto 2026)",
        opciones_banco, help="El banco puede detectarse automáticamente o seleccionarse para revisión."
    )
    codigo_elegido = None if banco_opcion == "Detectar automáticamente" else banco_opcion[:3]
    a, b = st.columns(2)
    with a:
        archivo_b = st.file_uploader("Extracto bancario (PDF, CSV o Excel)", type=["pdf", "csv", "xlsx"], key="extracto")
    with b:
        archivo_l = st.file_uploader("Libro banco (Excel)", type=["xlsx"], key="libro")
    if not archivo_b or not archivo_l:
        st.info("Descargá un par ficticio desde la barra lateral y cargá ambos documentos.")

banco_detectado = {"estado": "no_identificado", "codigo": None,
                  "nombre": None, "detalle": ""}
if archivo_b:
    try:
        if archivo_b.name.lower().endswith(".pdf"):
            import pdfplumber
            with pdfplumber.open(BytesIO(archivo_b.getvalue())) as pdf:
                cabecera = (pdf.pages[0].extract_text() or "") if pdf.pages else ""
        else:
            cabecera = cabecera_extracto(archivo_b.name, archivo_b.getvalue())
        banco_detectado = detectar_banco(cabecera)
    except Exception as error_banco:
        banco_detectado["detalle"] = f"No pudo leerse la cabecera: {error_banco}"
    with tab_docs:
        if banco_detectado["estado"] == "identificado":
            st.success(f'Banco identificado: {banco_detectado["nombre"]} '
                       f'({banco_detectado["codigo"]}). '
                       f'{banco_detectado["detalle"]}')
        elif banco_detectado["estado"] == "conflicto":
            st.error(banco_detectado["detalle"])
        else:
            st.warning(banco_detectado["detalle"] + " Seleccioná el banco manualmente.")
        st.caption("La identificación del banco no garantiza compatibilidad con el formato del extracto. "
                   "Para CSV/XLSX se requieren columnas reconocibles; para PDF, un adaptador específico.")
mov_b, mov_l, meta_b, meta_l = [], [], {}, {}
pares, errores, saldos_errores = [], [], []
grupos = []
compatible, mensaje_cuenta = False, ""
if archivo_b and archivo_l:
    file_id = hashlib.sha256(archivo_b.getvalue() + b"IMI-CONCILIA" +
                              archivo_l.getvalue()).hexdigest()
    if file_id != st.session_state.documentos_id:
        st.session_state.documentos_id = file_id
        st.session_state.revisiones = {}
        st.session_state.pop("editor_revisiones", None)
        st.session_state.revisiones_grupos = {}
        st.session_state.historial_grupos = []
        st.session_state.pop("aviso_grupos_guardado", None)
        st.session_state.revision_grupos_version += 1
    if banco_detectado["estado"] == "conflicto":
        errores.append("Entidad bancaria: evidencia contradictoria en la cabecera.")
    if codigo_elegido and banco_detectado["codigo"] and codigo_elegido != banco_detectado["codigo"]:
        errores.append("El banco seleccionado no coincide con el banco detectado en el extracto.")
    try:
        if archivo_b.name.lower().endswith(".pdf"):
            mov_b, meta_b = leer_extracto_pdf(archivo_b.getvalue())
        else:
            mov_b, meta_b = leer_extracto_tabular(archivo_b.name, archivo_b.getvalue())
        periodos_banco = {(m.fecha.year, m.fecha.month) for m in mov_b}
        periodo_detectado = next(iter(periodos_banco)) if len(periodos_banco) == 1 else None
        mov_l, meta_l = leer_libro_auto(
            archivo_l.getvalue(), periodo=periodo_detectado)
        if not MODO_PRIVADO and (
                meta_b.get("formato") == "Extracto digital de movimientos bancarios"
                or meta_l.get("formato") == "Libro Banco institucional IMI"):
            errores.append("BLOQUEADO: los formatos institucionales solo se procesan "
                           "en instalaciones privadas autorizadas. No utilizar la demo pública.")
        compatible, mensaje_cuenta = comprobar_cuentas(meta_b, meta_l)
        if not compatible:
            errores.append(mensaje_cuenta)
        elif not mov_b or not mov_l:
            errores.append("Los documentos deben incluir movimientos para comparar.")
        elif not meta_l.get("saldo_coherente", True) and (
                meta_l.get("formato") != "Libro Banco institucional IMI"):
            errores.append("El saldo final del libro no coincide con su suma de movimientos.")
        else:
            periodos_b = {(m.fecha.year, m.fecha.month) for m in mov_b}
            periodos_l = {(m.fecha.year, m.fecha.month) for m in mov_l}
            if len(periodos_b) != 1 or len(periodos_l) != 1 or periodos_b != periodos_l:
                errores.append("Los documentos no corresponden al mismo mes y año.")
            else:
                pares = conciliar(mov_b, mov_l)
                _, _, saldos_errores = saldos_extracto(mov_b)
    except Exception as e:
        errores.append(str(e))

with tab_docs:
    for aviso in meta_b.get("advertencias", []) + meta_l.get("advertencias", []):
        st.warning(aviso)
    if meta_l.get("formato") == "Libro Banco institucional IMI":
        st.caption(f"Retenciones en el mes: {meta_l.get('retenciones_cantidad', 0)}. "
                   "No se interpretan como transferencias bancarias.")
        if not meta_l.get("saldo_coherente", True):
            st.error("El libro contiene inconsistencias en la cadena de saldos. "
                     "Las coincidencias que se muestren son exploratorias: "
                     "NO constituyen conciliación contable aprobada.")
    for e in errores:
        st.error(e)
    if mov_b and mov_l:
        c1, c2, c3 = st.columns(3)
        c1.metric("Movimientos extracto", len(mov_b))
        c2.metric("Movimientos libro", len(mov_l))
        c3.metric("Cuentas compatibles", "Sí" if compatible else "No")
        if not errores:
            st.success(mensaje_cuenta)

with tab_concilia:
    st.subheader("Resultados de conciliación")
    if not archivo_b or not archivo_l:
        st.info("Primero cargá los dos archivos en la pestaña Documentos.")
    elif errores:
        st.error("No se puede conciliar. Revisá los documentos y los avisos de Documentos.")
    elif pares:
        grupos = sugerir_agrupaciones(pares)
        cobertura_actual = cobertura(
            pares, grupos, st.session_state.revisiones_grupos)
        pares_actualizados = estados_conciliados(
            pares, grupos, st.session_state.revisiones_grupos)
        estados = {x: sum(p["estado"] == x for p in pares_actualizados) for x in
                   ("Conciliado exacto", "Revisar fecha", "Revisar importe",
                    "Pendiente banco", "Pendiente libro")}
        st.caption("ESTADO ACTUALIZADO: incluye agrupaciones confirmadas "
                   "por el operador. No equivale a aprobación institucional.")
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Exactos individuales", estados["Conciliado exacto"])
        c2.metric("Banco conciliado por grupos",
                  cobertura_actual["movimientos_banco_vinculados"])
        c3.metric("Solo en extracto", estados["Pendiente banco"])
        c4.metric("Solo en libro", estados["Pendiente libro"])
        if (estados["Pendiente banco"] == 0
                and estados["Pendiente libro"] == 0
                and not (estados["Revisar fecha"] + estados["Revisar importe"])):
            st.success("Todos los movimientos y asientos están vinculados "
                       "en esta conciliación experimental.")
        with st.expander("Ver diagnóstico original antes de revisar los grupos"):
            st.caption("Estos valores históricos se conservan para auditoría. "
                       "No representan las operaciones que siguen pendientes.")
            st.write({
                "Pendientes originales de extracto": sum(
                    p["estado"] == "Pendiente banco" for p in pares),
                "Pendientes originales de libro": sum(
                    p["estado"] == "Pendiente libro" for p in pares),
            })
        if saldos_errores:
            st.error("Revisar cadena de saldos: " + ", ".join(saldos_errores))
        else:
            st.success("Cadena de saldos del extracto consistente.")
        todos = []
        for p in pares_actualizados:
            b, l = p["banco"], p["libro"]
            todos.append({
                "ID": p["id"], "Resultado actual": p["estado"],
                "Grupo": p["grupo_conciliacion"],
                "Asiento vinculado": p["asiento_vinculado"],
                "Banco: fecha": b.fecha.strftime("%d/%m/%Y") if b else "",
                "Banco: importe": float(b.importe) if b else None,
                "Libro: fecha": l.fecha.strftime("%d/%m/%Y") if l else "",
                "Libro: importe": float(l.importe) if l else None,
                "Diferencia": float(p["diferencia"]) if p["diferencia"] is not None else None,
                "Acción": p["observacion"],
            })
        filtro = st.selectbox("Filtrar", [
            "Todos", "Solo exactos individuales", "Conciliados por agrupación",
            "Solo diferencias y pendientes"
        ])
        mostrar = [x for x in todos if
                   filtro == "Todos" or
                   (filtro == "Solo exactos individuales" and
                    x["Resultado actual"] == "Conciliado exacto") or
                   (filtro == "Conciliados por agrupación" and
                    x["Resultado actual"] == ESTADO_GRUPO_CONCILIADO) or
                   (filtro == "Solo diferencias y pendientes" and
                    x["Resultado actual"] not in (
                        "Conciliado exacto", ESTADO_GRUPO_CONCILIADO))]
        if mostrar:
            st.dataframe(pd.DataFrame(mostrar), hide_index=True,
                         use_container_width=True)
        else:
            st.success("No hay operaciones para el filtro seleccionado.")
        if grupos:
            st.markdown("#### Revisión de conciliaciones agrupadas")
            st.warning("Las agrupaciones son propuestas. La revisión puede "
                       "respaldarse con el expediente administrativo, la "
                       "resolución y la nómina autorizada, cotejados con el "
                       "extracto y el libro banco. No se exigen comprobantes "
                       "individuales de transferencia si el circuito no "
                       "los genera. La validación es experimental y no "
                       "constituye aprobación contable.")
            datos_grupos = []
            for g in grupos:
                clave = clave_grupo(g)
                revision = st.session_state.revisiones_grupos.get(clave, {})
                datos_grupos.append({
                    "ID": clave,
                    "Asiento libro": g["libro_id"],
                    "Fecha banco": g["fecha_banco"],
                    "Fecha libro": g["fecha_libro"],
                    "Movimientos banco": g["cantidad_movimientos_banco"],
                    "Tipo de grupo": g.get("tipo", "Mismo signo"),
                    "Débitos": g.get("cantidad_debitos", 0),
                    "Créditos": g.get("cantidad_creditos", 0),
                    "Total débitos": g.get("total_debitos", ""),
                    "Total créditos": g.get("total_creditos", ""),
                    "Monto neto banco": g["importe_banco"],
                    "Monto asiento libro": g["importe_libro"],
                    "Conflicto": "Sí" if g["conflicto"] else "No",
                    "Estado": revision.get("decision", "Pendiente"),
                    "Observaciones": revision.get("observaciones", ""),
                })
            st.caption("Para validar un lote, cotejá el expediente y su nómina "
                       "de beneficiarios e importes con el extracto bancario, "
                       "incluidas posibles devoluciones. El importe neto "
                       "por sí solo no acredita el destino individual.")
            # Datos de la propuesta de solo lectura. La revisión se registra
            # con un formulario por grupo, sin edición de celdas.
            st.dataframe(pd.DataFrame(datos_grupos), hide_index=True,
                         use_container_width=True)
            mensaje_revision = st.session_state.pop("aviso_grupos_guardado", None)
            if mensaje_revision:
                st.success(mensaje_revision)
            for g in grupos:
                clave = clave_grupo(g)
                reg_actual = st.session_state.revisiones_grupos.get(clave, {})
                decision_actual = reg_actual.get("decision", "Pendiente")
                with st.expander(
                    f'{g["libro_id"]} · {g["cantidad_movimientos_banco"]} '
                    f'movimientos · {g["importe_banco"]} ARS · '
                    f'Estado: {decision_actual}',
                    expanded=len(grupos) == 1):
                    st.markdown("**1. Cotejá los movimientos con el expediente y la nómina**")
                    banco_ids = set(g["ids_movimientos_banco"])
                    detalle = [{
                        "ID banco": p["banco"].id,
                        "Fecha": p["banco"].fecha.strftime("%d/%m/%Y"),
                        "Importe": float(p["banco"].importe),
                        "Concepto": p["banco"].concepto,
                        "Referencia": p["banco"].referencia,
                    } for p in pares if p["banco"] is not None
                    and p["banco"].id in banco_ids]
                    st.dataframe(pd.DataFrame(detalle), hide_index=True,
                                 use_container_width=True, height=300)
                    if g.get("tipo") == "Neto con créditos compensatorios":
                        st.warning(
                            f'PROPUESTA NETA: {g["cantidad_debitos"]} débitos '
                            f'({g["total_debitos"]} ARS) más '
                            f'{g["cantidad_creditos"]} crédito(s) '
                            f'({g["total_creditos"]} ARS). '
                            "El crédito no es automáticamente una devolución: "
                            "cotejá el ajuste con el expediente y el "
                            "extracto antes de validar.")
                    st.caption("Compará cantidad de beneficiarios, distribución "
                               "de importes y total autorizado; revisá "
                               "separadamente cualquier crédito compensatorio.")
                    if g["conflicto"]:
                        st.error("Propuesta superpuesta: no se puede validar "
                                 "hasta resolver el conflicto.")
                    st.markdown("**2. Registrá tu decisión**")
                    with st.form(
                        f"form_rev_{clave}_{st.session_state.revision_grupos_version}"
                    ):
                        opcion = st.selectbox(
                            "Decisión del grupo", list(ESTADOS),
                            index=list(ESTADOS).index(decision_actual),
                            help="Para validar debés elegir explícitamente "
                                 "'Validada por operador'. Guardar no valida "
                                 "un estado que siga Pendiente.")
                        revisor = st.text_input(
                            "Nombre del revisor (declarado, no autenticado)",
                            value=reg_actual.get("revisor_declarado", ""),
                            max_chars=100)
                        observacion = st.text_area(
                            "Expediente / acto administrativo y observaciones del cotejo",
                            value=reg_actual.get("observaciones", ""),
                            max_chars=500)
                        evidencia = st.checkbox(
                            "Confirmo que cotejé expediente, nómina de beneficiarios, "
                            "extracto y libro banco, y revisé los créditos "
                            "o ajustes existentes.",
                            value=False)
                        enviar = st.form_submit_button(
                            "Guardar decisión del grupo", type="primary")
                    if enviar:
                        cuenta_verificada = bool(
                            meta_b.get("cuenta") and meta_l.get("cuenta")
                            and cuenta_normalizada(meta_b.get("cuenta")) ==
                                cuenta_normalizada(meta_l.get("cuenta"))
                        )
                        puede_confirmar = bool(
                            compatible and not errores and not saldos_errores
                            and meta_l.get("saldo_coherente", True)
                            and not meta_l.get("asientos_fuera_periodo_intercalados")
                            and cuenta_verificada
                        )
                        try:
                            nuevas, eventos = guardar_revisiones(
                                grupos, pares, st.session_state.revisiones_grupos,
                                [{"clave": clave, "decision": opcion,
                                  "observaciones": observacion}],
                                revisor=revisor,
                                documento_id=st.session_state.documentos_id,
                                evidencia_verificada=evidencia,
                                puede_confirmar=puede_confirmar)
                            st.session_state.revisiones_grupos = nuevas
                            st.session_state.historial_grupos.extend(eventos)
                            if eventos:
                                st.session_state.aviso_grupos_guardado = (
                                    f"Decisión registrada para {g['libro_id']}: "
                                    f"{opcion}. Los indicadores de cobertura "
                                    "se actualizaron. No equivale a aprobación.")
                            else:
                                st.session_state.aviso_grupos_guardado = (
                                    f"No hubo cambios: {g['libro_id']} continúa "
                                    f"en estado {decision_actual}. Elegí una "
                                    "decisión distinta y volvé a guardar.")
                            st.session_state.revision_grupos_version += 1
                            st.session_state.pop("editor_revisiones", None)
                            st.rerun()
                        except RevisionAgrupacionError as error_grupo:
                            st.error(f"No se guardó la decisión: {error_grupo}")
        ajuste = cobertura(pares, grupos, st.session_state.revisiones_grupos)
        if grupos:
            st.markdown("#### Cobertura tras validaciones humanas")
            cc1, cc2, cc3, cc4 = st.columns(4)
            cc1.metric("Grupos validados", ajuste["grupos_validados"])
            cc2.metric("Movimientos banco vinculados",
                       ajuste["movimientos_banco_vinculados"])
            cc3.metric("Pendientes banco por revisar",
                       ajuste["pendientes_banco_ajustados"])
            cc4.metric("Pendientes libro por revisar",
                       ajuste["pendientes_libro_ajustados"])
            st.caption("Las coincidencias exactas y los pendientes originales "
                       "permanecen sin modificar. Estos indicadores adicionales "
                       "reflejan exclusivamente revisiones humanas en esta sesión.")
        # Resultados después de aplicar SOLO los grupos validados
        # explícitamente por el operador. Se exportan localmente.
        restantes = pendientes_detallados(
            pares, grupos, st.session_state.revisiones_grupos)
        st.markdown("#### Qué movimientos siguen pendientes")
        st.caption("Estos son los movimientos que no tienen correspondencia "
                   "después de las agrupaciones validadas. El listado original "
                   "del motor de reglas no se altera.")
        st.markdown(
            f'**Solo en extracto bancario: {len(restantes["banco"])}**'
        )
        if restantes["banco"]:
            st.dataframe(pd.DataFrame(restantes["banco"]),
                         hide_index=True, use_container_width=True, height=340)
        else:
            st.success("No hay movimientos del extracto sin vincular.")
        st.markdown(
            f'**Solo en libro banco: {len(restantes["libro"])}**'
        )
        if restantes["libro"]:
            st.dataframe(pd.DataFrame(restantes["libro"]),
                         hide_index=True, use_container_width=True, height=180)
        else:
            st.success("No hay asientos del libro sin vincular.")
        resumen_pendientes = [
            ["IMI CONCILIA - PENDIENTES / BORRADOR", ""],
            ["Período", mov_b[0].fecha.strftime("%m/%Y")],
            ["Movimientos solo en extracto", len(restantes["banco"])],
            ["Asientos solo en libro", len(restantes["libro"])],
            ["Grupos validados experimentalmente", ajuste["grupos_validados"]],
            ["IMPORTANTE", "Revisión experimental; no es aprobación contable"],
        ]
        campos_pendientes = [
            "ID", "Fecha", "Importe (ARS)", "Descripción",
            "Referencia", "Situación"
        ]
        xlsx_pendientes = exportar_xlsx({
            "Resumen": resumen_pendientes,
            "Solo_extracto": [campos_pendientes] + [
                [fila[c] for c in campos_pendientes]
                for fila in restantes["banco"]
            ],
            "Solo_libro": [campos_pendientes] + [
                [fila[c] for c in campos_pendientes]
                for fila in restantes["libro"]
            ],
        })
        st.download_button(
            "Descargar pendientes restantes (Excel)",
            data=xlsx_pendientes,
            file_name="IMI_Concilia_Pendientes_Revision.xlsx",
            mime="application/vnd.openxmlformats-officedocument."
                 "spreadsheetml.sheet",
            use_container_width=True)
        usados_b = ajuste["ids_banco_vinculados"]
        usados_l = ajuste["ids_libro_vinculados"]
        revisar = [p for p in pares if p["revision"] and not (
            (p["banco"] and p["banco"].id in usados_b)
            or (p["libro"] and p["libro"].id in usados_l)
        )]
        st.markdown("#### Revisión operativa")
        if revisar:
            registros = []
            for p in revisar:
                r = st.session_state.revisiones.get(p["id"], {})
                registros.append({"ID":p["id"], "Estado":p["estado"],
                                  "Revisión":r.get("decision","Pendiente"),
                                  "Observaciones":r.get("comentario","")})
            editado = st.data_editor(pd.DataFrame(registros),
                hide_index=True, use_container_width=True, key="editor_revisiones",
                disabled=["ID","Estado"],
                column_config={
                    "Revisión": st.column_config.SelectboxColumn(
                        "Revisión", options=["Pendiente","Confirmado","Rechazado"],required=True),
                    "Observaciones": st.column_config.TextColumn("Observaciones",max_chars=250)
                })
            for _, r in editado.iterrows():
                st.session_state.revisiones[str(r["ID"])] = {
                    "decision": str(r["Revisión"]),
                    "comentario": "" if pd.isna(r["Observaciones"]) else str(r["Observaciones"])
                }
            faltan = sum(st.session_state.revisiones.get(p["id"],{}).get("decision","Pendiente")=="Pendiente" for p in revisar)
            if faltan:
                st.warning(f"{faltan} resultados aún requieren revisión.")
        else:
            st.success("No existen diferencias pendientes en este caso.")

with tab_informe:
    st.subheader("Informes preliminares")
    if meta_l.get("formato") == "Libro Banco institucional IMI" and (
            not meta_l.get("saldo_coherente", True) or
            meta_l.get("asientos_fuera_periodo_intercalados")):
        st.error("IMPORTANTE: existen advertencias de saldos o fechas en el libro "
                 "institucional. Todo reporte es diagnóstico, no certificado.")
    if not pares:
        st.info("Para generar informes, cargá primero un par de documentos compatible.")
    else:
        cuenta = str(meta_b.get("cuenta") or "")
        periodo = mov_b[0].fecha.strftime("%m/%Y")
        banco_informe = (banco_detectado.get("nombre") or
                         next((b["nombre"] for b in bancos_ar if b["codigo"] == codigo_elegido),
                              "Entidad sin verificar"))
        meta = {"banco":banco_informe, "periodo":periodo,
                "cuenta_oculta":"****"+cuenta[-4:] if cuenta else "No verificada",
                "extracto":archivo_b.name, "libro":archivo_l.name}
        xlsx = exportar_xlsx(preparar_hojas(
            pares, st.session_state.revisiones, meta,
            agrupaciones=grupos,
            revisiones_agrupadas=st.session_state.revisiones_grupos,
            historial_agrupaciones=st.session_state.historial_grupos))
        pdf = exportar_pdf(
            pares, st.session_state.revisiones, meta,
            agrupaciones=grupos,
            revisiones_agrupadas=st.session_state.revisiones_grupos)
        c1,c2 = st.columns(2)
        with c1:
            st.download_button("Descargar conciliación Excel", xlsx,
                file_name="IMI_Concilia_Borrador.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True, type="primary")
        with c2:
            st.download_button("Descargar informe PDF", pdf,
                file_name="IMI_Concilia_Informe_Borrador.pdf",
                mime="application/pdf", use_container_width=True)
        st.caption("Documentos de trabajo sin aprobación ni firma institucional.")

with tab_inicio:
    c1, c2 = st.columns([1.45,1])
    with c1:
        st.subheader("¿Qué es IMI Concilia?")
        st.write("Una herramienta para comparar movimientos del extracto bancario "
                 "con registros del libro banco, detectar diferencias y documentar "
                 "la revisión humana.")
        st.markdown("""**Flujo de la demo**
1. Descargar un extracto PDF y un libro Excel ficticios.
2. Cargar ambos documentos.
3. Ver resultados exactos, diferencias y pendientes.
4. Revisar los movimientos observados.
5. Exportar borradores en PDF y Excel.""")
    with c2:
        st.markdown("**Casos de prueba**")
        st.success("Caso 1 · 6 conciliaciones exactas")
        st.info("Caso 2 · Fecha, importe y pendientes")
        st.info("Caso 3 · Diferencias y pendientes")
        st.error("Caso 4 · Bloqueo por cuentas incompatibles")
    st.markdown("**Próximas etapas:** OCR opcional, más formatos bancarios, "
                "autenticación institucional y homologación para uso productivo.")


with tab_expedientes:
    st.subheader("Borrador del libro banco a partir de comprobantes")
    st.write("Cargá documentos que acrediten pagos o ingresos efectivamente realizados. "
             "El sistema extrae candidatos, conserva el documento de origen y exige "
             "confirmación humana antes de generar el Excel.")
    if MODO_PRIVADO:
        st.warning("Extracción documental experimental: validación únicamente en "
                   "entorno autorizado. No incorporará órdenes pendientes ni facturas "
                   "como transferencias ejecutadas.")
    else:
        st.error("Esta función es experimental. En el sitio público cargá SOLO "
                 "documentos ficticios: NO subas expedientes ni comprobantes reales.")
    st.caption("No se registran pagos en SIIF ni se alteran datos bancarios. "
               "Las facturas y órdenes de pago no acreditan una transferencia ejecutada.")
    demo_exp = generar_expedientes_ficticios()
    with st.expander("Descargar 3 documentos de prueba ficticios", expanded=True):
        for name, contenido in demo_exp.items():
            mime = ("application/pdf" if name.endswith(".pdf") else
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                    if name.endswith(".docx") else "text/plain")
            st.download_button(f"Descargar {name}", contenido,
                               file_name=name, mime=mime, key="demo_exp_" + name)
    confirmar = st.checkbox("Confirmo que voy a cargar solamente archivos ficticios",
                            key="confirma_ficticios")
    if confirmar:
        docs_exp = st.file_uploader(
            "Subir comprobantes o expedientes (varios archivos)",
            type=sorted(e.lstrip(".") for e in EXTENSIONES),
            accept_multiple_files=True, key="expedientes_archivos")
        col_o, col_t = st.columns([1, 2])
        with col_o:
            usar_ocr = st.checkbox("Usar OCR para escaneos e imágenes", value=False,
                                  key="expedientes_ocr")
        with col_t:
            st.caption("Para OCR se necesita Tesseract con el idioma español. "
                       "Los PDF digitales y archivos Word no necesitan OCR.")
        cuenta_expediente = st.text_input(
            "Cuenta bancaria para el libro banco",
            value="09900013142201607", key="cuenta_borrador",
            help="Cuenta ficticia de la demostración; verificar cuenta antes del uso real.")
        col_mes, col_anio, col_saldo = st.columns(3)
        with col_mes:
            mes_expediente = st.number_input("Mes", min_value=1, max_value=12,
                                             value=5, step=1, key="mes_borrador")
        with col_anio:
            anio_expediente = st.number_input("Año", min_value=2020, max_value=2100,
                                              value=2026, step=1, key="anio_borrador")
        with col_saldo:
            saldo_expediente = st.text_input(
                "Saldo inicial (ARS)", value="1.200.000,00", key="saldo_borrador")
        if docs_exp:
            huella = hashlib.sha256(
                b"".join(d.getvalue() + b"\0" for d in docs_exp) +
                str(usar_ocr).encode("ascii")
            ).hexdigest()[:16]
            with st.spinner("Leyendo documentos y buscando evidencia de pago..."):
                try:
                    candidatos, avisos = procesar_archivos(
                        [(d.name, d.getvalue()) for d in docs_exp], usar_ocr=usar_ocr)
                except ValueError as error_lote:
                    candidatos, avisos = [], [str(error_lote)]
            for aviso in avisos:
                st.warning(aviso)
            if candidatos:
                n_confirmados = sum(c["estado"] == "Respaldo de pago" for c in candidatos)
                st.info(f"Se localizaron {len(candidatos)} registros candidatos. "
                        f"{n_confirmados} tienen evidencia textual preliminar de ejecución. "
                        "Ninguno está validado automáticamente.")
                columnas = ["archivo", "pagina", "estado", "fecha", "importe",
                            "referencia", "concepto", "expediente", "cuenta",
                            "duplicado", "validar", "metodo", "hash", "evidencia"]
                df = pd.DataFrame(candidatos)[columnas]
                editados = st.data_editor(
                    df, use_container_width=True, hide_index=True,
                    key="edicion_exp_" + huella, num_rows="fixed",
                    disabled=["archivo", "pagina", "estado", "duplicado", "metodo",
                              "hash", "evidencia"],
                    column_config={
                        "validar": st.column_config.CheckboxColumn(
                            "Validar", help="Solo para respaldos de pago; revisar evidencia."),
                        "importe": st.column_config.TextColumn(
                            "Importe con signo", help="Negativo: egreso; positivo: ingreso."),
                        "evidencia": st.column_config.TextColumn("Texto de respaldo"),
                        "duplicado": st.column_config.CheckboxColumn("Posible duplicado"),
                    })
                st.caption("El importe negativo representa un egreso. "
                           "El operador puede corregir fecha, monto, referencia y concepto. "
                           "Las operaciones no ejecutadas y los duplicados no son exportables.")
                elegidos = [c for c in editados.to_dict("records") if c.get("validar", False)]
                st.metric("Registros seleccionados para el borrador", len(elegidos))
                if elegidos:
                    try:
                        archivo_generado = exportar_libro_banco(
                            elegidos, cuenta_expediente, saldo_expediente,
                            mes_expediente, anio_expediente)
                        st.success("Borrador generado. Incluye hoja de trazabilidad "
                                   "y puede volver a cargarse en Documentos.")
                        st.download_button(
                            "Descargar libro banco preliminar (Excel)",
                            archivo_generado, file_name="IMI_Concilia_Libro_Banco_Borrador.xlsx",
                            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            type="primary", key="descarga_borrador_expedientes")
                    except (ValueError, TypeError) as error:
                        st.error(f"No se puede generar el libro: {error}")
                else:
                    st.info("Validá al menos una operación respaldada para habilitar la descarga.")
            else:
                st.info("No se identificaron operaciones ejecutadas. "
                        "Revisá los documentos o probá activar OCR.")
