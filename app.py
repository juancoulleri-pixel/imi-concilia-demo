"""IMI Concilia — demo web: todos los datos de ejemplo son ficticios."""
from pathlib import Path
from datetime import date
from io import BytesIO
from datetime import date
import hashlib
import os
import streamlit as st
import pandas as pd

from core import (leer_pdf, leer_libro_xlsx, conciliar, comprobar_cuentas,
                  saldos_extracto, cuenta_normalizada)
from generar_demo import crear_casos, generar_expedientes_ficticios
from catalogo_bancos import catalogo_bancos
from identificacion_bancos import (identificar_banco, leer_registro,
                                   registrar_cuenta, enmascarar_cuenta,
                                   detectar_marca_visual_pdf, IdentificacionError)
from compensaciones import compensaciones_de_grupos
from expedientes import procesar_archivos, exportar_libro_banco, EXTENSIONES
from extractos_tabulares import leer_extracto_tabular, cabecera_extracto
from reportes import exportar_pdf, exportar_xlsx, preparar_hojas
from formatos_reales import leer_extracto_pdf, leer_libro_auto, sugerir_agrupaciones
from nominas import (NominaError, extraer_nomina, buscar_paginas_candidatas,
                     comparar_grupo, leer_monto_manual,
                     validar_total_autorizado,
                     preparar_hojas_cotejo, exportar_pdf_cotejo)
from controles_parciales import evaluar_operacion, estado_cierre_mensual
from altas_libro import (
    AltaLibroError, pendientes_del_banco, sugerir_beneficiario,
    asientos_similares, validar_propuesta, registrar_propuesta,
    preparar_hojas_propuestas, construir_libro_ensayo,
    marcar_altas_no_aprobadas, ESTADO_ALTA_PENDIENTE)
from revision_agrupaciones import (RevisionAgrupacionError, clave_grupo,
                                  cobertura, guardar_revisiones,
                                  estados_conciliados,
                                  ESTADO_GRUPO_CONCILIADO, ESTADOS)
from revision_pendientes import (
    RevisionComplementariaError, clave_caso, proponer_casos, guardar_casos,
    estado_complementario, pendientes_efectivos,
    ESTADO_LOTE, ESTADO_FECHA, ESTADOS as ESTADOS_CASOS)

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
if "revisiones_casos" not in st.session_state:
    st.session_state.revisiones_casos = {}
if "historial_casos" not in st.session_state:
    st.session_state.historial_casos = []
if "revision_casos_version" not in st.session_state:
    st.session_state.revision_casos_version = 0
if "altas_propuestas" not in st.session_state:
    st.session_state.altas_propuestas = {}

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

tab_inicio, tab_docs, tab_concilia, tab_informe, tab_expedientes, tab_nominas, tab_altas = st.tabs(
    ["01 · Resumen", "02 · Documentos", "03 · Conciliación", "04 · Informe",
     "05 · Generar libro banco", "06 · Expediente y nómina",
     "07 · Incorporar pendientes al libro"])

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
cabecera = ""
marca_visual = {}
registro_privado = {}
error_registro = ""
if MODO_PRIVADO:
    try:
        registro_privado = leer_registro()
    except IdentificacionError as exc:
        error_registro = str(exc)
        with tab_docs:
            st.error(f"Registro bancario local: {error_registro}")
if archivo_b:
    try:
        if archivo_b.name.lower().endswith(".pdf"):
            import pdfplumber
            data_banco = archivo_b.getvalue()
            with pdfplumber.open(BytesIO(data_banco)) as pdf:
                cabecera = (pdf.pages[0].extract_text() or "") if pdf.pages else ""
            if MODO_PRIVADO:
                # Cache por hash de archivo, en memoria de la sesión.
                # Nunca almacenamos el texto de terceros extraído por OCR:
                # solo la entidad que coincide en la zona del logotipo.
                marca_sha = hashlib.sha256(data_banco).hexdigest()
                registro_marca = st.session_state.get("registro_marca_visual")
                if (not registro_marca or
                        registro_marca.get("sha") != marca_sha):
                    marca_visual = detectar_marca_visual_pdf(data_banco)
                    st.session_state.registro_marca_visual = {
                        "sha": marca_sha, "valor": marca_visual}
                else:
                    marca_visual = registro_marca["valor"]
        else:
            cabecera = cabecera_extracto(archivo_b.name, archivo_b.getvalue())
        banco_detectado = identificar_banco(
            cabecera, registro=registro_privado if MODO_PRIVADO else {},
            marca_visual=marca_visual)
    except Exception as error_banco:
        banco_detectado["detalle"] = f"No pudo leerse la cabecera: {error_banco}"
mov_b, mov_l, meta_b, meta_l = [], [], {}, {}
pares, errores, saldos_errores = [], [], []
grupos = []
casos_complementarios = []
compensaciones = []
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
        st.session_state.revisiones_casos = {}
        st.session_state.historial_casos = []
        st.session_state.revision_casos_version += 1
        st.session_state.pop("aviso_casos_guardado", None)
        st.session_state.altas_propuestas = {}
    try:
        if archivo_b.name.lower().endswith(".pdf"):
            mov_b, meta_b = leer_extracto_pdf(archivo_b.getvalue())
        else:
            mov_b, meta_b = leer_extracto_tabular(archivo_b.name, archivo_b.getvalue())
        banco_detectado = identificar_banco(
            cabecera, cuenta_titular=meta_b.get("cuenta"),
            registro=registro_privado if MODO_PRIVADO else {},
            marca_visual=marca_visual)
        if banco_detectado["estado"] == "conflicto":
            errores.append("Entidad bancaria: hay evidencias contradictorias. "
                           "Revisá el banco del extracto.")
        if (codigo_elegido and banco_detectado.get("codigo") and
                codigo_elegido != banco_detectado["codigo"]):
            errores.append("El banco seleccionado contradice la identificación "
                           "obtenida del extracto y del registro.")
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
                pares = marcar_altas_no_aprobadas(
                    conciliar(mov_b, mov_l), meta_l)
                _, _, saldos_errores = saldos_extracto(mov_b)
    except Exception as e:
        errores.append(str(e))

with tab_docs:
    if archivo_b:
        if banco_detectado["estado"] == "identificado":
            st.success(
                f'Banco: {banco_detectado["nombre"]} '
                f'({banco_detectado["codigo"]}). '
                f'Método: {banco_detectado.get("metodo", "No declarado")}. '
                f'Confianza: {banco_detectado.get("confianza", "No confirmada")}.')
            if marca_visual.get("estado") == "identificado":
                st.caption(
                    "Evidencia adicional: el nombre del banco fue reconocido "
                    "por OCR local en el logotipo del PDF (aunque no se "
                    "encuentre en el texto extraíble).")
        elif banco_detectado["estado"] == "conflicto":
            st.error("Banco: evidencias contradictorias. "
                     + banco_detectado["detalle"])
        else:
            st.warning("Banco no identificado automáticamente. "
                       + banco_detectado.get("detalle", ""))
        if (MODO_PRIVADO and not error_registro
                and meta_b.get("cuenta")
                and codigo_elegido and
                banco_detectado["estado"] != "conflicto"):
            elegido_nombre = next(
                (b["nombre"] for b in bancos_ar if b["codigo"] == codigo_elegido),
                "Sin especificar")
            with st.form("registrar_banco_institucional"):
                st.info(
                    "Registrar correspondencia local: "
                    + enmascarar_cuenta(meta_b["cuenta"])
                    + f" → {elegido_nombre} ({codigo_elegido}). "
                    "No se subirá a GitHub. Este registro persiste en un "
                    "volumen privado de Docker y no autentica al operador.")
                tengo_constancia = st.checkbox(
                    "Verifiqué la entidad de esta cuenta titular contra "
                    "su constancia institucional. No utilizo cuentas de beneficiarios.")
                guardar_banco = st.form_submit_button(
                    "Registrar cuenta verificada en esta PC")
            if guardar_banco:
                if not tengo_constancia:
                    st.error("La cuenta solo puede registrarse tras cotejar "
                             "su constancia institucional.")
                else:
                    try:
                        mascara = registrar_cuenta(meta_b["cuenta"],codigo_elegido)
                        st.success(
                            "Registro privado actualizado para " + mascara
                            + ". La próxima carga se identificará automáticamente.")
                        st.rerun()
                    except (IdentificacionError, OSError) as e:
                        st.error("No se pudo registrar la cuenta localmente: " + str(e))
        st.caption("La firma de un formato PDF no identifica por sí sola "
                   "al banco. Si no hay CBU verificada, registro o nombre "
                   "explícito, seleccioná el banco y verificá la constancia.")
    for aviso in meta_b.get("advertencias", []) + meta_l.get("advertencias", []):
        st.warning(aviso)
    if meta_l.get("formato") == "Libro Banco institucional IMI":
        st.caption(f"Retenciones en el mes: {meta_l.get('retenciones_cantidad', 0)}. "
                   "No se interpretan como transferencias bancarias.")
        if meta_l.get("altas_sin_aprobacion"):
            st.error(
                f"LIBRO DE PRUEBA: {len(meta_l['altas_sin_aprobacion'])} "
                "asiento(s) fueron agregados desde el mismo extracto. "
                "Las coincidencias creadas así NO acreditan conciliación "
                "independiente. El cierre del mes está bloqueado.")
        if not meta_l.get("saldo_coherente", True):
            st.error("El libro contiene inconsistencias en la cadena de saldos. "
                     "Las coincidencias que se muestren son exploratorias: "
                     "NO constituyen conciliación contable aprobada.")
        if meta_l.get("diagnostico_saldos"):
            with st.expander("Ver filas e importes exactos de diferencias de saldo",
                             expanded=True):
                st.caption("Saldo esperado = saldo anterior + créditos "
                           "- débitos - retenciones. Se muestra el cálculo "
                           "según el orden original del libro; NO se corrige.")
                st.dataframe(pd.DataFrame([
                    {
                        "Fila":d["fila"],"Fecha":d["fecha"],
                        "Saldo anterior":float(d["saldo_previo"]),
                        "Crédito":float(d["credito"]),
                        "Débito":float(d["debito"]),
                        "Retención":float(d["retencion"]),
                        "Saldo esperado":float(d["saldo_esperado"]),
                        "Saldo registrado":float(d["saldo_informado"]),
                        "Diferencia":float(d["diferencia"]),
                    } for d in meta_l["diagnostico_saldos"]
                ]),hide_index=True,use_container_width=True)
        if meta_l.get("asientos_intercalados_detalle"):
            with st.expander("Fechas de otros períodos intercaladas"):
                st.dataframe(pd.DataFrame([
                    {"Fila":r["fila"],"Fecha":r["fecha"],
                     "Débito":float(r["debito"]),
                     "Crédito":float(r["credito"]),
                     "Retención":float(r["retencion"])}
                    for r in meta_l["asientos_intercalados_detalle"]
                ]),hide_index=True,use_container_width=True)
                st.warning("La fecha debe verificarse con el asiento original. "
                           "No se modifica el libro ni se convierte en "
                           "una transferencia pendiente.")
        if meta_l.get("retenciones_detalle"):
            with st.expander(
                f'Listado de retenciones: '
                f'{len(meta_l["retenciones_detalle"])} registros'):
                st.dataframe(pd.DataFrame([
                    {"Fila":r["fila"],"Fecha":r["fecha"],
                     "Retención (ARS)":float(r["importe"])}
                    for r in meta_l["retenciones_detalle"]
                ]),hide_index=True,use_container_width=True)
                st.caption("Las retenciones afectan el saldo del libro, "
                           "pero no se cuentan como transferencias bancarias.")
    for e in errores:
        st.error(e)
    if mov_b and mov_l:
        cierre_fuente = estado_cierre_mensual(
            meta_l, cuentas_compatibles=compatible,
            errores=errores, saldos_extracto_errores=saldos_errores)
        if not cierre_fuente["habilitado"]:
            st.error(
                "CIERRE MENSUAL BLOQUEADO. "
                + " ".join(cierre_fuente["razones"]))
            if cierre_fuente["primera_fecha_riesgo"] and not (
                    cierre_fuente["incidencias_sin_fecha"]
                    or errores or saldos_errores or not compatible):
                st.info(
                    "Se admiten revisiones OPERATIVAS PARCIALES de lotes "
                    "anteriores a la primera incidencia ("
                    + cierre_fuente["primera_fecha_riesgo"]
                    + "), tras cotejo documental. "
                    "Esto NO habilita el cierre del mes ni corrige saldos.")
        else:
            st.success("Sin observaciones bloqueantes para el cierre "
                       "documental (no implica aprobación institucional).")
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
        if meta_l.get("altas_sin_aprobacion"):
            st.error(
                "MODO BORRADOR: este libro incluye asientos propuestos "
                "desde el propio extracto. Las coincidencias automáticas "
                "de esas filas NO implican una conciliación independiente.")
        grupos = sugerir_agrupaciones(pares)
        casos_complementarios = proponer_casos(pares, grupos)
        compensaciones = compensaciones_de_grupos(pares, grupos)
        cobertura_actual = cobertura(
            pares, grupos, st.session_state.revisiones_grupos)
        pares_grupos = estados_conciliados(
            pares, grupos, st.session_state.revisiones_grupos)
        pares_actualizados = estado_complementario(
            pares_grupos, casos_complementarios,
            st.session_state.revisiones_casos)
        estados = {x: sum(p["estado"] == x for p in pares_actualizados) for x in
                   ("Conciliado exacto", "Revisar fecha", "Revisar importe",
                    "Pendiente banco", "Pendiente libro",
                    ESTADO_ALTA_PENDIENTE)}
        st.caption("ESTADO ACTUALIZADO: incluye agrupaciones 1:N y "
                   "revisiones complementarias verificadas por operador. "
                   "No equivale a aprobación institucional.")
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Exactos individuales", estados["Conciliado exacto"])
        c2.metric("Banco conciliado por grupos 1:N",
                  cobertura_actual["movimientos_banco_vinculados"])
        casos_cerrados = sum(
            p["estado"] in (ESTADO_LOTE, ESTADO_FECHA)
            and p.get("banco") is not None
            for p in pares_actualizados)
        if casos_cerrados:
            st.caption(f"Además: {casos_cerrados} movimiento(s) bancarios "
                       "vinculados por revisiones complementarias; "
                       "no son coincidencias exactas automáticas.")
        c3.metric("Solo en extracto", estados["Pendiente banco"])
        c4.metric("Solo en libro", estados["Pendiente libro"])
        if estados[ESTADO_ALTA_PENDIENTE]:
            st.error(
                f'{estados[ESTADO_ALTA_PENDIENTE]} movimiento(s) '
                "coinciden únicamente con asientos generados DESDE EL "
                "PROPIO EXTRACTO en una copia de prueba. Permanecen "
                "PENDIENTES; no son conciliaciones exactas independientes.")
        st.caption(
            f'Otras diferencias por revisar: '
            f'{estados["Revisar fecha"] + estados["Revisar importe"]}. '
            "No forman parte del contador «Solo en extracto/libro».")
        if (estados["Pendiente banco"] == 0
                and estados["Pendiente libro"] == 0
                and not (estados["Revisar fecha"] + estados["Revisar importe"]
                         + estados[ESTADO_ALTA_PENDIENTE])):
            cierre_estado = estado_cierre_mensual(
                meta_l, cuentas_compatibles=compatible,
                errores=errores, saldos_extracto_errores=saldos_errores)
            if cierre_estado["habilitado"]:
                st.success("Todos los movimientos y asientos están vinculados "
                           "en esta conciliación experimental.")
            else:
                st.warning(
                    "Los movimientos están vinculados, pero el CIERRE MENSUAL "
                    "SIGUE BLOQUEADO por incidencias del libro o del extracto. "
                    "Las validaciones registradas son operativas parciales.")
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
            "Revisiones complementarias", "Solo diferencias y pendientes"
        ])
        mostrar = [x for x in todos if
                   filtro == "Todos" or
                   (filtro == "Solo exactos individuales" and
                    x["Resultado actual"] == "Conciliado exacto") or
                   (filtro == "Conciliados por agrupación" and
                    x["Resultado actual"] == ESTADO_GRUPO_CONCILIADO) or
                   (filtro == "Revisiones complementarias" and
                    x["Resultado actual"] in (ESTADO_LOTE, ESTADO_FECHA)) or
                   (filtro == "Solo diferencias y pendientes" and
                    x["Resultado actual"] not in (
                        "Conciliado exacto", ESTADO_GRUPO_CONCILIADO,
                        ESTADO_LOTE, ESTADO_FECHA))]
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
                    "Alcance": ("Operativa parcial; mes pendiente"
                                if revision.get("validacion_parcial") else
                                "Operativa"),
                    "Tipo declarado": revision.get("tipo_operacion", ""),
                    "Período beneficio": revision.get("periodo_beneficio", ""),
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
                    cuenta_verificada = bool(
                        meta_b.get("cuenta") and meta_l.get("cuenta")
                        and cuenta_normalizada(meta_b.get("cuenta")) ==
                            cuenta_normalizada(meta_l.get("cuenta")))
                    control_lote = evaluar_operacion(
                        meta_l, g["fecha_banco"], g["fecha_libro"],
                        cuentas_compatibles=bool(compatible and cuenta_verificada),
                        errores=errores, saldos_extracto_errores=saldos_errores)
                    if not control_lote["permitido"]:
                        st.error(
                            "Validación del lote bloqueada: "
                            + control_lote["motivo"])
                    elif control_lote["parcial"]:
                        st.warning(
                            "VALIDACIÓN OPERATIVA PARCIAL POSIBLE. "
                            + control_lote["motivo"]
                            + " El cierre mensual seguirá bloqueado.")
                    else:
                        st.info("El lote puede pasar a revisión operativa "
                                "con evidencia documental. "
                                "No constituye aprobación contable.")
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
                        concepto_operacion = st.selectbox(
                            "Naturaleza del pago (declarada, no inferida por el monto)",
                            ["Sin clasificar", "Becas", "Proveedores",
                             "Honorarios", "Otros"],
                            index=(["Sin clasificar", "Becas", "Proveedores",
                                    "Honorarios", "Otros"].index(
                                reg_actual.get("tipo_operacion", "Sin clasificar"))
                                if reg_actual.get("tipo_operacion", "Sin clasificar")
                                in ["Sin clasificar", "Becas", "Proveedores",
                                    "Honorarios", "Otros"] else 0))
                        periodo_beneficio = st.text_input(
                            "Período del beneficio (opcional, MM/AAAA; "
                            "no es necesariamente el mes bancario)",
                            value=reg_actual.get("periodo_beneficio", ""),
                            max_chars=7, placeholder="08/2026")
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
                        # La validez del grupo (suma, cuenta y conflictos)
                        # se vuelve a comprobar al guardar. Las incidencias
                        # futuras no impiden revisar operaciones anteriores.
                        puede_confirmar = control_lote["permitido"]
                        try:
                            nuevas, eventos = guardar_revisiones(
                                grupos, pares, st.session_state.revisiones_grupos,
                                [{"clave": clave, "decision": opcion,
                                  "observaciones": observacion,
                                  "tipo_operacion": concepto_operacion,
                                  "periodo_beneficio": periodo_beneficio}],
                                revisor=revisor,
                                documento_id=st.session_state.documentos_id,
                                evidencia_verificada=evidencia,
                                puede_confirmar=puede_confirmar,
                                validacion_parcial=control_lote["parcial"],
                                salvedades_control=control_lote["motivo"])
                            st.session_state.revisiones_grupos = nuevas
                            st.session_state.historial_grupos.extend(eventos)
                            if eventos:
                                st.session_state.aviso_grupos_guardado = (
                                    f"Decisión registrada para {g['libro_id']}: "
                                    f"{opcion}. Los indicadores de cobertura "
                                    "se actualizaron. "
                                    + ("Revisión PARCIAL: cierre mensual "
                                       "bloqueado. " if control_lote["parcial"]
                                       else "")
                                    + "No equivale a aprobación.")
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
        if compensaciones:
            st.markdown("#### Posibles reversos y compensaciones")
            st.warning(
                "Las parejas débito/crédito son SUGERENCIAS, no devoluciones "
                "comprobadas. Una coincidencia solo por fecha e importe es "
                "un indicio débil. Revisá el origen del crédito.")
            datos_comp = [{
                "Asiento": p["asiento_libro"],
                "Débito": p["debito_id"],
                "Crédito": p["credito_id"],
                "Importe ARS": float(p["importe"]),
                "Fecha débito": p["fecha_debito"],
                "Fecha crédito": p["fecha_credito"],
                "Evidencia": p["nivel"],
                "Ambiguo": "Sí" if p["ambiguo"] else "No",
                "Acción": p["mensaje"],
            } for p in compensaciones]
            st.dataframe(pd.DataFrame(datos_comp), hide_index=True,
                         use_container_width=True)
            st.caption("Los movimientos ya pueden estar vinculados por el "
                       "importe neto del grupo, pero el carácter de reverso "
                       "sigue sujeto a validación documental.")
        if casos_complementarios:
            st.markdown("#### Importes repetidos y diferencias de fecha")
            st.info("El motor detecta pares únicos con desfase y bloques N:N "
                    "con el mismo valor repetido. Los bloques se pueden cotejar "
                    "por cantidad y suma, pero NO asignan beneficiarios de "
                    "forma individual. No se aprueba ninguna propuesta "
                    "automáticamente.")
            aviso_casos=st.session_state.pop("aviso_casos_guardado",None)
            if aviso_casos:
                st.success(aviso_casos)
            resumen_casos=[]
            for caso in casos_complementarios:
                clave=clave_caso(caso)
                reg=st.session_state.revisiones_casos.get(clave,{})
                resumen_casos.append({
                    "Caso":clave[:10], "Tipo":caso["tipo"],
                    "Importe individual (ARS)":float(caso["importe"]),
                    "Movimientos banco":caso["cantidad_banco"],
                    "Asientos libro":caso["cantidad_libro"],
                    "Fecha banco":", ".join(caso["fechas_banco"]),
                    "Fecha libro":", ".join(caso["fechas_libro"]),
                    "Estado":reg.get("decision","Pendiente"),
                })
            st.dataframe(pd.DataFrame(resumen_casos),hide_index=True,
                         use_container_width=True)
            salvedades_bloqueantes=bool(
                not compatible or errores or saldos_errores
                or not meta_l.get("saldo_coherente",True)
                or meta_l.get("asientos_fuera_periodo_intercalados")
                or not (meta_b.get("cuenta") and meta_l.get("cuenta")
                        and cuenta_normalizada(meta_b.get("cuenta")) ==
                        cuenta_normalizada(meta_l.get("cuenta"))))
            if salvedades_bloqueantes:
                st.error("REVISIÓN BLOQUEADA: el libro presenta diferencias "
                         "de saldo, fechas intercaladas u otros controles "
                         "no resueltos. Podés estudiar/rechazar propuestas, "
                         "pero no marcarlas como conciliadas todavía.")
            for caso in casos_complementarios:
                clave=clave_caso(caso)
                previo=st.session_state.revisiones_casos.get(clave,{})
                with st.expander(
                    f'{caso["tipo"]} · {caso["cantidad_banco"]} banco / '
                    f'{caso["cantidad_libro"]} libro · '
                    f'ARS {caso["importe"]} · '
                    f'{previo.get("decision","Pendiente")}'):
                    st.caption(caso["evidencia"])
                    por_b={p["banco"].id:p["banco"] for p in pares
                           if p["banco"] is not None}
                    por_l={p["libro"].id:p["libro"] for p in pares
                           if p["libro"] is not None}
                    registros_caso=[]
                    for id_b in caso["ids_banco"]:
                        m=por_b[id_b]
                        registros_caso.append({
                            "Fuente":"Banco","ID":m.id,
                            "Fecha":m.fecha.strftime("%d/%m/%Y"),
                            "Importe":float(m.importe),
                            "Descripción":m.concepto,
                            "Referencia":m.referencia})
                    for id_l in caso["ids_libro"]:
                        m=por_l[id_l]
                        registros_caso.append({
                            "Fuente":"Libro","ID":m.id,
                            "Fecha":m.fecha.strftime("%d/%m/%Y"),
                            "Importe":float(m.importe),
                            "Descripción":m.concepto,
                            "Referencia":m.referencia})
                    st.dataframe(pd.DataFrame(registros_caso),hide_index=True,
                                 use_container_width=True)
                    with st.form(
                        f'caso_{clave}_{st.session_state.revision_casos_version}'):
                        decision_caso=st.selectbox(
                            "Decisión",list(ESTADOS_CASOS),
                            index=list(ESTADOS_CASOS).index(
                                previo.get("decision","Pendiente")))
                        revisor_caso=st.text_input(
                            "Revisor (declarado, sin autenticación)",
                            value=previo.get("revisor_declarado",""),
                            max_chars=100)
                        observacion_caso=st.text_area(
                            "Fundamento documental del cotejo",
                            value=previo.get("observaciones",""),
                            max_chars=500)
                        evidencia_caso=st.checkbox(
                            "Cotejé el libro y el extracto. Si los importes "
                            "son repetidos, NO atribuyo un destinatario "
                            "específico sin evidencia.")
                        enviar_caso=st.form_submit_button(
                            "Guardar revisión complementaria",type="primary")
                    if enviar_caso:
                        try:
                            nuevas,ev=guardar_casos(
                                casos_complementarios,pares,
                                st.session_state.revisiones_casos,
                                [{"clave":clave,"decision":decision_caso,
                                  "observaciones":observacion_caso}],
                                revisor=revisor_caso,
                                documentos_sha256=st.session_state.documentos_id,
                                evidencia_verificada=evidencia_caso,
                                puede_confirmar=not salvedades_bloqueantes)
                            st.session_state.revisiones_casos=nuevas
                            st.session_state.historial_casos.extend(ev)
                            st.session_state.aviso_casos_guardado=(
                                f"Revisión registrada: {decision_caso}. "
                                "No constituye aprobación contable." if ev
                                else "No hay modificaciones en esta revisión.")
                            st.session_state.revision_casos_version+=1
                            st.session_state.pop("editor_revisiones",None)
                            st.rerun()
                        except RevisionComplementariaError as e:
                            st.error(f"No se guardó: {e}")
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
        # Pendientes tras TODAS las revisiones validadas: grupos 1:N
        # y casos complementarios. El motor original no se modifica.
        restantes = pendientes_efectivos(pares_actualizados)
        st.markdown("#### Qué movimientos siguen pendientes")
        st.caption("Se excluyen los movimientos vinculados mediante "
                   "agrupaciones y revisiones complementarias verificadas. "
                   "No se modifican los movimientos originales.")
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
        revisar = [p for p in pares_actualizados if p["revision"]]
        st.markdown("#### Revisión operativa")
        st.caption("Las anotaciones de esta grilla NO concilian movimientos. "
                   "Los cambios de estado contable se registran exclusivamente "
                   "en los formularios de grupos y casos complementarios.")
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
            st.success("No quedan movimientos pendientes para revisión operativa.")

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
        banco_informe = (
            banco_detectado.get("nombre")
            or next((b["nombre"] for b in bancos_ar
                     if b["codigo"] == codigo_elegido), "Entidad sin verificar")
        )
        metodo_banco = (
            banco_detectado.get("metodo", "")
            if banco_detectado.get("nombre") else
            ("Selección manual sin registro verificado"
             if codigo_elegido else "No identificado"))
        if metodo_banco:
            banco_informe += " · " + metodo_banco
        cierre_reporte = estado_cierre_mensual(
            meta_l, cuentas_compatibles=compatible,
            errores=errores, saldos_extracto_errores=saldos_errores)
        meta = {"banco":banco_informe, "periodo":periodo,
                "cuenta_oculta":"****"+cuenta[-4:] if cuenta else "No verificada",
                "extracto":archivo_b.name, "libro":archivo_l.name,
                "cierre_mensual": (
                    "Sin observaciones bloqueantes - NO APROBADO"
                    if cierre_reporte["habilitado"] else
                    "BLOQUEADO - salvedades pendientes"),
                "razones_cierre": " ".join(cierre_reporte["razones"]),
                "primera_fecha_riesgo": (
                    cierre_reporte["primera_fecha_riesgo"] or "")}
        hojas_informe = preparar_hojas(
            pares, st.session_state.revisiones, meta,
            agrupaciones=grupos,
            revisiones_agrupadas=st.session_state.revisiones_grupos,
            historial_agrupaciones=st.session_state.historial_grupos,
            compensaciones=compensaciones,
            casos_complementarios=casos_complementarios,
            revisiones_casos=st.session_state.revisiones_casos,
            historial_casos=st.session_state.historial_casos,
            diagnostico_libro=meta_l)
        evidencia_cotejo = None
        if (MODO_PRIVADO and
                st.session_state.get("nomina_documentos_id") ==
                st.session_state.documentos_id):
            evidencia_cotejo = st.session_state.get("nomina_cotejo")
            filas_nomina = st.session_state.get("nomina_filas_corregidas")
            if evidencia_cotejo and filas_nomina:
                hojas_informe.update(preparar_hojas_cotejo(
                    evidencia_cotejo, filas_nomina,
                    st.session_state.get("nomina_archivo_nombre", ""),
                    st.session_state.get("nomina_paginas_leidas", []),
                    st.session_state.get("nomina_revisado", False),
                    total_autorizado=st.session_state.get(
                        "nomina_total_autorizado","")))
                st.caption("El Excel incluirá el cotejo documental de nómina "
                           "y sus diferencias; nunca constituye certificación "
                           "de los pagos individuales.")
        xlsx = exportar_xlsx(hojas_informe)
        pdf = exportar_pdf(
            pares, st.session_state.revisiones, meta,
            agrupaciones=grupos,
            revisiones_agrupadas=st.session_state.revisiones_grupos,
            cotejo_nomina=evidencia_cotejo,
            compensaciones=compensaciones,
            casos_complementarios=casos_complementarios,
            revisiones_casos=st.session_state.revisiones_casos,
            diagnostico_libro=meta_l)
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



with tab_nominas:
    st.subheader("Cotejo de pagos masivos con expediente administrativo")
    st.write("Adjuntá un expediente escaneado y seleccioná las páginas de "
             "la nómina. El OCR local extrae **solo importes** y su página; "
             "no registra nombres, CUIL, DNI ni CBU. Los resultados deben "
             "revisarse antes de compararlos con las transferencias.")
    if not MODO_PRIVADO:
        st.error("La lectura de expedientes institucionales está DESHABILITADA "
                 "en la demo pública. Usá únicamente una instalación privada "
                 "autorizada para esta evaluación.")
    else:
        st.warning("OCR experimental. La resolución y nómina acreditan una "
                   "autorización; el extracto demuestra movimientos, pero "
                   "una coincidencia de importes NO prueba el destinatario "
                   "de cada transferencia. No se genera aprobación automática.")
        expediente_nomina = st.file_uploader(
            "Expediente administrativo con nómina (PDF escaneado)",
            type=["pdf"],key="pdf_nomina")
        if expediente_nomina:
            bytes_nomina = expediente_nomina.getvalue()
            huella_nomina = hashlib.sha256(bytes_nomina).hexdigest()
            id_documentos = st.session_state.documentos_id
            identificador_nomina = hashlib.sha256(
                bytes_nomina + str(id_documentos).encode("utf-8")).hexdigest()
            if st.session_state.get("nomina_session_id") != identificador_nomina:
                st.session_state.nomina_session_id = identificador_nomina
                for nombre_estado in (
                    "nomina_extraccion", "nomina_filas_corregidas",
                    "nomina_cotejo", "nomina_revisado", "nomina_paginas_leidas",
                    "nomina_candidatas", "nomina_archivo_nombre",
                    "nomina_documentos_id", "editor_nomina",
                    "nomina_total_autorizado"
                ):
                    st.session_state.pop(nombre_estado, None)
            st.caption("Máximo 15 MB y 75 páginas por PDF. La lectura usa "
                       "Tesseract local y trabaja en memoria, sin enviar "
                       "el expediente a GitHub ni a servicios externos.")
            if st.button("Buscar páginas candidatas automáticamente",
                         key="buscar_nomina"):
                with st.spinner("Analizando encabezados de páginas mediante OCR local..."):
                    try:
                        candidatas = buscar_paginas_candidatas(bytes_nomina)
                        st.session_state.nomina_candidatas = candidatas
                    except NominaError as error_nomina:
                        st.error(str(error_nomina))
            if "nomina_candidatas" in st.session_state:
                candidatas = st.session_state.nomina_candidatas
                st.info(
                    "Páginas candidatas (revisá que correspondan al mes correcto): "
                    + (", ".join(map(str,candidatas)) if candidatas else
                       "ninguna detectada automáticamente"))
            paginas_elegidas = st.text_input(
                "Páginas de UNA misma nómina (números del PDF)",
                placeholder="Ejemplo: 27-28 o 3,5",
                key="paginas_nomina_texto",
                help="El expediente puede contener nóminas de distintos "
                     "períodos. Seleccioná solo las páginas del lote a cotejar.")
            if st.button("Extraer importes de estas páginas",
                         key="extraer_nomina_btn",type="primary"):
                with st.spinner("Leyendo tabla de importes en las páginas seleccionadas..."):
                    try:
                        extraido = extraer_nomina(bytes_nomina,paginas_elegidas)
                        st.session_state.nomina_extraccion = extraido
                        st.session_state.nomina_filas_corregidas = None
                        st.session_state.nomina_cotejo = None
                        st.session_state.nomina_revisado = False
                        st.session_state.nomina_total_autorizado = ""
                        st.session_state.nomina_documentos_id = id_documentos
                        st.session_state.nomina_archivo_nombre = expediente_nomina.name
                        st.session_state.nomina_paginas_leidas = extraido["paginas"]
                        st.success(
                            f'Se localizaron {extraido["total_filas"]} filas. '
                            f'El OCR obtuvo importes provisionales en '
                            f'{extraido["identificados"]}; '
                            "revisá TODAS las cifras contra el PDF.")
                    except NominaError as error_nomina:
                        st.error(f"No se pudo extraer la nómina: {error_nomina}")
            extraido = st.session_state.get("nomina_extraccion")
            if extraido:
                st.markdown("#### Revisar y corregir importes OCR")
                total = extraido["total_filas"]
                identificados = extraido["identificados"]
                col1,col2,col3 = st.columns(3)
                col1.metric("Filas detectadas", total)
                col2.metric("Lecturas provisionales", identificados)
                col3.metric("Sin lectura OCR confiable", total-identificados)
                st.warning("El OCR puede leer una cifra incorrecta aun cuando "
                           "rellene su celda. Corregí también los números "
                           "que parezcan completos. No se muestran ni "
                           "se almacenan datos identificatorios.")
                anteriores = {
                    x["id_fila"]:x for x in
                    (st.session_state.get("nomina_filas_corregidas") or [])
                }
                tabla = []
                for z in extraido["filas"]:
                    guardada = anteriores.get(z["id_fila"])
                    importe = (
                        guardada.get("importe", "") if guardada is not None else
                        str(z["importe"]) if z["importe"] is not None else ""
                    )
                    tabla.append({
                        "Fila":z["id_fila"],"Página":z["pagina"],
                        "Nº de fila PDF":z["n_fila_pdf"],
                        "OCR original":z["ocr"],"Importe corregido (ARS)":importe,
                    })
                with st.form("guardar_revision_nomina"):
                    edicion = st.data_editor(
                        pd.DataFrame(tabla),hide_index=True,
                        use_container_width=True,height=400,num_rows="fixed",
                        disabled=["Fila","Página","Nº de fila PDF","OCR original"],
                        column_config={
                            "Importe corregido (ARS)":st.column_config.TextColumn(
                                "Importe autorizado (editable)",
                                help="Ingresá pesos: 700000 o 700.000,00.")
                        })
                    total_autorizado_input = st.text_input(
                        "Total autorizado según resolución (ARS, para controlar OCR)",
                        value=str(st.session_state.get(
                            "nomina_total_autorizado","")),
                        max_chars=24,placeholder="23350000",
                        help="Ingresá el total que figura en el expediente. "
                             "No se deduce automáticamente del movimiento bancario.")
                    revisado = st.checkbox(
                        "Cotejé las cifras de todas las filas con la nómina "
                        "del expediente y el total autorizado en la resolución.",
                        value=bool(st.session_state.get("nomina_revisado", False)))
                    boton_guardar = st.form_submit_button(
                        "Guardar importes revisados",type="primary")
                if boton_guardar:
                    try:
                        nuevos = []
                        for original,(_,fila) in zip(
                                extraido["filas"],edicion.iterrows()):
                            valor = leer_monto_manual(
                                fila["Importe corregido (ARS)"])
                            original_valor = original["importe"]
                            nuevos.append({
                                "id_fila":original["id_fila"],
                                "pagina":original["pagina"],
                                "n_fila_pdf":original["n_fila_pdf"],
                                "importe":str(valor) if valor is not None else "",
                                "fuente":("OCR provisional"
                                          if valor == original_valor else
                                          "Corregido por operador"),
                            })
                        if revisado:
                            validacion_total=validar_total_autorizado(
                                nuevos,total_autorizado_input)
                            if validacion_total["filas_incompletas"]:
                                raise NominaError(
                                    "No se puede marcar revisada: faltan "
                                    "importes de filas de la nómina.")
                            if not validacion_total["coincide"]:
                                raise NominaError(
                                    f'El total de la nómina difiere del autorizado '
                                    f'por {validacion_total["diferencia"]} ARS. '
                                    "Corregí las filas o la transcripción de "
                                    "la resolución antes de cerrar la revisión.")
                        elif total_autorizado_input.strip():
                            # Se puede guardar un cotejo provisional con
                            # diferencia, pero nunca marcarlo revisado.
                            validar_total_autorizado(nuevos,total_autorizado_input)
                        st.session_state.nomina_filas_corregidas = nuevos
                        st.session_state.nomina_total_autorizado = (
                            total_autorizado_input.strip())
                        st.session_state.nomina_revisado = revisado
                        st.session_state.nomina_cotejo = None
                        st.success("Importes guardados en esta sesión. "
                                   "El cotejo puede continuar; los valores "
                                   "no constituyen pagos certificados.")
                    except NominaError as error_nomina:
                        st.error(f"Corrigí la celda indicada: {error_nomina}")
                st.markdown("#### Comparación con los lotes bancarios")
                if not pares:
                    st.info("Para comparar importes cargá primero el extracto "
                            "y libro compatibles en 02 · Documentos.")
                elif not grupos:
                    st.info("No hay agrupaciones candidatas en esta conciliación.")
                else:
                    opciones = {clave_grupo(g):g for g in grupos}
                    clave_seleccionada = st.selectbox(
                        "Asiento / lote a cotejar",list(opciones),
                        format_func=lambda k:(
                            f'{opciones[k]["libro_id"]} · '
                            f'{opciones[k]["cantidad_movimientos_banco"]} '
                            f'movimientos · {opciones[k]["fecha_banco"]}'),
                        key="grupo_nomina_elegido")
                    filas = (st.session_state.get("nomina_filas_corregidas")
                             or extraido["filas"])
                    try:
                        cotejo = comparar_grupo(
                            opciones[clave_seleccionada],pares,filas)
                    except NominaError as error_nomina:
                        st.error(str(error_nomina))
                        cotejo = None
                    if cotejo:
                        total_autorizado=st.session_state.get(
                            "nomina_total_autorizado","")
                        if total_autorizado:
                            try:
                                total_diag=validar_total_autorizado(
                                    filas,total_autorizado)
                                if total_diag["coincide"]:
                                    st.success(
                                        "Control contra resolución: "
                                        "total de nómina coincidente.")
                                else:
                                    st.warning(
                                        f'Diferencia con total autorizado: '
                                        f'{total_diag["diferencia"]} ARS. '
                                        "El OCR todavía no puede considerarse revisado.")
                            except NominaError as e:
                                st.warning(str(e))
                        st.session_state.nomina_cotejo = cotejo
                        st.session_state.nomina_documentos_id = id_documentos
                        st.session_state.nomina_archivo_nombre = expediente_nomina.name
                        st.session_state.nomina_paginas_leidas = extraido["paginas"]
                        cp1,cp2,cp3,cp4 = st.columns(4)
                        cp1.metric("Beneficiarios en nómina",cotejo["cantidad_nomina"])
                        cp2.metric("Importes coincidentes",cotejo["coincidencias_por_importe"])
                        cp3.metric("Importes de nómina sin débito",
                                   cotejo["faltan_en_banco"])
                        cp4.metric("Débitos extra",cotejo["extras_en_banco"])
                        st.caption(
                            f'Estado: {cotejo["estado"]} · '
                            f'Banco: {cotejo["cantidad_debitos_banco"]} débitos '
                            f'y {cotejo["cantidad_creditos_banco"]} créditos. '
                            f'Nómina total: $ {cotejo["total_nomina"]}. '
                            f'Neto banco: $ {cotejo["neto_bancario"]}.')
                        if cotejo["filas_ocr_pendientes"]:
                            st.error(
                                f'Faltan corregir {cotejo["filas_ocr_pendientes"]} '
                                "importes de nómina. No puede declararse "
                                "el cotejo completo.")
                        elif (cotejo["faltan_en_banco"]==0
                              and cotejo["extras_en_banco"]==0):
                            st.success(
                                "La DISTRIBUCIÓN DE IMPORTES coincide. "
                                "No implica verificación de los beneficiarios.")
                        else:
                            st.warning(
                                "La distribución requiere revisión: importes "
                                "sin débito correspondiente o débitos extra.")
                        if cotejo["ajuste_credito_requiere_revision"]:
                            st.warning("Hay créditos bancarios en el grupo. "
                                       "No se consideran devoluciones "
                                       "comprobadas sin evidencia adicional.")
                        diferencias = (
                            [{"Fuente":"Nómina sin débito","Importe ARS":m,
                              "Cantidad":n}
                             for m,n in cotejo["importes_nomina_sin_banco"]]
                            + [{"Fuente":"Débito fuera de nómina",
                                "Importe ARS":m,"Cantidad":n}
                               for m,n in cotejo["importes_banco_sin_nomina"]]
                        )
                        if diferencias:
                            st.dataframe(pd.DataFrame(diferencias),
                                         hide_index=True,use_container_width=True)
                        hojas_doc = preparar_hojas_cotejo(
                            cotejo,filas,expediente_nomina.name,
                            extraido["paginas"],
                            st.session_state.get("nomina_revisado",False),
                            total_autorizado=st.session_state.get(
                                "nomina_total_autorizado",""))
                        ex1,ex2 = st.columns(2)
                        with ex1:
                            st.download_button(
                                "Descargar cotejo documental Excel",
                                exportar_xlsx(hojas_doc),
                                "IMI_Concilia_Cotejo_Nomina_Borrador.xlsx",
                                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                use_container_width=True)
                        with ex2:
                            st.download_button(
                                "Descargar cotejo documental PDF",
                                exportar_pdf_cotejo(
                                    cotejo,expediente_nomina.name,
                                    extraido["paginas"],
                                    st.session_state.get("nomina_revisado",False),
                                    total_autorizado=st.session_state.get(
                                        "nomina_total_autorizado","")),
                                "IMI_Concilia_Cotejo_Nomina_Borrador.pdf",
                                "application/pdf",use_container_width=True)
                        st.caption("Los informes son borradores sin nombres "
                                   "ni números de identificación. El expediente "
                                   "original permanece en el equipo autorizado.")



with tab_altas:
    st.subheader("Incorporar movimientos del extracto que faltan en el libro")
    st.warning(
        "SOLO BORRADORES. Un movimiento bancario demuestra una ejecución, "
        "pero no autoriza por sí mismo un asiento contable. "
        "La app nunca modifica el Excel original, SIIF ni la contabilidad "
        "institucional. Una propuesta no cuenta como conciliación aprobada.")
    if not MODO_PRIVADO:
        st.error(
            "Esta función no admite documentación institucional en la demo "
            "pública. Utilizá una instancia local privada autorizada.")
    elif not archivo_b or not archivo_l or not pares or errores:
        st.info("Cargá primero extracto y libro compatibles en "
                "02 · Documentos y revisá las advertencias.")
    else:
        candidatos_alta = pendientes_del_banco(pares_actualizados)
        st.metric("Movimientos solo en extracto, elegibles para propuesta",
                  len(candidatos_alta))
        if candidatos_alta:
            tabla_alta = [
                {
                    "ID":m.id,"Fecha banco":m.fecha.strftime("%d/%m/%Y"),
                    "Importe (ARS)":float(m.importe),
                    "Descripción":m.concepto,
                } for m in candidatos_alta.values()
            ]
            st.dataframe(pd.DataFrame(tabla_alta),hide_index=True,
                         use_container_width=True)
            elegido = st.selectbox(
                "Movimiento bancario sin asiento",
                sorted(candidatos_alta),
                format_func=lambda key: (
                    f'{key} · {candidatos_alta[key].fecha:%d/%m/%Y} · '
                    f'$ {candidatos_alta[key].importe} · '
                    f'{candidatos_alta[key].concepto[:55]}'))
            mov_alta = candidatos_alta[elegido]
            anteriores = st.session_state.altas_propuestas.get(elegido,{})
            similares = asientos_similares(mov_alta,mov_l)
            if similares:
                st.error(
                    "Ya hay asientos del libro con el MISMO importe y fechas "
                    "próximas. Antes de proponer otro asiento, verificá "
                    "que no sea un pago ya registrado o una diferencia "
                    "de fecha.")
                st.dataframe(pd.DataFrame([
                    {"Asiento":l.id,"Fecha":l.fecha.strftime("%d/%m/%Y"),
                     "Beneficiario":l.concepto,
                     "Importe":float(l.importe)}
                    for l in similares]),hide_index=True)
            with st.form(f"alta_libro_{elegido}"):
                st.markdown("#### Datos del asiento propuesto")
                st.caption(
                    f"Movimiento {elegido}: fecha e importe bancarios "
                    "son inalterables. El operador documenta a qué "
                    "obligación corresponde.")
                beneficiario_alta = st.text_input(
                    "Beneficiario / concepto contable",
                    value=anteriores.get("beneficiario") or
                    sugerir_beneficiario(mov_alta.concepto),
                    max_chars=120)
                expediente_alta = st.text_input(
                    "Expediente o respaldo administrativo",
                    value=anteriores.get("expediente", ""),
                    help="Podés guardar una propuesta sin expediente, "
                         "pero NO incorporarla a un libro de trabajo "
                         "hasta identificar su respaldo.")
                fecha_contable_alta = st.date_input(
                    "Fecha contable propuesta",
                    value=(date.fromisoformat(anteriores["fecha_contable"])
                           if anteriores.get("fecha_contable")
                           else mov_alta.fecha))
                responsable_alta = st.text_input(
                    "Revisor / preparó (declarado, no autenticado)",
                    value=anteriores.get("revisor_declarado",""),
                    max_chars=100)
                motivo_alta = st.text_area(
                    "Motivo de la omisión y explicación del asiento",
                    value=anteriores.get("observaciones", ""),
                    max_chars=500,
                    placeholder="Operación ejecutada en extracto y no registrada "
                                "en libro. Indicar motivo y verificación realizada.")
                respaldo_alta = st.checkbox(
                    "Verifiqué el expediente y la autorización del pago. "
                    "La cuenta y el importe corresponden al extracto y no "
                    "existe un asiento duplicado en el libro.",
                    value=bool(anteriores.get("respaldo_confirmado",False)))
                enviar_alta = st.form_submit_button(
                    "Guardar propuesta de incorporación",type="primary")
            if enviar_alta:
                try:
                    if not compatible or saldos_errores:
                        raise AltaLibroError(
                            "Cuenta incompatible o saldo del extracto irregular.")
                    if similares:
                        raise AltaLibroError(
                            "Hay un asiento de igual importe y fecha cercana "
                            "en el libro. No generes un asiento duplicado: "
                            "primero resolvé la coincidencia o el desfase "
                            "en 03 · Conciliación.")
                    candidata = validar_propuesta(
                        mov_alta,beneficiario=beneficiario_alta,
                        expediente=expediente_alta,
                        observaciones=motivo_alta,
                        revisor=responsable_alta,
                        documentos_id=st.session_state.documentos_id,
                        cuenta=meta_l.get("cuenta"),
                        respaldo_confirmado=respaldo_alta,
                        fecha_contable=fecha_contable_alta)
                    st.session_state.altas_propuestas = registrar_propuesta(
                        pares_actualizados,st.session_state.altas_propuestas,
                        candidata)
                    st.success(
                        "Propuesta registrada localmente. NO se modificó el "
                        "libro original ni disminuyeron los pendientes.")
                except (AltaLibroError,ValueError) as exc:
                    st.error(str(exc))
        else:
            st.success("No hay movimientos solo en extracto para proponer.")
        # Al cerrar o cambiar cualquiera de los documentos, se vacían
        # automáticamente las propuestas vinculadas a la huella anterior.
        propuestas_vigentes = [
            p for p in st.session_state.altas_propuestas.values()
            if p["documentos_sha256"] == st.session_state.documentos_id
            and p["id_banco"] in candidatos_alta]
        if propuestas_vigentes:
            st.markdown("#### Propuestas preparadas")
            st.dataframe(pd.DataFrame([
                {"Banco":p["id_banco"],"Fecha":p["fecha_banco"],
                 "Importe ARS":float(p["importe"]),
                 "Beneficiario":p["beneficiario"],
                 "Expediente":p["expediente"],"Estado":p["estado"]}
                for p in propuestas_vigentes]),
                hide_index=True,use_container_width=True)
            st.download_button(
                "Descargar propuestas de alta (Excel)",
                exportar_xlsx(preparar_hojas_propuestas(propuestas_vigentes)),
                "IMI_Concilia_Propuestas_Alta.xlsx",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True)
            st.markdown("#### Crear un libro banco ampliado DE TRABAJO")
            incluir_sin_respaldo = st.checkbox(
                "Incluir también propuestas SIN expediente o autorización "
                "cotejada, solo como asientos PENDIENTES de respaldo en "
                "una copia de prueba.",
                value=False, key="alta_libro_permitir_no_verificados")
            listas = [p for p in propuestas_vigentes
                      if incluir_sin_respaldo or (
                          p.get("respaldo_confirmado") and p.get("expediente"))]
            if listas:
                st.caption(
                    "Copia de TRABAJO: se reconstruye A:K, se insertan asientos "
                    "con etiquetas explícitas de respaldo y se proyectan "
                    "saldos posteriores. NO se conservan fórmulas, estilos "
                    "ni otras pestañas. Este Excel no es el libro oficial, "
                    "y reimportarlo NO prueba la conciliación: su cierre "
                    "queda bloqueado como libro de prueba.")
                confirmar_borrador = st.checkbox(
                    "Entiendo que la copia es SOLO PARA PRUEBAS, "
                    "que pierde fórmulas/estilos del libro fuente y que "
                    "su incorporación requiere aprobación institucional.",
                    key="alta_libro_confirma_borrador")
                if confirmar_borrador:
                    try:
                        if not compatible or errores or saldos_errores:
                            raise AltaLibroError(
                                "Se necesita un extracto consistente y "
                                "cuentas verificadas.")
                        hojas_trabajo = construir_libro_ensayo(
                            archivo_l.getvalue(),listas,
                            meta_l=meta_l,
                            documentos_id=st.session_state.documentos_id,
                            permitir_sin_respaldo=incluir_sin_respaldo)
                        st.download_button(
                            "Descargar LIBRO AUMENTADO - BORRADOR (Excel)",
                            exportar_xlsx(hojas_trabajo),
                            "IMI_Concilia_Libro_Aumentado_SOLO_PRUEBA.xlsx",
                            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            use_container_width=True,type="primary")
                        st.info(
                            "Para medir el efecto sobre la conciliación, "
                            "descargá esta COPIA y cargala como Libro banco "
                            "en 02 · Documentos. Eso reinicia las revisiones "
                            "de sesión; exportalas primero. "
                            "El original no se modifica.")
                    except (AltaLibroError,ValueError,TypeError) as exc:
                        st.error(f"No se generó el libro de prueba: {exc}")
            else:
                st.warning(
                    "Las propuestas carecen de expediente o cotejo documental. "
                    "Podés descargar el listado de pendientes o activar "
                    "explícitamente la inclusión como BORRADOR SIN RESPALDO. "
                    "Eso NO equivale a corregir el libro oficial.")
