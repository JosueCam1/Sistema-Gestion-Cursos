# Sistema de gestión de cursos preparatorios de maestría

El portal usa React y Vite. El modo conectado de esta entrega ofrece inicio y cierre de sesión, perfil y registro de programas mediante FastAPI y SQL Server. El modo de demostración conserva las vistas de coordinador, tutor, postulante y administrador con datos ficticios.

## Requisitos

- Node.js 20.19+ o 22.12+ y npm.
- Python 3.12, SQL Server y ODBC Driver 18 for SQL Server para el modo conectado.
- Dos terminales en VS Code, abiertas en la raíz del repositorio.

## Ejecutar en modo conectado

### Terminal 1 · API y base de datos

Crea una base vacía para el portal. Este ejemplo de Windows usa SQL Server Express local y autenticación integrada. Ejecuta el comando una vez con un usuario autorizado para crear bases:

```powershell
sqlcmd -S '.\SQLEXPRESS' -E -C -b -Q "CREATE DATABASE [portal_academico]"
```

Configura y ejecuta la API:

```powershell
cd backend
python -m venv .venv
Copy-Item .env.example .env
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m alembic upgrade head
.venv\Scripts\python.exe -m app.create_user --email coordinador@example.com --name "Coordinación de prueba" --role coordinador
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

El comando de creación solicita la contraseña de forma interactiva. Puedes repetir `--role` para asignar varios roles. Coordinación y administración pueden consultar y crear programas. Tutor y postulante pueden iniciar sesión y consultar su perfil. La documentación interactiva está en `http://localhost:5173/api/v1/docs`. Para solicitudes POST o DELETE desde un cliente de API, envía el encabezado `Origin` con el valor de `APP_ORIGIN`.

### Terminal 2 · Interfaz

```powershell
npm ci
$env:VITE_USE_BACKEND = "true"
npm run dev -- --host localhost --port 5173 --strictPort
```

Abre `http://localhost:5173`, inicia sesión con la cuenta creada y registra un programa. Al recargar, se recuperan la sesión y los programas desde la API. Vite reenvía `/api/v1` a `http://127.0.0.1:8000` en desarrollo.

## Pruebas

Desde `backend/`, ejecuta `.venv\Scripts\python.exe -m pytest -q`. Las pruebas aplican la migración sobre SQLite temporal por defecto. Para probar también el dialecto SQL Server, asigna a `PORTAL_TEST_DATABASE_URL` la URL de una **base exclusiva de pruebas**. Las pruebas aplican migraciones e insertan cuentas y programas ficticios. Usa una base separada de cualquier ambiente compartido.

Desde la raíz, ejecuta `npm run build` para compilar la interfaz. Para compilar sin tocar el directorio `dist/` ya versionado, usa `npm run build -- --outDir backend/.venv/frontend-build`.

## Modo de demostración

En una terminal nueva, ejecuta `npm ci` y luego `npm run dev`. Con `VITE_USE_BACKEND=false`, el selector de perfiles y las acciones de demostración funcionan con los datos incluidos en el frontend.

## Configuración de despliegue

Sirve el frontend y `/api/v1` bajo el mismo origen HTTPS, compila con `VITE_USE_BACKEND=true` y configura `APP_ORIGIN` con ese origen exacto. Deja `COOKIE_SECURE=true`. Ajusta `DATABASE_URL` para el servidor correspondiente y mantén las credenciales en variables privadas del backend. La opción `TrustServerCertificate=yes` y la cookie sin HTTPS del ejemplo corresponden al entorno local. Configura un límite de intentos en el proxy al desplegar con múltiples procesos, ya que el límite incluido se aplica por proceso.

## Piloto de WhatsApp

Consulta [WhatsApp](backend/WHATSAPP.md) para probar avisos, el asistente y las invitaciones con datos ficticios, o activar Cloud API con números autorizados durante 30 días.
