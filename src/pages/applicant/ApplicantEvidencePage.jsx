import { useMemo, useRef, useState } from "react";
import { UploadCloud } from "lucide-react";
import { DataTable, Screen, Section, SidePanel, Status } from "../../components/board/BoardPrimitives.jsx";
import { apiBaseUrl } from "../../services/apiClient.js";

export function ApplicantEvidencePage({ reviewState, fileName, onFile, onSubmitEvidence, notify, portalEvidence, portalEvidenceOptions, onUploadEvidence }) {
  const [activity, setActivity] = useState("Certificado de matemática");
  const [kind, setKind] = useState("Certificado PDF");
  const [comment, setComment] = useState("");
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const fileInput = useRef(null);
  const connected = Boolean(onUploadEvidence);
  const options = portalEvidenceOptions ?? [];
  const target = options.find(item => String(item.id) === activity);
  const items = useMemo(() => portalEvidence ? portalEvidence.map(row => ({
    id: row.ID_EVIDENCIA, activity: row.ID_ACTIVIDAD, title: row.TITULO || row.NOMBRE_ARCHIVO,
    date: String(row.FECHA_CARGA).slice(0, 10), name: row.NOMBRE_ARCHIVO, hasFile: row.HAS_FILE,
    status: {APROBADA: "Aprobada", PENDIENTE: "En revisión", RECHAZADA: "Rechazada"}[row.ESTADO_REVISION],
    feedback: row.OBSERVACIONES, reviewer: row.NOMBRE_REVISOR, reviewed: row.REVISADO_EN,
  })) : reviewState, [portalEvidence, reviewState]);
  const approved = items.filter(item => item.status === "Aprobada").length;
  const inReview = items.filter(item => item.status === "En revisión").length;
  const rejected = items.filter(item => item.status === "Rechazada" || item.status === "Requiere ajustes").length;
  const rejectedEvidence = items.find(item => item.status === "Rechazada" || item.status === "Requiere ajustes");
  const retry = connected ? options.find(item => item.id === rejectedEvidence?.activity) : rejectedEvidence;
  const pick = (chosen) => {
    if (!chosen) return;
    const limit = connected ? 8 : 10;
    if (chosen.size > limit * 1024 * 1024 || (connected && !/\.pdf$/i.test(chosen.name))) {
      notify(`Selecciona ${connected ? "un PDF" : "un archivo"} de hasta ${limit} MB.`);
      if (fileInput.current) fileInput.current.value = "";
      return;
    }
    setFile(chosen);
    if (!connected) onFile(chosen.name);
  };
  const submit = async () => {
    if (connected) {
      if (!file || !target || busy) return;
      setBusy(true);
      try {
        await onUploadEvidence(target, file);
        setFile(null);
        if (fileInput.current) fileInput.current.value = "";
        notify("Evidencia enviada a revisión.");
      } catch (error) { notify(error.message); }
      finally { setBusy(false); }
      return;
    }
    if (!fileName) return notify("Selecciona un archivo antes de enviarlo.");
    onSubmitEvidence?.(activity, fileName, comment);
    onFile("");
    setComment("");
  };
  const tableRows = items.map((item) => [
    item.title,
    item.date,
    <Status key={`${item.title}-status`} tone={item.status === "Aprobada" ? "success" : item.status === "En revisión" ? "warning" : item.status === "Rechazada" || item.status === "Requiere ajustes" ? "high" : "neutral"}>{item.status}</Status>,
    item.feedback || "Sin observaciones",
    ...(connected ? [item.reviewer ? `${item.reviewer} · ${String(item.reviewed ?? "").slice(0, 10)}` : "Pendiente",
      item.hasFile ? <a key={item.id} href={`${apiBaseUrl.replace(/\/$/, "")}/admissions/files/evidence/${item.id}`}>{item.name}</a> : item.name] : []),
  ]);

  return (
    <Screen className="reference-applicant-evidence" title="Evidencias" subtitle="Sube certificados y proyectos" aside={
      <SidePanel title="Resumen" subtitle="Tus entregas">
        <Section marker="A" title="Estado">
          <div className="applicant-evidence-stats">
            <div className="success"><strong>{approved}</strong><span>Aprobadas</span></div>
            <div className="warning"><strong>{inReview}</strong><span>En revisión</span></div>
            <div className="high"><strong>{rejected}</strong><span>Rechazadas</span></div>
          </div>
        </Section>
        <Section marker="B" title="Observación del tutor">
          <p className="applicant-tutor-feedback">{rejectedEvidence?.feedback ?? "No tienes evidencias con observaciones pendientes."}</p>
          <button type="button" className="reference-board-primary-action" disabled={!retry || busy} onClick={() => { setActivity(connected ? String(retry.id) : retry.title); fileInput.current?.click(); }}>Volver a cargar</button>
        </Section>
      </SidePanel>
    }>
      <Section marker="1" title="Cargar evidencia" hint="PDF o proyecto">
        <label className="reference-board-field applicant-evidence-activity">Actividad<select value={connected ? target?.id ?? "" : activity} onChange={event => setActivity(event.target.value)}>
          {connected ? <><option value="">{options.length ? "Selecciona una actividad" : "No hay actividades abiertas para entrega"}</option>
            {options.map(item => <option key={item.id} value={item.id}>{item.title} · {item.course}</option>)}</> :
            [...new Set(reviewState.map(item => item.title)), "Proyecto 2: propuesta", "Entrega final"].map(item => <option key={item}>{item}</option>)}
        </select></label>
        {connected ? target && <p>{target.kind === "PROYECTO" ? "Proyecto en PDF" : "Certificado PDF"}</p> :
          <div className="applicant-evidence-type">{["Certificado PDF", "Proyecto"].map((value) => <button type="button" key={value} className={kind === value ? "active" : ""} onClick={() => setKind(value)} aria-pressed={kind === value}>{value}</button>)}</div>}
        <label className="applicant-evidence-drop" onDragOver={event => event.preventDefault()} onDrop={event => { event.preventDefault(); pick(event.dataTransfer.files?.[0]); }}>
          <input ref={fileInput} type="file" accept={connected || kind === "Certificado PDF" ? ".pdf,application/pdf" : ".pdf,.doc,.docx,.zip,.ppt,.pptx"} onChange={event => pick(event.target.files?.[0])} />
          <UploadCloud size={22} /><span>{(connected ? file?.name : fileName) || (connected ? "Arrastra tu PDF aquí (máx. 8 MB)" : "Arrastra tu PDF o proyecto aquí (máx. 10 MB)")}</span>
        </label>
        {!connected && <label className="reference-board-field applicant-evidence-comment">Comentario para tu tutora<textarea rows="2" value={comment} onChange={(event) => setComment(event.target.value)} placeholder="Contexto o nota de la entrega (opcional)" /></label>}
        <button type="button" className="reference-board-primary-action applicant-evidence-submit" disabled={connected ? busy || !target || !file : !fileName} onClick={submit}><UploadCloud size={16} /> Enviar a revisión</button>
      </Section>
      <Section marker="2" title="Mis evidencias" hint="Fecha y estado">
        <DataTable caption="Historial de evidencias" headings={["Evidencia", "Fecha de carga", "Estado", "Observación", ...(connected ? ["Revisión", "Archivo"] : [])]} rows={tableRows} />
      </Section>
    </Screen>
  );
}
