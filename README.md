# IMI Concilia — demo interactiva

**Gobierno de Corrientes · IMI · lab.IA · propuesta de identidad visual**

> **PROTOTIPO DE DEMOSTRACIÓN**. No es un sistema institucional homologado. No contiene conexiones con bancos, SIIF ni credenciales reales. Los números de cuenta y movimientos incluidos son **ficticios**. No cargar información real o reservada en la demo pública.

**IMI Concilia** es un MVP de conciliación bancaria asistida: compara un extracto PDF con un libro banco Excel y propone resultados para que una persona los revise.

## ¿Qué permite probar?

- Subir un extracto bancario PDF digital compatible con el formato de ejemplo.
- Subir un libro banco Excel con el formato institucional de once columnas.
- Controlar si ambos documentos corresponden a la misma cuenta.
- Identificar coincidencias exactas, posibles diferencias de fecha e importe, resultados ambiguos y pendientes.
- Registrar confirmaciones, rechazos y observaciones del operador (solo durante la sesión).
- Exportar un **borrador Excel** y un **informe PDF preliminar**; no se emiten aprobaciones contables.

### Casos de prueba incluidos

| Caso | PDF + Excel | Resultado esperado |
|---|---|---|
| 1 · Cuenta 15 | `Caso1_...` | 6 coincidencias exactas |
| 2 · Cuenta 16 | `Caso2_...` | 3 exactas, 1 revisar fecha, 1 revisar importe, 2 pendientes |
| 3 · Cuenta 17 | `Caso3_...` | 3 exactas, 1 revisar importe, 2 pendientes |
| 4 · Cuentas incompatibles | `Caso4_...` | Bloqueo: cuenta 16 vs. cuenta 15 |

Los 8 archivos están en `ejemplos/` y también se descargan desde la barra lateral de la aplicación.

## Abrir como demo pública desde cualquier navegador

Se recomienda **Streamlit Community Cloud**. El visitante no instala Python ni ejecuta comandos. El servidor de Streamlit corre la aplicación y entrega una URL de tipo `https://...streamlit.app`.

1. Crear un repositorio en GitHub y subir **el contenido de esta carpeta** a la raíz del repositorio. `app.py` y `requirements.txt` deben quedar en el nivel principal, no en una subcarpeta.
2. Ir a https://share.streamlit.io y seleccionar **Create app** → **Yup, I have an app**.
3. Seleccionar el repositorio, la rama `main` y el archivo principal **`app.py`**.
4. En **Advanced settings**, seleccionar **Python 3.13**. La versión de Python del servidor se elige al desplegar.
5. Elegir una URL, pulsar **Deploy** y compartir el enlace resultante. No incluir datos reales en una demo pública.

No hay URL pública hasta que se realice el despliegue en Streamlit.

## Ejecutar localmente (desarrolladores)

Este MVP se preparó y probó en **Python 3.13**. No se garantiza compatibilidad con todas las versiones de Python; por ejemplo, ciertas versiones nuevas pueden carecer de paquetes precompilados de `pandas`.

En Windows (PowerShell):

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Abrir `http://localhost:8501`.

## Archivos del repositorio

- `app.py`: interfaz de Streamlit.
- `core.py`: lectura de archivos, validación de cuentas y motor de conciliación.
- `reportes.py`: exportación de borradores PDF y Excel.
- `ejemplos/`: cuatro pares de documentos ficticios para cargar.
- `assets/`: logo propuesto.
- `.streamlit/config.toml`: paleta del MVP y límite de carga.
- `.github/workflows/tests.yml`: prueba automática básica con Python 3.13.
- `tests/`: pruebas unitarias del motor.

## Futuras fases

El reconocimiento óptico de comprobantes (**OCR**) es una funcionalidad complementaria futura. También quedan pendientes adaptadores de PDF para otros formatos bancarios, autenticación institucional, trazabilidad de auditoría y validación para uso productivo.