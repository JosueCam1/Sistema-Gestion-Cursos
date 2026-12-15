import { LabelInput } from "../components/ui/LabelInput.jsx";
import { useCallback, useEffect, useState } from "react";
import { BookOpen, ClipboardCheck, FileText, History, ListChecks, Settings, UserRound, Users } from "lucide-react";
import { apiBaseUrl, apiRequest } from "../services/apiClient.js";
import { usePortalLanguage } from "../services/portalLanguage.jsx";
import { PortalFilePicker } from "../components/ui/PortalFilePicker.jsx";
import { ExecutiveDashboardPage } from "./coordinator/ExecutiveDashboardPage.jsx";
import { AdminDashboardPage } from "./admin/AdminDashboardPage.jsx";
import { AdminSettingsPage } from "./admin/AdminSettingsPage.jsx";
import { AdminUsersPage } from "./admin/AdminUsersPage.jsx";
import { ReportsReferencePage } from "./coordinator/ReportsPage.jsx";
import { Section } from "../components/board/BoardPrimitives.jsx";
import "../native-admissions.css";

const ROOT = "/admissions";
const PDF = ["application/pdf"];
const enrollmentStates = ["EN_CURSO", "APROBADO", "REPROBADO", "RETIRADO"];
const documentStates = ["APROBADO", "RECHAZADO"];
const evidenceStates = ["APROBADA", "RECHAZADA"];
const contactChannels = ["LLAMADA", "CORREO", "WHATSAPP", "VIDEOCONFERENCIA", "PRESENCIAL"];
const contactStates = ["ABIERTO", "EN_SEGUIMIENTO", "RESUELTO", "CRITICO"];
const labels = {
  ADMIN: "Administración", COORDINADOR: "Coordinación", TUTOR: "Tutoría", POSTULANTE: "Postulante",
  EN_CURSO: "En curso", APROBADO: "Aprobado", REPROBADO: "Reprobado", RETIRADO: "Retirado",
  PENDIENTE: "Pendiente", APROBADA: "Aprobada", RECHAZADO: "Rechazado", RECHAZADA: "Rechazada",
  BORRADOR: "Borrador", ACTIVA: "Activa", CERRADA: "Cerrada", ALTO: "Alto", MEDIO: "Medio", BAJO: "Bajo",
  LLAMADA: "Llamada", CORREO: "Correo", WHATSAPP: "WhatsApp", VIDEOCONFERENCIA: "Videoconferencia", PRESENCIAL: "Presencial",
  ABIERTO: "Abierto", EN_SEGUIMIENTO: "En seguimiento", RESUELTO: "Resuelto", CRITICO: "Crítico",
  CERTIFICADO_PDF: "Certificado PDF", PROYECTO: "Proyecto", ACTIVIDAD: "Actividad",
  CEDULA: "Cédula", TITULO: "Título", CV: "CV", CERTIFICADO: "Certificado",
  CONTACTO_TUTOR: "Contacto de tutor", CAMBIO_ESTADO: "Cambio de estado", ENTREGA: "Entrega", ALERTA: "Alerta",
};
const localEnglish = {
  "Admisiones y cursos preparatorios": "Admissions and preparatory courses", "Administración": "Administration",
  "Coordinación": "Coordination", "Tutoría": "Tutoring", "Postulante": "Applicant",
  "Catálogo": "Catalog", "Mi expediente": "My application record", "Inscripciones": "Enrollments",
  "Entregas": "Submissions", "Trazabilidad": "History", "Documentos": "Documents", "Configuración": "Settings",
  "Programas, convocatorias y requisitos": "Programs, calls, and requirements",
  "Todavía no hay registros para mostrar.": "There are no records to display yet.",
  "No tienes una cuenta de admisiones habilitada.": "Your admissions account is not enabled.",
  "El módulo de admisiones no está disponible en este entorno.": "The admissions module is unavailable in this environment.",
  "Cambios guardados.": "Changes saved.", "Cargando admisiones…": "Loading admissions…", "Descargar PDF": "Download PDF",
  "Guardar": "Save", "Enviar PDF": "Submit PDF", "Inscribirme": "Enroll", "Guardar perfil": "Save profile",
  "Progreso": "Progress", "Revisar documentos": "Review documents", "Revisar evidencias": "Review submissions",
  "No se pudo abrir admisiones.": "Admissions could not be opened.",
  "Seguimiento": "Follow-up",
  "Contacto de tutor": "Tutor contact",
  "Cambio de estado": "Status change",
  "Entrega": "Submission",
  "Alerta": "Alert",
  "Activar cuenta": "Activate account",
  "Desactivar cuenta": "Deactivate account",
  "¿Desactivar esta cuenta de admisiones?": "Deactivate this admissions account?",
  "Alertas de riesgo": "Risk alerts",
  "Asignar": "Assign",
  "Asignar tutor": "Assign tutor",
  "Auditoría": "Audit",
  "Calificación": "Grade",
  "Calificación sobre 100": "Grade out of 100",
  "Ciudad": "City",
  "Completa los datos que solicita admisiones.": "Complete the information required for admissions.",
  "Consulta el catálogo antes de elegir un curso preparatorio.": "Review the catalog before selecting a preparatory course.",
  "Contactos de tutoría": "Tutoring contacts",
  "Crear un registro": "Create a record",
  "Cuentas de admisiones": "Admissions accounts",
  "Curso preparatorio": "Preparatory course",
  "Días restantes": "Days remaining",
  "Entrega un PDF de hasta 8 MB.": "Upload a PDF up to 8 MB.",
  "Estado de la inscripción": "Enrollment status",
  "Estado de revisión": "Review status",
  "Estado de validación": "Validation status",
  "Estado del caso": "Case status",
  "Exportar inscripciones CSV": "Export enrollments CSV",
  "Fecha de nacimiento": "Date of birth",
  "Guarda tu expediente antes de inscribirte.": "Save your profile before enrolling.",
  "Guarda tu perfil antes de adjuntar documentos.": "Save your profile before uploading documents.",
  "Guardar estado": "Save status",
  "Guardar revisión": "Save review",
  "Historial de la inscripción": "Enrollment history",
  "Pendiente de asignar tutor": "Waiting for tutor assignment",
  "Tutor asignado": "Tutor assigned",
  "Coordinación te asignará un tutor. Tu inscripción ya está registrada.": "Coordination will assign you a tutor. Your enrollment is already registered.",
  "Todavía no tienes inscripciones asignadas. Aparecerán aquí cuando Coordinación te asigne como tutor.": "You do not have any assigned enrollments yet. They will appear here once Coordination assigns you as their tutor.",
  "Identificación": "Identification",
  "Información académica del sistema de admisiones.": "Academic information from the admissions system.",
  "Inscripción": "Enrollment",
  "Inscripción asignada": "Assigned enrollment",
  "Inscripciones y tutorías": "Enrollments and tutoring",
  "Institución de grado": "Degree institution",
  "Marcar como resuelta": "Mark as resolved",
  "Medio de contacto": "Contact channel",
  "Mis entregas": "My submissions",
  "Mis inscripciones": "My enrollments",
  "Necesitas una inscripción en curso para enviar evidencias.": "You need an active enrollment to submit work.",
  "Notificaciones de admisiones": "Admissions notices",
  "Próxima acción": "Next action",
  "Registrar contacto": "Record contact",
  "Registro para editar": "Record to edit",
  "Respuesta del postulante": "Applicant response",
  "Resultado del contacto": "Contact outcome",
  "Revisa archivos y registra la decisión de cada evidencia.": "Review files and record a decision for each submission.",
  "Revisa el avance, el riesgo y la tutoría por inscripción.": "Review progress, risk and tutoring for each enrollment.",
  "Consulta el avance y el estado de tus cursos.": "Review your progress and course status.",
  "Adjunta y consulta los PDF de tus actividades.": "Upload and review your activity PDFs.",
  "Secciones de admisiones": "Admissions sections",
  "Selecciona una opción": "Select an option",
  "Tipo de documento": "Document type",
  "Tipo de entrega": "Submission type",
  "Título de grado": "Degree",
  "Ponderación (%)": "Weight (%)",
  "Nota mínima (%)": "Minimum grade (%)",
  "Avance mínimo (%)": "Minimum progress (%)",
  "CURSO": "Course",
  "En curso": "In progress",
  "Aprobado": "Approved",
  "Reprobado": "Failed",
  "Retirado": "Withdrawn",
  "Aprobada": "Approved",
  "Rechazado": "Rejected",
  "Rechazada": "Rejected",
  "Cerrada": "Closed",
  "Bajo": "Low",
  "Medio": "Medium",
  "Alto": "High",
  "Resuelto": "Resolved",
  "En seguimiento": "In follow-up",
  "Abierto": "Open",
  "Crítico": "Critical",
  "Requiere PDF": "PDF required",
  "Proyectos": "Projects",
  "Actividades y proyectos": "Activities and projects",
  "Cursos preparatorios": "Preparatory courses",
  "Crear cuenta de admisiones": "Create an admissions account",
  "Esta operación no crea una contraseña para el portal. Configúrala por separado.": "This does not create a portal password. Provision it separately.",
  "Apellidos": "Last name",
  "Nombres": "First name",
  "Crear alerta": "Create an alert",
  "Motivo": "Reason",
  "Registrar alerta de riesgo": "Record risk alert",
  "Convocatorias": "Admissions calls",
  "Parámetros": "Parameters",
  "Clave": "Key",
  "Valor": "Value",

};
const allowedLocale = { es: "es-EC", en: "en-US" };
const catalogGroups = [
  { key: "programs", label: "Programas", singular: "Programa", id: "ID_PROGRAMA", title: "NOMBRE",
    fields: [["CODIGO","Código","text",30],["NOMBRE","Nombre","text",180],["FACULTAD","Facultad","optional",120],["ACTIVO","Activo","bool",true]] },
  { key: "calls", label: "Convocatorias", singular: "Convocatoria", id: "ID_CONVOCATORIA", title: "NOMBRE",
    fields: [["ID_PROGRAMA","Programa","programs"],["NOMBRE","Nombre","text",120],["FECHA_INICIO","Fecha de inicio","date"],
      ["FECHA_CIERRE","Fecha de cierre","date"],["NOTA_MINIMA_APROBACION","Nota mínima (%)","number",70],
      ["PORCENTAJE_MINIMO_AVANCE","Avance mínimo (%)","number",100],["ESTADO","Estado",["BORRADOR","ACTIVA","CERRADA"]]] },
  { key: "requirements", label: "Requisitos", singular: "Requisito", id: "ID_REQUISITO", title: "DESCRIPCION",
    fields: [["ID_CONVOCATORIA","Convocatoria","calls"],["DESCRIPCION","Descripción","text",255],["OBLIGATORIO","Obligatorio","bool",true]] },
  { key: "courses", label: "Cursos preparatorios", singular: "Curso", id: "ID_CURSO", title: "NOMBRE",
    fields: [["ID_CONVOCATORIA","Convocatoria","calls"],["CODIGO","Código","text",30],["NOMBRE","Nombre","text",160],
      ["DESCRIPCION","Descripción","textarea",2000],["FECHA_LIMITE","Fecha límite","date"],["ACTIVO","Activo","bool",true]] },
  { key: "activities", label: "Actividades y proyectos", singular: "Actividad", id: "ID_ACTIVIDAD", title: "TITULO",
    fields: [["ID_CURSO","Curso","courses"],["TIPO","Tipo",["ACTIVIDAD","PROYECTO"]],["TITULO","Título","text",160],
      ["DESCRIPCION","Descripción","textarea",2000],["PONDERACION","Ponderación (%)","weight",100],
      ["FECHA_LIMITE","Fecha límite","date"],["REQUIERE_PDF","Requiere PDF","bool",true]] },
];
const parameterGroup = { key: "configuration", label: "Parámetros", singular: "Parámetro", id: "ID_PARAMETRO", title: "CLAVE",
  fields: [["CLAVE","Clave","text",80],["VALOR","Valor","text",120],["DESCRIPCION","Descripción","optional",255]] };
const roleTabs = {
  POSTULANTE: [["catalog","Catálogo",BookOpen],["profile","Mi expediente",UserRound],["enrollments","Inscripciones",ListChecks],
    ["evidence","Entregas",ClipboardCheck],["tracking","Trazabilidad",History]],
  TUTOR: [["enrollments","Seguimiento",Users],["evidence","Entregas",ClipboardCheck],["tracking","Trazabilidad",History]],
  COORDINADOR: [["catalog","Catálogo",BookOpen],["enrollments","Inscripciones",Users],["documents","Documentos",FileText],
    ["evidence","Entregas",ClipboardCheck],["tracking","Trazabilidad",History]],
  ADMIN: [["catalog","Catálogo",BookOpen],["enrollments","Inscripciones",Users],["documents","Documentos",FileText],
    ["evidence","Entregas",ClipboardCheck],["tracking","Trazabilidad",History],["configuration","Configuración",Settings]],
};
const byGroup = (catalog, key) => Array.isArray(catalog?.[key]) ? catalog[key] : [];
const formData = event => {
  event.preventDefault();
  return new FormData(event.currentTarget);
};
const textValue = (values, key) => String(values.get(key) ?? "").trim();
const nullableText = (values, key) => textValue(values, key) || null;
const api = (path, method, body) => apiRequest(ROOT + path, {
  method, ...(body === undefined ? {} : { headers: {"Content-Type": "application/json"}, body: JSON.stringify(body) }),
});

function useAdmissionsLabels() {
  const { locale, t } = usePortalLanguage();
  const say = message => locale === "en" ? (localEnglish[message] ?? t(message)) : t(message);
  return { say, human: value => say(labels[value] ?? String(value ?? "—")), locale };
}

function dateText(value, locale) {
  if (!value) return "—";
  // SQL DATE is a civil date; do not shift it back a day in the browser.
  const date = new Date(/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(value) ? value + "T12:00:00-05:00" : value);
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat(allowedLocale[locale] ?? "es-EC", {
    dateStyle: "medium", timeZone: "America/Guayaquil",
  }).format(date);
}

function Heading({ title, hint }) {
  return <header className="adm-heading"><h3>{title}</h3>{hint && <p>{hint}</p>}</header>;
}

function Empty({ label }) {
  const { say } = useAdmissionsLabels();
  return <p className="portal-empty">{label ?? say("Todavía no hay registros para mostrar.")}</p>;
}

function Pill({ value }) {
  const { human } = useAdmissionsLabels();
  return <span className="portal-status" data-muted={["PENDIENTE","CERRADA","RETIRADO","ALTO","RECHAZADO","RECHAZADA","ERROR"].includes(value)}>
    {human(value)}
  </span>;
}

function OptionSelect({ name, label, options, defaultValue, disabled = false, required = true }) {
  const { say } = useAdmissionsLabels();
  return <LabelInput className="field"><span>{label}</span>
    <select name={name} defaultValue={defaultValue ?? ""} required={required} disabled={disabled}>
      <option value="">{say("Selecciona una opción")}</option>
      {options.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
    </select>
  </LabelInput>;
}

function Field({ name, label, value, type = "text", required = true, limit, ...props }) {
  return <LabelInput className="field"><span>{label}</span>{type === "textarea" ?
    <textarea name={name} defaultValue={value ?? ""} required={required} maxLength={limit} rows={3} {...props} /> :
    <input name={name} defaultValue={value ?? ""} type={type} required={required} maxLength={limit} {...props} />}</LabelInput>;
}

function PDFForm({ label, busy, onSend, children, onFileChange }) {
  const [file, setFile] = useState(null);
  const { say } = useAdmissionsLabels();
  return <form className="adm-form" onSubmit={async event => {
    const values = formData(event);
    if (file && await onSend(file, values)) setFile(null);
  }}>
    {children}
    <PortalFilePicker file={file} onChange={selected => { setFile(selected); onFileChange?.(selected); }}
      types={PDF} maxMiB={8} disabled={busy} help={say("Entrega un PDF de hasta 8 MB.")} />
    <button type="submit" className="button button-primary" disabled={!file || busy}>{label ?? say("Enviar PDF")}</button>
  </form>;
}

function FileLink({ section, id, available }) {
  const { say } = useAdmissionsLabels();
  return available ? <a className="button button-light" href={
    apiBaseUrl.replace(/\/$/, "") + ROOT + "/files/" + section + "/" + encodeURIComponent(id)}>{say("Descargar PDF")}</a> : null;
}

function CatalogFields({ item, definition, options }) {
  const { say, human } = useAdmissionsLabels();
  return <div className="adm-fields">{definition.fields.map(([key, label, kind, preset]) => {
    if (kind === "bool") return <label key={key} className="adm-checkbox"><input type="checkbox" name={key}
      defaultChecked={Boolean(item?.[key] ?? preset)} /> {say(label)}</label>;
    if (Array.isArray(kind)) return <OptionSelect key={key} name={key} label={say(label)} defaultValue={item?.[key] ?? kind[0]}
      options={kind.map(value => [value, human(value)])} />;
    if (key.startsWith("ID_")) {
      const def = catalogGroups.find(group => group.key === kind);
      return <OptionSelect key={key} name={key} label={say(label)} defaultValue={item?.[key]}
        options={byGroup(options, kind).map(row => [row[def.id], row[def.title]])} />;
    }
    const numeric = kind === "number" || kind === "weight";
    return <Field key={key} name={key} label={say(label)} required={!["optional","textarea"].includes(kind)}
      type={numeric ? "number" : kind === "optional" ? "text" : kind}
      value={item?.[key] ?? (numeric ? preset : "")} limit={numeric ? undefined : preset} min={numeric ? (kind === "weight" ? 0.01 : 0) : undefined}
      max={numeric ? 100 : undefined} step={numeric ? 0.01 : undefined} />;
  })}</div>;
}

function ManageCatalog({ definition, rows, options, busy, perform }) {
  const [selected, setSelected] = useState("");
  const { say } = useAdmissionsLabels();
  const item = rows.find(row => String(row[definition.id]) === selected);
  return <section className="card adm-card">
    <Heading title={say(definition.label)} />
    <LabelInput className="field"><span>{say("Registro para editar")}</span>
      <select value={selected} onChange={event => setSelected(event.target.value)}>
        <option value="">{say("Crear un registro")}</option>
        {rows.map(row => <option key={row[definition.id]} value={row[definition.id]}>
          {row[definition.title]} · #{row[definition.id]}</option>)}
      </select>
    </LabelInput>
    <form key={selected} className="adm-form" onSubmit={async event => {
      const form = event.currentTarget, values = formData(event);
      const body = Object.fromEntries(definition.fields.map(([name, , kind]) => [
        name, kind === "bool" ? values.has(name) :
          name.startsWith("ID_") || kind === "number" || kind === "weight" ? Number(values.get(name)) :
            ["optional","textarea"].includes(kind) ? nullableText(values, name) : textValue(values, name),
      ]));
      const updated = await perform(() => api("/manage/catalog/" + definition.key + (item ? "/" + item[definition.id] : ""),
        item ? "PUT" : "POST", body));
      if (updated && !item) form.reset();
    }}>
      <CatalogFields item={item} definition={definition} options={options} />
      <button type="submit" className="button button-primary" disabled={busy}>{say("Guardar")}</button>
    </form>
  </section>;
}

function Catalog({ catalog, staff, busy, perform, groups }) {
  const { say, human, locale } = useAdmissionsLabels();
  if (staff) return <div className="adm-grid">
    {catalogGroups.filter(definition => !groups || groups.includes(definition.key)).map(definition => <ManageCatalog key={definition.key} definition={definition} rows={byGroup(catalog, definition.key)}
      options={catalog} busy={busy} perform={perform} />)}
  </div>;
  const programs = byGroup(catalog, "programs");
  const calls = byGroup(catalog, "calls");
  const requirements = byGroup(catalog, "requirements");
  const courses = byGroup(catalog, "courses");
  const activities = byGroup(catalog, "activities");
  return <section className="card adm-card">
    <Heading title={say("Programas, convocatorias y requisitos")} hint={say("Consulta el catálogo antes de elegir un curso preparatorio.")} />
    {!programs.length && <Empty />}
    <div className="adm-grid">
    {programs.map(program => <article key={program.ID_PROGRAMA} className="adm-block">
      <h4>{program.NOMBRE}</h4><small>{program.FACULTAD}</small>
      {calls.filter(row => row.ID_PROGRAMA === program.ID_PROGRAMA).map(call => <details key={call.ID_CONVOCATORIA} className="adm-row">
        <summary>{call.NOMBRE} <Pill value={call.ESTADO} /></summary>
        <p>{dateText(call.FECHA_INICIO, locale)} – {dateText(call.FECHA_CIERRE, locale)}</p>
        <ul>{requirements.filter(row => row.ID_CONVOCATORIA === call.ID_CONVOCATORIA).map(row =>
          <li key={row.ID_REQUISITO}>{row.DESCRIPCION}{row.OBLIGATORIO ? " · " + say("Obligatorio") : ""}</li>)}</ul>
        {courses.filter(row => row.ID_CONVOCATORIA === call.ID_CONVOCATORIA).map(course => <div className="adm-block" key={course.ID_CURSO}>
          <strong>{course.NOMBRE}</strong><p>{course.DESCRIPCION}</p><small>{say("Fecha límite")}: {dateText(course.FECHA_LIMITE, locale)}</small>
          <ul>{activities.filter(row => row.ID_CURSO === course.ID_CURSO).map(row =>
            <li key={row.ID_ACTIVIDAD}>{row.TITULO} · {human(row.TIPO)} · {row.PONDERACION}%</li>)}</ul>
        </div>)}
      </details>)}
    </article>)}
    </div>
  </section>;
}

function DocumentRows({ rows, busy, perform, canReview }) {
  const { say, human, locale } = useAdmissionsLabels();
  if (!rows.length) return <Empty />;
  return <div className="adm-rows">{rows.map(row => <details key={row.ID_DOCUMENTO} className="adm-row">
    <summary><strong>{row.NOMBRE_ARCHIVO || human(row.TIPO_DOCUMENTO)}</strong> <Pill value={row.ESTADO_VALIDACION} /></summary>
    <p>{canReview && <>{row.NOMBRE_POSTULANTE ?? say("Postulante") + " #" + row.ID_POSTULANTE} · </>}{human(row.TIPO_DOCUMENTO)} · {dateText(row.CARGADO_EN, locale)}</p>
    {row.OBSERVACIONES && <p>{row.OBSERVACIONES}</p>}
    <FileLink section="documents" id={row.ID_DOCUMENTO} available={row.HAS_FILE} />
    {canReview && row.ESTADO_VALIDACION === "PENDIENTE" && <form className="adm-form" onSubmit={event => {
      const values = formData(event);
      perform(() => api("/review/documents/" + row.ID_DOCUMENTO, "PUT", {
        status: textValue(values, "status"), notes: textValue(values, "notes"),
      }));
    }}>
      <OptionSelect name="status" label={say("Estado de validación")}
        options={documentStates.map(state => [state, human(state)])} />
      <Field name="notes" label={say("Observaciones")} type="textarea" value={row.OBSERVACIONES} limit={2000} required={false} />
      <button type="submit" className="button button-primary" disabled={busy}>{say("Guardar")}</button>
    </form>}
  </details>)}</div>;
}

function Profile({ data, busy, perform, upload }) {
  const { say, human } = useAdmissionsLabels();
  const profile = data.profile ?? {};
  return <div className="adm-grid">
    <section className="card adm-card">
      <Heading title={say("Mi expediente")} hint={say("Completa los datos que solicita admisiones.")} />
      <form className="adm-form" key={JSON.stringify(profile)} onSubmit={event => {
        const values = formData(event);
        perform(() => api("/me/profile", "PUT", {
          identification: textValue(values, "identification"), birth_date: nullableText(values, "birth_date"),
          city: nullableText(values, "city"), degree: nullableText(values, "degree"), institution: nullableText(values, "institution"),
        }));
      }}>
        <Field name="identification" label={say("Identificación")} value={profile.IDENTIFICACION} limit={30} minLength={3} pattern="[A-Za-z0-9\-]+" autoComplete="off" />
        <Field name="birth_date" label={say("Fecha de nacimiento")} value={profile.FECHA_NACIMIENTO?.slice(0,10)} type="date" required={false} />
        <Field name="city" label={say("Ciudad")} value={profile.CIUDAD} limit={100} required={false} />
        <Field name="degree" label={say("Título de grado")} value={profile.TITULO_GRADO} limit={150} required={false} />
        <Field name="institution" label={say("Institución de grado")} value={profile.INSTITUCION_GRADO} limit={150} required={false} />
        <button type="submit" className="button button-primary" disabled={busy}>{say("Guardar perfil")}</button>
      </form>
    </section>
    <section className="card adm-card">
      <Heading title={say("Documentos")} />
      {data.profile ? <PDFForm busy={busy} onSend={(file, values) => upload("/me/documents", file, {kind: values.get("kind")})}>
        <OptionSelect name="kind" label={say("Tipo de documento")} options={["CEDULA","TITULO","CV","CERTIFICADO"].map(x => [x, human(x)])} />
      </PDFForm> : <p>{say("Guarda tu perfil antes de adjuntar documentos.")}</p>}
      <DocumentRows rows={data.documents ?? []} />
    </section>
  </div>;
}

function Enrollments({ data, applicant, manage, busy, perform }) {
  const { say, human, locale } = useAdmissionsLabels();
  const rows = data.enrollments ?? [];
  const tutorOptions = (data.tutors ?? [])
    .map(row => [row.ID_USUARIO, row.NOMBRE ?? row.NOMBRE_TUTOR ?? [row.NOMBRES, row.APELLIDOS].filter(Boolean).join(" ")]);
  const enrolled = new Set(rows.map(row => row.ID_CURSO));
  const courseOptions = byGroup(data.catalog, "courses")
    .filter(row => !enrolled.has(row.ID_CURSO))
    .map(row => [row.ID_CURSO, row.NOMBRE]);
  return <section className="card adm-card">
    <Heading title={say(applicant ? "Mis inscripciones" : "Inscripciones y tutorías")}
      hint={say(applicant ? "Consulta el avance y el estado de tus cursos." : "Revisa el avance, el riesgo y la tutoría por inscripción.")} />
    {manage && <a className="button button-light" href={apiBaseUrl.replace(/\/$/, "") + ROOT +
      "/export/enrollments"}>{say("Exportar inscripciones CSV")}</a>}
    {applicant && data.profile && <form className="adm-form" onSubmit={event => {
      const values = formData(event);
      perform(() => api("/me/enrollments", "POST", { course_id: Number(values.get("course_id")) }));
    }}>
      <OptionSelect name="course_id" label={say("Curso preparatorio")} options={courseOptions} disabled={!courseOptions.length} />
      <button type="submit" className="button button-primary" disabled={busy || !courseOptions.length}>{say("Inscribirme")}</button>
    </form>}
    {applicant && !data.profile && <p>{say("Guarda tu expediente antes de inscribirte.")}</p>}
    {!rows.length && <Empty label={data.role === "TUTOR"
      ? say("Todavía no tienes inscripciones asignadas. Aparecerán aquí cuando Coordinación te asigne como tutor.")
      : undefined} />}
    <div className="adm-rows">
      {rows.map(row => {
        const assignments = (data.assignments ?? []).filter(item => item.ID_INSCRIPCION === row.ID_INSCRIPCION && item.ACTIVO);
        // The current API provides an independent flag even when the assignment list is paginated.
        // The fallback also keeps this build compatible with the existing small local demo.
        const hasTutor = row.TIENE_TUTOR_ACTIVO ?? assignments.length > 0;
        const waiting = !hasTutor && row.ESTADO_PROCESO === "EN_CURSO";
        return <details className="adm-row" key={row.ID_INSCRIPCION}>
          <summary><strong>{row.NOMBRE_CURSO ?? "#" + row.ID_CURSO}</strong>
            {!applicant && row.NOMBRE_POSTULANTE && <> · {row.NOMBRE_POSTULANTE}</>} <Pill value={row.ESTADO_PROCESO} />
            {waiting && <span className="adm-tutor-pending">{say("Pendiente de asignar tutor")}</span>}
          </summary>
          <div className="adm-meta">
            <span>{say("Progreso")}: {row.PORCENTAJE_AVANCE ?? 0}%</span>
            <span>{say("Calificación")}: {row.CALIFICACION_ACTUAL ?? "—"}</span>
            <span>{say("Días restantes")}: {row.DIAS_RESTANTES ?? "—"}</span>
            {row.RIESGO_CALCULADO && <span>{say("Riesgo calculado")}: {human(row.RIESGO_CALCULADO)}
              {row.MOTIVOS_RIESGO?.length > 0 && <> · {row.MOTIVOS_RIESGO.join(", ")}</>}</span>}
            {!applicant && row.NIVEL_RIESGO && <span>{say("Riesgo")}: <Pill value={row.NIVEL_RIESGO} /></span>}
            <span>{say("Inscripción")}: {dateText(row.FECHA_INSCRIPCION, locale)}</span>
          </div>
          {waiting && applicant && <p>{say("Coordinación te asignará un tutor. Tu inscripción ya está registrada.")}</p>}
          {hasTutor && !assignments.length && <p>{say("Tutor asignado")}</p>}
          {assignments.length > 0 && <ul className="adm-inline-list">{assignments.map(item => <li key={item.ID_ASIGNACION ?? item.ID_TUTOR}>
            {say("Tutor")}: {item.NOMBRE_TUTOR ?? tutorOptions.find(([id]) => id === item.ID_TUTOR)?.[1] ?? "#" + item.ID_TUTOR}
          </li>)}</ul>}
          {manage && <a href={apiBaseUrl.replace(/\/$/, "") + ROOT + "/enrollments/" + row.ID_INSCRIPCION + "/report.pdf"}>
            {say("Descargar informe PDF")}
          </a>}
          {data.role === "ADMIN" && row.ESTADO_PROCESO === "APROBADO" && (
            row.AULA_PARALELO_ID ? <div>
              <p>{say("Paralelo académico")}: {(data.classroom_sections ?? []).filter(section => section.id === row.AULA_PARALELO_ID)
                .map(section => `${section.subject} · ${section.section} · ${section.term}`).join("") || row.AULA_PARALELO_ID}</p>
              <button type="button" className="button button-light" disabled={busy} onClick={() => {
                if (window.confirm(say("¿Retirar el vínculo con este paralelo?"))) {
                  perform(() => api("/enrollments/" + row.ID_INSCRIPCION + "/classroom", "DELETE"));
                }
              }}>{say("Retirar vínculo con el aula")}</button>
            </div> : <form className="adm-form" onSubmit={event => {
              event.preventDefault();
              const sectionId = Number(new FormData(event.currentTarget).get("section_id"));
              if (sectionId > 0) perform(() => api("/enrollments/" + row.ID_INSCRIPCION + "/classroom", "PUT", {section_id: sectionId}));
            }}>
              <OptionSelect name="section_id" label={say("Paralelo académico")} options={(data.classroom_sections ?? []).map(
                section => [section.id, `${section.subject} · ${section.section} · ${section.term}`]
              )} />
              <button type="submit" className="button button-primary" disabled={busy || !data.classroom_sections?.length}>
                {say("Matricular en el aula")}
              </button>
            </form>
          )}
          {manage && row.ESTADO_PROCESO === "EN_CURSO" && <div className="adm-grid">
            <form className="adm-form" onSubmit={event => {
              const values = formData(event);
              perform(() => api("/enrollments/" + row.ID_INSCRIPCION + "/status", "PUT", {status: textValue(values, "status")}));
            }}>
              <OptionSelect name="status" label={say("Estado de la inscripción")} defaultValue={row.ESTADO_PROCESO}
                options={enrollmentStates.map(value => [value, human(value)])} />
              <button type="submit" className="button button-primary" disabled={busy}>{say("Guardar estado")}</button>
            </form>
            <form className="adm-form" onSubmit={event => {
              const values = formData(event);
              perform(() => api("/enrollments/" + row.ID_INSCRIPCION + "/tutors", "POST", {tutor_id: Number(values.get("tutor_id"))}));
            }}>
              <OptionSelect name="tutor_id" label={say("Asignar tutor")} options={tutorOptions} disabled={!tutorOptions.length} />
              <button type="submit" className="button button-light" disabled={busy || !tutorOptions.length}>{say("Asignar")}</button>
            </form>
          </div>}
        </details>;
      })}
    </div>
  </section>;
}

function Evidence({ data, applicant, busy, perform, upload }) {
  const { say, human, locale } = useAdmissionsLabels();
  const [registration, setRegistration] = useState("");
  const rows = data.evidence ?? [];
  const own = (data.enrollments ?? []).filter(row => row.ESTADO_PROCESO === "EN_CURSO");
  const selected = own.find(row => String(row.ID_INSCRIPCION) === registration);
  const activities = byGroup(data.catalog, "activities")
    .filter(row => row.ID_CURSO === selected?.ID_CURSO);
  return <section className="card adm-card">
    <Heading title={say(applicant ? "Mis entregas" : "Revisar evidencias")}
      hint={say(applicant ? "Adjunta y consulta los PDF de tus actividades." : "Revisa archivos y registra la decisión de cada evidencia.")} />
    {applicant && own.length > 0 && <PDFForm key={registration} busy={busy || !activities.length}
      onSend={(file, values) => upload("/me/evidence", file, {
        enrollment_id: registration, activity_id: values.get("activity_id"), kind: values.get("kind"),
      })}>
      <LabelInput className="field"><span>{say("Inscripción")}</span>
        <select required value={registration} disabled={busy} onChange={event => setRegistration(event.target.value)}>
          <option value="">{say("Selecciona una opción")}</option>
          {own.map(row => <option key={row.ID_INSCRIPCION} value={row.ID_INSCRIPCION}>{row.NOMBRE_CURSO ?? "#" + row.ID_CURSO}</option>)}
        </select>
      </LabelInput>
      <OptionSelect name="activity_id" label={say("Actividad")} options={activities.map(row => [row.ID_ACTIVIDAD, row.TITULO])}
        disabled={!activities.length || busy} />
      <OptionSelect name="kind" label={say("Tipo de entrega")} options={["CERTIFICADO_PDF","PROYECTO"].map(x => [x, human(x)])}
        disabled={!activities.length || busy} />
    </PDFForm>}
    {applicant && !own.length && <p>{say("Necesitas una inscripción en curso para enviar evidencias.")}</p>}
    {!rows.length && <Empty />}
    <div className="adm-rows">
      {rows.map(row => <details className="adm-row" key={row.ID_EVIDENCIA}>
        <summary><strong>{row.TITULO ?? row.NOMBRE_ARCHIVO}</strong> <Pill value={row.ESTADO_REVISION} /></summary>
        <p>{row.NOMBRE_POSTULANTE && <>{row.NOMBRE_POSTULANTE} · </>}{human(row.TIPO_ENTREGA)} · {dateText(row.FECHA_CARGA, locale)}</p>
        {row.CALIFICACION != null && <p>{say("Calificación")}: {row.CALIFICACION}/100</p>}
        {row.NOMBRE_REVISOR && <p>{say("Responsable de revisión")}: {row.NOMBRE_REVISOR}</p>}
        {row.OBSERVACIONES && <p>{row.OBSERVACIONES}</p>}
        <FileLink section="evidence" id={row.ID_EVIDENCIA} available={row.HAS_FILE} />
        {!applicant && (row.ESTADO_REVISION === "PENDIENTE" || (row.ESTADO_REVISION === "APROBADA" && row.CALIFICACION == null))
          && (data.enrollments ?? []).some(enrollment => enrollment.ID_INSCRIPCION === row.ID_INSCRIPCION && enrollment.ESTADO_PROCESO === "EN_CURSO")
          && <EvidenceReview row={row} busy={busy} perform={perform} />}
      </details>)}
    </div>
  </section>;
}

function EvidenceReview({ row, busy, perform }) {
  const onlyGrade = row.ESTADO_REVISION === "APROBADA";
  const { say, human } = useAdmissionsLabels();
  const [status, setStatus] = useState(onlyGrade ? "APROBADA" : "");
  return <form className="adm-form" onSubmit={event => {
    const values = formData(event), grade = textValue(values, "grade");
    perform(() => api("/review/evidence/" + row.ID_EVIDENCIA, "PUT", {
      status, notes: nullableText(values, "notes"),
      grade: status !== "APROBADA" || grade === "" ? null : Number(grade),
    }));
  }}>
    {!onlyGrade && <LabelInput className="field"><span>{say("Estado de revisión")}</span>
      <select name="status" value={status} required onChange={event => setStatus(event.target.value)}>
        <option value="">{say("Selecciona una opción")}</option>
        {evidenceStates.map(value => <option key={value} value={value}>{human(value)}</option>)}
      </select>
    </LabelInput>}
    {status === "APROBADA" && <Field name="grade" label={say("Calificación sobre 100")} type="number"
      min={0} max={100} step=".01" required={onlyGrade} />}
    <Field name="notes" label={say("Observaciones")} value={row.OBSERVACIONES} type="textarea" limit={2000} required={false} />
    <button type="submit" className="button button-primary" disabled={busy}>{say("Guardar revisión")}</button>
  </form>;
}

function Followup({ data, busy, perform }) {
  const { say, human, locale } = useAdmissionsLabels();
  const rows = data.followups ?? [];
  const choices = (data.enrollments ?? []).filter(row => row.ESTADO_PROCESO === "EN_CURSO")
    .map(row => [row.ID_INSCRIPCION, [row.NOMBRE_POSTULANTE, row.NOMBRE_CURSO].filter(Boolean).join(" · ") || "#" + row.ID_INSCRIPCION]);
  return <section className="card adm-card">
    <Heading title={say("Contactos de tutoría")} />
    {data.role === "TUTOR" && choices.length > 0 && <form className="adm-form" onSubmit={async event => {
      const form = event.currentTarget, values = formData(event);
      if (await perform(() => api("/enrollments/" + Number(values.get("id")) + "/followups", "POST", {
        channel: textValue(values, "channel"), result: textValue(values, "result"), notes: textValue(values, "notes"),
        next_action: textValue(values, "next_action"), response: textValue(values, "response"),
        status: textValue(values, "status"),
        action: data.followup_details_enabled ? nullableText(values, "action") : null,
        commitments: nullableText(values, "commitments"), recommendations: nullableText(values, "recommendations"),
        evidence_id: values.get("evidence_id") ? Number(values.get("evidence_id")) : null,
      }))) form.reset();
    }}>
      <OptionSelect name="id" label={say("Inscripción asignada")} options={choices} />
      <OptionSelect name="channel" label={say("Medio de contacto")} options={contactChannels.map(value => [value, human(value)])} />
      <Field name="result" label={say("Resultado del contacto")} limit={160} />
      <Field name="notes" label={say("Observaciones")} type="textarea" required={false} limit={2000} />
      <Field name="response" label={say("Respuesta del postulante")} type="textarea" required={false} limit={2000} />
      <Field name="next_action" label={say("Próxima acción")} required={false} limit={255} />
      {data.followup_details_enabled && <Field name="action" label={say("Acción realizada")} required={false} limit={500} />}
      <Field name="commitments" label={say("Compromisos")} type="textarea" required={false} limit={2000} />
      <Field name="recommendations" label={say("Recomendaciones")} type="textarea" required={false} limit={2000} />
      <OptionSelect name="evidence_id" label={say("Evidencia asociada")} required={false}
        options={(data.evidence ?? []).map(row => [row.ID_EVIDENCIA, `#${row.ID_EVIDENCIA} · ${row.TITULO} · ${row.NOMBRE_POSTULANTE}`])} />
      <OptionSelect name="status" label={say("Estado del caso")} defaultValue="ABIERTO"
        options={contactStates.map(value => [value, human(value)])} />
      <button type="submit" className="button button-primary" disabled={busy}>{say("Registrar contacto")}</button>
    </form>}
    {!rows.length && <Empty />}
    <ul className="adm-inline-list">{rows.map(row => <li key={row.ID_SEGUIMIENTO}>
      <strong>{row.RESULTADO_CONTACTO}</strong> · {human(row.TIPO_CONTACTO)} · {dateText(row.FECHA_CONTACTO, locale)}
      {" "}<Pill value={row.ESTADO_CASO} />{row.PROXIMA_ACCION && <p>{say("Próxima acción")}: {row.PROXIMA_ACCION}</p>}
      <p>#{row.ID_SEGUIMIENTO} · {row.RESPONSABLE}</p>
      {row.ACCION && <p>{say("Acción realizada")}: {row.ACCION}</p>}
      {row.RESPUESTA_POSTULANTE && <p>{say("Respuesta del postulante")}: {row.RESPUESTA_POSTULANTE}</p>}
      {row.OBSERVACIONES && <p>{say("Observaciones")}: {row.OBSERVACIONES}</p>}
      {row.COMPROMISOS && <p>{say("Compromisos")}: {row.COMPROMISOS}</p>}
      {row.RECOMENDACIONES && <p>{say("Recomendaciones")}: {row.RECOMENDACIONES}</p>}
      {row.ID_EVIDENCIA && <p>{say("Evidencia asociada")}: #{row.ID_EVIDENCIA}</p>}
    </li>)}</ul>
    <a href={apiBaseUrl.replace(/\/$/, "") + ROOT + "/export/followups"}>{say("Exportar seguimientos CSV")}</a>
  </section>;
}

function Tracking({ data, manage, applicant, busy, perform }) {
  const { say, human, locale } = useAdmissionsLabels();
  const [enrollmentId, setEnrollmentId] = useState("");
  const alertEnrollments = (data.enrollments ?? []).filter(row => row.ESTADO_PROCESO === "EN_CURSO")
    .map(row => [row.ID_INSCRIPCION, [row.NOMBRE_POSTULANTE, row.NOMBRE_CURSO].filter(Boolean).join(" · ") || "#" + row.ID_INSCRIPCION]);
  const belongs = row => !enrollmentId || String(row.ID_INSCRIPCION) === enrollmentId;
  const alerts = (data.alerts ?? []).filter(belongs), history = (data.history ?? []).filter(belongs);
  const notices = (data.notices ?? []).filter(belongs), audit = data.audit ?? [];
  return <div className="adm-grid">
    <label className="field"><span>{say("Inscripción")}</span>
      <select value={enrollmentId} onChange={event => setEnrollmentId(event.target.value)}>
        <option value="">{say("Todas las inscripciones")}</option>
        {(data.enrollments ?? []).map(row => <option key={row.ID_INSCRIPCION} value={row.ID_INSCRIPCION}>
          {row.NOMBRE_POSTULANTE} · {row.NOMBRE_CURSO}
        </option>)}
      </select>
    </label>
    {!applicant && <Followup data={{...data, followups: (data.followups ?? []).filter(belongs)}} busy={busy} perform={perform} />}
    {!applicant && <section className="card adm-card">
      <Heading title={say("Alertas de riesgo")} />
      {manage && alertEnrollments.length > 0 && <details className="adm-row">
        <summary>{say("Registrar alerta de riesgo")}</summary>
        <form className="adm-form" onSubmit={async event => {
          const form = event.currentTarget, values = formData(event);
          if (await perform(() => api("/enrollments/" + Number(values.get("enrollment_id")) + "/alerts", "POST", {
            risk: textValue(values, "risk"), reason: textValue(values, "reason"),
          }))) form.reset();
        }}>
          <OptionSelect name="enrollment_id" label={say("Inscripción")} options={alertEnrollments} />
          <OptionSelect name="risk" label={say("Riesgo")} options={["BAJO","MEDIO","ALTO"].map(x => [x, human(x)])} />
          <Field name="reason" label={say("Motivo")} limit={255} />
          <button type="submit" className="button button-primary" disabled={busy}>{say("Crear alerta")}</button>
        </form>
      </details>}
      {!alerts.length && <Empty />}
      <ul className="adm-inline-list">{alerts.map(row => <li key={row.ID_ALERTA}>
        <strong>{row.MOTIVO}</strong> <Pill value={row.RESUELTA ? "RESUELTO" : row.NIVEL_RIESGO} />
        <p>{dateText(row.GENERADA_EN, locale)}{row.DIAS_RESTANTES != null && <> · {say("Días restantes")}: {row.DIAS_RESTANTES}</>}</p>
        {manage && !row.RESUELTA && <button type="button" className="button button-light" disabled={busy}
          onClick={() => perform(() => api("/alerts/" + row.ID_ALERTA + "/resolve", "PUT"))}>{say("Marcar como resuelta")}</button>}
      </li>)}</ul>
    </section>}
    <section className="card adm-card">
      <Heading title={say("Historial de la inscripción")} />
      {!history.length && <Empty />}
      <ul className="adm-inline-list">{history.map(row => <li key={row.ID_EVENTO}>
        <strong>{human(row.CATEGORIA_EVENTO)}</strong> · {dateText(row.REGISTRADO_EN, locale)}
        <p>{row.ACCION_REALIZADA}</p>
      </li>)}</ul>
    </section>
    {(applicant || manage) && <section className="card adm-card">
      <Heading title={say("Notificaciones de admisiones")} />
      {!notices.length && <Empty />}
      <ul className="adm-inline-list">{notices.map(row => <li key={row.ID_NOTIFICACION}>
        <strong>{row.ASUNTO}</strong> <Pill value={row.ESTADO_ENVIO} />
        {(row.RESULTADO_SMTP || row.RESULTADO_SIMULACION) && <p>{row.RESULTADO_SMTP || row.RESULTADO_SIMULACION}</p>}
        {row.CUERPO && <p>{row.CUERPO}</p>}
      </li>)}</ul>
    </section>}
    {data.role === "ADMIN" && <section className="card adm-card">
      <Heading title={say("Auditoría")} />
      {!audit.length && <Empty />}
      <ul className="adm-inline-list">{audit.map(row => <li key={row.ID_AUDITORIA}>
        <strong>{human(row.ACCION)} · {row.TABLA_AFECTADA}</strong> · {dateText(row.CREADO_EN, locale)}
        <small> #{row.REGISTRO_ID}</small>
      </li>)}</ul>
    </section>}
  </div>;
}

function Configuration({ data, busy, perform }) {
  const { say, human } = useAdmissionsLabels();
  const rows = data.users ?? [];
  return <div className="adm-grid">
    <ManageCatalog definition={parameterGroup} rows={data.configuration ?? []} options={{}} busy={busy} perform={perform} />
    <section className="card adm-card">
      <Heading title={say("Cuentas de admisiones")} />
      <details className="adm-row">
        <summary>{say("Crear cuenta de admisiones")}</summary>
        <p>{say("Esta operación no crea una contraseña para el portal. Configúrala por separado.")}</p>
        <form className="adm-form" onSubmit={async event => {
          const form = event.currentTarget, values = formData(event);
          if (await perform(() => api("/manage/users", "POST", {
            first_name: textValue(values, "first_name"), last_name: textValue(values, "last_name"),
            email: textValue(values, "email"), role: textValue(values, "role"),
          }))) form.reset();
        }}>
          <Field name="first_name" label={say("Nombres")} limit={100} />
          <Field name="last_name" label={say("Apellidos")} limit={100} />
          <Field name="email" label={say("Correo")} type="email" limit={150} />
          <OptionSelect name="role" label={say("Rol")} options={Object.keys(roleTabs).map(role => [role, human(role)])} />
          <button type="submit" className="button button-primary" disabled={busy}>{say("Crear cuenta de admisiones")}</button>
        </form>
      </details>
      {!rows.length && <Empty />}
      <ul className="adm-inline-list">{rows.map(row => <li key={row.ID_USUARIO}>
        <strong>{row.NOMBRES} {row.APELLIDOS}</strong><p>{row.EMAIL} · {human(row.ROL)}</p>
        <button type="button" className="button button-light" disabled={busy}
          onClick={() => {
            if (row.ACTIVO && !window.confirm(say("¿Desactivar esta cuenta de admisiones?"))) return;
            perform(() => api("/manage/users/" + row.ID_USUARIO, "PUT", {active: !row.ACTIVO}));
          }}>{say(row.ACTIVO ? "Desactivar cuenta" : "Activar cuenta")}</button>
      </li>)}</ul>
    </section>
  </div>;
}

const connectedRoutes = {
  programas: "catalog", cursos: "catalog", postulantes: "enrollments", seguimiento: "tracking",
  alertas: "tracking", reportes: "reports", auditoria: "tracking", ajustes: "catalog",
  avance: "enrollments", "mis-cursos": "catalog", evidencias: "evidence",
  plazos: "deadlines", avisos: "tracking", "mi-tutor": "enrollments",
  "tutor-postulantes": "enrollments", "tutor-seguimiento": "tracking", agenda: "deadlines",
  "tutor-alertas": "tracking", plantillas: "templates", "tutor-reportes": "reports",
  "admin-resumen": "overview", usuarios: "configuration", configuracion: "configuration",
  "admin-reportes": "reports",
};
const catalogRoutes = {
  programas: ["programs", "calls", "requirements"],
  cursos: ["courses", "activities"],
  ajustes: ["requirements", "calls"],
};
const exportUrl = path => apiBaseUrl.replace(/\/$/, "") + ROOT + "/export/" + path;
const accountRoles = {ADMIN: "Administrador", COORDINADOR: "Coordinador", TUTOR: "Tutor", POSTULANTE: "Postulante"};

function adminAccounts(users) {
  return users.map(row => ({
    id: row.ID_USUARIO,
    name: `${row.NOMBRES} ${row.APELLIDOS}`.trim(),
    email: row.EMAIL,
    initials: [row.NOMBRES, row.APELLIDOS].map(value => value?.[0] ?? "").join("").toUpperCase(),
    role: accountRoles[row.ROL] ?? row.ROL,
    state: row.ACTIVO ? "Activo" : "Inactivo",
  }));
}

function auditActor(accounts, id) {
  return accounts.find(account => account.id === id)?.name ?? (id == null ? "Sistema" : `Usuario #${id}`);
}

function auditDate(value) {
  if (!value) return "—";
  return new Intl.DateTimeFormat("es-EC", {dateStyle: "short", timeStyle: "short", timeZone: "America/Guayaquil"})
    .format(new Date(value));
}

function adminOverview(data, accounts) {
  const active = accounts.filter(account => account.state === "Activo");
  const today = new Intl.DateTimeFormat("en-CA", {timeZone: "America/Guayaquil"}).format(new Date());
  return {
    metrics: [active.length, Object.keys(accountRoles).length,
      data.audit.filter(event => event.CREADO_EN?.startsWith(today)).length,
      data.alerts.filter(alert => !alert.RESUELTA).length],
    access: Object.values(accountRoles).map(role => {
      const count = active.filter(account => account.role === role).length;
      return [role, count, active.length ? Math.round(count / active.length * 100) : 0];
    }),
    events: data.audit.slice(0, 8).map(event =>
      [auditDate(event.CREADO_EN), auditActor(accounts, event.ID_USUARIO), event.ACCION, event.TABLA_AFECTADA]),
    services: [["API de Admisiones", "Operativa", "success"]],
  };
}

function dashboardData(data) {
  const rows = data.enrollments;
  const people = items => new Set(items.map(row => row.ID_POSTULANTE)).size;
  const progress = items => items.length
    ? Math.round(items.reduce((sum, row) => sum + Number(row.PORCENTAJE_AVANCE || 0), 0) / items.length) : 0;
  const risk = row => row.RIESGO_CALCULADO ?? row.NIVEL_RIESGO;
  const active = rows.filter(row => row.ESTADO_PROCESO === "EN_CURSO");
  const atRisk = active.filter(row => ["ALTO", "MEDIO"].includes(risk(row)));
  const colors = ["#5E4396", "#00717C", "#B03A80", "#087548"];
  const programs = data.catalog.programs.map((program, index) => {
    const calls = new Set(data.catalog.calls.filter(call => call.ID_PROGRAMA === program.ID_PROGRAMA)
      .map(call => call.ID_CONVOCATORIA));
    const courses = new Set(data.catalog.courses.filter(course => calls.has(course.ID_CONVOCATORIA))
      .map(course => course.ID_CURSO));
    const members = rows.filter(row => courses.has(row.ID_CURSO));
    return {name: program.NOMBRE, students: people(members), progress: progress(members),
      atRisk: people(atRisk.filter(row => courses.has(row.ID_CURSO))), color: colors[index % colors.length]};
  });
  const submitted = new Set(data.evidence.filter(item => item.ESTADO_REVISION !== "RECHAZADA")
    .map(item => `${item.ID_INSCRIPCION}:${item.ID_ACTIVIDAD}`));
  return {
    students: people(rows), approved: people(rows.filter(row => row.ESTADO_PROCESO === "APROBADO")),
    atRisk: people(atRisk), progress: progress(rows), programs,
    courses: data.catalog.courses.filter(course => course.ACTIVO).length,
    pending: active.reduce((total, row) => total + data.catalog.activities.filter(item =>
      item.ID_CURSO === row.ID_CURSO && !submitted.has(`${row.ID_INSCRIPCION}:${item.ID_ACTIVIDAD}`)).length, 0),
    followups: data.followups.length, unanswered: data.followups.filter(row => row.SIN_RESPUESTA).length,
    attention: [...atRisk].sort((a, b) => Number(risk(b) === "ALTO") - Number(risk(a) === "ALTO")
      || a.DIAS_RESTANTES - b.DIAS_RESTANTES).slice(0, 8).map(row => [
        row.NOMBRE_POSTULANTE, row.NOMBRE_PROGRAMA, `${row.PORCENTAJE_AVANCE}%`,
        row.DIAS_RESTANTES, row.NOMBRE_TUTOR ?? "—", risk(row) === "ALTO" ? "Alto" : "Medio",
      ]),
    risks: [["Alto", "ALTO", "high"], ["Medio", "MEDIO", "medium"], ["Bajo", "BAJO", "low"]]
      .map(([label, value, tone]) => [label, people(active.filter(row => risk(row) === value)), tone]),
    deadlines: [15, 10, 5, 3, 1].map(days => [days, people(active.filter(row => row.DIAS_RESTANTES === days)),
      days <= 3 ? "danger" : days === 5 ? "warning" : "neutral"]),
    history: data.history.slice(0, 5),
  };
}

export function NativeAdmissions({ onSessionExpired, route, onNavigate, onOpenOperations, onChange }) {
  const { say, human } = useAdmissionsLabels();
  const [tab, setTab] = useState(null);
  const [state, setState] = useState({data: null, loading: true, error: null, success: false});
  const [busy, setBusy] = useState(false);
  const [creating, setCreating] = useState(false);
  const load = useCallback(async (signal, announce = false) => {
    try {
      const data = await apiRequest(ROOT + "/workspace", {signal});
      if (!signal?.aborted) setState({data, loading: false, error: null, success: announce});
      return true;
    } catch (error) {
      if (signal?.aborted) return false;
      if (error.status === 401) onSessionExpired?.();
      setState(prev => ({...prev, loading: false, error, success: false}));
      return false;
    }
  }, [onSessionExpired]);

  useEffect(() => {
    const ctrl = new AbortController();
    load(ctrl.signal);
    return () => ctrl.abort();
  }, [load]);

  async function perform(action) {
    if (busy) return false;
    setBusy(true);
    setState(prev => ({ ...prev, error: null, success: false }));
    try {
      await action();
      const refreshed = await load(undefined, true);
      onChange?.();
      if (!refreshed) setState(prev => ({...prev, success: true}));
      return true;
    } catch (error) {
      if (error.status === 401) onSessionExpired?.();
      else setState(prev => ({...prev, error, success: false}));
      return false;
    } finally {
      setBusy(false);
    }
  }
  function upload(path, file, values) {
    const params = new URLSearchParams({filename: file.name, ...values});
    return perform(() => apiRequest(ROOT + path + "?" + params, {
      method: "POST", headers: {"Content-Type": "application/pdf"}, body: file,
    }));
  }

  const { data, error, loading, success } = state;
  if (loading) return <p role="status" className="portal-empty">{say("Cargando admisiones…")}</p>;
  if (!data) return <div className="card adm-card">
    <p role="alert">{say(error?.status === 404 ? "El módulo de admisiones no está disponible en este entorno." :
      error?.status === 403 ? "No tienes una cuenta de admisiones habilitada." : error?.message ?? "No se pudo abrir admisiones.")}</p>
    <button type="button" className="button button-light" onClick={() => { setState(prev => ({...prev, loading: true})); load(); }}>{say("Reintentar")}</button>
  </div>;

  const tabs = roleTabs[data.role] ?? [];
  const current = route ? connectedRoutes[route] : tabs.find(([key]) => key === tab)?.[0] ?? tabs[0]?.[0];
  const applicant = data.role === "POSTULANTE";
  const manage = ["ADMIN","COORDINADOR"].includes(data.role);
  const feedback = <div className="adm-feedback" aria-live="polite">
    {success && <p role="status">{say("Cambios guardados.")}</p>}
    {error && <p role="alert">{say(error.message)}</p>}
  </div>;
  if (data.role === "ADMIN" && ["admin-resumen", "usuarios", "configuracion", "admin-reportes"].includes(route)) {
    const accounts = adminAccounts(data.users);
    if (route === "admin-resumen") return <AdminDashboardPage overview={adminOverview(data, accounts)}
      actions={{navigate: onNavigate, createAccount: () => { setCreating(true); onNavigate("usuarios"); }}}>
      {feedback}
      <Section title="Inscripciones y paso al aula">
        <Enrollments data={data} applicant={false} manage busy={busy} perform={perform} />
      </Section>
    </AdminDashboardPage>;
    if (route === "usuarios") return <AdminUsersPage connectedAccounts={accounts} busy={busy} onCreate={() => setCreating(true)}
      onToggle={account => {
        if (account.state === "Activo" && !window.confirm(`¿Desactivar la cuenta de ${account.name}?`)) return;
        perform(() => api("/manage/users/" + account.id, "PUT", {active: account.state === "Inactivo"}));
      }}>
      {feedback}
      {creating && <form className="adm-form" onSubmit={async event => {
        const values = formData(event);
        if (await perform(() => api("/manage/users", "POST", {
          first_name: textValue(values, "first_name"), last_name: textValue(values, "last_name"),
          email: textValue(values, "email"), role: textValue(values, "role"),
        }))) setCreating(false);
      }}>
        <p>La cuenta de Admisiones se habilita para iniciar sesión por separado.</p>
        <Field name="first_name" label="Nombres" limit={100} />
        <Field name="last_name" label="Apellidos" limit={100} />
        <Field name="email" label="Correo" type="email" limit={150} />
        <OptionSelect name="role" label="Rol de Admisiones" options={Object.entries(accountRoles)} />
        <button type="submit" className="reference-board-primary-action" disabled={busy}>Guardar cuenta</button>
        <button type="button" className="reference-board-outline-action" onClick={() => setCreating(false)}>Cancelar</button>
      </form>}
    </AdminUsersPage>;
    if (route === "configuracion") return <AdminSettingsPage>
      {feedback}
      <ManageCatalog definition={parameterGroup} rows={data.configuration} options={{}} busy={busy} perform={perform} />
    </AdminSettingsPage>;
    return <ReportsReferencePage connected={{
      enrollments: data.enrollments,
      matrix: exportUrl("enrollments"),
      trace: exportUrl("followups"),
      pdf: id => apiBaseUrl.replace(/\/$/, "") + ROOT + `/enrollments/${id}/report.pdf`,
      history: data.audit.filter(event => event.ACCION === "EXPORT").map(event =>
        [event.TABLA_AFECTADA, auditDate(event.CREADO_EN), auditActor(accounts, event.ID_USUARIO)]),
    }} />;
  }
  if (route === "panel" && data.role === "COORDINADOR") return <ExecutiveDashboardPage
    data={dashboardData(data)} actions={{navigate: onNavigate,
      showForm: title => (onOpenOperations ?? onNavigate)(title.startsWith("Reasignar") ? "postulantes" : "alertas"),
      exportCsv: () => { window.location.href = exportUrl("enrollments"); }}} />;
  if (route === "reportes" && manage) return <ReportsReferencePage connected={{
    enrollments: data.enrollments, matrix: exportUrl("enrollments"), trace: exportUrl("followups"),
    pdf: id => apiBaseUrl.replace(/\/$/, "") + ROOT + `/enrollments/${id}/report.pdf`,
    history: [],
  }} />;
  if (!current) return <p role="alert">{say("No tienes una cuenta de admisiones habilitada.")}</p>;

  return <div className="adm-module">
    <div className="adm-banner">
      <div><h2>{say("Admisiones y cursos preparatorios")}</h2>
        <p>{say("Información académica del sistema de admisiones.")}</p>
        {data.role === "COORDINADOR" && <p>{say(data.program_scope == null ? "Alcance global" :
          data.program_scope.length ? "Alcance limitado a programas asignados" : "Sin programas asignados")}</p>}
      </div>
      <Pill value={data.role} />
    </div>
    {Object.keys(data.indicators ?? {}).length > 0 && <section className="card adm-card">
      <Heading title={say("Resumen de inscripciones")} />
      <ul className="adm-inline-list">
        {Object.entries(data.indicators).map(([status, count]) => <li key={status}><Pill value={status} /> {count}</li>)}
      </ul>
    </section>}
    {!route && <nav className="adm-nav" aria-label={say("Secciones de admisiones")}>
      {tabs.map(([key, label, Icon]) => <button key={key} type="button" className="button button-light"
        aria-pressed={current === key} onClick={() => setTab(key)}>
        <Icon size={18} aria-hidden="true" /> {say(label)}
      </button>)}
    </nav>}
    <div className="adm-feedback" aria-live="polite">
      {success && <p role="status">{say("Cambios guardados.")}</p>}
      {error && <p role="alert">{say(error.message)}</p>}
    </div>
    {current === "catalog" && <Catalog catalog={data.catalog} staff={manage} busy={busy} perform={perform} groups={catalogRoutes[route]} />}
    {route === "mis-cursos" && <Enrollments data={data} applicant={applicant} manage={false} busy={busy} perform={perform} />}
    {route === "avance" && <Profile data={data} busy={busy} perform={perform} upload={upload} />}
    {route === "postulantes" && <section className="card adm-card"><Heading title={say("Revisar documentos")} />
      <DocumentRows rows={data.documents ?? []} busy={busy} perform={perform} canReview />
      <Evidence data={data} applicant={false} busy={busy} perform={perform} upload={upload} /></section>}
    {route === "tutor-postulantes" && <Evidence data={data} applicant={false} busy={busy} perform={perform} upload={upload} />}
    {current === "deadlines" && <section className="card adm-card"><Heading title={say("Actividades y plazos")} />
      <ul className="adm-inline-list">{data.catalog.activities.map(activity => <li key={activity.ID_ACTIVIDAD}>
        <strong>{activity.TITULO}</strong> · {activity.FECHA_LIMITE}
      </li>)}</ul></section>}
    {current === "templates" && <section className="card adm-card"><Heading title={say("Plantillas")} />
      <p>{say("Los avisos automáticos se generan al registrar inscripciones, revisar evidencias o al acercarse un vencimiento.")}</p></section>}
    {current === "reports" && <section className="card adm-card"><Heading title={say("Reportes")} />
      {manage && <p><a href={exportUrl("enrollments")}>{say("Exportar inscripciones CSV")}</a></p>}
      <a href={exportUrl("followups")}>{say("Exportar seguimientos CSV")}</a>
    </section>}
    {current === "profile" && applicant && <Profile data={data} busy={busy} perform={perform} upload={upload} />}
    {current === "enrollments" && <Enrollments data={data} applicant={applicant} manage={manage} busy={busy} perform={perform} />}
    {current === "overview" && <Enrollments data={data} applicant={false} manage={manage} busy={busy} perform={perform} />}
    {current === "documents" && manage && <section className="card adm-card"><Heading title={say("Revisar documentos")} />
      <DocumentRows rows={data.documents ?? []} busy={busy} perform={perform} canReview /></section>}
    {current === "evidence" && <Evidence data={data} applicant={applicant} busy={busy} perform={perform} upload={upload} />}
    {current === "tracking" && <Tracking data={data} applicant={applicant} manage={manage} busy={busy} perform={perform} />}
    {current === "configuration" && data.role === "ADMIN" && <Configuration data={data} busy={busy} perform={perform} />}
  </div>;
}
