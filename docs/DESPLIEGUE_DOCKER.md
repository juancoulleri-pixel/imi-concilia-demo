# IMI Concilia v3 sin JEV — Ejecución con Docker

El proyecto incluye `Dockerfile`, `compose.yaml` y `.dockerignore`.
No hace falta instalar Python ni Tesseract en la PC: están dentro del contenedor.

## 1. Requisitos

En Windows, instalar y abrir **Docker Desktop** con contenedores Linux y WSL 2.
Comprobar en PowerShell:

```powershell
docker version
docker compose version
```

Si no aparece el servidor Docker, iniciar Docker Desktop.

## 2. Descargar rama v3 sin JEV

```powershell
git clone --branch release/v3-sin-jev --single-branch https://github.com/juancoulleri-pixel/imi-concilia-demo.git
cd imi-concilia-demo
```

Si ya tenés el repositorio clonado, usar `git fetch origin` y cambiar a la rama de publicación sin descartar los cambios locales.

## 3. Iniciar el sistema

```powershell
docker compose up --build -d
```

Abrir en la **misma PC**:

http://localhost:8501

Docker instala automáticamente Python 3.13, dependencias, Tesseract OCR y el idioma español al construir la imagen.

## 4. Verificar y diagnosticar

```powershell
docker compose ps
docker compose logs -f
docker exec imi-concilia-v3 tesseract --list-langs
```

La lista de idiomas de Tesseract debe contener `spa`.

La imagen se valida además mediante el endpoint de salud de Streamlit (`/_stcore/health`).

## 5. Detener y actualizar

Detener el contenedor:

```powershell
docker compose down
```

Actualizar la versión publicada en la rama:

```powershell
git pull --ff-only
docker compose up --build -d
```

Si el puerto 8501 está ocupado, editar `compose.yaml`:

```yaml
ports:
  - "127.0.0.1:8502:8501"
```

Y abrir http://localhost:8502.

## 6. Seguridad

- El puerto queda vinculado a `127.0.0.1`; por defecto, **solo es accesible desde la computadora local**.
- El contenedor no incluye autenticación institucional ni se conecta a SIIF.
- **No exponer el puerto directamente en Internet.** Si se implementa en un servidor institucional, configurar acceso privado, HTTPS mediante proxy inverso, autenticación, límites de acceso y controles de auditoría.
- No cargar documentación institucional real en entornos públicos de Streamlit. Para pruebas con documentación real, acordar con el área de seguridad un entorno privado y autorizado.
- El contenedor ejecuta v3 **sin JEV**. No hay dependencia ni conexión con el servicio de Néstor.

## 7. Despliegue remoto

Docker permite ejecutar el mismo contenedor en un servidor Linux con Docker Engine y Compose. Para que otras PC accedan será necesario definir la publicación del servicio (VPN institucional o proxy HTTPS con autenticación). La configuración entregada solo habilita uso local a propósito.

Documentación oficial:
- https://docs.streamlit.io/deploy/tutorials/docker
- https://docs.docker.com/desktop/setup/install/windows-install/
- https://docs.docker.com/compose/install/
