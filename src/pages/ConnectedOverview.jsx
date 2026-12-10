import { PortalLoading } from "../components/ui/PortalLoading.jsx";
import { usePortalLanguage } from "../services/portalLanguage.jsx";
import { useEffect, useState } from "react";
import { BookOpen, CalendarDays, ClipboardList, GraduationCap, Send, Users } from "lucide-react";
import { MetricCard } from "../components/coordinator/MetricCard.jsx";
import { Section } from "../components/board/BoardPrimitives.jsx";
import { apiRequest } from "../services/apiClient.js";

const formatter = (locale) => new Intl.DateTimeFormat(locale === "en" ? "en-US" : "es-EC", {
  dateStyle: "medium", timeStyle: "short", timeZone: "America/Guayaquil",
});

const quickLinks = {
  administrador: [
    ["Programas", "Gestiona la oferta académica.", "programas", GraduationCap],
    ["Usuarios", "Administra cuentas y accesos.", "cuentas", Users],
    ["Estudiantes", "Asigna cuentas a sus paralelos.", "personas", BookOpen],
  ],
  profesor: [
    ["Mis cursos", "Organiza temas y materiales.", "cursos", BookOpen],
    ["Agenda", "Revisa tus próximas clases.", "calendario", CalendarDays],
    ["Enviar avisos", "Comunícate con tus paralelos.", "envio", Send],
  ],

};

export function ConnectedOverview({ role, onNavigate, onSessionExpired, showSourceProgress = true }) {
  const { locale, t } = usePortalLanguage();
  const [data, setData] = useState(null);
  const [sourceEnrollments, setSourceEnrollments] = useState([]);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    apiRequest("/academic/overview", { signal })
      .then((result) => { if (!signal.aborted) setData(result); })
      .catch((failure) => {
        if (signal.aborted) return;
        if (failure.status === 401) onSessionExpired();
        else setError(failure.message || "No se pudo cargar el resumen.");
      });
    if (role === "estudiante" && showSourceProgress) apiRequest("/academic/mil22/me", { signal })
      .then((rows) => { if (!signal.aborted) setSourceEnrollments(rows); })
      .catch(() => { if (!signal.aborted) setSourceEnrollments([]); });
    return () => controller.abort();
  }, [role, refresh, onSessionExpired, showSourceProgress]);

  if (error) return <Section marker="01" title={t("Resumen")}>
    <p role="alert">{t(error)}</p>
    <button type="button" className="button button-light" onClick={() => {
      setError(""); setRefresh((previous) => previous + 1);
    }}>{t("Reintentar")}</button>
  </Section>;
  if (!data) return <Section marker="01" title={t("Resumen")}><PortalLoading metrics /></Section>;
  const { metrics, upcoming, pending = [] } = data;
  if (role === "estudiante") return <>
    <Section marker="01" title={t("Pendientes por entregar")}>
      <div className="connected-board-pad student-priority">
        {pending.length ? <ul className="student-task-list">{pending.map(item => <li key={item.id}>
          <button type="button" onClick={() => onNavigate("cursos", item)}>
            <ClipboardList size={18} aria-hidden="true" />
            <span><strong>{item.title}</strong><small>{item.subject} · {item.section}</small></span>
            <small data-overdue={item.starts_at != null && item.starts_at * 1000 < Date.now()}>
              {item.starts_at == null ? t("Sin fecha") : formatter(locale).format(new Date(item.starts_at * 1000))}
            </small>
          </button>
        </li>)}</ul> : <p>{t("No tienes entregas pendientes.")}</p>}
        <button type="button" className="button button-light" onClick={() => onNavigate("tareas")}>{t("Ver todas las asignaciones")}</button>
      </div>
    </Section>
    <Section marker="02" title={t("Próximas fechas")}>
      <div className="connected-board-pad student-priority">
        {upcoming.length ? <ul className="student-task-list">{upcoming.map(item => <li key={item.id}>
          <button type="button" onClick={() => onNavigate("cursos", item)}>
            <CalendarDays size={18} aria-hidden="true" />
            <span><strong>{item.title}</strong><small>{item.subject} · {item.section}</small></span>
            <small>{formatter(locale).format(new Date(item.starts_at * 1000))}</small>
          </button>
        </li>)}</ul> : <p>{t("No tienes actividades próximas.")}</p>}
        <button type="button" className="button button-light" onClick={() => onNavigate("calendario")}>{t("Ver calendario")}</button>
      </div>
    </Section>
    {showSourceProgress && sourceEnrollments.length > 0 && <Section marker="03" title={t("Mi avance en admisiones")}>
      <ul className="connected-overview-list">
        {sourceEnrollments.map((row, index) => <li key={index}>
          <div><strong>{row.course}</strong><small>{row.program} · {row.call}</small></div>
          <span>{t("Avance")}: {row.progress}% · {row.grade}/100 · {row.status}</span>
        </li>)}
      </ul>
    </Section>}
  </>;
  const stats = role === "administrador" ? [
    ["Programas", metrics.programs, "programas"],
    ["Paralelos", metrics.sections, "cursos"],
    ["Cuentas activas", metrics.accounts, "cuentas"],
    ["Avisos", metrics.notices, "avisos"],
  ] : [
    ["Paralelos asignados", metrics.sections, "cursos"],
    ["Actividades publicadas", metrics.published, "cursos"],
    ["Evaluaciones", metrics.assessments, "tareas"],
    ["Avisos", metrics.notices, "avisos"],

  ];
  return <>
    <Section marker="01" title={t("Resumen general")} hint={t("Datos del portal")}>
      <div className="reference-stats connected-stats">
        {stats.map(([label, value, route]) => <MetricCard key={label} label={t(label)} value={value}
          tone="neutral" onClick={() => onNavigate(route)} />)}
      </div>
    </Section>
    <Section marker="02" title={t("Accesos rápidos")}>
      <div className="connected-quick-links">
        {quickLinks[role].map(([label, description, route, Icon]) =>
          <button type="button" key={route} onClick={() => onNavigate(route)}>
            <Icon size={19} aria-hidden="true" />
            <span><strong>{t(label)}</strong><small>{t(description)}</small></span>
          </button>)}
      </div>
    </Section>
    {role !== "administrador" && <Section marker="03" title={role === "profesor" ? t("Próximas actividades") : t("Próximas fechas")}>
      {upcoming.length ? <ul className="connected-overview-list">
        {upcoming.map((item) => <li key={item.id}><div><strong>{item.title}</strong>
          <small>{item.subject} · {item.section}</small></div>
          <span>{formatter(locale).format(new Date(item.starts_at * 1000))}</span></li>)}
      </ul> : <p>{t("No tienes actividades próximas.")}</p>}
      <button type="button" className="button button-light" onClick={() => onNavigate("calendario")}>
        {role === "profesor" ? t("Ver agenda") : t("Ver plazos")}</button>
    </Section>}

  </>;
}
