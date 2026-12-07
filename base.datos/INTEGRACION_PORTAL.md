# Integración del esquema de admisiones con el portal

> Esta guía describe el puente de importación. Para el flujo nativo de lectura
> y escritura, usa [Admisiones nativas](ADMISIONES_NATIVAS.md).

El archivo [bdd.maestrias.sql](bdd.maestrias.sql) es el aporte original de
[mil22-m](https://github.com/JosueCam1/Sistema-Gestion-Cursos/commit/910711c764091a6b11ef39d4dcd2995013b32d19).
Se conserva sin cambios. El portal utiliza una proyección de sus datos en una
segunda base. No ejecutes el script original en la base del portal: crea una base
con nombre fijo, usa separadores `GO` y la tabla `ROLES` puede chocar con `roles`
en SQL Server con intercalación insensible a mayúsculas.

## Prueba aislada

1. Instala el aporte original en una **instancia de pruebas**, o usa una copia
   sin datos reales de la base de admisiones. Concede al usuario de conexión
   únicamente lectura sobre las tablas de origen del puente.
2. Crea otra base de pruebas para el portal. En `backend/.env` usa
   `DATABASE_URL` para el portal y `MIL22_SOURCE_DATABASE_URL` para admisiones.
   Guarda ambas cadenas en privado. Mantén apagados los canales reales.
3. En `backend/`, ejecuta `python -m alembic upgrade head` y crea un
   administrador **local** con `python -m app.create_user`. Localiza su ID
   en Usuarios con una sesión administradora.
4. Ejecuta `python -m app.mil22_sync --source-label admisiones-prueba --author-id ID`.
   Calcula el resultado y revierte la transacción. Revisa el resultado y las
   colisiones antes de repetirlo con `--apply`. Conserva la etiqueta en futuros
   ciclos. No hay fusión automática por correo o código.
5. Antes de cada aplicación, respalda la tabla de destino y pausa API y
   trabajadores. La lectura del origen y la escritura del portal están
   separadas. El portal reconstruye en una sola transacción sus matrículas,
   tutorías y estados de evidencia importados sin borrar datos propios.
6. Para probar inicio de sesión con una cuenta importada, asigna una contraseña
   **desde el portal**, por un canal seguro. No se lee ni se copia
   `PASSWORD_HASH`, la identificación ni el teléfono desde admisiones. La
   vinculación de NORA requiere su propia verificación y consentimiento.

## Alcance

- Programas, convocatorias y sus requisitos, cursos, actividades, matrículas
  y tutorías tienen vínculos con los IDs originales. Los roles admitidos son
  ADMIN → administrador, TUTOR → profesor y POSTULANTE → estudiante.
  Con la migración 0009, COORDINADOR se vincula al rol independiente coordinador.
  Un cambio de rol de una cuenta importada bloquea la cuenta y sus sesiones
  hasta que se revise. El teléfono fuente nunca habilita mensajes.
- El esquema fuente no tiene paralelos. `M-<id>` es un identificador técnico
  del curso dentro del portal, no un paralelo registrado en admisiones. Un
  curso activo y una convocatoria activa habilitan el acceso de las
  inscripciones no retiradas; los retirados conservan su fila histórica pero
  no acceso al contenido. Si el origen no contempla esa política, no apliques
  la importación hasta revisar el criterio.
- Los plazos que son fechas, sin hora, vencen a las 23:59:59 de Ecuador.
  Las ponderaciones se muestran, no se recalcula el promedio fuente. El
  estudiante ve su avance y sus notas de la última sincronización.
- NORA consulta las actividades y matrículas reconciliadas, muestra solamente
  los tutores asociados a esa inscripción y no insiste con evidencias
  pendientes de revisión o aprobadas. El tutor tiene una lista limitada
  a las personas asignadas; eso no le da gestión sobre todo el curso.
- Se proyecta el último estado de evidencia por actividad y estudiante. No se
  importan o abren URLs externas de archivos. El portal acepta el PDF requerido
  y lo guarda como un adjunto **privado del portal** (máx. 8 MB), descargable por
  su dueño o quienes ya administran ese curso. No actualiza
  `EVIDENCIAS_ENTREGA` en admisiones ni escribe URLs allí. En producción conviene
  agregar escaneo de archivos y un almacenamiento privado revisado por el equipo.
- El portal muestra avance y riesgo importados, y administración ve el total de
  alertas abiertas y la fecha de último contacto. No se copian documentos
  personales, notas privadas, bitácoras, reportes ni el historial de
  notificaciones; siguen en la base nativa. Este puente **no es continuo ni
  bidireccional** y los cambios de matrícula cobran efecto al reconciliar.
  No lo actives para usuarios reales sin definir frecuencia, administración
  de accesos, desactivación y un mecanismo de revisión de discrepancias.

## Pruebas

En `backend/`: `python -m pytest -q`. Las pruebas nuevas crean dos bases
aisladas SQLite con los nombres de columnas del origen, comprueban ensayo sin
escritura, sincronización repetible, permisos de tutorías, acceso autenticado a
PDFs, retiro de matrícula y NORA. Esto no equivale a haber ejecutado el esquema
del equipo en SQL Server. Se requiere una prueba en SQL Server con la copia
aislada antes de aplicar la migración al entorno del equipo.
