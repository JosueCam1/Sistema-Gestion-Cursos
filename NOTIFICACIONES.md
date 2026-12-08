# Nora y correo académico

## Prueba local

Usa una base ficticia y ejecuta las migraciones del portal. La configuración de
demostración es `WHATSAPP_MODE=simulation` y `ACADEMIC_EMAIL_MODE=simulation`.
Con estos modos no se contacta a Meta ni a un servidor de correo.

- Como estudiante, **WhatsApp** muestra el estado de vínculo y permite consultar
  Nora directamente en el portal. En modo nativo, el número se obtiene de
  `USUARIOS.TELEFONO` de la base de mil22-m; el portal solo muestra los últimos
  cuatro dígitos. En simulación no se valida la posesión de un número real.
- Como profesor, **Enviar avisos** publica en la bandeja del portal. Si se ha
  habilitado el correo, la casilla de correo agrega una copia a la cola para los
  estudiantes activos seleccionados.
- Como administrador, **Canales → Notificaciones por correo** permite encolar
  un aviso para un paralelo o procesar la cola. La acción de correo no ejecuta
  el canal de WhatsApp. Para mostrar Canales, compila el frontend con
  `VITE_USE_BACKEND=true` y `VITE_WHATSAPP_PILOT=true`.

## Activación de WhatsApp Business

1. En [Meta para desarrolladores](https://developers.facebook.com/documentation/business-messaging/whatsapp/get-started/)
   configura el número institucional de WhatsApp Business y su aplicación.
2. Instala el backend en una URL pública HTTPS. Registra el webhook
   `/api/v1/whatsapp/webhook`, suscribe el campo `messages` y configura el
   token de verificación y el secreto de firma en el servidor. No pegues
   tokens en el repositorio, en el frontend ni en el chat.
3. Usa [la guía del piloto](backend/WHATSAPP.md) y `backend/.env.whatsapp.example`.
   Empieza con la lista autorizada para el piloto. En el alcance registrado, el
   chat de respuesta funciona sin plantilla; antes de activar recordatorios
   configura una plantilla de utilidad activa y su idioma.
4. Verifica primero con una cuenta de prueba: verificar número, solicitar
   pendientes, activar avisos y comprobar entrega desde el webhook. El chat
   individual usa el número institucional para todos; no requiere un emisor
   distinto por estudiante. **BAJA** desactiva recordatorios.
5. Para el alcance de estudiantes registrados, usa
   `WHATSAPP_CLOUD_SCOPE=registered` solo después de la prueba y con la base de
   mil22-m conectada. Confirma los permisos y costos del emisor antes de iniciar
   el trabajador de recordatorios: `python -m app.whatsapp_worker --watch`.

No se incorpora a Nora a grupos existentes ni se automatizan grupos docentes
en esta entrega. Se conservan los enlaces ya disponibles; la organización por
carrera, asignatura y sede queda para más adelante.

## Activación del correo institucional

En la configuración privada del backend y del trabajador:

```dotenv
ACADEMIC_EMAIL_ENABLED=true
ACADEMIC_EMAIL_MODE=smtp
ACADEMIC_SMTP_HOST=smtp.example.com
ACADEMIC_SMTP_PORT=465
ACADEMIC_SMTP_TLS=implicit
ACADEMIC_SMTP_FROM=avisos@example.com
ACADEMIC_SMTP_USER=avisos@example.com
ACADEMIC_SMTP_PASSWORD=
ACADEMIC_SMTP_TEST_RECIPIENTS=destinatario-de-prueba@example.com
# Actívalo solo si esta instancia tiene la base nativa de admisiones:
ACADEMIC_EMAIL_NATIVE_ENABLED=false
```

El remitente y las credenciales deben pertenecer al proveedor que autorizó el
envío. Si el proveedor exige STARTTLS, usa `ACADEMIC_SMTP_TLS=starttls` y el
puerto que indique. El correo usa conexiones autenticadas y TLS. Los
destinatarios salen del registro de cuentas y de sus matrículas, no de un campo
de correo escrito por quien publica el aviso.

Para procesar avisos automáticamente, ejecuta `python -m app.email_worker` desde
`backend/`. Usa primero una lista autorizada de destinatarios de prueba.
Solo tras autorizar el alcance real, quita esa lista y configura
`ACADEMIC_SMTP_ALLOW_ALL_RECIPIENTS=true`. Una aceptación SMTP confirma que el
servidor aceptó el mensaje, no que llegó a la bandeja. Los resultados inciertos
se revisan antes de reenviar para no duplicar mensajes.

Para las notificaciones de admisiones se necesita instalar también
`base.datos/portal_adjuntos.sql`. Mantén separados los modos y bases de demo,
prueba y operación. No actives trabajos reales sobre las bases de demostración.
