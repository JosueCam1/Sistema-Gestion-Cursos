import { EmptyState } from "../components/ui.jsx";
import { useState } from "react";
import { TutorApplicantsPage } from "./tutor/TutorApplicantsPage.jsx";
import { ConnectedTutorFollowups, TutorFollowupsPage } from "./tutor/TutorFollowupsPage.jsx";
import { ConnectedTutorAgenda, TutorAgendaPage } from "./tutor/TutorAgendaPage.jsx";
import { TutorAlertsPage } from "./tutor/TutorAlertsPage.jsx";
import { TutorTemplatesPage } from "./tutor/TutorTemplatesPage.jsx";
import { TutorReportsPage } from "./tutor/TutorReportsPage.jsx";
export function TutorPage(props) {
  const [caseId, setCaseId] = useState(null);
  function openCase(id) {
    setCaseId(id);
    props.navigate("tutor-postulantes");
  }
  switch (props.route) {
    case "tutor-postulantes":
      return <TutorApplicantsPage {...props} caseId={caseId} />;
    case "tutor-seguimiento":
      return props.workspace ? <ConnectedTutorFollowups workspace={props.workspace} onOpenCase={openCase} /> : <TutorFollowupsPage {...props} />;
    case "agenda":
      return props.workspace ? <ConnectedTutorAgenda workspace={props.workspace} onOpenCase={openCase} /> : <TutorAgendaPage {...props} />;
    case "tutor-alertas":
      return <TutorAlertsPage {...props} onOpenCase={openCase} />;
    case "plantillas":
      return <TutorTemplatesPage {...props} />;
    case "tutor-reportes":
      return <TutorReportsPage {...props} />;
    default:
      return (
        <EmptyState
          title="Sección no disponible"
          detail="Selecciona una opción del menú."
        />
      );
  }
}
