import { Search } from "../components/ui/Search.jsx";
import { LabelInput } from "../components/ui/LabelInput.jsx";
import { usePortalToast } from "../components/ui/PortalToasts.jsx";
import { PortalLoading } from "../components/ui/PortalLoading.jsx";
import { PortalFilePicker, materialTypes } from "../components/ui/PortalFilePicker.jsx";
import { usePortalLanguage } from "../services/portalLanguage.jsx";
import { useEffect, useRef, useState } from "react";
import { BookOpen, CalendarDays, ChevronRight, ClipboardList, GraduationCap, Layers } from "lucide-react";
import { NoraShortcut } from "../components/ui/NoraShortcut.jsx";
import { apiBaseUrl, apiRequest } from "../services/apiClient.js";

const assessmentKinds = ["tarea", "actividad", "cuestionario", "examen", "evaluacion"];
const categories = {
  tema: "Tema de estudio", material: "Material", clase: "Clase", tarea: "Tarea",
  actividad: "Actividad", cuestionario: "Cuestionario", examen: "Examen", evaluacion: "Evaluación",
};
const zones = { timeZone: "America/Guayaquil" };
const dateLabel = (locale) => new Intl.DateTimeFormat(locale === "en" ? "en-US" : "es-EC", { ...zones, dateStyle: "medium", timeStyle: "short" });
const dayKey = new Intl.DateTimeFormat("sv-SE", zones);
const dayLabel = (locale, value) => new Intl.DateTimeFormat(locale === "en" ? "en-US" : "es-EC", {
  ...zones, dateStyle: "full",
}).format(new Date(value + "T12:00:00-05:00"));
const shiftDay = (value, days) => dayKey.format(new Date(Date.parse(value + "T12:00:00-05:00") + days * 86400000));
const weekStart = value => {
  const weekday = new Date(value + "T12:00:00Z").getUTCDay();
  return shiftDay(value, -((weekday + 6) % 7));
};
const noticeOrigins = { estudiante: "Comentarios de estudiantes", administrador: "Avisos de administración", profesor: "Avisos de profesores" };
const dedicatedCoursePages = ["personas", "envio"];
const coursePanels = [
  ["modulos", "Módulos", Layers], ["tareas", "Tareas", ClipboardList],
  ["calendario", "Calendario", CalendarDays], ["calificaciones", "Calificaciones", GraduationCap],
];
const chooseSection = (rows, id, page) => rows.find(row => String(row.id) === id) ??
  (page === "cursos" || (dedicatedCoursePages.includes(page) && rows.length === 1) ? rows[0] : null);
const courseLabel = row => row ? [row.subject, row.section, row.term].filter(Boolean).join(" · ") : "";
const groupBy = (rows, keyFor) => rows.reduce((groups, row) => {
  const key = keyFor(row);
  (groups[key] ??= []).push(row);
  return groups;
}, Object.create(null));
const epoch = (value) => new Date(value * 1000);
const today = () => dayKey.format(new Date());
const toLocalInput = (value) => value ? new Date((value - 5 * 3600) * 1000).toISOString().slice(0, 16) : "";
const startsAt = (value) => value ? value + ":00-05:00" : null;

function request(path, method = "GET", body, signal) {
  return apiRequest("/academic" + path, {
    method, signal,
    ...(body && { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  });
}

function Form({ onSave, children, label = "Guardar", disabled = false }) {
  const { t } = usePortalLanguage();
  return <form className="auth-form academic-form" onSubmit={(event) => {
    event.preventDefault();
    onSave(Object.fromEntries(new FormData(event.currentTarget)));
  }}>{children}<button type="submit" disabled={disabled} className="button button-primary">{t(label)}</button></form>;
}

function Text({ name, label, value, type = "text", required = true, maxLength, min, max, step, pattern }) {
  const { t } = usePortalLanguage();
  return <LabelInput className="field"><span>{t(label)}</span>
    <input name={name} type={type} defaultValue={value ?? ""} required={required} maxLength={maxLength} min={min} max={max} step={step} pattern={pattern} />
  </LabelInput>;
}

function Area({ name, label, value, required = false, maxLength = 16000 }) {
  const { t } = usePortalLanguage();
  return <LabelInput className="field"><span>{t(label)}</span>
    <textarea name={name} defaultValue={value ?? ""} required={required} maxLength={maxLength} rows={4} />
  </LabelInput>;
}

function Select({ name, label, options, value, required = true, placeholder }) {
  const { t } = usePortalLanguage();
  return <LabelInput className="field"><span>{t(label)}</span>
    <select name={name} defaultValue={value ?? ""} required={required}>
      <option value="">{t(placeholder ?? (required ? "Selecciona una opción" : "Todos / ninguno"))}</option>
      {options.map(([key, text]) => <option key={key} value={key}>{t(text)}</option>)}
    </select>
  </LabelInput>;
}

function ItemEditor({ item, topics, onSave, initialKind = "", onlyKinds, calendarEntry = false }) {
  const { t } = usePortalLanguage();
  const [kind, setKind] = useState(item?.kind ?? initialKind);
  const showDate = kind !== "tema" && kind !== "material";
  return <Form label={item ? "Actualizar actividad" : "Crear actividad"} onSave={(data) => onSave({
    ...data,
    kind,
    parent_id: kind === "tema" ? null : Number(data.parent_id) || null,
    starts_at: startsAt(data.starts_at),
    published: data.published === "true",
  })}>
    <Text name="title" label="Título" value={item?.title} maxLength={160} />
    {!item && <LabelInput className="field"><span>{t("Categoría")}</span>
      <select value={kind} required onChange={event => setKind(event.target.value)}>
        <option value="">{t("Selecciona una opción")}</option>
        {Object.entries(categories).filter(([key]) => !onlyKinds || onlyKinds.includes(key))
          .map(([id, label]) => <option key={id} value={id}>{t(label)}</option>)}
      </select>
    </LabelInput>}
    {kind && kind !== "tema" && <Select name="parent_id" label="Tema principal" required={false}
      placeholder="Sin tema principal" value={item?.parent_id} options={topics.map((topic) => [topic.id, topic.title])} />}
    <Area name="body" label="Contenido o instrucciones" value={item?.body} />
    {(showDate || item?.starts_at != null) && <Text name="starts_at"
      label={assessmentKinds.includes(kind) ? "Fecha límite y hora en Ecuador" : "Fecha y hora en Ecuador"} type="datetime-local"
      required={calendarEntry || kind === "clase"} value={toLocalInput(item?.starts_at)} />}
    <Select name="published" label="Visibilidad" value={String(item?.published ?? false)}
      options={[["false", "Borrador o suspendida"], ["true", "Publicada"]]} />
  </Form>;
}

export function AcademicWorkspace({ profile, onSessionExpired, activePage, courseEntry, noraChat, onOpenNora }) {
  const { locale, t } = usePortalLanguage();
  const toast = usePortalToast();
  const admin = profile.roles.includes("administrador");
  const teacher = profile.roles.includes("profesor");
  const staff = admin || teacher;
  const legacyTutoring = !profile.native_admissions;
  const [localPage, setPage] = useState("cursos");
  const page = activePage ?? localPage;
  const [sectionId, setSectionId] = useState(courseEntry ? String(courseEntry.section_id) : "");
  const [coursePanel, setCoursePanel] = useState(courseEntry?.panel ?? (courseEntry?.kind === "clase" ? "calendario" : courseEntry ? "tareas" : "modulos"));
  const entryHandled = useRef(false);
  const [gradeSummary, setGradeSummary] = useState(null);
  const [gradeError, setGradeError] = useState("");
  const [sections, setSections] = useState([]);
  const [items, setItems] = useState([]);
  const [members, setMembers] = useState([]);
  const [accounts, setAccounts] = useState([]);
  const [tutoring, setTutoring] = useState([]);
  const [accountSearch, setAccountSearch] = useState("");
  const [cover, setCover] = useState({});
  const [inbox, setInbox] = useState([]);
  const [detail, setDetail] = useState(null);
  const detailRequest = useRef(null);
  const detailHeading = useRef(null);
  const detailTrigger = useRef(null);
  const focusDetail = useRef(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [scheduleCourse, setScheduleCourse] = useState("");
  const [assignmentCourse, setAssignmentCourse] = useState("");
  const [assignmentKind, setAssignmentKind] = useState("");
  const [calendarFrom, setCalendarFrom] = useState("");
  const [calendarTo, setCalendarTo] = useState("");
  const [revision, setRevision] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [category, setCategory] = useState("");
  const [teacherFilter, setTeacherFilter] = useState("");
  const [from, setFrom] = useState("");
  const [period, setPeriod] = useState("día");
  const [source, setSource] = useState("");
  const [loadingContent, setLoadingContent] = useState(true);
  const [emailChannel, setEmailChannel] = useState(null);

  useEffect(() => {
    if (page !== "envio" || !staff) return;
    const controller = new AbortController();
    request("/notification-channels", "GET", undefined, controller.signal)
      .then(({ email }) => { if (!controller.signal.aborted) setEmailChannel(email); })
      .catch(() => { if (!controller.signal.aborted) setEmailChannel(null); });
    return () => controller.abort();
  }, [page, staff]);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const read = (path) => request(path, "GET", undefined, signal);
    async function load() {
      try {
        const [courses, notices, people, tutorRows] = await Promise.all([
          ["avisos", "cuentas"].includes(page) ? [] : read("/sections"),
          page === "avisos" ? read("/inbox") : [],
          admin && ["cuentas", "personas", "calendario"].includes(page) ? read("/users") : [],
          staff && legacyTutoring && page === "personas" ? read("/mil22/tutoring") : [],
        ]);
        const chosenSection = chooseSection(courses, sectionId, page);
        const [roster, image] = await Promise.all([
          staff && chosenSection && ["personas", "envio"].includes(page) ? read(`/sections/${chosenSection.id}/members`) : [],
          staff && chosenSection && page === "cursos" ? read(`/sections/${chosenSection.id}/cover`) : {},
        ]);
        const scopedCourses = ["calendario", "tareas"].includes(page) ? courses :
          ["cursos", "personas"].includes(page) && chosenSection ? [chosenSection] : [];
        const activities = [];
        // Avoid opening a request for every course simultaneously on larger accounts.
        for (let i = 0; i < scopedCourses.length && !signal.aborted; i += 5) {
          const batch = await Promise.all(scopedCourses.slice(i, i + 5)
            .map((row) => read(`/sections/${row.id}/items`)));
          activities.push(...batch.flat());
        }
        if (signal.aborted) return;
        setSections(courses);
        setInbox(notices);
        setAccounts(people);
        setMembers(roster);
        setCover(image);
        setTutoring(tutorRows);
        setItems(activities);
      } catch (failure) {
        if (signal.aborted) return;
        if (failure.status === 401) onSessionExpired();
        else setError(failure.message);
      } finally {
        if (!signal.aborted) setLoadingContent(false);
      }
    }
    setLoadingContent(true);
    load();
    return () => controller.abort();
  }, [admin, staff, legacyTutoring, page, sectionId, revision, onSessionExpired]);

  useEffect(() => {
    setDetail(null);
    setDetailLoading(false);
    focusDetail.current = false;
    setError("");
    return () => detailRequest.current?.abort();
  }, [activePage]);

  async function act(action, success = "Cambios guardados.") {
    setBusy(true);
    setError("");
    try {
      await action();
      toast(success);
      setRevision((value) => value + 1);
      return true;
    } catch (failure) {
      if (failure.status === 401) onSessionExpired();
      else setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    if (!detail || !focusDetail.current) return;
    focusDetail.current = false;
    detailHeading.current?.focus();
  }, [detail]);

  function closeDetail(restore = false) {
    detailRequest.current?.abort();
    setDetail(null);
    setDetailLoading(false);
    focusDetail.current = false;
    if (restore) detailTrigger.current?.focus();
  }

  async function openItem(item, trigger = null) {
    closeDetail();
    if (trigger || courseEntry?.id === item.id) {
      detailTrigger.current = trigger;
      focusDetail.current = true;
    }
    setDetailLoading(true);
    const controller = new AbortController();
    detailRequest.current = controller;
    const read = (path) => request(path, "GET", undefined, controller.signal);
    setError("");
    try {
      const [comments, grades, attendance, submissions, roster] = await Promise.all([
        item.kind === "tema" ? read(`/items/${item.id}/comments`) : [],
        assessmentKinds.includes(item.kind) ? read(`/items/${item.id}/grades`) : [],
        staff && item.kind === "clase" ? read(`/items/${item.id}/attendance`) : [],
        assessmentKinds.includes(item.kind) ? read(`/items/${item.id}/submissions`) : [],
        staff && (item.kind === "tema" || item.kind === "clase" || assessmentKinds.includes(item.kind))
          ? read(`/sections/${item.section_id}/members`) : [],
      ]);
      if (!controller.signal.aborted) setDetail({ id: item.id, comments, grades, attendance, submissions, roster });
    } catch (failure) {
      if (controller.signal.aborted) return;
      if (failure.status === 401) onSessionExpired();
      else setError(failure.message);
    } finally {
      if (!controller.signal.aborted) setDetailLoading(false);
    }
  }

  function changePage(next) {
    setPage(next);
    closeDetail();
    setError("");
  }

  function chooseCourse(value) {
    setSectionId(value);
    setCoursePanel("modulos");
    setMembers([]);
    setCover({});
    closeDetail();
  }

  const section = chooseSection(sections, sectionId, page);
  const selectedSectionId = section?.id;
  useEffect(() => {
    if (!courseEntry?.id || entryHandled.current || loadingContent || page !== "cursos") return;
    entryHandled.current = true;
    const item = items.find(row => row.id === courseEntry.id && row.section_id === courseEntry.section_id);
    if (item) openItem(item);
  }, [courseEntry, loadingContent, items, page]);

  useEffect(() => {
    if (page !== "cursos" || coursePanel !== "calificaciones" || !selectedSectionId ||
        loadingContent) return;
    const controller = new AbortController();
    setGradeSummary(null);
    setGradeError("");
    request(`/sections/${selectedSectionId}/grade-summary`, "GET", undefined, controller.signal)
      .then((rows) => { if (!controller.signal.aborted) setGradeSummary({
        section: selectedSectionId, rows: new Map(rows.map(row => [row.item_id, row])),
      }); })
      .catch((failure) => {
        if (controller.signal.aborted) return;
        if (failure.status === 401) onSessionExpired();
        else setGradeError(failure.message);
      });
    return () => controller.abort();
  }, [page, coursePanel, selectedSectionId, onSessionExpired, loadingContent]);
  const selectionPath = section ? `/sections/${section.id}` : "";
  const courseItems = items.filter((item) => item.section_id === section?.id);
  const topics = courseItems.filter((item) => item.kind === "tema");
  const courseTasks = courseItems.filter(item => assessmentKinds.includes(item.kind))
    .sort((a, b) => (a.starts_at ?? Infinity) - (b.starts_at ?? Infinity) || a.id - b.id);
  const courseCalendar = groupBy(courseItems.filter(item => item.starts_at != null)
    .sort((a, b) => a.starts_at - b.starts_at), item => dayKey.format(epoch(item.starts_at)));
  const selectedItem = items.find(item => item.id === detail?.id);
  const canEditItem = selectedItem && (admin || (teacher && selectedItem.author_id === profile.id));
  const normalized = (value) => value.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const accountRows = accounts.filter((account) => account.roles.length &&
    normalized(account.name + " " + account.email).includes(normalized(accountSearch.trim())));
  const assignments = items.filter((item) => assessmentKinds.includes(item.kind) &&
    (!assignmentCourse || item.section_id === Number(assignmentCourse)) && (!assignmentKind || item.kind === assignmentKind))
    .sort((a, b) => (a.starts_at ?? Infinity) - (b.starts_at ?? Infinity) || a.id - b.id);
  const helpWith = (item) => !staff && onOpenNora && (item.kind === "tema" || assessmentKinds.includes(item.kind));
  const menus = [["cursos", "Cursos"], ["calendario", "Calendario"], ["avisos", "Notificaciones"],
    ["tareas", "Asignaciones"], ...(staff ? [["envio", "Enviar avisos"], ["personas", "Estudiantes"]] : []),
    ...(admin ? [["cuentas", "Cuentas"]] : [])];
  const noticeFrom = from && period === "semana" ? weekStart(from) : from;
  const noticeTo = noticeFrom && period === "semana" ? shiftDay(noticeFrom, 6) : noticeFrom;
  const courseById = new Map(sections.map(row => [row.id, row]));
  const selectedParent = selectedItem?.parent_id ? items.find(row => row.id === selectedItem.parent_id) : null;
  const attachedItems = selectedItem?.kind === "tema" ? items.filter(row => row.parent_id === selectedItem.id) : [];
  const courseOptions = sections.map(row => [row.id, courseLabel(row)]);

  function itemButton(item) {
    const marker = staff ? (item.published ? "Publicada" : "Suspendida o borrador") : null;
    return <button type="button" className="button button-light academic-item-button" onClick={event => openItem(item, event.currentTarget)}>
      <span className="academic-item-copy"><strong>{item.title}</strong>
        <small>{t(categories[item.kind])}{item.starts_at ? ` · ${dateLabel(locale).format(epoch(item.starts_at))}` : ""}</small>
      </span>
      {marker && <span className="portal-status" data-muted={!item.published}>{t(marker)}</span>}
    </button>;
  }

  const calendar = items.filter((item) => {
    if (!item.starts_at || (category && item.kind !== category) ||
      (scheduleCourse && item.section_id !== Number(scheduleCourse)) ||
      (teacherFilter && !courseById.get(item.section_id)?.teacher_ids?.includes(Number(teacherFilter)))) return false;
    const day = dayKey.format(epoch(item.starts_at));
    return (!calendarFrom || day >= calendarFrom) && (!calendarTo || day <= calendarTo);
  }).sort((left, right) => left.starts_at - right.starts_at);
  const groupedCalendar = groupBy(calendar, (item) => dayKey.format(epoch(item.starts_at)));
  function changeActivityFilter(set, value) {
    closeDetail();
    set(value);
  }
  const groupedNotices = groupBy(inbox.filter((notice) => {
    const day = dayKey.format(epoch(notice.created_at));
    return (!noticeFrom || (day >= noticeFrom && day <= noticeTo)) && (!source || notice.source === source);
  }), notice => {
    const day = dayKey.format(epoch(notice.created_at));
    return period === "semana" ? weekStart(day) : day;
  });

  const activityDetail = <>
        {detailLoading && <p role="status" className="academic-muted">{t("Cargando detalle de la actividad…")}</p>}
        {selectedItem && <section className="card academic-detail" key={selectedItem.id} aria-label={selectedItem.title}>
          <header className="academic-detail-header">
            <div><small>{t(categories[selectedItem.kind])} · {courseLabel(courseById.get(selectedItem.section_id))}</small>
              <h3 ref={detailHeading} tabIndex={-1}>{selectedItem.title}</h3>
              {selectedItem.starts_at != null && <small>{dateLabel(locale).format(epoch(selectedItem.starts_at))}</small>}
            </div>
            <div className="academic-detail-actions">
              {helpWith(selectedItem) && <NoraShortcut chatUrl={noraChat} item={selectedItem} onOpen={onOpenNora} disabled={busy} />}
              <button type="button" className="button button-light" onClick={() => closeDetail(true)}>{t("Cerrar detalle")}</button>
            </div>
          </header>
          {selectedParent && <p className="academic-muted">{t("Tema principal")}: {selectedParent.title}</p>}
          {selectedItem.body && <p className="whatsapp-pilot-reply">{selectedItem.body}</p>}
          {attachedItems.length > 0 && <section className="academic-subpanel">
            <h4>{t("Materiales y actividades del tema")}</h4>
            <ul className="academic-assignment-list">{attachedItems.map(item => <li key={item.id}>{itemButton(item)}</li>)}</ul>
          </section>}
          {selectedItem.source_evaluation && <p>{t("Ponderación de admisiones")}: {selectedItem.source_evaluation.weight}%
            {selectedItem.source_evaluation.requires_pdf && " · PDF"}</p>}
          {selectedItem.has_file && <a className="button button-light" href={apiBaseUrl.replace(/\/$/, "") +
            `/academic/items/${selectedItem.id}/file`}>{t("Descargar material")}</a>}
          {assessmentKinds.includes(selectedItem.kind) && <>
            <h4>{staff ? t("Respuestas entregadas") : t("Mi respuesta")}</h4>
            {detail.submissions.map((row) => <div key={row.user_id} className="whatsapp-pilot-reply">
              {staff && <strong>{detail.roster.find(person => person.id === row.user_id)?.name ?? `${t("Cuenta")} ${row.user_id}`} · </strong>}
              {row.source_status ? <span>{t("Estado en admisiones")}: {row.source_status}
                {row.source_grade != null && ` · ${row.source_grade}/100`}</span> :
                row.filename ? <a href={apiBaseUrl.replace(/\/$/, "") +
                  `/academic/items/${selectedItem.id}/submissions/${row.user_id}/pdf`}>{row.filename}</a> : row.body}
            </div>)}
            {!staff && !detail.submissions.some((row) => row.source_status !== "RECHAZADA") &&
              (selectedItem.source_evaluation?.requires_pdf
                ? <MaterialUpload pdfOnly disabled={busy || loadingContent} onSave={(file) =>
                    act(async () => {
                      await apiRequest(`/academic/items/${selectedItem.id}/submissions/pdf?filename=${encodeURIComponent(file.name)}`,
                        { method: "POST", headers: { "Content-Type": file.type }, body: file });
                      await openItem(selectedItem);
                    }, "Archivo guardado.")} />
                : <Form label="Entregar respuesta" onSave={(data) => act(async () => {
                    await request(`/items/${selectedItem.id}/submissions`, "POST", data);
                    await openItem(selectedItem);
                  })}><Area name="body" label="Respuesta" required maxLength={4000} /></Form>)}
          </>}
          {detail.grades.map(grade => <div key={grade.user_id} className="academic-subpanel">
            <strong>{t("Calificación:")} {grade.score}/100</strong>
            {staff && <small> · {detail.roster.find(person => person.id === grade.user_id)?.name ?? `${t("Cuenta")} ${grade.user_id}`}</small>}
            {grade.rubric && <p><strong>{t("Rúbrica")}:</strong> {grade.rubric}</p>}
            {grade.feedback && <p><strong>{t("Retroalimentación")}:</strong> {grade.feedback}</p>}
          </div>)}
          {selectedItem.kind === "tema" && <>
            <h4>{t("Retroalimentación del tema")}</h4>
            {!detail.comments.length && <p className="portal-empty">{t("Todavía no hay comentarios sobre este tema.")}</p>}
            <ul className="academic-assignment-list">{detail.comments.map(row => {
              const member = detail.roster.find(person => person.id === row.user_id && person.role === "estudiante");
              return <li key={row.id}>
                {staff && <strong>{member?.name ?? `${t("Cuenta")} ${row.user_id}`}</strong>}
                <small>{row.created_at && dateLabel(locale).format(epoch(row.created_at))}</small>
                <p className="whatsapp-pilot-reply">{row.body}</p>
                {staff && member?.active && <details><summary>{t("Responder por aviso privado")}</summary>
                  <Form label="Enviar respuesta privada" onSave={data => act(() =>
                    request(`/sections/${selectedItem.section_id}/notices`, "POST", { ...data, student_id: row.user_id, email: false }),
                    "Aviso publicado.")}>
                    <Text name="title" label="Asunto" maxLength={160} value={`${t("Respuesta")}: ${selectedItem.title}`.slice(0,160)} />
                    <Area name="body" label="Mensaje" required maxLength={2200} />
                  </Form>
                </details>}
              </li>;
            })}</ul>
            {!staff && <Form label="Enviar comentario o inconformidad" onSave={(data) => act(async () => {
              await request(`/items/${selectedItem.id}/comments`, "POST", data);
              await openItem(selectedItem);
            })}><Area name="body" label="Comentario al profesor" required maxLength={4000} /></Form>}
          </>}
          {canEditItem && <>
            <details><summary>{t("Adjuntar material")}</summary>
              <MaterialUpload disabled={busy || loadingContent} onSave={(file) =>
                act(() => apiRequest(`/academic/items/${selectedItem.id}/file?filename=${encodeURIComponent(file.name)}`, {
                  method: "PUT", headers: { "Content-Type": file.type }, body: file,
                }), "Archivo guardado.")} />
            </details>
            <details><summary>{t("Editar o suspender")}</summary>
              <ItemEditor item={selectedItem} topics={items.filter((item) => item.section_id === selectedItem.section_id && item.kind === "tema")}
                onSave={(data) => act(() => request(`/items/${selectedItem.id}`, "PUT", data))} />
            </details>
            <button className="button button-light" type="button" onClick={() => {
              if (window.confirm(`¿Eliminar «${selectedItem.title}»?`)) act(async () => {
                await request(`/items/${selectedItem.id}`, "DELETE");
                setDetail(null);
              });
            }}>{t("Eliminar actividad")}</button>
            {["clase", "tarea", "actividad", "cuestionario", "examen", "evaluacion"].includes(selectedItem.kind) &&
              <StudentRecord item={selectedItem} detail={detail} onSave={(path, data) => act(async () => {
                await request(path, "PUT", data);
                await openItem(selectedItem);
              })} />}
          </>}
        </section>}
  </>;

  return <div className={activePage ? "academic-workspace academic-embedded" : "academic-workspace"}>
    {!activePage && <nav className="academic-sidebar" aria-label={t("Panel académico")}>
      {menus.map(([key, label]) => <button key={key} type="button" className="button button-light"
        aria-current={page === key ? "page" : undefined} onClick={() => changePage(key)}>{t(label)}</button>)}
    </nav>}
    <section className="academic-content">
      {!activePage && <h2>{t(menus.find(([key]) => key === page)?.[1])}</h2>}
      {error && <p role="alert">{error}</p>}
      {loadingContent && <PortalLoading />}
      <fieldset disabled={busy || loadingContent} aria-busy={loadingContent} hidden={loadingContent} className="academic-fields">
        {dedicatedCoursePages.includes(page) && <LabelInput className="field"><span>{t("Curso y paralelo")}</span>
          <select value={section?.id ?? ""} onChange={event => chooseCourse(event.target.value)} disabled={!courseOptions.length}>
            <option value="" disabled={courseOptions.length === 1}>{t("Selecciona un curso")}</option>
            {courseOptions.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
          </select>
        </LabelInput>}

        {dedicatedCoursePages.includes(page) && !section &&
          <p className="portal-empty">{t(sections.length ? "Selecciona un paralelo para continuar." : "No hay paralelos disponibles.")}</p>}

        {page === "personas" && legacyTutoring && tutoring.length > 0 && <section className="card academic-detail">
          <h3>{t("Seguimiento de admisiones")}</h3>
          <ul className="connected-program-list">{tutoring.map((row, index) => <li key={index}>
            <strong>{row.student}</strong><span>{row.course} · {t("Avance")}: {row.progress}% · {t("Riesgo")}: {row.risk}
              {row.open_alerts != null && ` · ${t("Alertas abiertas")}: ${row.open_alerts}`}</span>
            {row.latest_contact && <small>{t("Último contacto")}: {row.latest_contact}</small>}
          </li>)}</ul>
        </section>}

        {page === "cursos" && <div className="course-workspace">
          <nav className="course-picker" aria-label={t("Lista de cursos")}>
            <h3>{t("Mis cursos")}</h3>
            {sections.length ? <ul>{sections.map(row => <li key={row.id}>
              <button className="course-picker-link" type="button"
                aria-current={row.id === section?.id ? "true" : undefined}
                onClick={() => { if (row.id !== section?.id) chooseCourse(String(row.id)); }}>
                <BookOpen size={16} aria-hidden="true" />
                <span><strong>{row.subject}</strong><small>{[row.section, row.term].filter(Boolean).join(" · ")}</small></span>
                <ChevronRight size={15} aria-hidden="true" />
              </button>
            </li>)}</ul> : <p className="portal-empty">{t("No hay paralelos disponibles.")}</p>}
          </nav>
          <div className="course-main">
          {admin && <details><summary>{t("Crear curso y paralelo")}</summary>
            <Form label="Crear curso" onSave={(data) => act(async () => {
              const created = await request("/sections", "POST", data);
              chooseCourse(String(created.id));
            })}>
              <Text name="subject" label="Materia" maxLength={100} /><Text name="section" label="Paralelo" maxLength={40} />
              <Text name="term" label="Período" maxLength={40} />
            </Form>
          </details>}
          {section && <>
            <header className="course-heading">
              <p>{[section.section, section.term].filter(Boolean).join(" · ")}</p>
              <h2>{section.subject}</h2>
            </header>
            <nav className="course-panels" aria-label={t("Navegación del curso")}>
              {coursePanels.map(([id, label, Icon]) => <button key={id} type="button"
                aria-current={coursePanel === id ? "page" : undefined}
                onClick={() => { if (coursePanel !== id) { closeDetail(); setError(""); setCoursePanel(id); } }}>
                <Icon size={17} aria-hidden="true" />{t(label)}
              </button>)}
            </nav>
            {coursePanel === "modulos" && <>
            {section.source_course && <><p>{t("Convocatoria")}: {section.source_course.call} · {section.source_course.code}</p>
              {section.source_course.requirements.length > 0 && <details><summary>{t("Requisitos de la convocatoria")}</summary>
                <ul>{section.source_course.requirements.map((row, index) => <li key={index}>{row.description}
                  {row.required && ` · ${t("Obligatorio")}`}</li>)}</ul>
              </details>}
            </>}
            {section.cover && <img className="academic-cover" src={section.cover} alt="" referrerPolicy="no-referrer" />}
            {admin && <details><summary>{t("Editar curso")}</summary>
              <Form key={section.id} onSave={(data) => act(() => request(selectionPath, "PUT", data))}>
                <Text name="subject" label="Materia" value={section.subject} maxLength={100} />
                <Text name="section" label="Paralelo" value={section.section} maxLength={40} />
                <Text name="term" label="Período" value={section.term} maxLength={40} />
              </Form>
            </details>}
            {staff && <details><summary>{t("Portada del curso")}</summary>
              <Form key={section.id} label="Proponer portada" onSave={(data) => act(() => request(selectionPath + "/cover", "PUT", data))}>
                <Text name="url" type="url" label="URL HTTPS de la imagen" maxLength={500} />
              </Form>
              {cover.proposed_url && <p>{t("Portada pendiente:")} <a href={cover.proposed_url} rel="noreferrer" target="_blank">{t("Ver propuesta")}</a>
                {admin && <button type="button" onClick={() => act(() => request(selectionPath + "/cover/approve", "POST"))}>{t("Aprobar portada")}</button>}
              </p>}
            </details>}
            <section className="academic-topic-index" aria-label={t("Índice de temas")}>
              <h3>{t("Módulos y temas")}</h3>
              {!topics.length && <p className="portal-empty">{t("Sin temas disponibles.")}</p>}
              {topics.length > 0 && <ol>
                {topics.map((topic, index) => {
                  const children = courseItems.filter(item => item.parent_id === topic.id);
                  return <li key={topic.id} className="academic-topic-entry">
                    <div className="academic-topic-heading"><span className="academic-topic-number" aria-hidden="true">{index + 1}</span>{itemButton(topic)}</div>
                    {children.length > 0 && <ul>{children.map(item => <li key={item.id}>{itemButton(item)}</li>)}</ul>}
                  </li>;
                })}
              </ol>}
            </section>
            {courseItems.some(item => item.kind !== "tema" && !item.parent_id) && <section className="academic-topic-index">
              <h4>{t("Otros contenidos del curso")}</h4>
              <ul>{courseItems.filter(item => item.kind !== "tema" && !item.parent_id).map(item =>
                <li key={item.id}>{itemButton(item)}</li>)}</ul>
            </section>}
            {staff && <details className="academic-subpanel"><summary>{t("Crear contenido del curso")}</summary>
              <ItemEditor key={section.id} topics={topics} onSave={data => act(() => request(selectionPath + "/items", "POST", data))} />
            </details>}
            </>}
            {coursePanel === "tareas" && <section className="course-section" aria-label={t("Tareas del curso")}>
              <h3>{t("Tareas del curso")}</h3>
              {staff && <ScheduledEditor key={section.id} courses={[[section.id, courseLabel(section)]]}
                suggestedId={String(section.id)} items={courseItems} onlyKinds={assessmentKinds}
                label="Crear asignación o examen" onSave={(_, data) => act(() => request(selectionPath + "/items", "POST", data))} />}
              <ul className="academic-assignment-list">{courseTasks.map(item => <li key={item.id}>{itemButton(item)}</li>)}</ul>
              {!courseTasks.length && <p className="portal-empty">{t("No hay asignaciones para mostrar.")}</p>}
            </section>}
            {coursePanel === "calendario" && <section className="course-section" aria-label={t("Calendario del curso")}>
              <h3>{t("Calendario del curso")}</h3>
              <p className="academic-muted">{t("Las fechas y horas se muestran en hora de Ecuador continental.")}</p>
              {staff && <ScheduledEditor key={section.id} courses={[[section.id, courseLabel(section)]]}
                suggestedId={String(section.id)} items={courseItems} onlyKinds={["clase", ...assessmentKinds]} calendarEntry
                label="Programar clase o actividad" onSave={(_, data) => act(() => request(selectionPath + "/items", "POST", data))} />}
              {Object.entries(courseCalendar).map(([key, rows]) => <section className="academic-subpanel" key={key}>
                <h4>{dayLabel(locale, key)}</h4>
                <ul className="academic-assignment-list">{rows.map(item => <li key={item.id}>{itemButton(item)}</li>)}</ul>
              </section>)}
              {!Object.keys(courseCalendar).length && <p className="portal-empty">{t("No hay actividades programadas en este curso.")}</p>}
            </section>}
            {coursePanel === "calificaciones" && <section className="course-section" aria-label={t("Calificaciones del curso")}>
              <h3>{t("Calificaciones del curso")}</h3>
              {gradeError ? <p role="alert">{gradeError}</p> : gradeSummary?.section !== section.id ? <PortalLoading /> :
                <ul className="course-grade-list">{courseTasks.map(item => {
                  const row = gradeSummary.rows.get(item.id);
                  const status = staff ? `${t("Calificadas")}: ${row?.graded_count ?? 0}` :
                    row?.score != null ? `${row.score}/100` : t("Sin calificar");
                  return <li key={item.id}>{itemButton(item)}<strong>{status}</strong></li>;
                })}</ul>}
              {!courseTasks.length && <p className="portal-empty">{t("No hay asignaciones para mostrar.")}</p>}
            </section>}
          </>}
          {page === "cursos" && activityDetail}
          </div>
        </div>}

        {page === "calendario" && <>
          <p className="academic-muted">{t("Las fechas y horas se muestran en hora de Ecuador continental.")}</p>
          <div className="academic-filters academic-filter-grid">
            <FilterSelect label="Curso y paralelo" value={scheduleCourse} onChange={value => changeActivityFilter(setScheduleCourse, value)} options={courseOptions} all="Todos los cursos" />
            <FilterSelect label="Filtrar por categoría" value={category} onChange={value => changeActivityFilter(setCategory, value)} options={Object.entries(categories)} all="Todas las categorías" />
            {admin && <FilterSelect label="Filtrar por docente" value={teacherFilter} onChange={value => changeActivityFilter(setTeacherFilter, value)}
              options={accounts.filter(account => account.roles.includes("profesor")).map(account => [account.id, account.name])} all="Todos los docentes" />}
            <LabelInput className="field"><span>{t("Desde")}</span><input type="date" value={calendarFrom}
              max={calendarTo || undefined} onChange={event => changeActivityFilter(setCalendarFrom, event.target.value)} /></LabelInput>
            <LabelInput className="field"><span>{t("Hasta")}</span><input type="date" value={calendarTo}
              min={calendarFrom || undefined} onChange={event => changeActivityFilter(setCalendarTo, event.target.value)} /></LabelInput>
          </div>
          {staff && <ScheduledEditor key={"schedule-" + scheduleCourse} courses={courseOptions}
            suggestedId={scheduleCourse} items={items} onlyKinds={["clase", ...assessmentKinds]}
            label="Programar clase o actividad" calendarEntry onSave={(id, data) => act(() => request(`/sections/${id}/items`, "POST", data))} />}
          {calendar.length === 0 && <p className="portal-empty">{t("Sin actividades programadas para estos filtros.")}</p>}
          {Object.entries(groupedCalendar).map(([key, entries]) => <section className="academic-subpanel" key={key}>
            <h3>{dayLabel(locale, key)}</h3>
            <ul className="academic-assignment-list">{entries.map(item => <li key={item.id}>{itemButton(item)}
              <small>{courseLabel(courseById.get(item.section_id))}</small></li>)}</ul>
          </section>)}
        </>}

        {page === "tareas" && <>
          <div className="academic-filters academic-filter-grid">
            <FilterSelect label="Curso y paralelo" value={assignmentCourse} onChange={value => changeActivityFilter(setAssignmentCourse, value)} options={courseOptions} all="Todos los cursos" />
            <FilterSelect label="Tipo de asignación" value={assignmentKind} onChange={value => changeActivityFilter(setAssignmentKind, value)}
              options={assessmentKinds.map(key => [key, categories[key]])} all="Todos los tipos" />
          </div>
          {staff && <ScheduledEditor key={"assignment-" + assignmentCourse} courses={courseOptions}
            suggestedId={assignmentCourse} items={items} onlyKinds={assessmentKinds}
            label="Crear asignación o examen" onSave={(id, data) => act(() => request(`/sections/${id}/items`, "POST", data))} />}
          {assignments.length ? <ul className="academic-assignment-list">
            {assignments.map(item => <li key={item.id}>
              {itemButton(item)}
              <small>{courseLabel(courseById.get(item.section_id))}</small>
            </li>)}</ul> : <p className="portal-empty">{t("No hay asignaciones para mostrar.")}</p>}
        </>}

        {page === "avisos" && <>
          <div className="academic-filters academic-filter-grid">
            <LabelInput className="field"><span>{t("Agrupar avisos")}</span><select value={period}
              onChange={event => setPeriod(event.target.value)}><option value="día">{t("Por día")}</option><option value="semana">{t("Por semana")}</option></select></LabelInput>
            <LabelInput className="field"><span>{t(period === "semana" ? "Fecha dentro de la semana" : "Fecha del aviso")}</span>
              <input type="date" value={from} onChange={event => setFrom(event.target.value)} max={today()} /></LabelInput>
            {staff && <FilterSelect label="Origen" value={source} onChange={setSource} options={Object.entries(noticeOrigins)} all="Todos los orígenes" />}
          </div>
          {!Object.keys(groupedNotices).length && <p className="portal-empty">{t("Sin avisos en este período.")}</p>}
          {Object.entries(groupedNotices).map(([day, rows]) => <section key={day} className="academic-subpanel academic-notice-group">
            <h3>{period === "semana" ? `${t("Semana del")} ${dayLabel(locale, day)} — ${dayLabel(locale, shiftDay(day, 6))}` : dayLabel(locale, day)}</h3>
            {Object.entries(groupBy(rows, row => dayKey.format(epoch(row.created_at)))).map(([noticeDay, dayRows]) =>
              <div className="academic-notice-day" key={noticeDay}>
                {period === "semana" && <h4>{dayLabel(locale, noticeDay)}</h4>}
                {staff ? Object.entries(groupBy(dayRows, row => row.source)).map(([origin, originRows]) =>
                  <div key={origin} className="academic-notice-source">
                    {period === "semana" ? <h5>{t(noticeOrigins[origin] ?? origin)}</h5> : <h4>{t(noticeOrigins[origin] ?? origin)}</h4>}
                    {originRows.map(row => <NoticeRow key={row.id} row={row} />)}
                  </div>) : dayRows.map(row => <NoticeRow key={row.id} row={row} />)}
              </div>)}
          </section>)}
        </>}

        {page === "envio" && section && <>
          <p className="academic-muted">{t("Solo se enviarán avisos a las cuentas activas de este paralelo.")}</p>
          <CourseNotice key={section.id} members={members} admin={admin} emailChannel={emailChannel} onSend={data =>
            act(() => request(selectionPath + "/notices", "POST", data),
              data.email ? "Aviso publicado y correo encolado." : "Aviso publicado.")} />
        </>}

        {page === "personas" && section && <>
          <h3>{t("Integrantes del paralelo")}</h3>
          {!members.length && <p className="portal-empty">{t("No hay integrantes asignados a este paralelo.")}</p>}
          <ul className="academic-assignment-list">{members.map((member) => <li key={member.id}><strong>{member.name}</strong> · {t(member.role)}
            {!member.active && <small>{t("Cuenta suspendida")}</small>}
            {admin && !(section.source_course && member.role === "estudiante") && <button type="button" onClick={() => act(() =>
              request(selectionPath + `/members/${member.id}?enabled=false`, "PUT"))}>{t("Retirar del curso")}</button>}
          </li>)}</ul>
          {admin && <Form label="Asignar cuenta al curso" onSave={(data) => act(() =>
            request(selectionPath + `/members/${data.user_id}`, "PUT"))}>
            <Select name="user_id" label="Cuenta" options={accounts
              .filter((account) => account.active && !account.roles.includes("administrador") &&
                (!section.source_course || account.roles.includes("profesor")))
              .map((account) => [account.id, `${account.name} · ${account.roles.map(t).join(", ")}`])} />
          </Form>}
          <h3>{t("Asistencia por clase")}</h3>
          {!courseItems.some(item => item.kind === "clase") && <p className="portal-empty">{t("No hay clases para registrar asistencia.")}</p>}
          <ul className="academic-assignment-list">{courseItems.filter(item => item.kind === "clase").map(item =>
            <li key={item.id}>{itemButton(item)}</li>)}</ul>
        </>}

        {page === "cuentas" && admin && <>
          <details><summary>{t("Crear cuenta")}</summary><AccountForm onSave={(data) => act(() => request("/users", "POST", data))} /></details>
          <div className="field portal-search-area"><span>{t("Buscar usuarios por nombre o correo")}</span><Search label={t("Buscar usuarios por nombre o correo")} value={accountSearch} onChange={(event) => setAccountSearch(event.target.value)} /></div>
          {!accountRows.length && <p className="portal-empty">{t("No hay usuarios que coincidan.")}</p>}
          {accountRows.map((account) => <details key={account.id} className="academic-account-row">
            <summary><strong>{account.name}</strong> · <span>{account.roles.map(t).join(", ")}</span>
              {" "}<span className="portal-status" data-muted={!account.active}>{account.active ? t("Activa") : t("Suspendida")}</span>
              <small>{account.email}</small>
            </summary>
            {account.source_managed
              ? <p>{t("La identidad se administra en admisiones.")}</p>
              : <AccountForm key={JSON.stringify(account)} account={account}
                  onSave={(data) => act(() => request(`/users/${account.id}`, "PUT", data))} />}
            {account.source_managed && account.academic_enabled != null &&
              account.roles.includes("estudiante") &&
              <div className="academic-actions">
                <span>{t(account.academic_enabled ? "Acceso académico habilitado" : "Sin acceso al aula académica")}</span>
                <button type="button" className="button button-light" onClick={() => act(() =>
                  request(`/access/${account.id}`, "PUT", {enabled: !account.academic_enabled}))}>
                  {t(account.academic_enabled ? "Retirar acceso académico" :
                    "Habilitar como estudiante")}
                </button>
              </div>}
            <Form label="Restablecer contraseña" onSave={(data) => act(() =>
              request(`/users/${account.id}/password`, "PUT", data))}>
              <Text name="password" label="Contraseña nueva (mínimo 12 caracteres)" type="password" maxLength={256} />
            </Form>
            {account.id !== profile.id && !account.source_managed && <button className="button button-light" type="button" onClick={() => {
              if (window.confirm(`¿Eliminar el acceso y los datos de contacto de ${account.name}?`)) {
                act(() => request(`/users/${account.id}`, "DELETE"));
              }
            }}>{t("Eliminar cuenta")}</button>}
          </details>)}
        </>}

        {page !== "cursos" && activityDetail}
      </fieldset>
    </section>
  </div>;
}

function FilterSelect({ label, value, onChange, options, all }) {
  const { t } = usePortalLanguage();
  return <LabelInput className="field"><span>{t(label)}</span>
    <select value={value} disabled={!options.length} onChange={event => onChange(event.target.value)}>
      <option value="">{t(all)}</option>
      {options.map(([key, text]) => <option key={key} value={key}>{t(text)}</option>)}
    </select>
  </LabelInput>;
}

function ScheduledEditor({ courses, suggestedId, items, onlyKinds, label, onSave, calendarEntry = false }) {
  const { t } = usePortalLanguage();
  const [picked, setPicked] = useState("");
  const validSuggestedId = courses.some(([id]) => String(id) === suggestedId) ? suggestedId : "";
  const defaultId = validSuggestedId || (courses.length === 1 ? String(courses[0][0]) : "");
  const selected = courses.some(([id]) => String(id) === picked) ? picked : defaultId;
  if (!courses.length) return null;
  return <details className="academic-subpanel">
    <summary>{t(label)}</summary>
    <FilterSelect label="Publicar en curso y paralelo" value={selected} onChange={setPicked} options={courses}
      all="Selecciona un curso" />
    {selected && <ItemEditor key={selected} initialKind={calendarEntry ? "clase" : ""} calendarEntry={calendarEntry}
      onlyKinds={onlyKinds} topics={items.filter(item => item.section_id === Number(selected) && item.kind === "tema")}
      onSave={data => onSave(selected, data)} />}
  </details>;
}

function CourseNotice({ members, admin, emailChannel, onSend }) {
  const { t } = usePortalLanguage();
  const [mode, setMode] = useState("group");
  const recipients = members.filter(row => row.active && row.role === "estudiante");
  const group = members.filter(row => row.active && (row.role === "estudiante" || admin && row.role === "profesor"));
  const disabled = mode === "group" ? !group.length : !recipients.length;
  return <Form label={mode === "group" ? "Publicar aviso al grupo" : "Publicar aviso individual"} disabled={disabled}
    onSave={data => onSend({ title: data.title, body: data.body,
      student_id: mode === "student" ? Number(data.student_id) : null, email: data.email === "on" })}>
    <LabelInput className="field"><span>{t("Destinatarios")}</span><select value={mode} onChange={event => setMode(event.target.value)}>
      <option value="group">{t(admin ? "Todo el paralelo: estudiantes y profesores" : "Todos los estudiantes del paralelo")}</option>
      <option value="student">{t("Un estudiante")}</option>
    </select></LabelInput>
    {mode === "student" && <Select name="student_id" label="Estudiante destinatario"
      options={recipients.map(row => [row.id, row.name])} />}
    {disabled && <p className="portal-empty">{t("No hay destinatarios activos para esta opción.")}</p>}
    <Text name="title" label="Asunto" maxLength={160} /><Area name="body" label="Mensaje" required maxLength={2200} />
    {emailChannel && <label className="academic-check"><input type="checkbox" name="email" />
      {t(emailChannel === "simulation" ? "Simular también el correo a estudiantes" : "Encolar también el correo a estudiantes")}
    </label>}
  </Form>;
}

function NoticeRow({ row }) {
  const { t, locale } = usePortalLanguage();
  return <details className="academic-notice-row">
    <summary><strong>{row.title}</strong><small>{dateLabel(locale).format(epoch(row.created_at))} · {t(noticeOrigins[row.source] ?? row.source)}</small></summary>
    <p className="whatsapp-pilot-reply">{row.body}</p>
  </details>;
}

function MaterialUpload({ disabled, onSave, pdfOnly = false }) {
  const { t } = usePortalLanguage();
  const [file, setFile] = useState(null);
  return <form className="academic-form" onSubmit={async (event) => {
    event.preventDefault();
    if (file && !disabled && await onSave(file)) setFile(null);
  }}>
    <PortalFilePicker file={file} onChange={setFile} types={pdfOnly ? ["application/pdf"] : materialTypes} maxMiB={8}
      disabled={disabled} help={t(pdfOnly ? "Entrega un PDF de hasta 8 MB." : "Archivo PDF, PNG o JPEG (máximo 8 MB)")} />
    <button type="submit" className="button button-light" disabled={!file || disabled}>{t("Guardar archivo")}</button>
  </form>;
}

function AccountForm({ account, onSave }) {
  return <Form label={account ? "Guardar cuenta" : "Crear cuenta"} onSave={(data) =>
    onSave({ ...data, active: data.active === "true" })}>
    <Text name="name" label="Nombre" value={account?.name} maxLength={160} />
    <Text name="email" label="Correo" value={account?.email} type="email" maxLength={254} />
    <Select name="role" label="Rol" value={account?.roles[0]}
      options={[["estudiante", "Estudiante"], ["profesor", "Profesor"], ["administrador", "Administrador"]]} />
    <Select name="active" label="Acceso" value={String(account?.active ?? true)}
      options={[["true", "Activo"], ["false", "Suspendido"]]} />
    {!account && <Text name="password" label="Contraseña inicial (mínimo 12 caracteres)" type="password" maxLength={256} />}
  </Form>;
}

function StudentRecord({ item, detail, onSave }) {
  const { t } = usePortalLanguage();
  const [studentId, setStudentId] = useState("");
  const students = detail.roster.filter(row => row.role === "estudiante");
  const attendance = item.kind === "clase";
  const records = attendance ? detail.attendance : detail.grades;
  const record = records.find(row => row.user_id === Number(studentId));
  const states = [
    ["presente", "Presente"], ["ausente", "Ausente"], ["tarde", "Tarde"], ["justificado", "Justificado"],
  ];
  return <details className="academic-subpanel"><summary>{attendance ? t("Registrar asistencia") : t("Calificar y retroalimentar")}</summary>
    {!students.length && <p className="portal-empty">{t("No hay estudiantes asignados a este paralelo.")}</p>}
    {!!records.length && <ul className="academic-assignment-list">{records.map(row => <li key={row.user_id}>
      {students.find(student => student.id === row.user_id)?.name ?? row.user_id} · {row.status ? t(states.find(([key]) => key === row.status)?.[1] ?? row.status) : `${row.score}/100`}
    </li>)}</ul>}
    <FilterSelect label="Estudiante" value={studentId} onChange={setStudentId}
      options={students.map(student => [student.id, student.name])} all="Selecciona un estudiante" />
    {studentId && <Form key={studentId + "-" + JSON.stringify(record)} onSave={data =>
      onSave(`/items/${item.id}/${attendance ? "attendance" : "grades"}/${studentId}`,
        attendance ? data : { ...data, score: Number(data.score) })}>
      {attendance ? <Select name="status" label="Estado" options={states} value={record?.status} /> : <>
        <Text name="score" type="number" label="Calificación sobre 100" min={0} max={100} step={1} value={record?.score} />
        <Area name="rubric" label="Rúbrica" maxLength={8000} value={record?.rubric} />
        <Area name="feedback" label="Retroalimentación" maxLength={8000} value={record?.feedback} />
      </>}
    </Form>}
  </details>;
}
