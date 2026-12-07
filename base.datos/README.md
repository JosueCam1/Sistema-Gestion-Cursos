# Base de Datos: Sistema de Gestión de Cursos Preparatorios para Programas de Maestría

Este documento describe la arquitectura, el modelo relacional y las reglas de negocio implementadas en el script de base de datos (**SQL Server / T-SQL**) para el **Sistema de Gestión de Cursos Preparatorios para Programas de Maestría**.

---

## 1. Propósito del Modelo

La base de datos está diseñada para garantizar la **trazabilidad integral** del proceso de admisión y nivelación de postulantes a programas de maestría, cubriendo:

- Parametrización académica de programas, convocatorias, cursos preparatorios y actividades/proyectos evaluables.
- Gestión de postulantes, documentación personal y carga de evidencias (certificados PDF y proyectos).
- Seguimiento individualizado por parte de tutores con registro multicanal y compromisos.
- Detección temprana de deserción mediante alertas automáticas y clasificación de riesgo (**Alto, Medio, Bajo**).
- Auditoría completa de acciones y soporte directo para reportes consolidados (PDF/Excel) y dashboard ejecutivo.

---

## 2. Arquitectura por Dominios Funcionales

El esquema consta de **17 tablas** organizadas en **7 módulos funcionales**:

### Módulo 1: Identidad, Roles y Perfil del Postulante
| Tabla | Descripción |
| :--- | :--- |
| `ROLES` | Catálogo de perfiles de acceso al sistema (`ADMIN`, `COORDINADOR`, `TUTOR`, `POSTULANTE`). |
| `USUARIOS` | Almacena credenciales, datos básicos de contacto y estado activo de todos los actores del sistema. |
| `POSTULANTES_PERFIL` | Extensión `1:1` de `USUARIOS` con información académica y de identificación exclusiva de los postulantes. |
| `DOCUMENTOS_PERSONALES` | Registro de documentos habilitantes cargados por el postulante (cédula, título, hoja de vida, certificados) y su estado de validación. |

### Módulo 2: Programas, Convocatorias y Parametrización
| Tabla | Descripción |
| :--- | :--- |
| `PARAMETROS_SISTEMA` | Configuración global clave-valor (plazos máximos, umbrales de inactividad, parámetros operativos). |
| `PROGRAMAS_MAESTRIA` | Catálogo de programas de posgrado ofrecidos por la institución. |
| `CONVOCATORIAS` | Periodos de admisión asociados a un programa, con fechas de inicio/cierre, nota mínima y porcentaje mínimo de avance requerido. |
| `REQUISITOS_PROGRAMA` | Lista de requisitos obligatorios u opcionales configurados por el coordinador para cada convocatoria. |

### Módulo 3: Cursos Preparatorios, Actividades y Proyectos
| Tabla | Descripción |
| :--- | :--- |
| `CURSOS_PREPARATORIOS` | Cursos de nivelación vinculados a una convocatoria con su fecha límite general de cumplimiento. |
| `ACTIVIDADES_CURSO` | Unidades evaluables dentro de un curso (`ACTIVIDAD` o `PROYECTO`), con su ponderación porcentual (`0 < ponderacion <= 100`), fecha límite y bandera de obligatoriedad de archivo PDF. |

### Módulo 4: Inscripciones y Asignación de Tutores
| Tabla | Descripción |
| :--- | :--- |
| `INSCRIPCIONES_CURSO` | Relación entre el postulante y el curso preparatorio. Centraliza el porcentaje de avance, calificación acumulada, nivel de riesgo (`BAJO`, `MEDIO`, `ALTO`) y estado del proceso (`EN_CURSO`, `APROBADO`, `REPROBADO`, `RETIRADO`). |
| `ASIGNACIONES_TUTOR` | Vincula a cada inscripción con el tutor responsable de su acompañamiento académico y administrativo. |

### Módulo 5: Evidencias y Evaluación
| Tabla | Descripción |
| :--- | :--- |
| `EVIDENCIAS_ENTREGA` | Registra cada entrega realizada por el postulante (`CERTIFICADO_PDF` o `PROYECTO`), la ruta en almacenamiento seguro, fecha de carga, estado de revisión (`PENDIENTE`, `APROBADA`, `RECHAZADA`), calificación, observaciones y usuario revisor. |

### Módulo 6: Seguimiento de Tutores y Trazabilidad
| Tabla | Descripción |
| :--- | :--- |
| `SEGUIMIENTOS_TUTOR` | Bitácora de gestiones realizadas por el tutor: fecha, hora, medio de contacto (`LLAMADA`, `CORREO`, `WHATSAPP`, `VIDEOCONFERENCIA`, `PRESENCIAL`), resultado, compromisos, recomendaciones, próxima acción, respuesta del postulante y estado del caso. |
| `HISTORIAL_TRAZABILIDAD` | Línea de tiempo cronológica e inmutable que consolida todas las interacciones sobre una inscripción (contactos de tutor, correos automáticos, cambios de estado, entregas y alertas). |

### Módulo 7: Notificaciones, Alertas y Auditoría
| Tabla | Descripción |
| :--- | :--- |
| `NOTIFICACIONES_ENVIADAS` | Historial de correos automáticos disparados por eventos del sistema (registro, inscripción, carga/aprobación/rechazo de evidencias y recordatorios a `15, 10, 5, 3 y 1` días del vencimiento). |
| `ALERTAS_RIESGO` | Registro de alertas generadas según el semáforo de riesgo (`ALTO`, `MEDIO`, `BAJO`), indicando el motivo y los días restantes. |
| `BITACORA_AUDITORIA` | Registro técnico de seguridad y control interno (`INSERT`, `UPDATE`, `DELETE`, `LOGIN`, `EXPORT`) con detalle en formato JSON validado (`ISJSON`) e IP de origen. |

---

## 3. Diagrama Entidad-Relación (Resumen de Cardinalidades)

```text
ROLES (1) ────────< (N) USUARIOS
                         │
                         ├── (1:1) ── POSTULANTES_PERFIL
                         │                 │
                         │                 ├── (1:N) ── DOCUMENTOS_PERSONALES
                         │                 └── (1:N) ── INSCRIPCIONES_CURSO
                         │                                   │
PROGRAMAS_MAESTRIA (1) ──< (N) CONVOCATORIAS                  ├── (1:N) ── ASIGNACIONES_TUTOR >── USUARIOS (Tutor)
                                │                            ├── (1:N) ── EVIDENCIAS_ENTREGA >── ACTIVIDADES_CURSO
                                ├── (1:N) ── REQUISITOS      ├── (1:N) ── SEGUIMIENTOS_TUTOR
                                └── (1:N) ── CURSOS_PREP. ───┼── (1:N) ── HISTORIAL_TRAZABILIDAD
                                                 │           ├── (1:N) ── ALERTAS_RIESGO
                                                 └── (1:N) ──┴── (1:N) ── NOTIFICACIONES_ENVIADAS
```

---

## 4. Decisiones Técnicas y Reglas de Integridad (SQL Server)

1. **Tipos de datos optimizados para T-SQL:**
   - Identificadores autoincrementales mediante `INT IDENTITY(1,1)` para catálogos/entidades maestras y `BIGINT IDENTITY(1,1)` para tablas de alto crecimiento histórico (`HISTORIAL_TRAZABILIDAD`, `NOTIFICACIONES_ENVIADAS`, `ALERTAS_RIESGO`, `BITACORA_AUDITORIA`).
   - Precisión temporal con `DATETIME2` y `SYSDATETIME()`.
   - Validación nativa de payload JSON en `BITACORA_AUDITORIA` mediante `NVARCHAR(MAX)` y `CHECK (ISJSON(DETALLE_JSON) = 1)`.
2. **Prevención de ciclos en cascada (`Error 1785` de SQL Server):**
   - Las relaciones principales desde `INSCRIPCIONES_CURSO` hacia sus registros dependientes utilizan `ON DELETE CASCADE`, mientras que las referencias secundarias hacia `USUARIOS` o `EVIDENCIAS_ENTREGA` utilizan `ON DELETE NO ACTION` para evitar múltiples rutas de eliminación en cascada.
3. **Almacenamiento desacoplado de archivos:**
   - Los archivos PDF y proyectos no se almacenan como `VARBINARY` dentro de la base de datos transaccional; en su lugar, se persiste la ruta/URL del repositorio de archivos (`URL_ARCHIVO`, `URL_ALMACENAMIENTO`) junto con sus metadatos y estados de validación.
4. **Restricciones de negocio (`CHECK` y `UNIQUE`):**
   - Unicidad de inscripción por postulante y curso (`UQ_POSTULANTE_CURSO`).
   - Control de rangos de ponderación (`0 < PONDERACION <= 100`) y coherencia cronológica de convocatorias (`FECHA_CIERRE >= FECHA_INICIO`).
   - Dominios cerrados mediante restricciones `CHECK` para estados de revisión, niveles de riesgo, tipos de contacto y roles.

---

## 5. Mapeo con Reportes e Indicadores del Sistema

| Requerimiento Funcional | Tablas Fuente Principales |
| :--- | :--- |
| **Dashboard Ejecutivo** (Total postulantes, cursos activos, aprobados, en riesgo, % cumplimiento, seguimientos sin respuesta) | `INSCRIPCIONES_CURSO`, `CURSOS_PREPARATORIOS`, `EVIDENCIAS_ENTREGA`, `SEGUIMIENTOS_TUTOR` |
| **Reporte Individual del Postulante (PDF)** | `USUARIOS`, `POSTULANTES_PERFIL`, `PROGRAMAS_MAESTRIA`, `INSCRIPCIONES_CURSO`, `EVIDENCIAS_ENTREGA`, `SEGUIMIENTOS_TUTOR` |
| **Matriz Consolidada de Seguimiento (Excel / PDF)** | `INSCRIPCIONES_CURSO`, `POSTULANTES_PERFIL`, `PROGRAMAS_MAESTRIA`, `CURSOS_PREPARATORIOS`, `ASIGNACIONES_TUTOR`, `SEGUIMIENTOS_TUTOR` |
| **Informe de Trazabilidad (Excel / PDF)** | `HISTORIAL_TRAZABILIDAD`, `SEGUIMIENTOS_TUTOR`, `USUARIOS`, `INSCRIPCIONES_CURSO` |

---

## 6. Instrucciones de Ejecución

1. Abrir **SQL Server Management Studio (SSMS)** o **Azure Data Studio** conectado a su instancia de SQL Server (2016 o superior recomendado por el soporte de `ISJSON`).
2. Crear la base de datos destino y seleccionarla:
   ```sql
   CREATE DATABASE SISTEMAGESTIONCURSOSMAESTRIA;
   GO
   USE SISTEMAGESTIONCURSOSMAESTRIA;
   GO
   ```
3. Ejecutar el script DDL completo en orden secuencial respetando los separadores de lote `GO`.
4. Verificar que la tabla `ROLES` contenga los 4 registros iniciales (`ADMIN`, `COORDINADOR`, `TUTOR`, `POSTULANTE`).