# Admisiones nativas de mil22-m

Cuando se habilita este modo, **la base original de admisiones es la fuente de
verdad**. FastAPI lee y escribe directamente en sus tablas; ya no depende de
volver a copiar las matrículas para mostrar sus cambios. El frontend usa la API
y no recibe credenciales de SQL Server. El portal conserva una base separada
para sesiones, contraseña, preferencias y la vinculación de WhatsApp. Las
cuentas vinculadas abren Admisiones; la demo académica anterior se conserva
solo para cuentas no vinculadas o cuando se desactiva el modo.

## Arranque en un entorno de pruebas

1. En una instancia **aislada**, prepara el [DDL original](bdd.maestrias.sql).
   El script crea y selecciona un nombre de base fijo: no lo ejecutes sobre una
   instancia con la base del equipo. Ejecuta luego
   [portal_adjuntos.sql](portal_adjuntos.sql) en esa misma base de pruebas.
   Agrega las tablas auxiliares de adjuntos privados, control de envíos y detalle de seguimiento.
2. En una **segunda base de pruebas**, migra el portal con
   `python -m alembic upgrade head`. Crea una cuenta administrativa local para
   inicializar el portal. En su configuración privada:
   - `DATABASE_URL`: base del portal.
   - `MIL22_SOURCE_DATABASE_URL`: acceso de solo lectura a la base nativa.
   - `MIL22_NATIVE_DATABASE_URL`: cuenta de aplicación de permisos mínimos
     sobre **la misma base nativa**, con los permisos de escritura necesarios;
     no usar `sa` ni permisos de creación de tablas en el servidor de la API.
3. Vincula inicialmente las cuentas con el [puente de importación](INTEGRACION_PORTAL.md),
   primero sin `--apply` y luego con `--apply` sobre la copia de pruebas. El
   vínculo usa ID fuente, correo y rol; no copia contraseñas ni habilita WhatsApp.
   Asigna una contraseña del portal desde la cuenta local. Para cuentas nuevas
   creadas en Admisiones, repite el aprovisionamiento antes de intentar acceder.
   El autorregistro de postulantes se habilita mediante la configuración de verificación por correo.
4. Arranca FastAPI y el frontend en modo conectado con `VITE_USE_BACKEND=true`.
   Las cuentas vinculadas abren Admisiones; NORA requiere su propio número
   verificado. Mantén apagadas las credenciales y los envíos reales durante la prueba.

## Flujos disponibles por rol

| Rol | Acciones |
|---|---|
| Administración | Cuentas y su acceso nativo, parámetros, catálogo, expedientes, alertas, reportes globales y auditoría de operaciones de Admisiones. |
| Coordinación | Programas, convocatorias, requisitos, cursos, evaluaciones, revisión de documentos y evidencias, asignación individual de tutor, alertas, indicadores y reportes dentro de su alcance. |
| Tutoría | Consulta sus casos, actividades, plazos y semáforo. Revisa evidencias, registra contactos y descarga informes de sus asignaciones. |
| Postulante | Expediente propio, catálogos abiertos, inscripción, carga de documentos/evidencias PDF, revisión, avance, estado y avisos. NORA lee su tutor, plazos, avisos y estado de inscripción desde la base nativa. |

Configura `DOCUMENTOS_OBLIGATORIOS` como lista de tipos separados por comas
(`CEDULA,TITULO,CV,CERTIFICADO`) si el equipo decide exigirlos aprobados antes
de inscribirse. Los requisitos descriptivos de las convocatorias se muestran
separadamente: el esquema original no define el tipo de documento por requisito.

La nota usa la última evidencia aprobada con nota por actividad. Su promedio
se pondera sobre el peso total de las actividades; lo no entregado cuenta
como cero. El avance es el porcentaje de actividades aprobadas con nota.
Coordinación o administración aprueba explícitamente solo si se cumplen los
mínimos de convocatoria. No se aprueba una inscripción automáticamente.

Los PDFs se guardan de manera privada en una extensión de la base de origen
(máximo 8 MB). No se abren ni copian URLs históricas ajenas al portal. Los
controles actuales comprueban tipo y tamaño; configura escaneo de archivos y
revisa la política de retención antes de recibir documentos reales.

## Notificaciones y operaciones pendientes de producción

Las operaciones crean avisos pendientes y registros de auditoría/trazabilidad.
El trabajador unificado `python -m app.email_worker` procesa el correo académico
y, con `ACADEMIC_EMAIL_NATIVE_ENABLED=true`, el de admisiones. Se recomienda
primero configurar solo destinatarios de prueba. También se puede ejecutar
`python -m app.admissions_notices --queue-deadlines` para encolar recordatorios
de curso y actividad a 15, 10, 5, 3 y 1 días y simular el envío. La opción `--send` usa la
configuración SMTP explícita de la [guía de notificaciones](../NOTIFICACIONES.md).
El correo de admisiones incluye un texto genérico; el resultado incierto no se
reintenta automáticamente. No programes dos trabajadores para la misma cola.
La bandeja nativa no se reenvía por WhatsApp. Nora responde bajo demanda a
cuentas activas con el teléfono registrado y vinculado, sin leer adjuntos.
Las alarmas de riesgo de este módulo se crean desde el equipo académico.

El módulo no concede permisos a usuarios sin vínculo, ni deja usar rutas
académicas antiguas a una cuenta reasignada a Admisiones. Aún hacen falta
probar el DDL y las operaciones en **SQL Server**, acordar políticas operativas
de documentos e identidad y validar SMTP/Meta con números de prueba antes
de habilitar el sistema real. Las pruebas automatizadas usan una
adaptación del DDL a SQLite.
# Alcance, aula y reportes

- En **Admisiones → Configuración**, Administración puede crear el parámetro
  `COORDINACION_PROGRAMAS_<ID_USUARIO>` con los IDs nativos de programa separados por coma.
  Un parámetro ausente o el valor `GLOBAL` conserva el alcance anterior. Un valor inválido
  deja ese coordinador sin programas. Los documentos previos a la primera inscripción
  los atiende Administración o una cuenta con alcance global.
- Ejecuta `python -m alembic upgrade head` en el backend. En **Inscripciones**,
  Administración puede elegir un paralelo para una inscripción aprobada de un postulante activo
  y vinculado. El paso habilita el acceso académico y registra la matrícula del paralelo elegido.
  Repetirlo conserva una sola matrícula. Retirar el vínculo elimina la matrícula creada por este paso
  y conserva los accesos y matrículas que ya existían.
- Vuelve a ejecutar `portal_adjuntos.sql` en la base nativa para habilitar la acción explícita
  en los seguimientos. El script es aditivo. Los compromisos, recomendaciones y la evidencia
  asociada se guardan en los campos existentes de `SEGUIMIENTOS_TUTOR`.
- El riesgo calculado usa las fechas de Ecuador y tres parámetros de configuración opcionales:
  `RIESGO_INACTIVIDAD_DIAS` (7), `RIESGO_AVANCE_MINIMO` (50) y
  `RIESGO_PLAZO_CERCANO_DIAS` (5). Inactividad prolongada, último contacto sin respuesta
  o actividad vencida generan riesgo alto. Pendientes, avance bajo o plazo cercano generan
  riesgo medio si no existe una señal alta. Las inscripciones al día tienen riesgo bajo.
- Los recordatorios de curso siguen disponibles. También se encolan recordatorios para actividades
  pendientes a 15, 10, 5, 3 y 1 días. El procesamiento usa la inscripción, el destinatario,
  la actividad, el hito y la fecha para reconocer un aviso ya encolado.
- Para habilitar el autorregistro, configura un secreto aleatorio de al menos 32 caracteres en
  `ADMISSIONS_SIGNUP_SECRET` y habilita el correo SMTP. El código de verificación vence en
  20 minutos. La cuenta se crea con acceso a Admisiones y el correo de registro completado se
  procesa con el trabajador de Admisiones (`ACADEMIC_EMAIL_NATIVE_ENABLED=true`).
- **Panel** calcula indicadores sobre todas las inscripciones visibles. Un postulante aprobado
  completó todas sus inscripciones vigentes. Los indicadores de puntualidad usan la primera entrega
  aceptada o en revisión por actividad; las actividades completadas tienen evidencia aprobada.
- **Seguimiento** reúne los contactos, cambios de estado, evidencias, revisión y resultado del
  correo en la ficha de la inscripción. Cada evento de la bitácora muestra fecha y responsable.
- **Reportes** genera el PDF individual con los cursos visibles del postulante y ofrece matriz y
  trazabilidad en Excel, PDF y CSV. La matriz usa una fila por inscripción. Una descarga admite
  hasta 10.000 filas. Tutoría solo puede descargar datos de sus inscripciones y contactos autorizados.

## Validación automatizada

Desde `backend/`, ejecuta `python -m pytest -q` con las dependencias de
`requirements-dev.txt`. El flujo integrado cubre registro verificado, permisos por rol y programa,
inscripción, evidencia privada, revisión, progreso, acceso al aula, trazabilidad con responsable,
actualización de indicadores, alertas sin duplicados y archivos PDF y Excel.

## Datos ficticios de la demostración

Para SQL Server, ejecuta [seed_admisiones_demo.sql](seed_admisiones_demo.sql)
después del esquema y las tablas auxiliares, dentro de una base de pruebas
nueva. Incluye los cuatro roles, programas, un curso con actividad, dos
inscripciones y evidencia ficticia. Completa el puente de cuentas descrito
arriba para iniciar sesión desde el portal.

Para recrear la misma demostración local con SQLite, instala
`backend/requirements-dev.txt`. Desde la raíz compila el frontend en PowerShell:

```powershell
$env:VITE_USE_BACKEND = 'true'
$env:VITE_WHATSAPP_PILOT = 'true'
npm run build -- --outDir backend/.venv/admissions-build
```

Desde `backend/` ejecuta `python run_admissions_demo.py 55732`. El comando
crea dos bases SQLite aisladas, vincula las cuentas ficticias y sirve el portal
en `http://127.0.0.1:55732/` con correo y WhatsApp simulados. También puedes
ejecutarlo con `--seed-only` para generar únicamente las bases. En esta
demostración local puedes iniciar sesión como `admin@example.com`,
`coord@example.com`, `tutor@example.com` o `aspirante@example.com` con
`fictional-Native-Test-2026!`.
