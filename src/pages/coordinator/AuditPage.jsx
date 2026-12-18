import { useState } from 'react';
import { ArrowRight, Download, FileBarChart2, FileText, MessageCircle, Plus, UserRound, Users } from 'lucide-react';
import { Screen, Section, SidePanel, DataTable, Status, Toggle } from '../../components/board/BoardPrimitives.jsx';

export function AuditReferencePage({ actions, workspace }) {
  const [actor, setActor] = useState("");
  const [category, setCategory] = useState("");
  const logs = workspace ? workspace.history.map(row => [row.REGISTRADO_EN.replace("T", " ").slice(0, 19),
    row.NOMBRE_ACTOR ?? "Sistema", row.ID_INSCRIPCION, row.ACCION_REALIZADA, row.CATEGORIA_EVENTO]) : [
    ["19 nov 10:42", "M. Torres", "Tutor", "Aprobó evidencia", "Evidencias"],
    ["19 nov 10:30", "M. Torres", "Tutor", "Registró llamada", "Seguimiento"],
    ["19 nov 09:12", "Sistema", "Auto", "Cambió riesgo a alto", "Alertas"],
    ["18 nov 17:05", "Coordinación", "Coord.", "Editó fecha límite", "Cursos"],
  ];
  const visible = logs.filter(row => (!actor || row[1] === actor) && (!category || row[4] === category));
  return (
    <Screen
      className="reference-audit-view"
      title="Bitácora de auditoría"
      subtitle="Historial completo de acciones del sistema"
      aside={
        <SidePanel title="Resumen" subtitle="Hoy">
          <Section marker="A" title="Actividad">
            <div className="reference-summary-cards compact">
              <div>
                <strong>{workspace ? logs.length : 128}</strong>
                <span>Acciones</span>
              </div>
              {!workspace && <div>
                <strong>46</strong>
                <span>Accesos</span>
              </div>}
            </div>
          </Section>
          {workspace ? <Section marker="B" title="Informes"><button className="reference-board-outline-action" type="button"
            onClick={() => actions.navigate("reportes")}>Descargar informes de trazabilidad</button></Section> : <Section marker="B" title="Exportar">
            <div className="reference-board-actions">
              <button
                className="reference-export-excel"
                type="button"
                onClick={() => actions.notify("Bitácora de Excel preparada.")}
              >
                Bitácora en Excel
              </button>
              <button
                className="reference-export-pdf"
                type="button"
                onClick={() => actions.notify("Bitácora PDF preparada.")}
              >
                Bitácora en PDF
              </button>
            </div>
          </Section>}
        </SidePanel>
      }
    >
      <Section marker="1" title="Filtros" hint={workspace ? `${visible.length} eventos visibles` : "1.482 registros"}>
        <div className="reference-filter-fields">
          <label>
            Usuario
            <select value={actor} onChange={event => setActor(event.target.value)}>
              <option value="">Todos</option>
              {[...new Set(logs.map(row => row[1]))].map(name => <option key={name}>{name}</option>)}
            </select>
          </label>
          <label>
            Módulo
            <select value={category} onChange={event => setCategory(event.target.value)}>
              <option value="">Todos</option>
              {[...new Set(logs.map(row => row[4]))].map(name => <option key={name}>{name}</option>)}
            </select>
          </label>
        </div>
      </Section>
      <Section marker="2" title="Registro de acciones" hint="Más recientes">
        <DataTable
          className="reference-audit-table"
          caption="Registro de acciones"
          headings={["Fecha", "Usuario", workspace ? "Inscripción" : "Rol", "Acción", "Módulo"]}
          rows={visible}
        />
      </Section>
    </Screen>
  );
}
