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
from jev_client import JevError, evaluar_pendientes

ROOT = Path(__file__).resolve().parent
st.set_page_config(page_title="IMI Concilia | Demo", page_icon="🏦", layout="wide")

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
st.warning("DEMO PÚBLICA · Utilizá únicamente los documentos ficticios incluidos. "
           "No cargues datos bancarios reales, personales ni reservados.")
st.caption("Identidad visual propuesta, no oficializada · Sin conexión a bancos o SIIF · Sin aprobación automática.")

@st.cache_data(show_spinner=False)
def ejemplos():
    return crear_casos()

casos = ejemplos()
if "revisiones" not in st.session_state:
    st.session_state.revisiones = {}
if "documentos_id" not in st.session_state:
    st.session_state.documentos_id = None
if "jev_resultados" not in st.session_state:
    st.session_state.jev_resultados = None


def obtener_config_jev():
    """JEV inactivo por defecto; credenciales siempre del servidor."""
    try:
        valores = st.secrets
        url = str(valores.get("JEV_BASE_URL", "") or "")
        token = str(valores.get("JEV_AUTH_TOKEN", "") or "")
        activo = valores.get("JEV_ENABLED", False)
    except Exception:
        url, token, activo = "", "", False
    url = url or os.getenv("JEV_BASE_URL", "")
    token = token or os.getenv("JEV_AUTH_TOKEN", "")
    activo = str(activo).lower() in {"1", "true", "yes"} or (
        os.getenv("JEV_ENABLED", "").strip().lower() in {"1", "true", "yes"}
    )
    return url, token, activo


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
    st.write("Los documentos deben representar la misma cuenta. Se aceptan PDF del formato de "
             "ejemplo y CSV/XLSX con encabezados reconocibles; otros PDF requieren adaptadores específicos.")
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
compatible, mensaje_cuenta = False, ""
if archivo_b and archivo_l:
    file_id = hashlib.sha256(archivo_b.getvalue() + b"IMI-CONCILIA" +
                              archivo_l.getvalue()).hexdigest()
    if file_id != st.session_state.documentos_id:
        st.session_state.documentos_id = file_id
        st.session_state.revisiones = {}
        st.session_state.pop("editor_revisiones", None)
        st.session_state.jev_resultados = None
        st.session_state.pop("editor_jev", None)
    if banco_detectado["estado"] == "conflicto":
        errores.append("Entidad bancaria: evidencia contradictoria en la cabecera.")
    if codigo_elegido and banco_detectado["codigo"] and codigo_elegido != banco_detectado["codigo"]:
        errores.append("El banco seleccionado no coincide con el banco detectado en el extracto.")
    try:
        if archivo_b.name.lower().endswith(".pdf"):
            mov_b, meta_b = leer_pdf(archivo_b.getvalue())
        else:
            mov_b, meta_b = leer_extracto_tabular(archivo_b.name, archivo_b.getvalue())
        mov_l, meta_l = leer_libro_xlsx(archivo_l.getvalue())
        compatible, mensaje_cuenta = comprobar_cuentas(meta_b, meta_l)
        if not compatible:
            errores.append(mensaje_cuenta)
        elif not mov_b or not mov_l:
            errores.append("Los documentos deben incluir movimientos para comparar.")
        elif not meta_l.get("saldo_coherente", True):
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
        estados = {x: sum(p["estado"] == x for p in pares) for x in
                   ("Conciliado exacto", "Revisar fecha", "Revisar importe",
                    "Pendiente banco", "Pendiente libro")}
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Exactos", estados["Conciliado exacto"])
        c2.metric("Sugerencias", estados["Revisar fecha"]+estados["Revisar importe"])
        c3.metric("Pendientes banco", estados["Pendiente banco"])
        c4.metric("Pendientes libro", estados["Pendiente libro"])
        if saldos_errores:
            st.error("Revisar cadena de saldos: " + ", ".join(saldos_errores))
        else:
            st.success("Cadena de saldos del extracto consistente.")
        todos = []
        for p in pares:
            b, l = p["banco"], p["libro"]
            todos.append({
                "ID": p["id"], "Resultado": p["estado"],
                "Banco: fecha": b.fecha.strftime("%d/%m/%Y") if b else "",
                "Banco: importe": float(b.importe) if b else None,
                "Libro: fecha": l.fecha.strftime("%d/%m/%Y") if l else "",
                "Libro: importe": float(l.importe) if l else None,
                "Diferencia": float(p["diferencia"]) if p["diferencia"] is not None else None,
                "Acción": p["observacion"],
            })
        filtro = st.selectbox("Filtrar", ["Todos", "Sólo exactos", "Sólo diferencias y pendientes"])
        mostrar = [x for x in todos if filtro == "Todos" or
                   (filtro == "Sólo exactos" and x["Resultado"] == "Conciliado exacto") or
                   (filtro == "Sólo diferencias y pendientes" and x["Resultado"] != "Conciliado exacto")]
        st.dataframe(pd.DataFrame(mostrar), hide_index=True, use_container_width=True)
        revisar = [p for p in pares if p["revision"]]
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

    if pares and not errores:
        st.divider()
        st.markdown("#### Análisis experimental con JEV")
        st.caption("JEV propone posibles correspondencias SOLO para movimientos "
                   "que siguen pendientes después del motor de reglas. "
                   "No aprueba, modifica ni contabiliza operaciones.")
        n_banco = sum(p["estado"] == "Pendiente banco" for p in pares)
        n_libro = sum(p["estado"] == "Pendiente libro" for p in pares)
        if not n_banco or not n_libro:
            st.info("No hay operaciones pendientes de ambos lados que JEV deba comparar.")
        else:
            url_jev, token_jev, jev_activo = obtener_config_jev()
            if not jev_activo:
                st.info("La integración JEV está desactivada. Para utilizarla, configurar "
                        "JEV_ENABLED, JEV_BASE_URL y JEV_AUTH_TOKEN en los secretos del "
                        "servidor. El modo predeterminado es sin conexión.")
            elif not url_jev or not token_jev:
                st.error("JEV está activado, pero faltan URL o credenciales del servidor.")
            else:
                st.warning("Consultá JEV solo con información ficticia en esta demo. "
                           "Se transmitirán fecha, importe, concepto y referencia de "
                           "los movimientos candidatos. No se envían los archivos originales.")
                if st.button("Consultar JEV sobre movimientos pendientes",
                             type="secondary", key="consultar_jev"):
                    try:
                        with st.spinner("Consultando el motor de decisiones JEV..."):
                            resultado_jev = evaluar_pendientes(
                                pares, base_url=url_jev, token=token_jev,
                                max_consultas=6)
                        st.session_state.jev_resultados = {
                            "archivos": st.session_state.documentos_id,
                            "datos": resultado_jev,
                        }
                    except JevError as error_jev:
                        st.session_state.jev_resultados = None
                        st.error(f"No se pudieron obtener sugerencias de JEV: {error_jev}")
                guardados = st.session_state.jev_resultados
                if guardados and guardados.get("archivos") == st.session_state.documentos_id:
                    resultados_jev = guardados["datos"]
                    if resultados_jev:
                        filas_jev = []
                        for r in resultados_jev:
                            filas_jev.append({
                                "Banco": r["banco_id"],
                                "Libro sugerido": r["libro_id"] or "NINGUNO",
                                "Probabilidad JEV": (
                                    f'{r["probabilidad_reportada"]:.1%}'
                                    if r["probabilidad_reportada"] is not None else "No informada"
                                ),
                                "Conflicto": "Sí" if r["conflicto"] else "No",
                                "Validación humana": "Pendiente",
                                "Observaciones": "",
                            })
                        st.markdown("**Sugerencias de JEV para revisar**")
                        st.caption("La probabilidad es la reportada por JEV; "
                                   "NO ha sido calibrada como certeza contable.")
                        st.data_editor(
                            pd.DataFrame(filas_jev), hide_index=True,
                            use_container_width=True, key="editor_jev",
                            disabled=["Banco", "Libro sugerido", "Probabilidad JEV",
                                      "Conflicto"],
                            column_config={
                                "Validación humana": st.column_config.SelectboxColumn(
                                    "Validación humana",
                                    options=["Pendiente", "Confirmada", "Rechazada"],
                                    required=True
                                ),
                                "Observaciones": st.column_config.TextColumn(
                                    "Observaciones", max_chars=250
                                ),
                            },
                        )
                        st.caption("Las validaciones JEV no alteran los resultados de "
                                   "conciliación ni sus informes; son observaciones "
                                   "experimentales de esta sesión.")
                    else:
                        st.info("Las reglas de preselección no encontraron "
                                "candidatos para consultar a JEV.")

with tab_informe:
    st.subheader("Informes preliminares")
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
        xlsx = exportar_xlsx(preparar_hojas(pares, st.session_state.revisiones, meta))
        pdf = exportar_pdf(pares, st.session_state.revisiones, meta)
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
        st.warning("Caso 5 · Movimiento ambiguo para evaluación con JEV")
    st.markdown("**Próximas etapas:** OCR opcional, más formatos bancarios, "
                "autenticación institucional y homologación para uso productivo.")


with tab_expedientes:
    st.subheader("Borrador del libro banco a partir de comprobantes")
    st.write("Cargá documentos que acrediten pagos o ingresos efectivamente realizados. "
             "El sistema extrae candidatos, conserva el documento de origen y exige "
             "confirmación humana antes de generar el Excel.")
    st.error("Esta función es experimental. En el sitio público cargá SOLO documentos "
             "ficticios: NO subas expedientes, cuentas ni comprobantes institucionales reales.")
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
