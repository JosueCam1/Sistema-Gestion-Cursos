import { LabelInput } from "./LabelInput.jsx";
import { useRef, useState } from "react";
import { MessageCircle, Send } from "lucide-react";
import { usePortalLanguage } from "../../services/portalLanguage.jsx";
import { whatsappPilotRequest as request } from "../../services/whatsappPilotApi.js";

const examples = ["¿Qué tareas vencen mañana?", "Explícame la planificación de proyectos"];

export function NoraConversation({ itemId, onSessionExpired, onNavigate }) {
  const { t } = usePortalLanguage();
  const [question, setQuestion] = useState("");
  const [turns, setTurns] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [context, setContext] = useState(itemId || null);
  const input = useRef(null);
  const nextId = useRef(0);
  const lastTopic = useRef(null);
  const lastQuestion = useRef(null);

  async function ask(value) {
    const text = value.trim();
    if (!text || busy) return;
    const id = ++nextId.current;
    setBusy(true);
    setError("");
    setQuestion("");
    try {
      const result = await request("/me/question", "POST", {
        question: text, item_id: context, context_item_id: lastTopic.current, previous_question: lastQuestion.current,
      });
      if (["ai", "excerpts"].includes(result.mode) && result.sources?.[0]) lastTopic.current = result.sources[0].id;

      lastQuestion.current = text;
      setTurns((history) => [...history.slice(-11), { id, text, ...result }]);
    } catch (failure) {
      setQuestion(text);
      if (failure.status === 401) onSessionExpired();
      else setError(failure.message || "No se pudo consultar a Nora.");
    } finally {
      setBusy(false);
      requestAnimationFrame(() => input.current?.focus());
    }
  }

  return <section className="card nora-conversation" aria-labelledby="nora-conversation-heading">
    <h3 id="nora-conversation-heading"><MessageCircle size={19} aria-hidden="true" /> {t("Pregúntale a Nora")}</h3>
    <p>{t("Pregunta por tus tareas, clases, notas, docentes, avisos o material. Nora puede consultar tu aula sin cambiar tus datos.")}</p>
    {context && <div className="nora-context">
      {t("Estás consultando sobre el tema o tarea que abriste.")}
      <button type="button" className="button button-light" onClick={() => { setContext(null); lastTopic.current = null; lastQuestion.current = null; }}>{t("Buscar en todos mis cursos")}</button>
    </div>}
    {!turns.length && !context && <div className="whatsapp-pilot-actions">
      {examples.map(example => <button key={example} type="button" className="button button-light"
        disabled={busy} onClick={() => ask(example)}>{t(example)}</button>)}
    </div>}
    {turns.length > 0 && <ol className="nora-turns" role="log" aria-label={t("Respuestas de Nora")} aria-live="polite">
      {turns.map(turn => <li key={turn.id}>
        <p className="nora-question">{turn.text}</p>
        <div className="nora-answer">
          <small>{t(turn.mode === "ai" ? "Nora · IA local" : turn.mode === "records" ? (turn.lookup === "model" ? "Nora · IA + datos del portal" : "Nora · Datos del portal") : turn.mode === "excerpts" ? "Extractos · IA no disponible" : "Nora")}</small>
          <p>{turn.reply}</p>
          {onNavigate && ["tareas", "calendario", "cursos", "avisos"].includes(turn.action?.page) &&
            <button type="button" className="button button-light"
              onClick={() => onNavigate(turn.action.page)}>{t("Abrir")} {t(turn.action.label)}</button>}
          {turn.sources?.length > 0 && <ul aria-label={t("Fuentes del curso")}>{turn.sources.map(source =>
            <li key={source.id}>{source.title} · {source.course}</li>)}</ul>}
        </div>
      </li>)}
    </ol>}
    {error && <p role="alert">{error}</p>}
    {busy && <p role="status">{t("Nora está consultando tus cursos…")}</p>}
    <form onSubmit={event => { event.preventDefault(); ask(question); }}>
      <LabelInput className="field" htmlFor="nora-question">{t("Tu pregunta")}
      <textarea id="nora-question" ref={input} maxLength={750} rows={2} value={question}
        placeholder={t("Escribe tu propia pregunta…")} required onChange={event => setQuestion(event.target.value)} disabled={busy} /></LabelInput>
      <button type="submit" className="button button-primary" disabled={busy || !question.trim()}>
        <Send size={15} aria-hidden="true" /> {t("Preguntar")}
      </button>
    </form>
  </section>;
}
