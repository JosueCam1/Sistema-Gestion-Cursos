import { LabelInput } from "../components/ui/LabelInput.jsx";
import { usePortalLanguage } from "../services/portalLanguage.jsx";
import { NoraConversation } from "../components/ui/NoraConversation.jsx";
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

export function WhatsAppPilot({ staff, contextItemId, onSessionExpired, nativeAdmission, onNavigate }) {
  const { locale, t } = usePortalLanguage();
  const [mode, setMode] = useState(null);
  const [sections, setSections] = useState([]);
  const [notices, setNotices] = useState([]);
  const [account, setAccount] = useState(null);
  const [link, setLink] = useState(null);
  const [disabled, setDisabled] = useState(false);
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
      staff ? null : request("/me/link"),
    ]).then(([configuration, groupRows, noticeRows, preference]) => {
      if (!current) return;
      setMode(configuration);
      setSections(groupRows);
      setNotices(noticeRows);
      setAccount(preference);
    }).catch((failure) => {
      if (!current) return;
      if (failure.status === 401) onSessionExpired();
      else if (failure.status === 404) setDisabled(true);
      else setError(failure.message);
    });
    return () => { current = false; };
  }, [staff, onSessionExpired]);

  useEffect(() => {
    if (!link) return;
    const timer = setTimeout(() => setLink(null), Math.max(0, link.expires_at * 1000 - Date.now()));
    return () => clearTimeout(timer);
  }, [link]);

  useEffect(() => {
    if (staff || !contextItemId) return;
    let current = true;
    request("/me/assistant", "POST", { option: "detalle", item_id: contextItemId })
      .then(({ reply }) => { if (current) setReply(reply); })
      .catch((failure) => {
        if (!current) return;
        if (failure.status === 401) onSessionExpired();
        else if (failure.status !== 404) setError(failure.message);
      });
    return () => { current = false; };
  }, [staff, contextItemId, onSessionExpired]);

  async function act(action) {
    setError("");
    setFeedback("");
    setBusy(true);
    try {
      await action();
    } catch (error) {
      if (error.status === 401) onSessionExpired();
      else setError(error.message);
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

  async function refreshLink() {
    const state = await request("/me/link");
    setAccount(state);
    // Check the newly verified number, not a previously linked account.
    if (link && state.linked && state.last_link_id === link.request_id) {
      setLink(null);
      setFeedback("Número vinculado.");
    }
  }

  function bind(event) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const payload = account?.source_phone_required ? {} : { number: String(fields.get("number") ?? "").trim() };
    act(async () => {
      const result = await request("/me/link", "POST", payload);
      setLink(result);
    });
  }

  if (disabled) return <section className="whatsapp-pilot">
    <section className="card"><h3>{t("Asistente académico")}</h3>
      <p>{t("WhatsApp no está habilitado en este entorno.")}</p>
    </section>
    {staff && <AcademicEmail />}
  </section>;

  return (
    <section className="whatsapp-pilot" aria-labelledby="whatsapp-pilot-heading">
      <h2 id="whatsapp-pilot-heading">{t("NORA · Asistente académico")}</h2>
      {mode?.mode === "simulation" && <p>{t("Los mensajes y estados de entrega se simulan en esta base de pruebas.")}</p>}
      {mode?.mode === "cloud" && <p>{t("WhatsApp Business está configurado. Vincula tu número para usar Nora desde WhatsApp.")}
        {mode.expires_at && <> {t("Fin de la prueba:")} {new Date(mode.expires_at).toLocaleString(locale === "en" ? "en-US" : "es-EC")}.</>}
      </p>}
      {staff && mode?.reminders_available === false &&
        <p>{t("Los recordatorios necesitan una plantilla aprobada en Meta.")}</p>}
      {error && <p role="alert">{error}</p>}
      {feedback && <p role="status">{t(feedback)}</p>}
      {!staff && <NoraConversation key={contextItemId ?? "nora-chat"} itemId={contextItemId} onSessionExpired={onSessionExpired} onNavigate={onNavigate} />}
      <fieldset className="whatsapp-pilot-tools" disabled={busy || !mode}>
        {staff ? (
          <button type="button" className="button button-primary" disabled={mode?.reminders_available === false} onClick={() => {
            if (mode.mode === "cloud" && !window.confirm(t("¿Procesar los recordatorios de WhatsApp para los números verificados que aceptaron recibirlos?"))) return;
            act(async () => {
              const { queued, sent, mode: transport } = await request("/reminders/run", "POST");
              await refreshNotices();
              setFeedback(`Avisos nuevos: ${queued}. ${transport === "cloud" ? "Aceptados por Meta" : "Envíos simulados"}: ${sent}.`);
            });
          }}>{t("Ejecutar recordatorios")}</button>
        ) : (
          <>
            <section className="card" aria-label={t("Número de WhatsApp")}>
              <h3>{t("Número de WhatsApp")}</h3>
              {account?.linked
                ? <p>{t("Número vinculado terminado en")} <strong>{account.last_digits}</strong>.</p>
                : <p>{t("No tienes un número vinculado.")}</p>}
              {account?.source_phone_required && (account.registered_last_digits
                ? <p>{t("Número registrado en la plataforma terminado en")} <strong>{account.registered_last_digits}</strong>.</p>
                : <p>{t("No encontramos un número de WhatsApp válido en tu registro. Pide a administración que lo actualice.")}</p>)}
              {mode?.link_available && account && (!account.source_phone_required || account.registered_last_digits) &&
                <form className="academic-form" onSubmit={bind}>
                {!account.source_phone_required && <LabelInput className="field"><span>{t("Tu número con código de país")}</span>
                  <input name="number" type="tel" autoComplete="tel" placeholder="+593991234567"
                    pattern="\+[1-9][0-9]{7,14}" maxLength={16} required />
                </LabelInput>}
                <button type="submit" className="button button-primary">{t(account.linked && !account.source_phone_required ? "Vincular otro número" : "Vincular WhatsApp")}</button>
              </form>}
              {link && <div className="whatsapp-pilot-actions">
                <p>{t("Abre WhatsApp desde tu número y envía el mensaje preparado. El enlace vence en 10 minutos.")}</p>
                <a className="button button-primary" href={link.url} target="_blank" rel="noreferrer">{t("Abrir WhatsApp")}</a>
                <button type="button" className="button button-light" onClick={() => act(refreshLink)}>{t("Comprobar vínculo")}</button>
              </div>}
              {!mode?.link_available && <p>{t("La vinculación de números reales no está disponible en este entorno.")}</p>}
              {account?.linked && <>
                <label>
                  <input type="checkbox" checked={account.enabled} onChange={(event) => {
                    const enabled = event.target.checked;
                    act(async () => {
                      const result = await request("/me/consent", "PUT", { enabled });
                      setAccount((previous) => ({ ...previous, enabled: result.enabled }));
                      setFeedback("Preferencia guardada.");
                    });
                  }} /> {t("Recibir avisos por WhatsApp")}
                </label>
                <div><button type="button" className="button button-light" onClick={() => {
                  if (!window.confirm(t("¿Desvincular el número y detener sus avisos?"))) return;
                  act(async () => {
                    await request("/me/link", "DELETE");
                    setLink(null);
                    setAccount(await request("/me/link"));
                    setFeedback("Número desvinculado.");
                  });
                }}>{t("Desvincular WhatsApp")}</button></div>
              </>}
            </section>
            <details className="card">
              <summary>{t("Consultas rápidas del portal (sin IA)")}</summary>
              <p>{t("Consulta aquí tus datos del portal, incluso sin vincular WhatsApp.")}</p>
              <div className="whatsapp-pilot-actions">
                {Object.entries({ pendientes: "Pendientes", plazos: "Plazos", tutor: "Tutor", avisos: "Avisos", ayuda: "Ayuda", ...(nativeAdmission && { estado: "Estado de inscripción" }) }).map(([option, label]) => (
                  <button key={option} type="button" className="button button-light" onClick={() => act(async () => {
                    setReply((await request("/me/assistant", "POST", { option })).reply);
                  })}>{t(label)}</button>
                ))}
              </div>
              {reply && <p className="whatsapp-pilot-reply" role="status">{reply}</p>}
            </details>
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
                    <form className="whatsapp-pilot-actions wa-invite-fields" onSubmit={(event) => saveInvite(event, section.id)}>
                      <LabelInput className="field">
                        <span>{t("Enlace de invitación")}</span>
                        <input name="url" type="url" defaultValue={section.invite_url ?? ""} maxLength={255} required />
                      </LabelInput>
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
      {staff && <AcademicEmail sections={sections} />}
    </section>
  );
}
