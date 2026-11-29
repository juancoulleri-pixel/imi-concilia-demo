# Arquitectura resumida

## Flujo del MVP

1. Cargar extracto bancario PDF.
2. Cargar libro banco Excel.
3. Verificar compatibilidad de cuenta.
4. Ejecutar motor de conciliación.
5. Clasificar resultados.
6. Registrar revisión operativa.
7. Exportar borradores.

## Componentes

- **Interfaz**: Streamlit.
- **Procesamiento**: Python.
- **Lectura PDF**: pdfplumber.
- **Lectura Excel**: pandas + openpyxl.
- **Reportes**: reportlab + generador OOXML simple.

## Futuro opcional

- OCR de comprobantes como complemento externo.
- Nuevos adaptadores de extracto para otros bancos.
- Integración con repositorios documentales institucionales.