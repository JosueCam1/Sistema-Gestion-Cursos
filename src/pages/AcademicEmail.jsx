import { usePortalLanguage } from "../services/portalLanguage.jsx";
import { useEffect, useState } from "react";
import { apiRequest } from "../services/apiClient.js";

const endpoint = "/notifications/email";

export function AcademicEmail({ sections, onProcessed }) {
  const { locale, t } = usePortalLanguage();
  const [mode, setMode] = useState(null);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    apiRequest(endpoint + "/settings")
      .then(({ mode }) => { if (active) setMode(mode); })
      .catch((error) => {
        if (active && error.status !== 404) setError(error.message);
      });
    return () => { active = false; };
  }, []);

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
    const { email, whatsapp } = await apiRequest(endpoint + "/run-all", { method: "POST" });
    const { reminders, processed } = email;
    if (whatsapp) await onProcessed();
    const whatsappSummary = whatsapp?.expired
      ? " WhatsApp: ventana de prueba vencida."
      : whatsapp ? ` WhatsApp procesados: ${whatsapp.sent}.` : "";
    setFeedback(
      `Recordatorios nuevos: ${reminders}. Simulados: ${processed.simulado ?? 0}. ` +
      `Aceptados por SMTP: ${processed.aceptado_smtp ?? 0}. ` +
      `Sin confirmación: ${processed.sin_confirmacion ?? 0}. Cancelados: ${processed.cancelado ?? 0}.${whatsappSummary}`
    );
  }

  if (!mode && !error) return null;
  return (
    <section className="card" aria-labelledby="academic-email-heading">
      <h3 id="academic-email-heading">{t("Notificaciones por correo")}</h3>
      {mode === "simulation" && <p>{t("Modo de prueba. Los correos se registran como simulados.")}</p>}
      {error && <p role="alert">{error}</p>}
      {feedback && <p role="status">{feedback}</p>}
      {mode && (
        <fieldset disabled={busy} className="whatsapp-pilot-tools">
          <form className="whatsapp-pilot-tools" onSubmit={publish}>
            <label className="field">{t("Materia y paralelo")}
              <select name="section_id" required defaultValue="">
                <option value="" disabled>{t("Selecciona un paralelo")}</option>
                {sections.map((section) => (
                  <option key={section.id} value={section.id}>
                    {section.subject} · {section.section} · {section.term}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">{t("Tipo de aviso")}
              <select name="category">
                <option value="Asignación">{t("Asignación")}</option>
                <option value="Anuncio">{t("Anuncio")}</option>
                <option value="Aviso académico">{t("Aviso académico")}</option>
              </select>
            </label>
            <label className="field">{t("Asunto")}<input name="title" maxLength={140} required /></label>
            <label className="field">{t("Mensaje")}<textarea name="message" maxLength={2000} required /></label>
            <button type="submit" className="button button-primary" disabled={!sections.length}>
              {t("Encolar correo")}
            </button>
          </form>
          <button type="button" className="button button-light" onClick={() => act(processQueue)}>
            {t("Procesar recordatorios de ambos canales")}
          </button>
        </fieldset>
      )}
    </section>
  );
}
