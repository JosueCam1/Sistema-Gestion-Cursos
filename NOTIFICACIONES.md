
# Correo académico

El panel de coordinación del piloto permite encolar asignaciones, anuncios y avisos académicos por materia y paralelo. El worker también encola recordatorios de las actividades registradas cuando se alcanza la fecha de aviso. Usa el correo de las cuentas activas con rol de estudiante y matrícula en el paralelo.

## Demostración en Windows

Con las dependencias del [README](README.md) instaladas, ejecuta desde la raíz:

```powershell
.\demo-notifications.ps1 -Port 8010 -Python "$PWD\backend\.venv\Scripts\python.exe"
```

Abre http://127.0.0.1:8010 con `coordinacion-wa@example.com` y la clave de demostración `Solo-Demo-2026!`. Abre el piloto de WhatsApp y, en **Notificaciones por correo**, elige **Metodología A**, publica un anuncio y pulsa **Procesar recordatorios de ambos canales**. La primera ejecución crea dos recordatorios de correo, uno por cada paralelo ficticio, y procesa el anuncio para el estudiante de Metodología A. La misma acción genera un recordatorio de WhatsApp para la cuenta con consentimiento en ese canal. La API de la demo se puede revisar en http://127.0.0.1:8010/api/v1/docs.

## Envío por SMTP

Migra con `python -m alembic upgrade head` y configura el entorno privado del backend:

```dotenv
ACADEMIC_EMAIL_ENABLED=true
ACADEMIC_EMAIL_MODE=smtp
ACADEMIC_SMTP_HOST=smtp.example.com
ACADEMIC_SMTP_PORT=465
ACADEMIC_SMTP_TLS=implicit
ACADEMIC_SMTP_FROM=avisos@example.com
ACADEMIC_SMTP_USER=avisos@example.com
ACADEMIC_SMTP_PASSWORD=
# Para una primera prueba, limita los destinatarios SMTP:
ACADEMIC_SMTP_TEST_RECIPIENTS=destinatario-de-prueba@example.com
```

Para STARTTLS elige `ACADEMIC_SMTP_TLS=starttls` y el puerto indicado por el proveedor. Inicia `python -m app.email_worker` desde `backend/` usando la misma base y configuración que el servidor. El worker revisa la cola cada 30 segundos. Un correo aceptado por SMTP aún puede rebotar o quedar en spam. Si el resultado de la solicitud es incierto, el aviso queda en revisión y se evita duplicar el envío. Una interrupción del proceso después de reclamar un aviso también requiere revisar su estado antes de reintentar.

La pantalla de envío se encuentra en el panel del piloto de WhatsApp. Los endpoints de correo y el worker tienen configuración propia. Los anuncios y las asignaciones se publican desde el formulario del piloto. Los recordatorios automáticos leen las actividades del esquema provisional del piloto.


## Activación de WhatsApp de NORA

En WhatsApp Manager se solicitó la revisión de la plantilla de utilidad **recordatorio_entrega** en español de Ecuador. Espera a que aparezca activa antes de habilitar envíos. Sus dos variables posicionales son el nombre de la actividad y la fecha de entrega. En el backend usa `WHATSAPP_TEMPLATE=recordatorio_entrega` y `WHATSAPP_LANGUAGE=es_EC`. Sigue [la guía de WhatsApp](backend/WHATSAPP.md) para configurar el secreto de Meta, credenciales del emisor, la ventana de 30 días, destinatarios de prueba y el webhook HTTPS.

Para ejecución automática, mantén `python -m app.whatsapp_worker --watch` y `python -m app.email_worker` junto al servidor. Ambos consultan las actividades del mismo esquema provisional y deduplican por estudiante y por canal. Los envíos reales a estudiantes requieren conectar el esquema académico definitivo y administrar sus preferencias. El piloto sigue limitado a destinatarios autorizados en WhatsApp.
