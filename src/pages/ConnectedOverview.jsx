import { useEffect, useState } from "react";
import { MetricCard } from "../components/coordinator/MetricCard.jsx";
import { Section } from "../components/board/BoardPrimitives.jsx";
import { apiRequest } from "../services/apiClient.js";
import { portalApi } from "../services/portalApi.js";

const assessments = new Set(["tarea", "actividad", "cuestionario", "examen", "evaluacion"]);
const format = new Intl.DateTimeFormat("es-EC", {
  dateStyle: "medium", timeStyle: "short", timeZone: "America/Guayaquil",
});

export function ConnectedOverview({ role, onNavigate, onSessionExpired }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const read = (path) => apiRequest("/academic" + path, { signal });
    async function load() {
      try {
        const [sections, notices, users, catalog] = await Promise.all([
          read("/sections"), read("/inbox"),
          role === "administrador" ? read("/users") : [],
          role === "administrador" ? portalApi.programs(0, 1, signal) : null,
        ]);
        const courseItems = role === "administrador" ? [] : await Promise.all(
          sections.map((section) => read(`/sections/${section.id}/items`)),
        );
        if (!signal.aborted) setData({ sections, notices, users, catalog, items: courseItems.flat() });
      } catch (failure) {
        if (signal.aborted) return;
        if (failure.status === 401) onSessionExpired();
        else setError(failure.message || "No se pudo cargar el resumen.");
      }
    }
    load();
    return () => controller.abort();
  }, [role, onSessionExpired]);

  if (error) return <Section marker="01" title="Resumen"><p role="alert">{error}</p></Section>;
  if (!data) return <Section marker="01" title="Resumen"><p role="status">Cargando tus datos…</p></Section>;
  const { sections, notices, users, catalog, items } = data;
  const now = Date.now() / 1000;
  const next = items.filter((item) => item.starts_at && item.starts_at >= now)
    .sort((a, b) => a.starts_at - b.starts_at).slice(0, 4);
  const tasks = items.filter((item) => assessments.has(item.kind));
  const stats = role === "administrador" ? [
    ["Programas", catalog?.total ?? "–", "programas"],
    ["Paralelos", sections.length, "cursos"],
    ["Cuentas activas", users.filter((user) => user.active).length, "cuentas"],
    ["Avisos", notices.length, "avisos"],
  ] : role === "profesor" ? [
    ["Paralelos asignados", sections.length, "cursos"],
    ["Actividades publicadas", items.filter((item) => item.published).length, "cursos"],
    ["Evaluaciones", tasks.length, "tareas"],
    ["Avisos", notices.length, "avisos"],
  ] : [
    ["Mis paralelos", sections.length, "cursos"],
    ["Clases", items.filter((item) => item.kind === "clase").length, "calendario"],
    ["Actividades disponibles", tasks.length, "tareas"],
    ["Avisos recibidos", notices.length, "avisos"],
  ];
  return <>
    <Section marker="01" title="Resumen general" hint="Datos del portal">
      <div className="reference-stats connected-stats">
        {stats.map(([label, value, route]) => <MetricCard key={label} label={label} value={value}
          tone="neutral" onClick={() => onNavigate(route)} />)}
      </div>
    </Section>
    {role !== "administrador" && <Section marker="02" title={role === "profesor" ? "Próximas actividades" : "Próximas fechas"}>
      {next.length ? <ul className="connected-overview-list">
        {next.map((item) => <li key={item.id}><strong>{item.title}</strong>
          <span>{format.format(new Date(item.starts_at * 1000))}</span></li>)}
      </ul> : <p>No tienes actividades próximas.</p>}
      <button type="button" className="button button-light" onClick={() => onNavigate("calendario")}>
        {role === "profesor" ? "Ver agenda" : "Ver plazos"}</button>
    </Section>}
  </>;
}
