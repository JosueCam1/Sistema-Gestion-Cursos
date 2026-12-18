import { useEffect, useState } from "react";
import { Check, FileDown, MessageSquareText } from "lucide-react";
import { Section, SidePanel, Status } from "../../components/board/BoardPrimitives.jsx";
import { applicants, followups } from "../../data/demoData.js";
import { apiBaseUrl, apiRequest } from "../../services/apiClient.js";

const demoApplicants = applicants.filter((applicant) => applicant.tutor === "M. Torres");
const initialHistory = [
  { applicantId: "POS-0042", date: "19 nov · 10:30", medium: "Llamada", result: "Sin respuesta" },
  { applicantId: "POS-0042", date: "18 nov · 09:00", medium: "Correo de alerta", result: "5 días de plazo" },
  { applicantId: "POS-0042", date: "15 nov · 16:20", medium: "Sistema", result: "Riesgo medio pasa a alto" },
  ...followups.map((item, index) => ({
    applicantId: applicants.find((applicant) => applicant.name === item.person)?.id,
    date: item.date,
    medium: item.medium,
    result: item.result,
    next: item.next,
    order: index,
  })),
];
const today = new Date().toISOString().slice(0, 10);
const emptyDraft = { date: today, time: "10:30", medium: "Llamada", result: "", commitment: "", notes: "", next: "",
  recommendations: "", action: "", response: "", status: "ABIERTO", evidence: "" };
const channels = {Llamada: "LLAMADA", Correo: "CORREO", WhatsApp: "WHATSAPP", Videoconferencia: "VIDEOCONFERENCIA", Presencial: "PRESENCIAL"};
const caseStates = {ABIERTO: "Abierto", EN_SEGUIMIENTO: "En seguimiento", RESUELTO: "Resuelto", CRITICO: "Crítico"};
export const riskLabel = {ALTO: "Alto", MEDIO: "Medio", BAJO: "Bajo"};
export const riskTone = {ALTO: "high", MEDIO: "medium", BAJO: "low"};
const apiRoot = `${apiBaseUrl.replace(/\/$/, "")}/admissions`;
const contactDate = value => value ? new Intl.DateTimeFormat("es-EC", {timeZone: "America/Guayaquil", dateStyle: "short", timeStyle: "short"})
  .format(new Date(/Z$|[+-]\d\d:\d\d$/.test(value) ? value : `${value}Z`)) : "Fecha pendiente";

export function TutorApplicantsPage({ showForm, notify, workspace, refresh, onSessionExpired, caseId, readOnly = false }) {
  const [selectedId, setSelectedId] = useState("POS-0042");
  const [draft, setDraft] = useState(emptyDraft);
  const [history, setHistory] = useState(initialHistory);
  const [showAllHistory, setShowAllHistory] = useState(false);
  const [caseRecord, setCaseRecord] = useState(null);
  const [caseError, setCaseError] = useState("");
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const assignedApplicants = workspace ? workspace.enrollments.map(row => ({
    id: String(row.ID_INSCRIPCION), name: row.NOMBRE_POSTULANTE, program: row.NOMBRE_PROGRAMA, course: row.NOMBRE_CURSO,
    progress: row.PORCENTAJE_AVANCE, days: row.DIAS_PROXIMA_ACTIVIDAD ?? row.DIAS_RESTANTES,
    risk: riskLabel[row.RIESGO_CALCULADO ?? row.NIVEL_RIESGO] ?? "Bajo",
    status: row.ESTADO_PROCESO.replaceAll("_", " "), active: row.ESTADO_PROCESO === "EN_CURSO",
  })) : demoApplicants;
  useEffect(() => { if (caseId) setSelectedId(String(caseId)); }, [caseId]);
  const selectedApplicant = assignedApplicants.find(applicant => applicant.id === selectedId) ?? assignedApplicants[0];
  const activeId = workspace ? selectedApplicant?.id : null;
  useEffect(() => {
    if (!activeId) return;
    const controller = new AbortController();
    setCaseError("");
    apiRequest(`/admissions/enrollments/${activeId}/case`, {signal: controller.signal}).then(setCaseRecord).catch(error => {
      if (controller.signal.aborted) return;
      if (error.status === 401) onSessionExpired?.();
      else setCaseError(error.message);
    });
    return () => controller.abort();
  }, [activeId, revision, onSessionExpired]);
  const detail = String(caseRecord?.enrollment.ID_INSCRIPCION) === activeId ? caseRecord : null;
  const applicantHistory = workspace ? (detail?.timeline ?? []).map(entry => ({
    date: contactDate(entry.date), medium: entry.actor, result: [entry.action, entry.result].filter(Boolean).join(" · "),
  })) : history.filter(entry => entry.applicantId === selectedApplicant?.id);
  const visibleHistory = showAllHistory ? applicantHistory : applicantHistory.slice(0, 3);
  const updateDraft = (field) => (event) => setDraft((current) => ({ ...current, [field]: event.target.value }));
  const saveFollowup = async () => {
    if (!draft.result.trim()) {
      notify("Escribe el resultado del contacto antes de registrar el seguimiento.");
      return;
    }
    if (workspace) {
      setBusy(true);
      try {
        await apiRequest(`/admissions/enrollments/${activeId}/followups`, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({
          channel: channels[draft.medium], result: draft.result, notes: draft.notes || null, next_action: draft.next || null,
          response: draft.response || null, commitments: draft.commitment || null, recommendations: draft.recommendations || null,
          action: draft.action || null, evidence_id: draft.evidence ? Number(draft.evidence) : null, status: draft.status,
        })});
        setDraft(emptyDraft);
        setRevision(value => value + 1);
        await refresh?.();
        notify("Seguimiento registrado.");
      } catch (error) {
        if (error.status === 401) onSessionExpired?.();
        else notify(error.message);
      } finally { setBusy(false); }
      return;
    }
    const formattedDate = new Date(`${draft.date}T${draft.time || "12:00"}`).toLocaleDateString("es-EC", { day: "2-digit", month: "short" });
    setHistory((current) => [{
      applicantId: selectedApplicant.id,
      date: `${formattedDate} · ${draft.time}`,
      medium: draft.medium,
      result: draft.result.trim(),
      next: draft.next.trim(),
      commitment: draft.commitment.trim(),
      notes: draft.notes.trim(),
    }, ...current]);
    setDraft(emptyDraft);
    setShowAllHistory(false);
    notify(`Seguimiento registrado para ${selectedApplicant.name}.`);
  };
  const saveDraft = () => {
    sessionStorage.setItem("tutor-followup-draft", JSON.stringify({ applicantId: selectedApplicant.id, ...draft }));
    notify("Borrador guardado en este dispositivo.");
  };
  const exportReport = (format) => {
    if (format === "PDF") {
      window.print();
      return;
    }
    const rows = [
      ["Fecha", "Postulante", "Programa", "Medio", "Resultado", "Próxima acción"],
      ...applicantHistory.map((entry) => [entry.date, selectedApplicant.name, selectedApplicant.program, entry.medium, entry.result, entry.next ?? ""]),
    ];
    const csv = rows.map((row) => row.map((cell) => `"${String(cell).replaceAll('"', '""')}"`).join(",")).join("\r\n");
    const url = URL.createObjectURL(new Blob(["\uFEFF" + csv], { type: "text/csv;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `seguimiento-${selectedApplicant.id}.csv`;
    link.click();
    URL.revokeObjectURL(url);
    notify("Informe de seguimiento descargado en formato CSV para Excel.");
  };
  const selectTemplate = () => showForm(
    "Usar plantilla de mensaje",
    `Prepara un mensaje para ${selectedApplicant.name}. Puedes editar el texto antes de aplicarlo al seguimiento.`,
    [
      { label: "Plantilla", name: "template", type: "select", options: ["Recordatorio de plazo", "Solicitud de actualización", "Confirmación de compromiso"] },
      { label: "Mensaje", name: "message", type: "textarea", defaultValue: `Hola ${selectedApplicant.name}, ¿cómo va tu avance en ${selectedApplicant.program}? Cuéntame si necesitas apoyo.` , required: true },
    ],
    (values) => {
      setDraft((current) => ({ ...current, result: values.message }));
      notify("Plantilla aplicada al resultado del seguimiento. Puedes editarla antes de guardar.");
    },
  );

  if (!selectedApplicant) return <Section title="Seguimiento de postulantes"><p>No hay inscripciones disponibles para tu cuenta.</p></Section>;

  return (
    <div className="reference-board-layout reference-tutor-applicants">
      <article className="reference-board-main">
        <header className="reference-screen-heading">
          <h1>Seguimiento de postulantes</h1>
          <p>{workspace ? `${assignedApplicants.length} inscripciones ${readOnly ? "visibles" : "asignadas"}` : "Tutora M. Torres · 24 postulantes asignados"}</p>
        </header>
        <Section marker="1" title="Mis postulantes" hint="Color = nivel de riesgo">
          <div className="tutor-applicant-cards">
            {assignedApplicants.map((applicant) => (
              <button
                type="button"
                key={applicant.id}
                className={`tutor-applicant-card risk-${applicant.risk.toLowerCase()} ${selectedApplicant.id === applicant.id ? "selected" : ""}`}
                onClick={() => { setSelectedId(applicant.id); setShowAllHistory(false); setDraft(emptyDraft); }}
                aria-pressed={selectedApplicant.id === applicant.id}
                disabled={busy}
              >
                <span className="tutor-applicant-card-top">
                  <strong>{applicant.progress}%</strong>
                </span>
                <span className="tutor-applicant-card-copy">
                  <b>{applicant.name}</b>
                  <small>{applicant.program} · {applicant.course && `${applicant.course} · `}{applicant.days} días · riesgo {applicant.risk.toLowerCase()}</small>
                  <span className="tutor-progress-track"><i style={{ width: `${applicant.progress}%` }} /></span>
                </span>
              </button>
            ))}
          </div>
        </Section>
        {!readOnly && (!workspace || selectedApplicant.active) && <Section marker="2" title="Registrar seguimiento" hint={`${selectedApplicant.name} · Inscripción ${selectedApplicant.id.replace("POS-", "")}`}>
          {workspace ? <p>La plataforma registra la fecha, la hora y tu cuenta al guardar.</p> : <div className="tutor-followup-fields">
            <label className="reference-board-field">Fecha<input type="date" value={draft.date} onChange={updateDraft("date")} /></label>
            <label className="reference-board-field">Hora<input type="time" value={draft.time} onChange={updateDraft("time")} /></label>
          </div>}
          <div className="tutor-followup-contact">
            <span>Tipo de contacto</span>
            <div className="tutor-contact-options">
              {Object.keys(channels).map((medium) => (
                <button type="button" className={draft.medium === medium ? "active" : ""} key={medium} onClick={() => setDraft((current) => ({ ...current, medium }))} aria-pressed={draft.medium === medium}>{medium}</button>
              ))}
            </div>
          </div>
          <div className="tutor-followup-fields">
            <label className="reference-board-field">Resultado del contacto<textarea value={draft.result} onChange={updateDraft("result")} rows="3" maxLength={160} /></label>
            <label className="reference-board-field">Compromisos adquiridos<textarea value={draft.commitment} onChange={updateDraft("commitment")} rows="3" maxLength={2000} /></label>
            <label className="reference-board-field">{workspace ? "Observaciones" : "Observaciones y recomendaciones"}<textarea value={draft.notes} onChange={updateDraft("notes")} rows="3" maxLength={2000} /></label>
            <label className="reference-board-field">Próxima acción<input value={draft.next} onChange={updateDraft("next")} placeholder="Ej.: llamar el 21/11" maxLength={255} /></label>
            {workspace && <>
              <label className="reference-board-field">Respuesta del postulante<textarea value={draft.response} onChange={updateDraft("response")} rows="2" maxLength={2000} /></label>
              <label className="reference-board-field">Estado del caso<select value={draft.status} onChange={updateDraft("status")}>{Object.entries(caseStates).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
              <label className="reference-board-field">Recomendaciones<textarea value={draft.recommendations} onChange={updateDraft("recommendations")} rows="2" maxLength={2000} /></label>
              <label className="reference-board-field">Acción realizada<input value={draft.action} onChange={updateDraft("action")} maxLength={500} /></label>
              <label className="reference-board-field">Evidencia asociada<select value={draft.evidence} onChange={updateDraft("evidence")}><option value="">Ninguna</option>
                {detail?.evidence.map(row => <option key={row.ID_EVIDENCIA} value={row.ID_EVIDENCIA}>{row.NOMBRE_ARCHIVO} · #{row.ID_EVIDENCIA}</option>)}</select></label>
            </>}
          </div>
          <div className="tutor-followup-actions">
            {!workspace && <button type="button" className="reference-board-outline-action" onClick={saveDraft}>Guardar borrador</button>}
            <button type="button" className="reference-board-primary-action" disabled={busy || (workspace && !detail)} onClick={saveFollowup}><Check size={16} /> {workspace ? "Registrar seguimiento" : "Registrar y notificar"}</button>
          </div>
        </Section>}
        {detail && <Section marker="3" title="Actividades y evidencias" hint={selectedApplicant.course}>
          <ul className="adm-inline-list">{detail.activities.map(row => <li key={row.ID_ACTIVIDAD}><strong>{row.TITULO}</strong> · {row.FECHA_LIMITE} · {row.ESTADO_EVIDENCIA ?? "Pendiente de entrega"}</li>)}</ul>
          {detail.activities.length === 0 && <p>Este curso aún no tiene actividades.</p>}
          {detail.evidence.filter(row => row.HAS_FILE).map(row => <p key={row.ID_EVIDENCIA}><a href={`${apiRoot}/files/evidence/${row.ID_EVIDENCIA}`}>{row.NOMBRE_ARCHIVO}</a></p>)}
        </Section>}
      </article>
      <aside className="reference-board-aside">
        <SidePanel title="Ficha del caso" subtitle={`${selectedApplicant.name} · ${selectedApplicant.program}`}>
          <Section marker="A" title="Riesgo">
            <div className="tutor-case-status">
              <Status tone={selectedApplicant.risk === "Alto" ? "high" : selectedApplicant.risk === "Medio" ? "medium" : "low"}>{selectedApplicant.risk}</Status>
              <Status>Estado: {selectedApplicant.status.toLowerCase()}</Status>
            </div>
            <p className="tutor-case-description">{selectedApplicant.progress}% de avance · {selectedApplicant.days} días para el próximo plazo.</p>
            {detail?.applicant.email && <p>{detail.applicant.email}</p>}
          </Section>
          <Section marker="B" title="Historial de trazabilidad">
            <div className="tutor-case-timeline">
              {visibleHistory.map((entry, index) => (
                <div key={`${entry.date}-${index}`}><strong>{entry.date}</strong><span>{entry.medium} · {entry.result}</span></div>
              ))}
              {caseError && <p role="alert">{caseError}</p>}
              {visibleHistory.length === 0 && !caseError && <p>{workspace && !detail ? "Cargando historial…" : "Aún no hay eventos registrados para este caso."}</p>}
            </div>
            <button type="button" className="reference-board-outline-action tutor-side-action" onClick={() => setShowAllHistory((current) => !current)}>{showAllHistory ? "Ver menos" : "Ver historial completo"}</button>
          </Section>
          <Section marker="C" title="Herramientas">
            {workspace ? ["pdf", "xlsx"].map(format => <a key={format} className="reference-board-outline-action tutor-side-action" href={`${apiRoot}/export/followups?format=${format}&enrollment_id=${activeId}`}><FileDown size={16} /> Exportar {format === "xlsx" ? "Excel" : "PDF"}</a>) : <>
              <button type="button" className="reference-board-outline-action tutor-side-action" onClick={selectTemplate}><MessageSquareText size={16} /> Usar plantilla de mensaje</button>
              <button type="button" className="reference-board-outline-action tutor-side-action" onClick={() => showForm("Exportar informe", `Descarga la trazabilidad de ${selectedApplicant.name}.`, [{ label: "Formato", name: "format", type: "select", options: ["Excel", "PDF"] }], (values) => exportReport(values.format === "PDF" ? "PDF" : "Excel"))}><FileDown size={16} /> Exportar informe PDF / Excel</button>
            </>}
          </Section>
        </SidePanel>
      </aside>
    </div>
  );
}
