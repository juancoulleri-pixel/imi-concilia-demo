# IMI Concilia v3 × JEV — Integración experimental

## Qué se incorporó

La rama \`feature/v3-jev-sugerencias\` agrega un cliente HTTP para el microservicio **Jev Decision Microservice** y una sección en la pestaña de conciliación.

- **Decisión utilizada:** \`choice\`, con alternativas \`["NINGUNO", "L001", ...]\`.
- **Solo recibe:** fecha, importe, referencia y concepto de operaciones que el motor de conciliación dejó pendientes, más IDs internos.
- **No recibe:** extractos completos, archivos, CBU, CUIT, nombre del titular ni saldos.
- **Nunca modifica:** operaciones de origen, coincidencias exactas, libro banco ni informes.
- **No autoaprueba:** cualquier sugerencia se muestra para revisión humana.
- **Falla de conexión:** la conciliación existente sigue funcionando.

El servicio está **desactivado de manera predeterminada**. Sin configuración, la app sigue funcionando sin JEV.

## Contrato esperado de JEV

La integración sigue el contrato documentado previamente por el equipo de lab.IA, pero **la API real todavía no ha sido verificada en línea desde este repositorio**. En particular, no se ha realizado un ensayo contra un JEV que esté efectivamente desplegado.

\`\`\`http
POST /v1/decide
Authorization: Bearer <JEV_AUTH_TOKEN>
Content-Type: application/json
\`\`\`

\`\`\`json
{
  "context": "BANCO: id=B001; fecha=2026-05-10; importe=-75000.00; concepto=TRANSFERENCIA ...\nCANDIDATOS EN LIBRO:\nid=L002; fecha=2026-05-11; importe=-75000.00; concepto=PAGO ...",
  "decisions": [
    {
      "id": "match_concilia",
      "type": "choice",
      "query": "¿Qué movimiento del libro banco corresponde a la operación bancaria indicada? Elegí NINGUNO ante incertidumbre.",
      "options": ["NINGUNO", "L002", "L003"]
    }
  ]
}
\`\`\`

Respuesta esperada:

\`\`\`json
{
  "decisions": {
    "match_concilia": {
      "type": "choice",
      "selected": "L002",
      "probabilities": {"NINGUNO": 0.15, "L002": 0.80, "L003": 0.05}
    }
  },
  "model": "openjev"
}
\`\`\`

Los tests, incluido el Caso 5 de punta a punta, simulan el servidor HTTP; **no demuestran precisión ni que el servicio de Néstor esté respondiendo**.

## Configuración segura

**Nunca subir tokens a GitHub.** Configurarlos en Streamlit → App settings → Secrets (para un despliegue *privado*) o en variables de entorno del servidor:

\`\`\`toml
JEV_ENABLED = true
JEV_BASE_URL = "https://servidor-institucional/jev"
JEV_AUTH_TOKEN = "PEGAR_EL_TOKEN_REAL_SOLO_EN_SECRETOS"
\`\`\`

El cliente forma la ruta completa \`<JEV_BASE_URL>/v1/decide\` y también acepta una URL que ya termine en \`/v1/decide\`.

- HTTP sin TLS se acepta **solo en localhost** para desarrollo local.
- Para acceder a JEV por HTTPS externo es indispensable que el servidor permita conexiones desde el lugar donde corre Concilia.
- Si el servidor usa Tailscale privado, **Streamlit Community Cloud no necesariamente puede acceder a él**; no hay túnel configurado por este repositorio.
- Evitar envíos de expedientes reales a la demo pública. La configuración de JEV en un entorno privado debe acordarse con el equipo de infraestructura y seguridad.

## Prueba local sugerida con datos ficticios

1. Tener JEV real corriendo y \`/health/ready\` disponible.
2. Configurar las tres variables anteriores con URL/credenciales reales en el **servidor** de Streamlit.
3. Ejecutar la app en un entorno de red autorizado.
4. Descargar desde la barra lateral los dos archivos del **Caso 5 — JEV — Ambigüedad ficticia** y cargarlos en **02 · Documentos**. El resultado previo a JEV será: 1 exacto, 1 pendiente banco, 2 pendientes libro. Los casos 1–4 siguen disponibles.
5. Ir a \`03 · Conciliación → Análisis experimental con JEV\`.
6. Pulsar \`Consultar JEV sobre movimientos pendientes\`.
7. Comparar las sugerencias con el resultado correcto y registrar si fueron aceptadas/rechazadas por el operador.

La interfaz permite registrar una validación experimental por sesión. No se integra esa validación al informe contable ni al motor de conciliación.

## Preselección determinística

Para evitar pedirle a la IA que interprete todo el libro:

- Ambos movimientos deben tener el mismo signo.
- Las fechas deben diferir como máximo 7 días.
- Los montos difieren, como máximo, en el mayor de ARS 100 y 5 % del importe, con un tope de ARS 1000 para el componente porcentual.
- Se comparan hasta cinco movimientos del libro por cada movimiento bancario y, por defecto, seis movimientos bancarios por consulta manual.
- Los posibles vínculos se muestran como **sugerencias**, independientemente de la probabilidad reportada.

**Importante:** la probabilidad que devuelve JEV no es una probabilidad contable validada hasta que se calibre con datos etiquetados. La opción \`NINGUNO\` es obligatoria. Si el mismo movimiento de libro se propone para dos movimientos bancarios, se marca como conflicto.

## Validación técnica

\`python -m pytest -q tests/test_jev.py\` ejecuta pruebas del payload, autenticación, opción «NINGUNO», respuestas inválidas y ausencia de auto-conciliación. Las pruebas de GitHub Actions también cubren el resto de v3.

## Trabajo pendiente

- Acceder al repositorio privado \`Laboratorio-IA-Ctes/jev-service\` para comprobar la implementación exacta de la API actual y validar el tipo de \`context\`, el nombre de la decisión y la estructura de \`choice\`.
- Probar una llamada real autenticada en la red del laboratorio; confirmar que \`MOCK_INFERENCE=false\` y que el servicio utiliza efectivamente el modelo.
- Medir precisión (sugerencia correcta, falsa coincidencia, «ninguno», tiempo de respuesta) en movimientos ficticios etiquetados y luego, en entorno autorizado, documentados.
- Solo después definir un umbral de uso operativo; no hay aceptación automática.
