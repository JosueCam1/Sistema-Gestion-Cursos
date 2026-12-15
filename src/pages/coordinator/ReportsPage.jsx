import { useState } from 'react';
import { ArrowRight, Download, FileBarChart2, FileText, MessageCircle, Plus, UserRound, Users } from 'lucide-react';
import { Screen, Section, SidePanel, DataTable, Status, Toggle } from '../../components/board/BoardPrimitives.jsx';

export function ReportsReferencePage({ actions, connected }) {
  const [selected, setSelected] = useState("");
  const [scheduleOpen, setScheduleOpen] = useState(false);
  const [scheduleDraft, setScheduleDraft] = useState(null);
  if (connected) {
    const options = connected.enrollments;
    const enrollment = options.find(row => String(row.ID_INSCRIPCION) === selected) ?? options[0];
    const reports = [
      ["PDF", "Individual", "Por inscripción", "#5d4393", enrollment && connected.pdf(enrollment.ID_INSCRIPCION)],
      ["CSV", "Matriz consolidada", "Inscripciones", "#00747c", connected.matrix],
      ["CSV", "Trazabilidad", "Contactos registrados", "#ae367d", connected.trace],
      ["ALL", "Global", "Indicadores", "#08774b", connected.matrix],
    ];
    return <Screen className="reference-reports-view" title="Reportes" subtitle="Genera y exporta en un clic"
      aside={<SidePanel title="Filtros del reporte" subtitle="Informe individual">
        <Section marker="A" title="Alcance">
          <label className="reference-board-field">Inscripción
            <select value={enrollment?.ID_INSCRIPCION ?? ""} onChange={event => setSelected(event.target.value)}>
              {options.length === 0 && <option value="">Sin inscripciones</option>}
              {options.map(row => <option key={row.ID_INSCRIPCION} value={row.ID_INSCRIPCION}>
                {row.NOMBRE_POSTULANTE} · {row.NOMBRE_CURSO}
              </option>)}
            </select>
          </label>
          {enrollment && <a className="reference-board-primary-action" href={connected.pdf(enrollment.ID_INSCRIPCION)}>Generar reporte</a>}
        </Section>
        <Section marker="B" title="Envío programado" hint="Borrador de demostración">
          <Toggle label="Enviar matriz cada lunes" checked={scheduleDraft?.frequency === "Semanal"}
            onChange={() => setScheduleOpen(true)} />
          <button type="button" className="reference-board-outline-action" onClick={() => setScheduleOpen(!scheduleOpen)}>
            Configurar envío
          </button>
          {scheduleOpen && <form onSubmit={event => {
            event.preventDefault();
            const values = new FormData(event.currentTarget);
            setScheduleDraft({frequency: values.get("frequency"), recipient: values.get("recipient")});
            setScheduleOpen(false);
          }}>
            <LabelInput className="reference-board-field">Frecuencia
              <select name="frequency" defaultValue={scheduleDraft?.frequency}><option>Semanal</option><option>Mensual</option></select>
            </LabelInput>
            <LabelInput className="reference-board-field">Destinatario
              <input type="email" name="recipient" defaultValue={scheduleDraft?.recipient} required />
            </LabelInput>
            <button className="reference-board-primary-action" type="submit">Guardar borrador</button>
          </form>}
          {scheduleDraft && <p role="status">Borrador {scheduleDraft.frequency.toLowerCase()} para {scheduleDraft.recipient}.</p>}
        </Section>
      </SidePanel>}>
      <Section marker="1" title="Generar reporte" hint="Elige formato">
        <div className="reference-report-cards">{reports.map(([badge, title, detail, color, href]) => {
          const content = <><span style={{backgroundColor: color}}><strong>{badge}</strong></span>
            <span><b>{title}</b><small>{detail}</small></span></>;
          return href ? <a className="reference-report-tile" key={title} href={href}>{content}</a> :
            <button className="reference-report-tile" key={title} type="button" disabled>{content}</button>;
        })}</div>
      </Section>
      <Section marker="2" title="Reportes recientes" hint="Exportaciones registradas">
        <DataTable className="reference-reports-table" caption="Reportes recientes"
          headings={["Reporte", "Fecha", "Generado por"]} rows={connected.history}/>
        {connected.history.length === 0 && <p>Todavía no hay exportaciones registradas.</p>}
      </Section>
    </Screen>;
  }
  const reports = [
    ["Matriz consolidada", "Excel", "19 nov", "Coordinación"],
    ["Trazabilidad MBA", "PDF", "18 nov", "M. Torres"],
    ["Individual A. Paredes", "PDF", "18 nov", "M. Torres"],
    ["Global 2026-II", "PDF", "15 nov", "Administrador"],
  ];
  return (
    <Screen
      className="reference-reports-view"
      title="Reportes"
      subtitle="Genera y exporta en un clic"
      aside={
        <SidePanel title="Filtros del reporte" subtitle="Antes de generar">
          <Section marker="A" title="Alcance">
            <label className="reference-board-field">
              Programa
              <select>
                <option>Todos</option>
                <option>MBA</option>
                <option>Software</option>
                <option>Educación</option>
              </select>
            </label>
            <label className="reference-board-field">
              Tutor
              <select>
                <option>Todos</option>
                <option>M. Torres</option>
                <option>C. Vega</option>
              </select>
            </label>
            <div className="reference-date-fields">
              <label className="reference-board-field">
                Desde
                <input type="date" defaultValue="2026-10-01" />
              </label>
              <label className="reference-board-field">
                Hasta
                <input type="date" defaultValue="2026-11-19" />
              </label>
            </div>
            <button
              className="reference-board-primary-action"
              type="button"
              onClick={() =>
                actions.notify("Reporte generado como demostración local.")
              }
            >
              Generar reporte
            </button>
          </Section>
          <Section marker="B" title="Envío programado">
            <Toggle label="Enviar matriz cada lunes" />
            <button
              className="reference-board-outline-action"
              type="button"
              onClick={() =>
                actions.showForm(
                  "Configurar envío",
                  "Define cuándo enviar el reporte.",
                  [
                    {
                      label: "Frecuencia",
                      name: "frecuencia",
                      type: "select",
                      options: ["Cada lunes", "Cada mes"],
                    },
                    {
                      label: "Destinatarios",
                      name: "destinatarios",
                      placeholder: "Correo institucional",
                    },
                  ],
                )
              }
            >
              Configurar envío
            </button>
          </Section>
        </SidePanel>
      }
    >
      <Section marker="1" title="Generar reporte" hint="Elige formato">
        <div className="reference-report-cards">
          {[
            ["PDF", "Individual", "Por postulante", "#5d4393"],
            ["XLS", "Matriz consolidada", "Excel o PDF", "#00747c"],
            ["PDF", "Trazabilidad", "PDF o Excel", "#ae367d"],
            ["ALL", "Global", "Indicadores", "#08774b"],
          ].map(([badge, title, detail, color]) => (
            <button
              key={title}
              className="reference-report-tile"
              type="button"
              onClick={() => actions.notify(`${title}: formato seleccionado.`)}
            >
              <span style={{ backgroundColor: color }}>
                <strong>{badge}</strong>
              </span>
              <span>
                <b>{title}</b>
                <small>{detail}</small>
              </span>
            </button>
          ))}
        </div>
      </Section>
      <Section marker="2" title="Reportes recientes" hint="Últimos 4">
        <DataTable
          className="reference-reports-table"
          caption="Reportes recientes"
          headings={["Reporte", "Formato", "Fecha", "Generado por"]}
          rows={reports}
        />
      </Section>
    </Screen>
  );
}
