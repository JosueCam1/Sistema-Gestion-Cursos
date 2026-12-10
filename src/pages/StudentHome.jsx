import { LabelInput } from "../components/ui/LabelInput.jsx";
import { useEffect, useState } from "react";
import { ArrowUpRight, Bell, BookOpen, CalendarDays, ClipboardList, GraduationCap, NotebookPen, Users } from "lucide-react";
import { PortalLoading } from "../components/ui/PortalLoading.jsx";
import { usePortalLanguage } from "../services/portalLanguage.jsx";
import { apiRequest } from "../services/apiClient.js";

const states = [["pendiente", "Pendientes"], ["atrasada", "Atrasadas"], ["entregada", "Entregadas"]];
const types = { tarea: "Tarea", actividad: "Actividad", examen: "Examen", cuestionario: "Cuestionario", evaluacion: "Evaluación" };
const chunk = 6;

function Panel({ title, Icon, children, id, className = "" }) {
  return <section aria-labelledby={id} className={`student-home-panel ${className}`}>
    <header><h2 id={id}><Icon size={19} aria-hidden="true" /> {title}</h2></header>
    {children}
  </section>;
}

export function StudentHome({ profile, onNavigate, onSessionExpired }) {
  const { t, locale } = usePortalLanguage();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [requestId, setRequestId] = useState(0);
  const [tab, setTab] = useState("board");
  const [course, setCourse] = useState("");
  const [status, setStatus] = useState("pendiente");
  const [page, setPage] = useState(0);
  const [noticeLimit, setNoticeLimit] = useState(3);
  const [teacherCourse, setTeacherCourse] = useState("");
  const [note, setNote] = useState("");
  const [noteOpen, setNoteOpen] = useState(true);
  const noteKey = `student-home-note-${profile.id}`;

  useEffect(() => {
    try { setNote(sessionStorage.getItem(noteKey) || ""); } catch { /* optional local note */ }
  }, [noteKey]);

  useEffect(() => {
    const controller = new AbortController();
    apiRequest("/academic/student-home", { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) setData(result); })
      .catch(failure => {
        if (controller.signal.aborted) return;
        if (failure.status === 401) onSessionExpired();
        else setError(failure.message);
      });
    return () => controller.abort();
  }, [onSessionExpired, requestId]);

  const fmt = new Intl.DateTimeFormat(locale === "en" ? "en-US" : "es-EC", {
    dateStyle: "medium", timeStyle: "short", timeZone: "America/Guayaquil",
  });
  const fmtDate = value => fmt.format(new Date(value * 1000));
  const openCourse = (section_id, panel = "modulos") => onNavigate("cursos", { section_id, panel });
  const choices = <><option value="">{t("Todos los cursos")}</option>
    {data?.courses.map(row => <option key={row.id} value={row.id}>{row.subject} · {row.section}</option>)}</>;
  const board = tab === "board";
  if (error) return <div className="student-home-error" role="alert"><p>{error}</p>
    <button type="button" className="button button-light" onClick={() => { setError(""); setRequestId(n => n + 1); }}>{t("Reintentar")}</button></div>;
  if (!data) return <PortalLoading metrics />;

  const courses = new Map(data.courses.map(row => [row.id, row]));
  const filtered = data.assignments.filter(row => (!course || String(row.section_id) === course) && (!status || row.status === status));
  const totals = (state) => data.counts.filter(row => row.status === state && (!course || String(row.section_id) === course))
    .reduce((total, row) => total + row.total, 0);
  const teachers = data.teachers.filter(row => !teacherCourse || String(row.section_id) === teacherCourse);

  const gradePanel = <Panel title={t(board ? "Calificaciones del curso" : "Mis cursos")} Icon={GraduationCap} id="student-home-grades">
    {data.courses.length ? <ul className="student-home-courses">{data.courses.map((row, index) =>
      <li key={row.id} className="student-course-card" data-color={index % 3}>
        <div className="student-course-cover">
          {row.cover && <img src={row.cover} alt="" referrerPolicy="no-referrer" />}
          <BookOpen size={28} aria-hidden="true" />
          <span className="student-course-grade" aria-label={t("Promedio de actividades calificadas")}>
            {row.average == null ? t("Sin notas") : `${new Intl.NumberFormat(locale === "en" ? "en-US" : "es-EC").format(row.average)}%`}
          </span>
        </div>
        <div className="student-course-copy">
          <h3>{row.subject}</h3><p>{row.section} · {row.term}</p>
          <button type="button" onClick={() => openCourse(row.id, "calificaciones")}>{t("Ver calificaciones")}</button>
          <button type="button" onClick={() => openCourse(row.id)}>{t("Ir al curso")} <ArrowUpRight size={13} aria-hidden="true" /></button>
        </div>
      </li>)}</ul> : <p className="portal-empty">{t("No tienes cursos asignados.")}</p>}
  </Panel>;

  return <div className="student-home">
    <nav aria-label={t("Vista del inicio")} className="student-home-nav">
      <button type="button" aria-current={board ? "page" : undefined} onClick={() => setTab("board")}>{t("Tablero")}</button>
      <button type="button" aria-current={!board ? "page" : undefined} onClick={() => setTab("courses")}>{t("Cursos")}</button>
    </nav>
    {board ? <>
      <details className="student-home-note" open={noteOpen} onToggle={event => setNoteOpen(event.currentTarget.open)}>
        <summary><NotebookPen size={17} aria-hidden="true" /> {t("Nota rápida")}</summary>
        <LabelInput htmlFor="student-note">{t("Solo visible en esta pestaña.")}
        <textarea id="student-note" value={note} maxLength={800} rows={2} placeholder={t("Escribe una nota…")}
          onChange={event => {
            const value = event.target.value;
            setNote(value);
            try { sessionStorage.setItem(noteKey, value); } catch { /* no persistence available */ }
          }} /></LabelInput>
      </details>
      <div className="student-home-grid">
        <div className="student-home-column">
          <Panel title={t("Trabajo del curso")} Icon={ClipboardList} id="student-home-work">
            <div className="student-home-filters">
              <LabelInput>{t("Filtrar por curso")}<select value={course} onChange={event => { setCourse(event.target.value); setPage(0); }}>{choices}</select></LabelInput>
              <LabelInput>{t("Estado de la entrega")}<select value={status} onChange={event => { setStatus(event.target.value); setPage(0); }}>
                <option value="">{t("Todos los estados")}</option>
                {states.map(([value, label]) => <option key={value} value={value}>{t(label)}</option>)}
              </select></LabelInput>
            </div>
            <div className="student-home-counts">
              {states.map(([value, label]) => <button key={value} type="button" data-state={value} aria-pressed={status === value}
                onClick={() => { setStatus(status === value ? "" : value); setPage(0); }}>
                <strong>{totals(value)}</strong><span>{t(label)}</span>
              </button>)}
            </div>
            {filtered.length ? <ul className="student-home-list">{filtered.slice(page * chunk, (page + 1) * chunk).map(row =>
              <li key={row.id}>
                <button type="button" className="student-home-task" onClick={() => onNavigate("cursos", row)}>
                  <span className="student-task-icon"><ClipboardList size={18} aria-hidden="true" /></span>
                  <span><strong>{row.title}</strong><small>{courses.get(row.section_id)?.subject} · {t(types[row.kind] ?? "Actividad")}</small></span>
                  <span className="student-task-date" data-state={row.status}><CalendarDays size={14} aria-hidden="true" />
                    {row.starts_at ? fmtDate(row.starts_at) : t("Sin fecha")}</span>
                </button>
              </li>)}</ul> : <p className="portal-empty">{t("No hay entregas para este filtro.")}</p>}
            {filtered.length > chunk && <nav className="student-home-pager" aria-label={t("Páginas de entregas")}>
              <button type="button" disabled={!page} onClick={() => setPage(page - 1)}>{t("Anterior")}</button>
              <span>{page + 1} / {Math.ceil(filtered.length / chunk)}</span>
              <button type="button" disabled={(page + 1) * chunk >= filtered.length} onClick={() => setPage(page + 1)}>{t("Siguiente")}</button>
            </nav>}
          </Panel>
          {gradePanel}
        </div>
        <div className="student-home-column">
          <Panel title={t("Anuncios")} Icon={Bell} id="student-home-announcements">
            {data.notices.length ? <ul className="student-home-notices">{data.notices.slice(0, noticeLimit).map(row =>
              <li key={row.id}><details><summary>
                <strong>{row.title}</strong><small>{row.sender} · {fmtDate(row.created_at)}</small>
                <small>{courses.get(row.section_id)?.subject}</small>
              </summary><p>{row.body}</p></details></li>)}</ul> : <p className="portal-empty">{t("No tienes anuncios recientes.")}</p>}
            {data.notices.length > noticeLimit && <button type="button" className="button button-light"
              onClick={() => setNoticeLimit(limit => limit + 3)}>{t("Mostrar más")}</button>}
            <button type="button" className="student-home-text-link" onClick={() => onNavigate("avisos")}>{t("Ver todos los avisos")} <ArrowUpRight size={13} aria-hidden="true" /></button>
          </Panel>
          <Panel title={t("Personas")} Icon={Users} id="student-home-people">
            <div className="student-home-filters"><LabelInput>{t("Filtrar docentes por curso")}
              <select value={teacherCourse} onChange={event => setTeacherCourse(event.target.value)}>{choices}</select></LabelInput></div>
            {teachers.length ? <ul className="student-home-people">{teachers.map(row =>
              <li key={`${row.id}-${row.section_id}`}><span aria-hidden="true">{row.name.split(/\s+/).slice(0, 2).map(word => word[0]).join("").toUpperCase()}</span>
                <div><strong>{row.name}</strong><small>{t("Profesor")} · {courses.get(row.section_id)?.subject}</small></div></li>)}</ul>
              : <p className="portal-empty">{t("No hay docentes asignados para este filtro.")}</p>}
          </Panel>
        </div>
      </div>
    </> : gradePanel}
  </div>;
}
