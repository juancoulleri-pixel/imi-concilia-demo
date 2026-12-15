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
