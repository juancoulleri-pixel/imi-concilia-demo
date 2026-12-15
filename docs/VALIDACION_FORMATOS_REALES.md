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
  hasta tres días de desfase. Las sugerencias NO modifican estados, ni
  certifican o aprueban conciliaciones.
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
