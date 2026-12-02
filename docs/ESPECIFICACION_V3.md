# IMI Concilia v3 — Especificación de evolución

**Estado:** propuesta funcional y desarrollo experimental en rama `feature/v3-expedientes-bancos`. **No disponible aún como versión productiva.**

## Objetivo

Incorporar creación asistida y auditable de **borradores del libro banco** desde expedientes y comprobantes, lectura de extractos de bancos argentinos e identificación de la entidad, manteniendo la conciliación exacta por reglas y la revisión humana.

## Entrada documental

1. PDF digital: extracción de capa de texto.
2. PDF escaneado e imágenes JPG/PNG/TIFF: OCR cuando no exista texto utilizable.
3. DOCX: texto, tablas y metadatos; archivo DOC antiguo mediante conversión controlada (no ejecución de macros).
4. XLSX, CSV, TXT: lectura estructurada.
5. ODT/EML y otros formatos: incorporar adaptadores específicos tras probar muestras reales; los archivos desconocidos se rechazan informando qué convertir. **No es técnicamente honesto prometer lectura confiable de cualquier formato.**

La extracción documental debe producir valores *y evidencia*: origen del expediente, archivo, página, segmento, fecha de extracción, hash, campo y confianza/alerta de validación. Datos ausentes quedan vacíos; no se inventan.

## Generación de libro banco

Para cada operación, mostrar:

| Campo | Uso |
|---|---|
| Cuenta y banco | Identificación de la cuenta que soporta el movimiento |
| Fecha de ejecución | Fecha de pago/acreditación efectiva, no fecha de emisión de factura |
| Signo e importe / moneda | Movimiento bancario real, con centavos exactos |
| Beneficiario/ordenante y CUIT | Contraparte, cuando se documente |
| Concepto | Descripción y categorización |
| Expediente, orden de pago, comprobante | Trazabilidad |
| Documento y página de respaldo | Justificación del dato extraído |
| Estado | Pendiente / validado / descartado |

**Regla de seguridad:** recibir una factura u orden de pago no acredita por sí solo un débito bancario; exigir comprobante de pago/transferencia o fuente apropiada. No crear asientos automáticos definitivos y no mezclar registros provenientes del extracto con el libro construido, para no conciliar una fuente contra sí misma.

Detección de duplicados: hash de archivo, combinación de cuenta/comprobante/fecha/importe y revisión manual de posibles duplicados. Nunca suprimir silenciosamente.

## Catálogo nacional de entidades

BCRA, nómina de agosto de 2026: **60 bancos** y, por separado, **13 compañías financieras**. Lista en `catalogo_bancos.py` con código de entidad, denominación y alias comerciales.

- Selector: «Detectar automáticamente» + los 60 bancos.
- Identificación conservadora: nombre del banco en la cabecera del extracto y CBU explícita de la cuenta si está presente.
- La CBU tiene 22 dígitos y contiene un código de entidad de tres cifras. Una CBU de una **contraparte** no identifica al banco emisor del extracto.
- Si hay conflicto entre señales: bloquear confirmación hasta revisión.
- Si falta identificación: permitir selección manual y registrar la excepción.
- **Identificar un banco no equivale a poder leer automáticamente sus extractos**: cada layout debe probarse y agregarse al catálogo de parsers con controles de integridad (totales, saldo anterior/final, operaciones).

Fuentes:
- https://www.bcra.gob.ar/sistema-financiero-nomina-de-entidades/?bco=AAA00&tipo=1
- https://www.bcra.gob.ar/archivos/Pdfs/PublicacionesEstadisticas/Entidades/202608e.pdf
- https://www.bcra.gob.ar/clave-bancaria-uniforme-cbu/

Actualización periódica del padrón para evitar entidades desactualizadas.

## JEV

Se propone utilizar JEV para **clasificación acotada** de documentos, selección de candidatos de emparejamiento o priorización de excepciones, una vez validado el contrato real del microservicio y su precisión. JEV no sustituye al OCR ni debe decidir que un pago ocurrió sin respaldo documental.

## Flujo previsto

`Expedientes → texto/OCR → extracción por tipo documental → datos con respaldo → validación humana → borrador de libro banco`

`Extracto → identificación del banco → parser correspondiente → movimientos bancarios → conciliación actual → revisión e informe`

## Validación con Alberto

- Comparar borrador generado con libro banco revisado por el operador.
- Evaluar por separado exactitud de extracción, completitud, falsos movimientos, duplicados, banco reconocido y saldo reconciliado.
- Probar muestras anonimizadas de Banco de Corrientes y Banco Nación antes de intentar los restantes.
- Exigir **cero asientos aceptados automáticamente** y revisión de todas las extracciones dudosas.

## Seguridad

La demo pública vigente es solo para datos ficticios. Los expedientes institucionales se procesarán en infraestructura privada o local autorizada, con acceso restringido, retención definida y registro de auditoría.

## Estado de esta rama (02/12/2026)

- [x] Padrón de 60 bancos (BCRA, agosto de 2026) e identificación preliminar por cabecera/CBU.
- [x] Selector bancario y advertencias ante bancos conflictivos.
- [x] Importación de extractos CSV y XLSX con campos reconocibles (fecha, concepto, importe o débito/crédito).
- [x] Lectura de expedientes PDF digital, DOCX, XLSX, CSV, TXT, JPG, PNG y TIFF.
- [x] OCR opcional para PDF escaneado e imágenes mediante Tesseract español.
- [x] Extracción preliminar por reglas de fecha de ejecución, importe, referencia, expediente y cuenta.
- [x] Alertas de documentos no ejecutados y de duplicados, sin aprobación automática.
- [x] Validación humana y exportación a XLSX de borrador del libro banco con segunda hoja de trazabilidad.
- [x] Documentos de prueba ficticios para descargar y cargar.
- [x] Tests automáticos de proceso documental, exportación y reconocimiento tabular.
- [ ] Adaptar PDFs reales de Banco Corrientes y Banco Nación; luego incorporar lectores específicos por otros bancos.
- [ ] Incorporar un modelo inteligente de extracción y evaluar exactitud frente a las reglas.
- [ ] Conectar JEV cuando se verifiquen su API real, credenciales y disponibilidad del servicio.
- [ ] Calibrar la generación de libro con documentación institucional anonimizada y validación de Alberto.
- [ ] Endurecer almacenamiento, trazabilidad de aprobaciones, perfiles y seguridad institucional para uso real.

### Restricciones

El sistema procesa una propuesta de operación por página o documento lógico. No interpreta todavía múltiples asientos en una sola página. Requiere identificación explícita de ejecución para proponer un movimiento; no deduce pagos desde órdenes de pago o facturas. El OCR puede fallar en escaneos deteriorados. El usuario debe corroborar los datos y nunca cargar información real en la demo pública.

### Ejecución de OCR

En Windows se instala Tesseract OCR y el idioma español por separado; `pytesseract` es solo la interfaz Python. En Streamlit Community Cloud el archivo `packages.txt` solicita `tesseract-ocr` y `tesseract-ocr-spa`; esto requiere validar efectivamente el despliegue del entorno y permisos.
