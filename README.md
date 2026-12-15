# IMI Concilia · Demo web

**Gobierno de Corrientes · IMI · lab.IA**

> **PROTOTIPO DE DEMOSTRACIÓN**. La identificación gráfica es una propuesta, no un aval institucional oficial. Solo utilizar datos ficticios. No subir información financiera real, personal ni reservada a una demo pública.

**IMI Concilia** compara movimientos de extractos bancarios PDF con un libro banco Excel y señala coincidencias, diferencias de fecha o importe y movimientos pendientes para su revisión. El MVP no se conecta a bancos ni a SIIF y no registra pagos, asientos ni aprobaciones oficiales.

## Demo sin instalar Python

Este repositorio está preparado para desplegarse en **Streamlit Community Cloud**.

1. Ingresar a https://share.streamlit.io y acceder con una cuenta vinculada a GitHub.
2. Seleccionar **Create app → Yup, I have an app**.
3. Repository: juancoulleri-pixel/imi-concilia-demo
4. Branch: main
5. Main file path: app.py
6. Advanced settings → **Python 3.13**.
7. Elegir un subdominio disponible y pulsar **Deploy**.

**El usuario final solo necesita un navegador.** No debe instalar Python. La dirección pública definitiva se obtiene después del despliegue y debe verificarse antes de compartirla.

## Cómo probarla

En la barra lateral de la demo se generan **cuatro pares de documentos completamente ficticios** para descargar y volver a cargar en la pestaña **Documentos**. No se almacenan en archivos binarios del repositorio; se generan en memoria mediante generar_demo.py.

| Caso | Resultado esperado |
| --- | --- |
| 1 · Cuenta 15, exacto | 6 movimientos conciliados |
| 2 · Cuenta 16, diferencias | 3 exactos, 1 revisar fecha, 1 revisar importe, 2 pendientes |
| 3 · Cuenta 17, pendientes | 3 exactos, 1 revisar importe, 2 pendientes |
| 4 · Cuentas diferentes | Bloqueo de conciliación |

El usuario puede revisar resultados, registrar observaciones y descargar dos **borradores no aprobados**: un Excel de movimientos y un informe PDF.

## Estructura del proyecto

- app.py: interfaz de usuario Streamlit.
- core.py: lectura y control de cuentas y motor de conciliación.
- generar_demo.py: creación en memoria de 4 pares PDF/Excel sintéticos.
- reportes.py: exportación de borradores.
- assets/logo.svg: logotipo vectorial propuesto.
- requirements.txt: dependencias necesarias.
- .python-version: versión recomendada de Python.
- .streamlit/config.toml: configuración visual.
- .github/workflows/tests.yml: pruebas automáticas en GitHub Actions.
- tests/test_demo.py: validación de lectura, conciliación y reportes.

## Ejecutar localmente con Python 3.13

En PowerShell:

~~~powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
~~~

Abrir http://localhost:8501.

## Límites de esta versión

El lector PDF es compatible con el **formato digital de los documentos de prueba** y no garantiza compatibilidad universal con extractos de otros bancos. El motor no debe utilizarse como conciliación definitiva sin validación. La revisión queda en la sesión actual, sin persistencia centralizada. El OCR de comprobantes queda fuera del MVP principal, reservado para una fase futura.

## Rama experimental v3 (feature/v3-expedientes-bancos)

Esta rama es una **prueba de concepto**, no una implementación de uso institucional.
La demo publicada desde `main` no incorpora estos cambios.

**Novedades:**
- Selector de los 60 bancos del padrón BCRA (agosto de 2026), identificación preliminar de entidad por cabecera/CBU.
- Carga de extractos PDF de la maqueta actual, y de CSV/XLSX con encabezados de fecha e importe reconocibles.
- Pestaña 05: importar comprobantes PDF, DOCX, XLSX, CSV, TXT e imágenes.
- OCR opcional para PDF escaneado e imágenes (Tesseract español).
- Candidatos de pago/ingreso con trazabilidad al archivo y página de origen, duplicados y controles de estado.
- Descarga de un libro banco Excel **preliminar** luego de revisión humana; puede reimportarse para conciliar.
- Ejemplos ficticios de comprobantes descargables.

**Probar la pestaña 05:**
1. Seleccionar rama `feature/v3-expedientes-bancos` para un despliegue de prueba aislado.
2. Abrir «05 · Generar libro banco» y confirmar que se utilizarán exclusivamente archivos ficticios.
3. Descargar los comprobantes de ejemplo (dos operaciones ejecutadas y una orden pendiente).
4. Subir los documentos, revisar fecha, importe, cuenta y concepto; validar solamente los dos comprobantes ejecutados.
5. Descargar el libro banco borrador y cargarlo en la pestaña «02 · Documentos» junto con un extracto del mismo período y cuenta.

**OCR en Windows:** además de `pip install -r requirements.txt`, instalar Tesseract OCR con idioma español y añadirlo al PATH. Python solo no instala ese motor.

**OCR en Streamlit Cloud:** `packages.txt` solicita `tesseract-ocr` y `tesseract-ocr-spa`; es necesario comprobar la instalación en el despliegue.

**Límites pendientes:** no existen lectores para los PDF reales de los 60 bancos; no hay extracción con un modelo IA ni conexión real con JEV. Cada página o documento aporta como máximo una propuesta de operación; múltiples movimientos requieren parsers especializados. El sistema no debe elaborar un libro definitivo ni tratar órdenes de pago o facturas como pagos consumados.

Especificación: [docs/ESPECIFICACION_V3.md](docs/ESPECIFICACION_V3.md).

## Docker — v3 sin JEV

Esta rama incluye `Dockerfile` y `compose.yaml` para ejecutar Streamlit con Python 3.13 y OCR Tesseract en español **sin instalar Python localmente**. Docker no conecta JEV.

~~~powershell
git clone --branch release/v3-sin-jev --single-branch https://github.com/juancoulleri-pixel/imi-concilia-demo.git
cd imi-concilia-demo
docker compose up --build -d
~~~

Abrir http://localhost:8501 en la PC. Para ver los registros, ejecutar `docker compose logs -f`; para apagar, `docker compose down`. El contenedor está asociado solo a 127.0.0.1 por seguridad.

[Guía de Docker, OCR y despliegue privado](docs/DESPLIEGUE_DOCKER.md).

## Validación experimental de formatos institucionales (rama feature/v3-formatos-reales)

Incluye adaptadores para extractos PDF digitales y para la hoja principal de los libros banco institucionales, con retenciones separadas, alertas de saldos y sugerencias de agrupaciones 1:N. No utiliza JEV ni modifica asientos, no aprueba conciliaciones y no introduce datos institucionales en el repositorio.

Para mantener la v3 estable en el puerto 8501, esta rama utiliza **otro contenedor** en **http://localhost:8502**; es necesario habilitar explícitamente la variable de entorno **IMI_ENTORNO_PRIVADO=true** únicamente en una instalación local autorizada y sin acceso de Internet. Esta variable no es autenticación ni un control de seguridad de red.

Instrucciones: [docs/VALIDACION_FORMATOS_REALES.md](docs/VALIDACION_FORMATOS_REALES.md).
