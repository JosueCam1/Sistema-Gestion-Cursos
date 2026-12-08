import { LabelInput } from "../components/ui/LabelInput.jsx";
import { usePortalLanguage } from "../services/portalLanguage.jsx";
import { useEffect, useState } from "react";
import { apiRequest } from "../services/apiClient.js";

const endpoint = "/notifications/email";

export function AcademicEmail({ sections }) {
  const { locale, t } = usePortalLanguage();
  const [mode, setMode] = useState(null);
  const [academicSections, setAcademicSections] = useState([]);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    apiRequest(endpoint + "/settings")
      .then(async ({ mode }) => {
        if (!active) return;
        setMode(mode);
        if (sections == null) {
          const rows = await apiRequest("/academic/sections");
          if (active) setAcademicSections(rows);
        }
      })
      .catch((error) => {
        if (active && error.status !== 404) setError(error.message);
      });
    return () => { active = false; };
  }, [sections]);

  const availableSections = sections ?? academicSections;

  async function act(action) {
    setError("");
    setFeedback("");
    setBusy(true);
    try {
      await action();
    } catch (error) {
      setError(error.message);
    } finally {
      setBusy(false);
    }
  }

  function publish(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = Object.fromEntries(new FormData(form));
    const payload = JSON.stringify(fields);
    if (form.dataset.payload !== payload) {
      form.dataset.payload = payload;
      form.dataset.eventId = crypto.randomUUID();
    }
    act(async () => {
      const result = await apiRequest(endpoint + "/publications", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...fields, section_id: Number(fields.section_id),
          event_id: form.dataset.eventId }),
      });
      form.reset();
      delete form.dataset.payload;
      delete form.dataset.eventId;
      setFeedback(`Correos agregados a la cola: ${result.queued}.`);
    });
  }

  async function processQueue() {
    const { reminders, processed } = await apiRequest(endpoint + "/run", { method: "POST" });
    setFeedback(
      `Recordatorios nuevos: ${reminders}. Simulados: ${processed.simulado ?? 0}. ` +
      `Aceptados por SMTP: ${processed.aceptado_smtp ?? 0}. ` +
      `Sin confirmación: ${processed.sin_confirmacion ?? 0}. Cancelados: ${processed.cancelado ?? 0}.`
    );
  }

  if (!mode && !error) return null;
  return (
    <section className="card" aria-labelledby="academic-email-heading">
      <h3 id="academic-email-heading">{t("Notificaciones por correo")}</h3>
      {mode === "simulation" && <p>{t("Modo de prueba. Los correos se registran como simulados.")}</p>}
      {mode === "smtp" && <p>{t("Correo SMTP configurado. Aceptado por SMTP no significa entregado en la bandeja.")}</p>}
      {error && <p role="alert">{error}</p>}
      {feedback && <p role="status">{feedback}</p>}
      {mode && (
        <fieldset disabled={busy} className="whatsapp-pilot-tools">
          <form className="whatsapp-pilot-tools" onSubmit={publish}>
            <LabelInput className="field">{t("Materia y paralelo")}
              <select name="section_id" required defaultValue="">
                <option value="" disabled>{t("Selecciona un paralelo")}</option>
                {availableSections.map((section) => (
                  <option key={section.id} value={section.id}>
                    {section.subject} · {section.section} · {section.term}
                  </option>
                ))}
              </select>
            </LabelInput>
            <LabelInput className="field">{t("Tipo de aviso")}
              <select name="category">
                <option value="Asignación">{t("Asignación")}</option>
                <option value="Anuncio">{t("Anuncio")}</option>
                <option value="Aviso académico">{t("Aviso académico")}</option>
              </select>
            </LabelInput>
            <LabelInput className="field">{t("Asunto")}<input name="title" maxLength={140} required /></LabelInput>
            <LabelInput className="field">{t("Mensaje")}<textarea name="message" maxLength={2000} required /></LabelInput>
            <button type="submit" className="button button-primary" disabled={!availableSections.length}>
              {t("Encolar correo")}
            </button>
          </form>
          <button type="button" className="button button-light" onClick={() => {
            if (mode === "smtp" && !window.confirm(t("¿Procesar ahora los correos pendientes?"))) return;
            act(processQueue);
          }}>
            {t("Procesar cola de correo")}
          </button>
        </fieldset>
      )}
    </section>
  );
}
