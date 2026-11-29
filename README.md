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
