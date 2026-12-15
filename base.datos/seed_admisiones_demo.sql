-- Datos ficticios para una base nueva de Admisiones en SQL Server.
SET NOCOUNT ON;
SET XACT_ABORT ON;
BEGIN TRANSACTION;

IF EXISTS (SELECT 1 FROM dbo.USUARIOS) OR EXISTS (SELECT 1 FROM dbo.PROGRAMAS_MAESTRIA)
    THROW 50001, 'La carga de demostracion requiere una base de Admisiones vacia.', 1;

DECLARE @hoy DATE = CONVERT(DATE, DATEADD(HOUR, -5, SYSUTCDATETIME()));
DECLARE @programa INT, @convocatoria INT, @curso INT, @actividad INT;
DECLARE @coordinador INT, @tutor INT, @aspirante INT, @otro INT;

INSERT INTO dbo.USUARIOS (ID_ROL, NOMBRES, APELLIDOS, EMAIL, PASSWORD_HASH)
SELECT r.ID_ROL, demo.nombre, 'Ficticio', demo.correo, 'SINTETICO_NO_USADO'
FROM (VALUES
    ('ADMIN', 'admin', 'admin@example.com'),
    ('COORDINADOR', 'coord', 'coord@example.com'),
    ('TUTOR', 'tutor', 'tutor@example.com'),
    ('TUTOR', 'otro-tutor', 'otro-tutor@example.com'),
    ('POSTULANTE', 'aspirante', 'aspirante@example.com'),
    ('POSTULANTE', 'otro-aspirante', 'otro-aspirante@example.com')
) AS demo(rol, nombre, correo)
JOIN dbo.ROLES AS r ON r.NOMBRE = demo.rol;

SELECT @coordinador = ID_USUARIO FROM dbo.USUARIOS WHERE EMAIL = 'coord@example.com';
SELECT @tutor = ID_USUARIO FROM dbo.USUARIOS WHERE EMAIL = 'tutor@example.com';
SELECT @aspirante = ID_USUARIO FROM dbo.USUARIOS WHERE EMAIL = 'aspirante@example.com';
SELECT @otro = ID_USUARIO FROM dbo.USUARIOS WHERE EMAIL = 'otro-aspirante@example.com';

INSERT INTO dbo.PROGRAMAS_MAESTRIA (CODIGO, NOMBRE) VALUES ('DEMO', N'Maestría de demostración');
SET @programa = CONVERT(INT, SCOPE_IDENTITY());
INSERT INTO dbo.PROGRAMAS_MAESTRIA (CODIGO, NOMBRE) VALUES ('OTRO', 'Programa de otro equipo');

INSERT INTO dbo.CONVOCATORIAS (ID_PROGRAMA, NOMBRE, FECHA_INICIO, FECHA_CIERRE)
VALUES (@programa, 'Convocatoria ficticia', DATEADD(DAY, -2, @hoy), DATEADD(DAY, 15, @hoy));
SET @convocatoria = CONVERT(INT, SCOPE_IDENTITY());
INSERT INTO dbo.CURSOS_PREPARATORIOS (ID_CONVOCATORIA, CODIGO, NOMBRE, FECHA_LIMITE)
VALUES (@convocatoria, 'MET', N'Metodología de investigación', DATEADD(DAY, 15, @hoy));
SET @curso = CONVERT(INT, SCOPE_IDENTITY());
INSERT INTO dbo.ACTIVIDADES_CURSO (ID_CURSO, TIPO, TITULO, PONDERACION, FECHA_LIMITE)
VALUES (@curso, 'PROYECTO', N'Pregunta de investigación', 100, DATEADD(DAY, 5, @hoy));
SET @actividad = CONVERT(INT, SCOPE_IDENTITY());

INSERT INTO dbo.POSTULANTES_PERFIL (ID_POSTULANTE, IDENTIFICACION)
VALUES (@aspirante, 'DEMO-24'), (@otro, 'DEMO-25');
INSERT INTO dbo.INSCRIPCIONES_CURSO
    (ID_POSTULANTE, ID_CURSO, ESTADO_PROCESO, PORCENTAJE_AVANCE, CALIFICACION_ACTUAL)
VALUES (@aspirante, @curso, 'APROBADO', 100, 92), (@otro, @curso, 'EN_CURSO', 0, 0);

INSERT INTO dbo.ASIGNACIONES_TUTOR (ID_INSCRIPCION, ID_TUTOR)
SELECT ID_INSCRIPCION, @tutor FROM dbo.INSCRIPCIONES_CURSO
WHERE ID_POSTULANTE = @otro AND ID_CURSO = @curso;
INSERT INTO dbo.EVIDENCIAS_ENTREGA
    (ID_INSCRIPCION, ID_ACTIVIDAD, TIPO_ENTREGA, NOMBRE_ARCHIVO, URL_ARCHIVO, ESTADO_REVISION, CALIFICACION, REVISADO_POR, REVISADO_EN)
SELECT ID_INSCRIPCION, @actividad, 'PROYECTO', 'evidencia-ficticia.pdf', 'ficticio', 'APROBADA', 92, @tutor, SYSUTCDATETIME()
FROM dbo.INSCRIPCIONES_CURSO WHERE ID_POSTULANTE = @aspirante AND ID_CURSO = @curso;

INSERT INTO dbo.PARAMETROS_SISTEMA (CLAVE, VALOR)
VALUES (CONCAT('COORDINACION_PROGRAMAS_', @coordinador), CONVERT(VARCHAR(12), @programa));

COMMIT TRANSACTION;
