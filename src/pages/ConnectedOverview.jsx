import { PortalLoading } from "../components/ui/PortalLoading.jsx";
import { usePortalLanguage } from "../services/portalLanguage.jsx";
import { useEffect, useState } from "react";
import { MetricCard } from "../components/coordinator/MetricCard.jsx";
import { Section } from "../components/board/BoardPrimitives.jsx";
import { apiRequest } from "../services/apiClient.js";

const formatter = (locale) => new Intl.DateTimeFormat(locale === "en" ? "en-US" : "es-EC", {
  dateStyle: "medium", timeStyle: "short", timeZone: "America/Guayaquil",
});

export function ConnectedOverview({ role, onNavigate, onSessionExpired }) {
  const { locale, t } = usePortalLanguage();
  const [data, setData] = useState(null);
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
    return () => controller.abort();
  }, [role, refresh, onSessionExpired]);

  if (error) return <Section marker="01" title={t("Resumen")}>
    <p role="alert">{t(error)}</p>
    <button type="button" className="button button-light" onClick={() => {
      setError(""); setRefresh((previous) => previous + 1);
    }}>{t("Reintentar")}</button>
  </Section>;
  if (!data) return <Section marker="01" title={t("Resumen")}><PortalLoading metrics /></Section>;
  const { metrics, upcoming } = data;
  const stats = role === "administrador" ? [
    ["Programas", metrics.programs, "programas"],
    ["Paralelos", metrics.sections, "cursos"],
    ["Cuentas activas", metrics.accounts, "cuentas"],
    ["Avisos", metrics.notices, "avisos"],
  ] : role === "profesor" ? [
    ["Paralelos asignados", metrics.sections, "cursos"],
    ["Actividades publicadas", metrics.published, "cursos"],
    ["Evaluaciones", metrics.assessments, "tareas"],
    ["Avisos", metrics.notices, "avisos"],
  ] : [
    ["Mis paralelos", metrics.sections, "cursos"],
    ["Clases", metrics.classes, "calendario"],
    ["Actividades disponibles", metrics.assessments, "tareas"],
    ["Avisos recibidos", metrics.notices, "avisos"],
  ];
  return <>
    <Section marker="01" title={t("Resumen general")} hint={t("Datos del portal")}>
      <div className="reference-stats connected-stats">
        {stats.map(([label, value, route]) => <MetricCard key={label} label={t(label)} value={value}
          tone="neutral" onClick={() => onNavigate(route)} />)}
      </div>
    </Section>
    {role !== "administrador" && <Section marker="02" title={role === "profesor" ? t("Próximas actividades") : t("Próximas fechas")}>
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
