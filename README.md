# Sistema de gestión de cursos preparatorios de maestría

El portal usa React y Vite con una API FastAPI. En modo conectado, los roles de administrador, profesor y estudiante usan cuentas, cursos, calendario, asignaciones, entregas y notificaciones persistentes. El frontend original también se puede abrir con sus datos de demostración.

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
.venv\Scripts\python.exe -m app.create_user --email coordinador@example.com --name "Coordinación de prueba" --role administrador
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

El comando de creación solicita la contraseña de forma interactiva. Puedes repetir `--role` para asignar varios roles. La cuenta administradora puede crear programas, cursos y usuarios. Profesores y estudiantes acceden a los cursos que les asigna administración. Para ver la documentación interactiva en desarrollo, habilita `API_DOCS_ENABLED=true` en el proceso del backend y abre `http://localhost:5173/api/v1/docs`. Se deshabilita por defecto. Para solicitudes que cambian datos desde un cliente de API, envía el encabezado `Origin` con el valor de `APP_ORIGIN`.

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

## Demostración conectada con SQLite

Desde la raíz, tras instalar las dependencias de Node y del backend, ejecuta:

```powershell
.\demo-notifications.ps1 -Port 18195 -Python "$PWD\backend\.venv\Scripts\python.exe"
```

Abre http://127.0.0.1:18195. La contraseña de las cuentas ficticias es `Solo-Demo-2026!`.

| Rol | Cuenta |
|---|---|
| Administrador | `coordinacion-wa@example.com` |
| Profesor | `profesor-wa@example.com` |
| Estudiante de Metodología | `estudiante-wa@example.com` |
| Estudiante de Estadística | `otra-estudiante-wa@example.com` |

La demostración crea una base aislada con cursos, un tema, una clase, un cuestionario y un aviso. Los canales externos quedan en simulación. Entra como estudiante de Metodología y abre **Plazos**, **Avisos** o **WhatsApp**. En WhatsApp puedes consultar a NORA con datos ficticios sin contactar a Meta.

## Demostración del frontend original

En una terminal nueva, ejecuta `npm ci` y luego `npm run dev`. Con `VITE_USE_BACKEND=false`, el selector de perfiles y las acciones de demostración funcionan con los datos incluidos en el frontend.

## Configuración de despliegue

Sirve el frontend y `/api/v1` bajo el mismo origen HTTPS, compila con `VITE_USE_BACKEND=true` y configura `APP_ORIGIN` con ese origen exacto. Deja `COOKIE_SECURE=true`. Ajusta `DATABASE_URL` para el servidor correspondiente y mantén las credenciales en variables privadas del backend. La opción `TrustServerCertificate=yes` y la cookie sin HTTPS del ejemplo corresponden al entorno local. Configura en el proxy un límite de cuerpo (8 MiB para archivos y un límite menor para JSON), cabeceras de protección también para el frontend y un límite de intentos al desplegar con múltiples procesos, ya que el límite incluido se aplica por proceso.

## Piloto de WhatsApp

Consulta [WhatsApp](backend/WHATSAPP.md) para probar avisos, el asistente y las invitaciones con datos ficticios, o activar Cloud API con números autorizados durante 30 días.


## Gestión académica

El portal conectado usa los roles **administrador**, **profesor** y **estudiante**. Aplica `python -m alembic upgrade head` sobre una base de pruebas antes de abrirlo. Los roles anteriores de tutor y coordinador pasan a profesor, y postulante pasa a estudiante. Vuelve a asignar los profesores a sus cursos desde **Estudiantes** en la cuenta administradora. Conserva una copia de la base antes de migrar.

La fecha y hora de una actividad alimentan el calendario en hora de Ecuador. Para actividades con entrega, esa hora actúa como cierre y habilita un recordatorio el día anterior cuando la actividad está publicada. Los avisos manuales de **Enviar avisos** se registran en la bandeja del portal y se pueden encolar por correo cuando el canal está habilitado. El envío externo de recordatorios se configura por separado en la [guía de notificaciones](NOTIFICACIONES.md).

Los materiales admiten un archivo PDF, PNG o JPEG por actividad, con límite de 8 MB y descarga autenticada. Las evaluaciones aceptan una entrega de texto por estudiante, con calificación manual, rúbrica y retroalimentación.
## Base de admisiones aportada por mil22-m

El [puente de integración](base.datos/INTEGRACION_PORTAL.md) reconcilia una
base de admisiones de solo lectura con el portal. Preserva el script SQL Server
original y documenta el ensayo reversible, las reglas de acceso y qué datos se
sincronizan sin exponer documentos ni habilitar mensajes reales.

### Admisiones nativas (opcional)

[Guía del modo nativo](base.datos/ADMISIONES_NATIVAS.md): el backend consulta y
escribe en la base de `mil22-m` y el portal refleja el flujo por rol. Mantén esta
modalidad deshabilitada hasta validar una copia aislada de SQL Server.
