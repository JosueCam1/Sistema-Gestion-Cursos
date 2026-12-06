import { usePortalLanguage } from "../services/portalLanguage.jsx";
import { AcademicEmail } from "./AcademicEmail.jsx";
import { useEffect, useState } from "react";
import { whatsappPilotRequest as request } from "../services/whatsappPilotApi.js";

const statusLabels = {
  pendiente: "Pendiente",
  procesando: "Procesando",
  aceptado: "Aceptado por Meta",
  enviado: "Enviado",
  entregado: "Entregado",
  leido: "Leído",
  fallido: "Fallido",
  incierto: "Sin confirmación",
  enviado_simulado: "Enviado (simulado)",
  entregado_simulado: "Entregado (simulado)",
  fallido_simulado: "Fallido (simulado)",
  cancelado: "Cancelado",
};

function Notices({ notices, onDelivery }) {
  const { locale, t } = usePortalLanguage();
  return (
    <section className="card" aria-label={t("Avisos")}>
      <h3>{t("Avisos")}</h3>
      {notices.length === 0 ? <p>{t("Sin avisos.")}</p> : (
        <ul className="connected-program-list">
          {notices.map((notice) => (
            <li key={notice.id}>
              <span>{notice.body}</span>
              <strong>{t(statusLabels[notice.status])}</strong>
              {onDelivery && notice.status === "enviado_simulado" && (
                <div className="whatsapp-pilot-actions">
                  <button type="button" className="button button-light" onClick={() => onDelivery(notice.id, "entregado_simulado")}>{t("Simular entrega")}</button>
                  <button type="button" className="button button-light" onClick={() => onDelivery(notice.id, "fallido_simulado")}>{t("Simular fallo")}</button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function WhatsAppPilot({ staff }) {
  const { locale, t } = usePortalLanguage();
  const [mode, setMode] = useState(null);
  const [sections, setSections] = useState([]);
  const [notices, setNotices] = useState([]);
  const [consent, setConsent] = useState(null);
  const [reply, setReply] = useState("");
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let current = true;
    Promise.all([
      request("/mode"),
      request(staff ? "/sections" : "/me/groups"),
      request(staff ? "/notices" : "/me/notices"),
      staff ? null : request("/me/consent").catch((error) => {
        if (error.status !== 404) throw error;
        return null;
      }),
    ]).then(([configuration, groupRows, noticeRows, preference]) => {
      if (!current) return;
      setMode(configuration);
      setSections(groupRows);
      setNotices(noticeRows);
      setConsent(preference?.enabled ?? null);
    }).catch((error) => { if (current) setError(error.message); });
    return () => { current = false; };
  }, [staff]);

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

  async function refreshNotices() {
    setNotices(await request(staff ? "/notices" : "/me/notices"));
  }

  function saveInvite(event, id) {
    event.preventDefault();
    const url = new FormData(event.currentTarget).get("url").trim();
    act(async () => {
      const result = await request(`/sections/${id}/invite`, "PUT", { url });
      setSections((rows) => rows.map((row) => row.id === id ? { ...row, ...result } : row));
      setFeedback("Invitación guardada.");
    });
  }

  return (
    <section className="whatsapp-pilot" aria-labelledby="whatsapp-pilot-heading">
      <h2 id="whatsapp-pilot-heading">{t("WhatsApp · piloto local")}</h2>
      {mode?.mode === "simulation" && <p>{t("Los mensajes y estados de entrega se simulan en esta base de pruebas.")}</p>}
      {mode?.mode === "cloud" && <p>Ventana de Cloud API hasta {new Date(mode.expires_at).toLocaleString(locale === "en" ? "en-US" : "es-EC")}. El chat de esta pantalla es una vista de prueba.</p>}
      {error && <p role="alert">{error}</p>}
      {feedback && <p role="status">{t(feedback)}</p>}
      <fieldset className="whatsapp-pilot-tools" disabled={busy || !mode}>
        {staff ? (
          <button type="button" className="button button-primary" onClick={() => act(async () => {
            const { queued, sent, mode: transport } = await request("/reminders/run", "POST");
            await refreshNotices();
            setFeedback(`Avisos nuevos: ${queued}. ${transport === "cloud" ? "Aceptados por Meta" : "Envíos simulados"}: ${sent}.`);
          })}>{t("Ejecutar recordatorios")}</button>
        ) : (
          <>
            {consent !== null && (
              <label>
                <input type="checkbox" checked={consent} onChange={(event) => {
                  const enabled = event.target.checked;
                  setConsent(enabled);
                  act(async () => {
                    try {
                      await request("/me/consent", "PUT", { enabled });
                      setFeedback("Preferencia guardada.");
                    } catch (error) {
                      setConsent(!enabled);
                      throw error;
                    }
                  });
                }} /> {t("Recibir avisos por WhatsApp")}
              </label>
            )}
            {consent === null ? <p>{t("Tu cuenta aún no tiene un número de prueba vinculado.")}</p> : (
              <section aria-label={t("Asistente académico")}>
                <h3>{t("Asistente académico")}</h3>
                <div className="whatsapp-pilot-actions">
                  {Object.entries({ pendientes: "Pendientes", plazos: "Plazos", tutor: "Tutor", ayuda: "Ayuda" }).map(([option, label]) => (
                    <button key={option} type="button" className="button button-light" onClick={() => act(async () => {
                      setReply((await request("/me/assistant", "POST", { option })).reply);
                    })}>{t(label)}</button>
                  ))}
                </div>
                {reply && <p className="whatsapp-pilot-reply" role="status">{reply}</p>}
              </section>
            )}
          </>
        )}
        <section className="card" aria-label={t("Grupos por materia")}>
          <h3>{t("Grupos por materia")}</h3>
          {sections.length === 0 ? <p>{t("Sin materias asignadas.")}</p> : (
            <ul className="connected-program-list">
              {sections.map((section) => (
                <li key={section.id ?? JSON.stringify([section.subject, section.section, section.term])}>
                  <strong>{section.subject} · Paralelo {section.section} · {section.term}</strong>
                  {staff ? (
                    <form className="whatsapp-pilot-actions" onSubmit={(event) => saveInvite(event, section.id)}>
                      <label className="field">
                        <span>{t("Enlace de invitación")}</span>
                        <input name="url" type="url" defaultValue={section.invite_url ?? ""} maxLength={255} required />
                      </label>
                      <button className="button button-light" type="submit">{t("Guardar enlace")}</button>
                    </form>
                  ) : section.invite_url ? (
                    <a href={section.invite_url} target="_blank" rel="noreferrer">{t("Abrir invitación en WhatsApp")}</a>
                  ) : <span>{t("Invitación pendiente.")}</span>}
                </li>
              ))}
            </ul>
          )}
        </section>
        <button type="button" className="button button-light" onClick={() => act(refreshNotices)}>{t("Actualizar avisos")}</button>
        <Notices notices={notices} onDelivery={staff && mode?.mode === "simulation" ? (id, status) => act(async () => {
          await request(`/notices/${id}/delivery`, "PATCH", { status });
          await refreshNotices();
        }) : null} />
      </fieldset>
      {staff && <AcademicEmail sections={sections} onProcessed={refreshNotices} />}
    </section>
  );
}
