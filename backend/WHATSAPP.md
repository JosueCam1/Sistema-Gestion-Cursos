# Piloto de WhatsApp

El piloto usa tablas provisionales con prefijo `wa_pilot_` para materias, paralelos, matrículas, actividades, contactos y avisos. La migración `0002_whatsapp_pilot` agrega estas tablas junto a las cuentas existentes. Cuando esté lista la base académica del equipo, sustituye las consultas de materias, matrículas y actividades por las del esquema acordado.

## Demostración local sin Meta

1. En VS Code abre una terminal en `backend/`. Usa el entorno virtual del [README](../README.md) y crea una base exclusiva para el piloto. Para una prueba rápida en Windows:

   ```powershell
   $env:DATABASE_URL = "sqlite:///./whatsapp-pilot.db"
   $env:WHATSAPP_PILOT_ENABLED = "true"
   $env:WHATSAPP_MODE = "simulation"
   $env:APP_ORIGIN = "http://localhost:5173"
   $env:COOKIE_SECURE = "false"
   .venv\Scripts\python.exe -m alembic upgrade head
   .venv\Scripts\python.exe -m app.seed_whatsapp_pilot --local-test-database
   .venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```

   También puedes usar SQL Server Express con una base dedicada y la misma sintaxis de conexión que aparece en `.env.example`.

2. En otra terminal, desde la raíz:

   ```powershell
   $env:VITE_USE_BACKEND = "true"
   $env:VITE_WHATSAPP_PILOT = "true"
   npm run dev -- --host localhost --port 5173 --strictPort
   ```

3. Ingresa en `http://localhost:5173` con `coordinacion-wa@example.com` y la contraseña que elegiste al cargar los datos. Guarda un enlace de invitación para **Metodología A**. Para mostrar el flujo sin abrir un grupo real, puedes usar `https://chat.whatsapp.com/PilotoFicticioA123`.
4. Pulsa **Ejecutar recordatorios** y después **Simular entrega**. La cuenta `estudiante-wa@example.com` puede ver el aviso, consultar **Pendientes**, **Plazos**, **Tutor** o **Ayuda** y abrir la invitación de su materia. `otra-estudiante-wa@example.com` pertenece a **Estadística B**, tiene el consentimiento desactivado al cargar la base y solo puede consultar su materia.
5. Para ejecutar los recordatorios automáticamente, inicia `.venv\Scripts\python.exe -m app.whatsapp_worker --watch` desde otra terminal en `backend/` con las mismas variables. Comprueba los plazos cada 30 segundos usando el calendario de Ecuador. La opción **Actualizar avisos** muestra el estado guardado.

## Cloud API durante 30 días

1. Prepara una app Meta, un número de WhatsApp Business, un token de usuario del sistema autorizado para mensajería y una plantilla de utilidad aprobada. La plantilla de recordatorio que espera el piloto tiene dos parámetros de cuerpo posicionales, actividad y fecha, en ese orden. Por ejemplo, `Te recordamos que la actividad {{1}} vence el {{2}}. Revisa el portal académico.` [WhatsApp Cloud API](https://developers.facebook.com/documentation/business-messaging/whatsapp/overview/)
2. Copia los nombres de `.env.whatsapp.example` al `backend/.env` de la instancia de pruebas. Selecciona `WHATSAPP_MODE=cloud` y configura `WHATSAPP_PILOT_START` con la fecha de inicio y su zona horaria. Usa la versión de Graph, el ID del número, el idioma y el nombre de plantilla de tu app. Incluye únicamente números autorizados para la prueba en `WHATSAPP_ALLOWLIST`, separados por comas. El token y los secretos van en variables privadas del servidor.
3. Configura el webhook público HTTPS en `/api/v1/whatsapp/webhook` y suscribe el campo `messages` del número de prueba. Usa el mismo `WHATSAPP_VERIFY_TOKEN` que configuraste en el backend. El webhook comprueba la firma con `WHATSAPP_APP_SECRET`. [Webhooks de Meta](https://developers.facebook.com/docs/graph-api/webhooks/getting-started/)
4. Con el permiso de la persona que recibe la prueba, vincula su número de WhatsApp a una cuenta ficticia mediante `.venv\Scripts\python.exe -m app.bind_whatsapp_test_number --email estudiante-wa@example.com --number <numero-E164> --consent-confirmed`. Si usas el número de prueba que proporciona Meta, registra también ese destinatario en la consola de Meta. El portal acepta la baja mediante **BAJA** en el chat o desde la preferencia del perfil. La vinculación manual sigue disponible para cuentas ficticias; para autoservicio, consulta la sección de NORA más abajo.
5. Ejecuta un recordatorio desde coordinación o con el trabajador. Comprueba primero el estado **Aceptado por Meta** y luego **Entregado** cuando llegue el webhook. Escribe **1**, **2** o **3** al número para probar pendientes, plazos o tutor.

El backend cierra envíos y webhook al cumplirse 30 días desde `WHATSAPP_PILOT_START`. Meta administra la vigencia de su token. Para cerrar también el acceso de esas credenciales al terminar el piloto, revócalas desde Meta. [Vigencia de tokens de Meta](https://developers.facebook.com/docs/business-management-apis/system-users/install-apps-and-generate-tokens/)

La integración registra una sola notificación por actividad y estudiante. Si la solicitud a Meta falla con un resultado incierto, queda visible en el portal para revisión y se evita el reenvío automático de ese mismo aviso.

## Grupos

El piloto guarda una invitación por materia, paralelo y período. El enlace lo registra coordinación después de que se haya creado el grupo en WhatsApp. El portal lo muestra según la matrícula y no puede controlar quién recibe el enlace si un participante lo comparte fuera. Para automatizar la creación se requiere validar la elegibilidad del número institucional y el máximo de ocho participantes de Groups API. [Groups API](https://developers.facebook.com/documentation/business-messaging/whatsapp/groups)

## NORA para estudiantes en el portal conectado

Entra como estudiante y abre **WhatsApp** en el menú. **Pendientes** y **Plazos**
consultan directamente las evaluaciones publicadas y vigentes de tus paralelos.
Excluyen borradores, actividades bajo temas ocultos y entregas ya enviadas.
**Tutor** muestra quién está asignado a tus materias; **Avisos** muestra títulos
de tu bandeja (el cuerpo se lee dentro del portal). Estas consultas se pueden
probar desde el portal sin vincular un número cuando el módulo está habilitado.

Para vincular tu propio número durante el piloto Cloud, define también
`WHATSAPP_BUSINESS_NUMBER` en formato internacional: es el número visible del
emisor institucional, no su `WHATSAPP_PHONE_ID`. En el piloto sin base
nativa, escribe el número internacional autorizado. En el portal nativo, Nora
usa el número registrado y muestra solo el final. Pulsa **Vincular WhatsApp**
y abre el enlace para enviar el mensaje preparado desde ese mismo número. El código
vence en 10 minutos y solo se procesa a través del webhook firmado de Meta.
Vuelve al portal y pulsa **Comprobar vínculo**. El portal muestra solo los últimos
cuatro dígitos. Un número nuevo no activa recordatorios por defecto; el estudiante
puede activar avisos por separado, desactivarlos o desvincular el número.
No se requiere un número emisor por estudiante: cada uno conversa con el
mismo número institucional, pero el backend consulta su cuenta vinculada.

Los comandos del chat son **1** (pendientes), **2** (plazos), **3** (tutor),
**4** (avisos) y **BAJA** (desactiva recordatorios, no desvincula). Los avisos
son recordatorios de entregas; no se reenvía el cuerpo de cada anuncio académico
por WhatsApp ni se muestran notas o comentarios privados en el chat.

Rutas adicionales de estudiante alojadas bajo `/api/v1/whatsapp/pilot`:
`GET /me/link` (estado), `POST /me/link` (solicitud de vínculo),
`DELETE /me/link` (desvincular), `PUT /me/consent` (avisos) y
`POST /me/assistant` (consulta con una opción validada). El webhook de Meta
sigue en `/api/v1/whatsapp/webhook`. Aplica `alembic upgrade head` antes de arrancar.
Los nombres de tablas con prefijo de piloto se conservan por compatibilidad.
El alcance `WHATSAPP_CLOUD_SCOPE=pilot` conserva la lista de prueba y 30 días.
Para una instancia aprobada y ya probada, `WHATSAPP_CLOUD_SCOPE=registered`
requiere la conexión nativa `MIL22_NATIVE_DATABASE_URL` y el número institucional
`WHATSAPP_BUSINESS_NUMBER`. El único número de estudiante elegible es el de
`USUARIOS.TELEFONO` para la identidad activa vinculada. El estudiante confirma
posesión desde WhatsApp y acepta los recordatorios por separado. Si se cambia
el teléfono en el registro, el vínculo anterior deja de servir. Este alcance
no conecta grupos; se limita a conversaciones individuales y recordatorios de
entregas de aula. Nota: un despliegue piloto no se convierte a producción
cambiando esta variable en la demo; usa una base y configuración independientes.

En los detalles de un tema o asignación, **Consultar con NORA** abre el chat
institucional con el comando `NORA <id>` ya escrito, sin enviarlo. El comando
solo devuelve el título y el plazo aplicable de actividades publicadas
en los paralelos del remitente verificado. No pone datos personales ni el
contenido de la actividad en el enlace. En simulación o sin un número vinculado
y habilitado, el atajo ofrece la consulta dentro del portal. El enlace
`wa.me` usa la experiencia oficial de WhatsApp para teléfono o WhatsApp Web.

## Ensayo con un solo destinatario

En una instancia de prueba en modo `registered`, configura `WHATSAPP_TEST_RECIPIENT`
como el número internacional autorizado, distinto del remitente institucional.
El receptor y la vinculación quedan limitados a ese número; se sigue exigiendo un
estudiante activo y la verificación del número registrado. No añadas números reales
al repositorio. Deja la variable vacía para el modo habitual de estudiantes registrados.
