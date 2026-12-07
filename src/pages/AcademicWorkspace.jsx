import { usePortalToast } from "../components/ui/PortalToasts.jsx";
import { PortalLoading } from "../components/ui/PortalLoading.jsx";
import { PortalFilePicker, materialTypes } from "../components/ui/PortalFilePicker.jsx";
import { usePortalLanguage } from "../services/portalLanguage.jsx";
import { useEffect, useRef, useState } from "react";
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

function Form({ onSave, children, label = "Guardar" }) {
  const { t } = usePortalLanguage();
  return <form className="auth-form academic-form" onSubmit={(event) => {
    event.preventDefault();
    onSave(Object.fromEntries(new FormData(event.currentTarget)));
  }}>{children}<button type="submit" className="button button-primary">{t(label)}</button></form>;
}

function Text({ name, label, value, type = "text", required = true, maxLength }) {
  const { t } = usePortalLanguage();
  return <label className="field"><span>{t(label)}</span>
    <input name={name} type={type} defaultValue={value ?? ""} required={required} maxLength={maxLength} />
  </label>;
}

function Area({ name, label, value, required = false, maxLength = 16000 }) {
  const { t } = usePortalLanguage();
  return <label className="field"><span>{t(label)}</span>
    <textarea name={name} defaultValue={value ?? ""} required={required} maxLength={maxLength} rows={4} />
  </label>;
}

function Select({ name, label, options, value, required = true }) {
  const { t } = usePortalLanguage();
  return <label className="field"><span>{t(label)}</span>
    <select name={name} defaultValue={value ?? ""} required={required}>
      <option value="">{required ? t("Selecciona una opción") : t("Todos / ninguno")}</option>
      {options.map(([key, text]) => <option key={key} value={key}>{t(text)}</option>)}
    </select>
  </label>;
}

function ItemEditor({ item, topics, onSave }) {
  return <Form label={item ? "Actualizar actividad" : "Crear actividad"} onSave={(data) => onSave({
    ...data,
    parent_id: Number(data.parent_id) || null,
    starts_at: startsAt(data.starts_at),
    published: data.published === "true",
  })}>
    <Text name="title" label="Título" value={item?.title} maxLength={160} />
    {item ? <input type="hidden" name="kind" value={item.kind} /> :
      <Select name="kind" label="Categoría" options={Object.entries(categories)} />}
    {item?.kind !== "tema" && <Select name="parent_id" label="Tema principal" required={false}
      value={item?.parent_id} options={topics.map((topic) => [topic.id, topic.title])} />}
    <Area name="body" label="Contenido o instrucciones" value={item?.body} />
    <Text name="starts_at" label="Fecha y hora en Ecuador" type="datetime-local"
      required={false} value={toLocalInput(item?.starts_at)} />
    <Select name="published" label="Visibilidad" value={String(item?.published ?? false)}
      options={[["false", "Borrador o suspendida"], ["true", "Publicada"]]} />
  </Form>;
}

export function AcademicWorkspace({ profile, onSessionExpired, activePage, noraChat, onOpenNora }) {
  const { locale, t } = usePortalLanguage();
  const toast = usePortalToast();
  const admin = profile.roles.includes("administrador");
  const teacher = profile.roles.includes("profesor");
  const staff = admin || teacher;
  const [localPage, setPage] = useState("cursos");
  const page = activePage ?? localPage;
  const [sectionId, setSectionId] = useState("");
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
  const [revision, setRevision] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [category, setCategory] = useState("");
  const [teacherFilter, setTeacherFilter] = useState("");
  const [from, setFrom] = useState("");
  const [period, setPeriod] = useState("día");
  const [source, setSource] = useState("");
  const [loadingContent, setLoadingContent] = useState(true);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const read = (path) => request(path, "GET", undefined, signal);
    async function load() {
      try {
        const needsRoster = staff && sectionId && ["personas", "envio"].includes(page);
        const needsCover = staff && sectionId && page === "cursos";
        const [courses, notices, people, roster, image, tutorRows] = await Promise.all([
          ["avisos", "cuentas"].includes(page) ? [] : read("/sections"),
          page === "avisos" ? read("/inbox") : [],
          admin && ["cuentas", "personas", "calendario"].includes(page) ? read("/users") : [],
          needsRoster ? read(`/sections/${sectionId}/members`) : [],
          needsCover ? read(`/sections/${sectionId}/cover`) : {},
          staff && page === "personas" ? read("/mil22/tutoring") : [],
        ]);
        const scopedCourses = ["calendario", "tareas"].includes(page) ? courses :
          ["cursos", "personas"].includes(page) ? courses.filter((row) => String(row.id) === sectionId) : [];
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
  }, [admin, staff, page, sectionId, revision, onSessionExpired]);

  useEffect(() => {
    setDetail(null);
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

  function closeDetail() {
    detailRequest.current?.abort();
    setDetail(null);
  }

  async function openItem(item) {
    closeDetail();
    const controller = new AbortController();
    detailRequest.current = controller;
    const read = (path) => request(path, "GET", undefined, controller.signal);
    setError("");
    try {
      const [comments, grades, attendance, submissions] = await Promise.all([
        item.kind === "tema" ? read(`/items/${item.id}/comments`) : [],
        read(`/items/${item.id}/grades`),
        staff && item.kind === "clase" ? read(`/items/${item.id}/attendance`) : [],
        assessmentKinds.includes(item.kind) ? read(`/items/${item.id}/submissions`) : [],
      ]);
      if (!controller.signal.aborted) setDetail({ id: item.id, comments, grades, attendance, submissions });
    } catch (failure) {
      if (controller.signal.aborted) return;
      if (failure.status === 401) onSessionExpired();
      else setError(failure.message);
    }
  }

  function changePage(next) {
    setPage(next);
    closeDetail();
    setError("");
  }

  function chooseCourse(value) {
    setSectionId(value);
    setMembers([]);
    setCover({});
    closeDetail();
  }

  const section = sections.find((entry) => String(entry.id) === sectionId);
  const selectionPath = section ? `/sections/${section.id}` : "";
  const courseItems = items.filter((item) => item.section_id === section?.id);
  const topics = courseItems.filter((item) => item.kind === "tema");
  const selectedItem = items.find((item) => item.id === detail?.id);
  const canEditItem = selectedItem && (admin || (teacher && selectedItem.author_id === profile.id));
  const students = members.filter((row) => row.role === "estudiante");
  const normalized = (value) => value.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const accountRows = accounts.filter((account) => account.roles.length &&
    normalized(account.name + " " + account.email).includes(normalized(accountSearch.trim())));
  const assignments = items.filter((item) => assessmentKinds.includes(item.kind))
    .sort((a, b) => (a.starts_at ?? Infinity) - (b.starts_at ?? Infinity) || a.id - b.id);
  const helpWith = (item) => !staff && onOpenNora && (item.kind === "tema" || assessmentKinds.includes(item.kind));
  const menus = [["cursos", "Cursos"], ["calendario", "Calendario"], ["avisos", "Notificaciones"],
    ["tareas", "Asignaciones"], ...(staff ? [["envio", "Enviar avisos"], ["personas", "Estudiantes"]] : []),
    ...(admin ? [["cuentas", "Cuentas"]] : [])];
  const dateEnd = from && period === "semana" ? dayKey.format(new Date(Date.parse(from + "T12:00:00-05:00") + 6 * 86400000)) : from;

  function itemButton(item) {
    const marker = staff ? (item.published ? "Publicada" : "Suspendida o borrador") : null;
    return <button type="button" className="button button-light academic-item-button" onClick={() => openItem(item)}>
      <span className="academic-item-copy"><strong>{item.title}</strong>
        <small>{t(categories[item.kind])}{item.starts_at ? ` · ${dateLabel(locale).format(epoch(item.starts_at))}` : ""}</small>
      </span>
      {marker && <span className="portal-status" data-muted={!item.published}>{t(marker)}</span>}
    </button>;
  }

  const calendar = items.filter((item) => item.starts_at && (!category || item.kind === category) &&
    (!teacherFilter || sections.some((course) =>
      course.id === item.section_id && course.teacher_ids.includes(Number(teacherFilter)))))
    .sort((left, right) => left.starts_at - right.starts_at);
  const groupedCalendar = groupBy(calendar, (item) => dayKey.format(epoch(item.starts_at)));
  const groupedNotices = groupBy(inbox.filter((notice) => {
    const day = dayKey.format(epoch(notice.created_at));
    return (!from || (day >= from && day <= dateEnd)) && (!source || notice.source === source);
  }), (notice) => dayKey.format(epoch(notice.created_at)));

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
        {["cursos", "personas", "envio", ...(staff ? ["calendario"] : [])].includes(page) &&
          <label className="field"><span>{t("Curso y paralelo")}</span>
            <select value={sectionId} onChange={(event) => chooseCourse(event.target.value)}>
              <option value="">{t("Selecciona un curso")}</option>
              {sections.map((row) => <option key={row.id} value={row.id}>{row.subject} · {row.section} · {row.term}</option>)}
            </select>
          </label>}

        {["cursos", "personas", "envio"].includes(page) && !section &&
          <p className="portal-empty">{t(sections.length ? "Selecciona un paralelo para continuar." : "No hay paralelos disponibles.")}</p>}

        {page === "personas" && tutoring.length > 0 && <section className="card academic-detail">
          <h3>{t("Seguimiento de admisiones")}</h3>
          <ul className="connected-program-list">{tutoring.map((row, index) => <li key={index}>
            <strong>{row.student}</strong><span>{row.course} · {t("Avance")}: {row.progress}% · {t("Riesgo")}: {row.risk}
              {row.open_alerts != null && ` · ${t("Alertas abiertas")}: ${row.open_alerts}`}</span>
            {row.latest_contact && <small>{t("Último contacto")}: {row.latest_contact}</small>}
          </li>)}</ul>
        </section>}

        {page === "cursos" && <>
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
            <h3>{section.subject}</h3>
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
            {!loadingContent && topics.length === 0 && <p>{t("Sin temas disponibles.")}</p>}
            <ol>
              {topics.map((topic) => <li key={topic.id}>{itemButton(topic)}
                <ul>{courseItems.filter((item) => item.parent_id === topic.id).map((item) =>
                  <li key={item.id}>{itemButton(item)}</li>)}</ul>
              </li>)}
            </ol>
            {courseItems.filter((item) => item.kind !== "tema" && !item.parent_id).map((item) =>
              <div key={item.id}>{itemButton(item)}</div>)}
          </>}
        </>}

        {page === "calendario" && <>
          {admin && <label className="field"><span>{t("Filtrar por docente")}</span>
            <select value={teacherFilter} onChange={(event) => setTeacherFilter(event.target.value)}>
              <option value="">{t("Todos")}</option>
              {accounts.filter((account) => account.roles.includes("profesor")).map((account) =>
                <option key={account.id} value={account.id}>{account.name}</option>)}
            </select>
          </label>}
          <label className="field"><span>{t("Filtrar por categoría")}</span>
            <select value={category} onChange={(event) => setCategory(event.target.value)}>
              <option value="">{t("Todas")}</option>{Object.entries(categories).map(([key, label]) => <option key={key} value={key}>{t(label)}</option>)}
            </select>
          </label>
          {!loadingContent && calendar.length === 0 && <p>{t("Sin actividades programadas.")}</p>}
          {Object.entries(groupedCalendar).map(([key, entries]) => <section key={key}><h3>{key}</h3>
            <ul>{entries.map((item) => <li key={item.id}>{itemButton(item)}
              <small>{sections.find((row) => row.id === item.section_id)?.subject}</small></li>)}</ul>
          </section>)}
        </>}

        {staff && section && ["cursos", "calendario"].includes(page) &&
          <details><summary>{t("Crear actividad en")} {section.subject}</summary>
            <ItemEditor key={section.id} topics={topics} onSave={(data) =>
              act(() => request(selectionPath + "/items", "POST", data))} />
          </details>}

        {page === "tareas" && (assignments.length ? <ul className="academic-assignment-list">
          {assignments.map((item) => <li key={item.id}>
            {itemButton(item)}
            <small>{sections.find((row) => row.id === item.section_id)?.subject}</small>
          </li>)}</ul> : <p className="portal-empty">{t("No hay asignaciones para mostrar.")}</p>)}

        {page === "avisos" && <>
          <div className="academic-filters">
            <label className="field"><span>{t("Desde")}</span><input type="date" value={from}
              onChange={(event) => setFrom(event.target.value)} max={today()} /></label>
            <label className="field"><span>{t("Período")}</span><select value={period}
              onChange={(event) => setPeriod(event.target.value)}><option value="día">{t("día")}</option><option value="semana">{t("semana")}</option></select></label>
            {staff && <label className="field"><span>{t("Origen")}</span><select value={source} onChange={(event) => setSource(event.target.value)}>
              <option value="">{t("Todos")}</option><option value="estudiante">{t("Estudiantes")}</option>
              <option value="administrador">{t("Administración")}</option><option value="profesor">{t("Profesorado")}</option>
            </select></label>}
          </div>
          {!loadingContent && !Object.keys(groupedNotices).length && <p>{t("Sin avisos en este período.")}</p>}
          {Object.entries(groupedNotices).map(([day, rows]) => <section key={day}><h3>{day}</h3>
            {rows.map((row) => <details key={row.id}><summary>{row.title} · {t(row.source)}</summary><p>{row.body}</p></details>)}
          </section>)}
        </>}

        {page === "envio" && section && <Form label="Publicar aviso" onSave={(data) =>
          act(async () => { await request(selectionPath + "/notices", "POST", {
            ...data, student_id: Number(data.student_id) || null, email: data.email === "on",
          }); }, "Aviso publicado.")}>
          <Select name="student_id" label="Destinatario" required={false}
            options={students.filter((row) => row.active).map((row) => [row.id, row.name])} />
          <Text name="title" label="Asunto" maxLength={160} /><Area name="body" label="Mensaje" required maxLength={2200} />
          <label><input type="checkbox" name="email" /> {t("Encolar también por correo")}</label>
        </Form>}

        {page === "personas" && section && <>
          <ul>{members.map((member) => <li key={member.id}>{member.name} · {t(member.role)}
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
          <h3>{t("Asistencia")}</h3>
          {courseItems.filter((item) => item.kind === "clase").map((item) => <div key={item.id}>{itemButton(item)}</div>)}
        </>}

        {page === "cuentas" && admin && <>
          <details><summary>{t("Crear cuenta")}</summary><AccountForm onSave={(data) => act(() => request("/users", "POST", data))} /></details>
          <label className="field"><span>{t("Buscar usuarios por nombre o correo")}</span>
            <input type="search" value={accountSearch} onChange={(event) => setAccountSearch(event.target.value)} /></label>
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

        {selectedItem && <section className="card academic-detail" key={selectedItem.id}>
          <header className="academic-detail-header">
            <div><small>{t(categories[selectedItem.kind])}</small><h3>{selectedItem.title}</h3></div>
            <div className="academic-detail-actions">
              {helpWith(selectedItem) && <NoraShortcut chatUrl={noraChat} item={selectedItem} onOpen={onOpenNora} disabled={busy} />}
              <button type="button" className="button button-light" onClick={closeDetail}>{t("Cerrar detalle")}</button>
            </div>
          </header>
          <p className="whatsapp-pilot-reply">{selectedItem.body}</p>
          {selectedItem.source_evaluation && <p>{t("Ponderación de admisiones")}: {selectedItem.source_evaluation.weight}%
            {selectedItem.source_evaluation.requires_pdf && " · PDF"}</p>}
          {selectedItem.has_file && <a href={`/api/v1/academic/items/${selectedItem.id}/file`}>{t("Descargar material")}</a>}
          {assessmentKinds.includes(selectedItem.kind) && <>
            <h4>{staff ? t("Respuestas entregadas") : t("Mi respuesta")}</h4>
            {detail.submissions.map((row) => <div key={row.user_id} className="whatsapp-pilot-reply">
              {staff && <span>{t("Cuenta")} {row.user_id} · </span>}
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
          {detail.grades.map((grade) => <p key={grade.user_id}>{t("Calificación:")} {grade.score}/100 · {grade.rubric} · {grade.feedback}</p>)}
          {selectedItem.kind === "tema" && <>
            <h4>{t("Retroalimentación del tema")}</h4>
            <ul>{detail.comments.map((row) => <li key={row.id}>{row.body}</li>)}</ul>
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
      </fieldset>
    </section>
  </div>;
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
  const { locale, t } = usePortalLanguage();
  const [students, setStudents] = useState([]);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    request(`/sections/${item.section_id}/members`)
      .then((people) => { if (active) setStudents(people.filter((row) => row.role === "estudiante")); })
      .catch((failure) => { if (active) setError(failure.message); });
    return () => { active = false; };
  }, [item.section_id]);

  const attendance = item.kind === "clase";
  return <details><summary>{attendance ? t("Registrar asistencia") : t("Calificar y retroalimentar")}</summary>
    {error && <p role="alert">{error}</p>}
    <ul>{(attendance ? detail.attendance : detail.grades).map((row) => <li key={row.user_id}>
      {students.find((student) => student.id === row.user_id)?.name ?? row.user_id} · {row.status ?? row.score}
    </li>)}</ul>
    <Form onSave={({ student_id, ...data }) => onSave(`/items/${item.id}/${attendance ? "attendance" : "grades"}/${student_id}`,
      attendance ? data : { ...data, score: Number(data.score) })}>
      <Select name="student_id" label="Estudiante" options={students.map((student) => [student.id, student.name])} />
      {attendance ? <Select name="status" label="Estado" options={[
        ["presente", "Presente"], ["ausente", "Ausente"], ["tarde", "Tarde"], ["justificado", "Justificado"],
      ]} /> : <>
        <Text name="score" type="number" label="Calificación sobre 100" />
        <Area name="rubric" label="Rúbrica" maxLength={8000} />
        <Area name="feedback" label="Retroalimentación" maxLength={8000} />
      </>}
    </Form>
  </details>;
}
