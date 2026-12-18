import { useState } from 'react';
import { ArrowRight, Download, FileBarChart2, FileText, MessageCircle, Plus, UserRound, Users } from 'lucide-react';
import { Screen, Section, SidePanel, DataTable, Status, Toggle } from '../../components/board/BoardPrimitives.jsx';
import { riskLabel, riskTone } from "../tutor/TutorApplicantsPage.jsx";

export function AlertsReferencePage({ actions, workspace }) {
  const [risk, setRisk] = useState("");
  const entries = workspace?.enrollments.filter(row => row.ESTADO_PROCESO === "EN_CURSO") ?? [];
  const alertRows = workspace ? entries.filter(row => risk ? row.RIESGO_CALCULADO === risk : row.RIESGO_CALCULADO !== "BAJO")
    .map(row => [row.NOMBRE_POSTULANTE, row.MOTIVOS_RIESGO.join(", ") || "Al día", [riskLabel[row.RIESGO_CALCULADO], riskTone[row.RIESGO_CALCULADO]], row.ID_INSCRIPCION]) : [
    ["Ana Paredes", "Sin actividad 9 días", ["Alto", "high"]],
    ["Diego Salazar", "No carga evidencias", ["Alto", "high"]],
    ["Karla Mena", "Bajo avance", ["Medio", "medium"]],
  ];
  const rules = workspace ? [
    "Alto por inactividad prolongada, último contacto sin respuesta o actividad vencida.",
    "Medio por actividades pendientes, avance por debajo del mínimo o un plazo próximo.",
    "Bajo cuando la inscripción está al día.",
  ] : [
    "Alto: sin actividad en 7 días",
    "Alto: no responde comunicaciones",
    "Alto: no carga evidencias",
    "Medio: actividades pendientes",
    "Medio: bajo avance",
  ];
  return (
    <Screen
      className="reference-alerts-view"
      title="Alertas de riesgo"
      subtitle="Semáforo y reglas automáticas"
      aside={
        <SidePanel title="Avisos por correo" subtitle="Antes del vencimiento">
          <Section marker="A" title="Días de aviso">
            {workspace ? <ul className="adm-inline-list">{[15, 10, 5, 3, 1].map(days => <li key={days}>{days} {days === 1 ? "día" : "días"} antes de cada actividad</li>)}</ul> : [
              [15, 40],
              [10, 28],
              [5, 17],
              [3, 9],
              [1, 4],
            ].map(([day, count]) => (
              <Toggle
                key={day}
                label={`${day} días · ${count} postulantes`}
                checked
              />
            ))}
          </Section>
          {!workspace && <Section marker="B" title="Plantilla">
            <label className="reference-board-field">
              Asunto
              <input defaultValue="Tu plazo vence pronto" />
            </label>
            <button
              className="reference-board-primary-action"
              type="button"
              onClick={() =>
                actions.showForm(
                  "Editar aviso",
                  "Personaliza el mensaje de recordatorio.",
                  [
                    {
                      label: "Asunto",
                      name: "asunto",
                      defaultValue: "Tu plazo vence pronto",
                      required: true,
                    },
                    {
                      label: "Mensaje",
                      name: "mensaje",
                      type: "textarea",
                      required: true,
                    },
                  ],
                )
              }
            >
              Editar mensaje
            </button>
          </Section>}
        </SidePanel>
      }
    >
      <Section marker="1" title="Semáforo" hint={workspace ? `${entries.length} inscripciones en curso` : "412 postulantes"}>
        <div className="reference-risk-cards">
          {workspace ? Object.entries(riskLabel).map(([value, label]) => <button type="button" key={value}
            className={riskTone[value]} aria-pressed={risk === value} onClick={() => setRisk(risk === value ? "" : value)}>
            <strong>{entries.filter(row => row.RIESGO_CALCULADO === value).length}</strong><span>Riesgo {label.toLowerCase()}</span>
          </button>) : <>
          <div className="high">
            <strong>11</strong>
            <span>Riesgo alto</span>
          </div>
          <div className="medium">
            <strong>36</strong>
            <span>Riesgo medio</span>
          </div>
          <div className="low">
            <strong>365</strong>
            <span>Riesgo bajo</span>
          </div>
          </>}
        </div>
      </Section>
      <Section
        marker="2"
        title="Reglas automáticas"
        hint={workspace ? "Cálculo sobre los registros de Admisiones" : "Activar o desactivar"}
      >
        {workspace ? <ul className="adm-inline-list">{rules.map(rule => <li key={rule}>{rule}</li>)}</ul> : rules.map((rule, index) => (
          <Toggle key={rule} label={rule} checked={index !== 4} />
        ))}
      </Section>
      <Section marker="3" title="Alertas activas" hint="Más urgentes">
        <DataTable
          className="reference-alerts-table"
          caption="Alertas activas"
          headings={["Postulante", "Motivo", "Nivel"]}
          rows={alertRows.map((row) => [
            row[0],
            row[1],
            <Status key={row[3] ?? row[0]} tone={row[2][1]}>
              {row[2][0]}
            </Status>,
          ])}
        />
        {workspace && <button className="reference-board-outline-action" type="button" onClick={() => actions.openOperations("alertas")}>Gestionar alertas registradas</button>}
      </Section>
    </Screen>
  );
}
