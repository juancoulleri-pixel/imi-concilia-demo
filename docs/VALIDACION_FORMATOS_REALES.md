# Validación local de IMI Concilia: formatos reales

**Rama experimental**: feature/v3-formatos-reales (sin JEV).
No reemplaza las ramas main ni release/v3-sin-jev.

## Funciones ya incorporadas

- Lector de extracto PDF digital de movimientos bancarios: fechas, importes,
  saldos, descripción, cuenta y período. Recorre múltiples páginas, soporta
  el orden ascendente o descendente y verifica la cadena de saldos.
- Lector de la hoja principal de libro banco institucional: Fecha, Beneficiario,
  Débitos, Créditos, Retenciones, Saldo y Expediente.
- Filtrado al mes y año del extracto. Retenciones fuera de la conciliación
  automática, con avisos de inconsistencias y fechas de otro mes intercaladas.
- Sugerencias agrupadas 1:N para varios movimientos bancarios pendientes de
  un mismo día que suman exactamente un asiento pendiente del libro, con
  hasta tres días de desfase. Además de pagos del mismo signo, admite
  **sumas netas con débitos y créditos** (p. ej. pagos de becas con un abono
  compensatorio). Muestra cantidades y subtotales por signo.
  **La coincidencia neta NO demuestra que el crédito sea una devolución**:
  puede pertenecer a otro concepto. El revisor debe cotejar los comprobantes
  y confirmar la vinculación antes de aceptar la sugerencia. No se realizan
  conciliaciones ni aprobaciones automáticas.
- Compatibilidad con la maqueta original y los cuatro casos ficticios.

## Ejecutar sin modificar la v3 estable

La instalación estable permanece en http://localhost:8501.

Abrir PowerShell y ejecutar:

    cd C:\Users\Elecciones
    git clone --branch feature/v3-formatos-reales --single-branch https://github.com/juancoulleri-pixel/imi-concilia-demo.git imi-concilia-v3-validacion
    cd imi-concilia-v3-validacion
    $env:IMI_ENTORNO_PRIVADO = "true"
    docker compose up --build -d

Abrir http://localhost:8502 (contenedor imi-concilia-v3-validacion).

El puerto queda publicado exclusivamente en 127.0.0.1. Esta configuración
requiere que la PC esté autorizada para tratar la documentación institucional.
La variable IMI_ENTORNO_PRIVADO habilita el modo de evaluación, pero
NO reemplaza autenticación, redes protegidas, HTTPS ni autorización oficial.
Nunca habilitar este modo en Streamlit Community Cloud.

Para detener solo el contenedor de validación, desde su carpeta:

    docker compose down

## Procedimiento de prueba

1. Confirmar que se trata de documentación de una cuenta y un mes autorizados.
2. Cargar PDF del extracto y Excel del libro en la pestaña 02 - Documentos.
3. Validar el número de operaciones, los saldos y las cuentas antes de
   interpretar el resultado. El sistema detecta y avisa inconsistencias.
4. En 03 - Conciliación, revisar coincidencias individuales y por separado
   las sugerencias de agrupación de operaciones, que permanecen pendientes.
5. Comparar cada caso con la conciliación manual del responsable.
6. Registrar errores, agrupaciones rechazadas, importes, tiempos y causas
   antes de decidir cambios adicionales.

## Soporte documental de pagos masivos (becas)

Para los pagos de becas, el respaldo puede ser un **expediente administrativo**
con resolución, acto de autorización y **nómina de beneficiarios e importes**.
No se exigen recibos individuales de transferencia si el procedimiento
administrativo no los produce.

La verificación del operador debe cotejar:
- Resolución y nómina (período de becas, total, cantidad y distribución de
  importes; identificación de beneficiarios cuando la información bancaria
  lo permita).
- Extracto bancario (fechas y movimientos realmente debitados/acreditados).
- Libro banco (registro global y período contable).
- Devoluciones o créditos compensatorios, que **no deben presumirse** como
  reversos sin revisar su origen.

Distinguir **comprobante de contabilidad del gasto** (autorización o registro
del gasto) de **constancia de transferencia bancaria ejecutada**. La
primera no sustituye la segunda; el extracto provee evidencia de movimientos,
pero si carece de CBU/identificadores de destino no permite verificar por sí
solo cada beneficiario individual. Una nómina con igual conjunto de montos
es evidencia de consistencia, no prueba de titularidad del destino.

El expediente de referencia y las observaciones se registran como texto del
operador: el PDF sensible **no se carga al repositorio GitHub ni a la demo
pública**. El OCR y la comparación automática de nóminas escaneadas quedan
pendientes de homologación con la oficina usuaria.

## Validación humana de agrupaciones (nueva etapa)

En la pestaña **03 · Conciliación**, la sección
**Revisión de conciliaciones agrupadas** ahora permite:

1. Desplegar el detalle de movimientos de cada grupo (fecha, importe,
   referencia, descripción). Revisar la correspondencia real de todos ellos
   contra los documentos pertinentes; **una suma igual no alcanza para
   afirmar que pertenecen a un mismo pago**.
2. Indicar el **revisor declarado**. Esta app todavía **NO autentica** la
   identidad y no registra aprobación institucional.
3. Abrir el detalle del grupo. En **Decisión del grupo**, seleccionar
   explícitamente **Validada por operador** o **Rechazada** (el valor
   predeterminado **Pendiente** no valida nada). Ingresar nombre del revisor
   y una observación que indique la evidencia consultada.
4. Para validar, marcar la declaración explícita de que se contrastó
   la evidencia de **todos** los movimientos. Luego elegir
   **Guardar decisión del grupo**. Un mensaje verde confirma el guardado;
   si faltan datos, se muestra el motivo del rechazo del formulario. Si hay conflictos,
   importes alterados, fechas fuera de ventana o cuentas/saldos
   incompatibles, la confirmación se rechaza.
5. Consultar los indicadores adicionales: grupos validados,
   movimientos bancarios vinculados y pendientes restantes.
   **Las coincidencias exactas originales NO se alteran.**
   La sección **Qué movimientos siguen pendientes** muestra ID, fecha,
   importe, descripción y referencia de cada movimiento aún sin vincular.
   El botón **Descargar pendientes restantes (Excel)** genera localmente
   dos hojas separadas: Solo_extracto y Solo_libro.
6. Ir a **04 · Informe** y descargar PDF o Excel. El Excel incorpora hojas
   **Agrupaciones**, **Detalle_grupos** y **Historial_grupos**.
   Los campos de identificación del revisor son declarados, no
   autenticados. El documento es siempre borrador no aprobado.

Para el caso observado de julio, tras verificar y confirmar la agrupación
de **50 transferencias con un asiento de libro**, lo esperado es que
el indicador adicional muestre 50 movimientos bancarios vinculados
y 52 pendientes bancarios por revisar, mientras las métricas originales
de conciliaciones exactas mantienen el valor 4.

**Persistencia:** la aplicación conserva las decisiones únicamente en
memoria de sesión de Streamlit. Antes de cerrar, descargar el Excel
con el historial si necesitás conservar una evidencia de la prueba.
No hay una base de datos institucional, una firma digital ni un servicio
de autorización. Al cambiar cualquiera de los dos archivos, el historial
de esa pareja se reinicia deliberadamente.

## Estado operativo después de las validaciones

Las conciliaciones 1:N confirmadas por el operador ya **no aparecen como
«Pendiente banco» o «Pendiente libro»**. El sistema calcula el estado actual
desde las confirmaciones válidas, sin modificar el algoritmo original:

- Coincidencias individuales: **Conciliado exacto**.
- Movimientos bancarios y asientos incluidos en agrupaciones confirmadas:
  **Conciliado por agrupación**.
- Movimientos que siguen sin vincular: **Pendiente banco** o
  **Pendiente libro** (en pantalla: «Solo en extracto»/«Solo en libro»).

El resumen principal de 03 - Conciliación muestra los **pendientes actuales**.
El diagnóstico original permanece en un panel desplegable de auditoría.
El Excel descargado desde 04 - Informe refleja la misma información:
«Movimientos» muestra el **Estado actual**, «Por_revisar» contiene
**únicamente los casos que todavía necesitan intervención** y en las
columnas finales de «Movimientos» se guarda el estado inicial del motor,
ID del grupo y asiento vinculado.

**Ejemplo sintético de cobertura completa:** 106 movimientos del banco,
cuatro coincidencias individuales y 102 movimientos bancarios de
agrupaciones validadas ⇒ **0 pendientes**. Los dos asientos de libro
vinculados por grupos se contabilizan aparte: no deben sumarse a los 106
movimientos bancarios.

La vista es una conciliación **experimental revisada por operador**;
no constituye una aprobación institucional ni certificación contable.
Al revocar una validación los movimientos recuperan su estado pendiente
tanto en pantalla como en los nuevos reportes.

## Cotejo de una nómina escaneada (nuevo)

La pestaña **06 · Expediente y nómina** se habilita **solo** en una
instalación institucional autorizada, con IMI_ENTORNO_PRIVADO=true.

1. Cargar el extracto bancario y el libro banco del período.
2. Abrir **06 · Expediente y nómina** y cargar el PDF del expediente
   (máximo 15 MB, 75 páginas).
3. Identificar **las páginas de UNA misma nómina**. La opción
   «Buscar páginas candidatas automáticamente» aplica OCR local a los
   encabezados, sin asegurar que pertenezcan al mismo mes. Revisar
   la resolución y el período antes de seleccionar.
4. Indicar las páginas (ejemplo: 27-28) y presionar
   **Extraer importes de estas páginas**. Se usa Tesseract local
   para leer la columna monetaria de las tablas escaneadas.
5. Revisar **todas las filas, no solamente las vacías**. En una
   prueba local con el escaneo aportado se detectaron 50 filas, pero
   el OCR solo interpretó preliminarmente 36 importes; algunos de
   esos valores pueden estar mal leídos. **Nunca se aprueban
   automáticamente**. Corregir los importes contra el PDF y dejar
   constancia de la revisión.
6. Seleccionar un grupo de conciliación (asiento de libro). El cotejo
   compara la distribución de importes autorizados contra los débitos
   bancarios del grupo, respetando importes repetidos. Los créditos
   se tratan por separado: no se presume que sean devoluciones.
7. Descargar Excel o PDF de cotejo de la pestaña 06. El Excel general
   de la pestaña 04 incorpora hojas Cotejo_nomina, Importes_nomina
   y Diferencias_nomina si se realizó un cotejo asociado a ese par
   de documentos.

La extracción no almacena nombres, DNI, CUIT, CUIL ni CBU de los
beneficiarios; solo página, índice de lectura e importes.
Una igualdad de importes **no prueba identidad del destinatario**
cuando el extracto no incluye identificadores de los receptores.
No se modifica el libro banco, no se ordenan pagos ni se aprueba
la conciliación. Las revisiones se conservan únicamente en la sesión
hasta exportar.

**Limitación técnica:** el detector requiere tablas con bordes y
la columna de montos situada hacia la derecha. En documentos deteriorados
o diseños diferentes puede fallar; la revisión manual es obligatoria.

## Reconocimiento automático del banco y reversos potenciales

La entidad se identifica de modo conservador, con fundamento visible:

1. **CBU del titular en cabecera**: se valida la longitud de 22 dígitos y
   los dos dígitos verificadores (BCRA, ponderador 9713). No utilizar
   CBU de beneficiarios, destinatarios o líneas de transferencias.
2. **Registro PRIVADO de cuentas institucionales verificadas**: cuando
   un PDF no trae CBU o nombre del banco pero sí la cuenta completa,
   el operador selecciona la entidad en 02 · Documentos, coteja su
   constancia y marca el control antes de pulsar
   «Registrar cuenta verificada en esta PC».
   La próxima carga identifica esa cuenta automáticamente.
3. **Nombre textual de la entidad en cabecera**.
4. **OCR local del logotipo en la primera página**: hay PDFs cuyo encabezado
   visual incluye un logotipo o nombre bancario dibujado como gráficos
   vectoriales o imagen, que no aparece en el texto extraíble. La app
   renderiza exclusivamente el margen superior izquierdo de la página
   inicial, utiliza Tesseract en español y coteja el nombre detectado
   con el catálogo de entidades. No lee transferencias ni datos del
   cuerpo del extracto para detectar la entidad.
5. **Firma de formato PDF**: sirve para reconocer cómo leer movimientos,
   pero NO acredita por sí sola el banco emisor.

Si CBU, registro, texto y logo se contradicen, el sistema muestra
**conflicto**, no elige arbitrariamente una entidad.

**Validación específica del formato BanCo:** en la muestra institucional
de julio, mayo y agosto el logotipo visible muestra «BanCo — El Banco de
Corrientes», pero ese texto NO se obtiene con la extracción textual del
PDF. El OCR de la zona del logo sí reconoce la denominación y permite
asociarla al código 094 sin registrar previamente la cuenta en el
volumen privado. El registro sigue siendo un mecanismo alternativo
y de corroboración, no un prerrequisito.

La detección visual solo identifica bancos con denominación OCR
suficientemente reconocible; no hay reconocimiento universal de
todos los logos ni entrenamiento de redes neuronales.

En Docker experimental el registro se guarda como
/app/private/cuentas_institucionales.json en un volumen privado local
denominado imi_concilia_cuentas. Ni el JSON ni las cuentas se versionan.
El contenedor persiste el registro al reconstruirse. Si se utiliza
docker compose down -v se destruye el volumen y se pierden las
asociaciones. No compartir ni exportar este volumen fuera de
instalaciones autorizadas. La identidad de quien registra la
cuenta no está autenticada en esta demo.

Si el documento solo permite identificar la cuenta titular
pero no hay CBU o texto de banco, **primero** elegir manualmente el
banco y registrar la asociación verificada. El sistema no deduce
que una cuenta cuyo número comienza en 099 sea del banco 094:
son identificadores de naturaleza distinta.

### Posibles compensaciones y reversos

Al crear propuestas de agrupación 1:N, IMI Concilia busca pares de
débito/crédito del mismo importe absoluto y fechas compatibles.

- Una **referencia distintiva compartida** aporta evidencia reforzada,
  pero sigue requiriendo revisión humana.
- Sin referencia fiable, solo sugiere un par cuando **fecha e importe
  coinciden**; la evidencia es débil. Los valores vacíos o referencias
  como 0 no se consideran válidos para afirmar el mismo origen.
- Si hay más de un débito candidato o crédito posible, se etiqueta
  **ambiguo** y no se selecciona arbitrariamente.
- No altera el neto ya conciliado ni aprueba que el crédito sea una
  devolución.

La pestaña 03 muestra **Posibles reversos y compensaciones**.
El Excel del informe incorpora **Compensaciones_posibles** y el PDF
explicita que las coincidencias no están acreditadas.

## Agosto 2026: diagnóstico sin introducir emparejamientos falsos

Se añadió un módulo independiente, revision_pendientes.py, sin cambiar
el motor de coincidencias exactas de core.py:

- **Bloques N:N con importes repetidos:** si banco y libro contienen
  igual importe, fecha y multiplicidad (por ejemplo dos pagos de un mismo
  valor en cada fuente), se presenta el conjunto completo. No se asigna
  arbitrariamente cuál transferencia corresponde a qué beneficiario.
  Se requiere revisión humana, con observación y responsable declarado.
- **Desfase de fecha:** las propuestas únicas que core.py clasifica como
  Revisar fecha pueden documentarse expresamente. No se convierten en
  coincidencias exactas automáticamente.
- Los cambios tienen un registro reversible, enlazado a la huella del
  par de documentos, con exportación en las hojas
  Casos_complementarios e Historial_complementarios.
- **Bloqueo de cierre:** si el libro tiene inconsistencias de saldo,
  asientos de otros meses intercalados, cuentas no verificadas u otras
  advertencias bloqueantes, los nuevos casos se pueden visualizar,
  pero NO se pueden confirmar como conciliados. En agosto hay que
  aclarar esos problemas con la oficina usuaria primero.
- **Estado efectivo:** los formularios verificados actualizan la lista
  operativa y la hoja Por_revisar, sin cambiar el core.py ni los
  movimientos originales. Al revocar una revisión reaparecen los
  pendientes. La relación N:N no demuestra identidad individual.

En **02 · Documentos** se muestran los detalles calculados por fila:
saldo anterior, créditos, débitos, retenciones, saldo esperado,
saldo registrado y diferencia, además de las fechas fuera del período
y las retenciones aisladas. En el Excel se exportan Saldos_observados,
Retenciones_aisladas y Fechas_intercaladas. Nunca se corrige el libro
fuente automáticamente.

### Período de las becas

En 03 · Conciliación el operador puede declarar **naturaleza del
pago** (Becas, Proveedores, Honorarios, etc.) y **período del beneficio**
(MM/AAAA) para cada lote 1:N. Son datos documentales, no predicciones
basadas en fecha bancaria, cantidad ni importe. Por ejemplo, las
transferencias ejecutadas en agosto no demuestran por sí solas a qué
período del beneficio corresponden. El expediente y la nómina son la
fuente de ese dato. La etiqueta y su historial se exportan en las
hojas Agrupaciones e Historial_grupos.

### Control del total autorizado en el OCR

En 06 · Expediente y nómina puede indicarse el total autorizado
según resolución. Una nómina NO podrá marcarse revisada si tiene
filas incompletas, si no se declaró el total autorizado o si la suma
de los importes corregidos difiere de ese total. Un OCR que lee una
fila de 450000 como 50000 debe disparar una diferencia de 400000
antes de registrar la revisión. La comparación aritmética sigue sin
acreditar la identidad de los beneficiarios ni ejecución bancaria.

## Validación operativa parcial y cierre mensual (agosto)

Un error aislado del libro registrado más adelante en el mes no debe
impedir que el operador contraste un lote de transferencias anterior,
pero NO puede liberar la aprobación/cierre del mes.

El control conservador se aplica POR LOTE:

- **Siempre se bloquea** si las cuentas no coinciden, hay errores de
  importación o el saldo del EXTRACTO bancario es inconsistente.
- Si el libro tiene diferencias de saldo o fechas fuera de mes
  intercaladas, se localiza el momento de riesgo. Para un asiento con
  fecha errónea de otro mes, se considera la fecha más temprana de los
  registros vecinos *del mes seleccionado*, no su fecha errónea.
  Una anomalía sin contexto temporal verificable bloquea cualquier
  validación parcial.
- Solo un lote cuyas fechas de banco Y libro sean **anteriores** a
  la primera incidencia puede registrarse como **validación operativa
  parcial**, después de comprobar suma, exclusividad y expediente/nómina.
  Si el lote ocurre el mismo día de la incidencia o después, se bloquea.
- El operador declara el concepto del lote y el período de beneficio
  por separado de la fecha bancaria. Para agosto el asiento de becas
  del 05/08 antecede a las anomalías del libro posteriores, por lo que
  se podrá revisar SIN certificar los saldos del mes.
- Los grupos confirmados constan como operaciones vinculadas y
  reducen los pendientes operativos. El informe y el historial
  incorporan el alcance **OPERATIVA PARCIAL - NO CIERRA MES** y
  las salvedades. Las discrepancias del libro y sus filas no cambian.

El **CIERRE MENSUAL** sigue BLOQUEADO mientras permanezcan las
incidencias de saldo, fechas intercaladas u otros problemas de fuente,
**incluso si todos los movimientos individuales están vinculados**.
No existen firma, aprobación contable ni autenticación institucional
en este prototipo. Los casos N:N y diferencias de fecha posteriores al
primer problema del libro permanecen bloqueados y no se resuelven
automáticamente.

**Procedimiento de prueba:** volver a cargar agosto, abrir 03 y revisar
L002 (50 movimientos) con el expediente correcto. Confirmar con
observaciones y responsable declarado. Comprobar que el lote deja de
figurar como pendiente, mientras el aviso CIERRE MENSUAL BLOQUEADO y
las hojas Saldos_observados / Fechas_intercaladas siguen presentes.
Revocar la decisión y verificar que los 50 movimientos reaparezcan.

## Honorarios con fechas bancarias diferentes y alta de asientos faltantes

### Pagos N:N de un mismo beneficiario con desfase

IMI Concilia puede proponer, sin confirmar, un bloque donde:
- existen al menos dos asientos del mismo día e importe en el libro;
- existen igual cantidad de movimientos bancarios del mismo importe;
- los débitos se ejecutaron entre el día contable y los dos días posteriores;
- las descripciones sugieren el mismo beneficiario, sin concluir identidad.

Por ejemplo, dos honorarios autorizados el 18/08 y ejecutados el 18/08
y el 19/08. Deben seguirse cotejando los expedientes de cada obligación.
El motor exacto original no se modifica. Los bloques duplicados sin
desfase continúan usando el flujo N:N ya existente.

### 07 · Incorporar pendientes al libro

**Solo modo privado.** Esta pestaña lista exclusivamente los movimientos
que siguen **Solo en extracto** luego de considerar los grupos validados
y los casos complementarios. Nunca modifica el archivo institucional.

1. Elegí el movimiento que falta en el libro. Los importes y fechas
   bancarias no son editables; sí se puede declarar una fecha contable
   del mismo mes, con diferencia máxima de 3 días.
2. Completá beneficiario/concepto, revisor y explicación de la omisión.
   Indicá el expediente administrativo si existe.
3. Marcá «Verifiqué el expediente y la autorización» **solo si realmente
   se cotejó el respaldo**. Si falta, la propuesta se guarda como
   «Pendiente de respaldo».
4. Descargá **Propuestas de alta (Excel)**: es una hoja de investigación,
   no un asiento que se incorpora oficialmente.
5. Para un libro de trabajo, la opción normal incluye solamente
   propuestas con expediente y respaldo revisado. Excepcionalmente podés
   habilitar **Incluir SIN respaldo**, con confirmación explícita.
   El asiento se incorpora en un Excel de prueba **etiquetado**
   «ALTA DE PRUEBA SIN RESPALDO - NO APROBADA».
6. El Excel de trabajo usa A:K compatibles con el importador,
   inserta los movimientos por fecha y proyecta los saldos posteriores.
   Incorpora las hojas Altas_propuestas, Auditoria_saldos,
   Fuente_original_A_K y Advertencias. **No preserva fórmulas,
   estilos ni otras hojas del libro institucional.**
7. Si reimportás el libro de prueba en 02 · Documentos, Concilia
   reconoce el marcador de los asientos propuestos y **bloquea el cierre
   mensual y nuevas validaciones parciales**, aunque la coincidencia
   aritmética del pago aparezca ahora exacta. No falsificar una
   conciliación independiente generando su contraparte desde el banco.

**Nunca reemplazar el libro oficial por el borrador**. El asiento
de Bosco u otro movimiento no documentado requiere el procedimiento
administrativo de verificación/incorporación a cargo de la oficina
competente. La app solo prepara propuestas auditables.

## Incorporación asistida de movimientos sin asiento

En la pestaña **07 · Incorporar pendientes al libro** se pueden registrar
propuestas para movimientos **únicamente del extracto** sin asiento en el
libro. Está disponible solo en Docker privado autorizado.

1. Seleccionar un movimiento bancario pendiente. Si ya existe un asiento
   de igual importe con fecha a tres días o menos, la app **bloquea el alta**
   para evitar crear una duplicación accidental. Primero revisar el caso
   como desfase o agrupación.
2. Registrar beneficiario/concepto, fecha contable, expediente si se dispone,
   revisor y explicación documental. El importe y la fecha del extracto
   permanecen inalterables. Sin expediente, la propuesta se conserva
   **pendiente de respaldo**.
3. Descargar el listado de propuestas (Excel) sin modificar el libro.
4. Opcionalmente generar un **LIBRO AUMENTADO - BORRADOR** para ensayo.
   Si no hay expediente, se requiere activar explícitamente la opción de
   incluir propuestas sin respaldo y luego una segunda confirmación.
   La columna K identifica inequívocamente cada asiento creado desde el
   extracto como ALTA DE PRUEBA SIN RESPALDO / CON RESPALDO,
   siempre NO APROBADA.
5. La copia **reconstruye** la hoja A:K y proyecta los saldos desde la
   primera alta. **NO preserva** el formato, las fórmulas, las otras
   pestañas ni la validez contable del archivo original. Incluye hojas
   con propuestas, auditoría de saldos, valores de la fuente y avisos.
6. Al reimportar un borrador a IMI Concilia, el parser reconoce las filas
   de ALTA DE PRUEBA; las coincidencias generadas por esos asientos se
   marcan **Alta propuesta desde extracto (no aprobada)**. No se contabilizan
   como conciliación independiente ni habilitan el cierre mensual.
   Requieren registrar el asiento formalmente, fuera de este prototipo,
   con la documentación y el procedimiento institucional correspondiente.

**Caso de prueba:** el movimiento ficticio equivalente a un débito bancario
sin asiento se puede proponer aun sin expediente, pero no debe desaparecer
de los pendientes tras importarse el libro de ensayo. El original se
conserva inalterado. Nunca cargar datos institucionales en la demo pública.

### Honorarios en dos fechas

Se conserva el algoritmo previo de coincidencia exacta y de bloque N:N
de mismo día. Se añadió detección de N:N con **fecha de ejecución en banco
de hasta dos días después de la fecha del libro**, solo si coinciden
cantidad, importe y un nombre normalizado compatible. La correspondencia
es una **sugerencia operativa**: no asigna cada transferencia a un
expediente ni confirma identidad. Una revisión documentada sigue siendo
obligatoria para considerar los movimientos vinculados.

## Límites actuales

- Máximo 12 MB por PDF/Excel de extracto y libro.
- Los documentos escaneados requieren OCR; algunos expedientes pueden superar
  los límites documentales y necesitan procesamiento controlado distinto.
- No resuelve arbitrariamente pagos repetidos del mismo importe.
- No asume que las retenciones coincidan con movimientos bancarios.
- No aprueba contabilidad ni se conecta a SIIF.
- Las diferencias en saldos de la hoja principal deben evaluarse con el
  operador antes de emitir una conciliación definitiva.

## Pruebas automatizadas

    python -m pytest -q tests/test_formatos_reales.py

Los tests se generan con cuentas y operaciones completamente ficticias.
Ninguno de los documentos institucionales se incorporó a este repositorio.
