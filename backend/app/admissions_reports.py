"""Permission-scoped admissions reports."""
import csv
from datetime import date, datetime, time
from io import BytesIO, StringIO
from typing import Literal
from xml.sax.saxutils import escape

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from sqlalchemy import select

from .admissions import MANAGE, csv_safe, ctx_dep, day_now, enrollments, rows

router = APIRouter()
ReportFormat = Literal["csv", "xlsx", "pdf"]
MATRIX_HEADERS = (
    ("ID_INSCRIPCION", "Inscripción"), ("NOMBRE_POSTULANTE", "Postulante"), ("NOMBRE_CURSO", "Curso"),
    ("ESTADO_PROCESO", "Estado"), ("PORCENTAJE_AVANCE", "Avance (%)"), ("CALIFICACION_ACTUAL", "Calificación"),
    ("NIVEL_RIESGO", "Riesgo registrado"), ("NOMBRE_PROGRAMA", "Programa"), ("FECHA_INSCRIPCION", "Fecha de inscripción"),
    ("DIAS_RESTANTES", "Días restantes"), ("NOMBRE_TUTOR", "Tutor"), ("NUM_SEGUIMIENTOS", "Seguimientos"),
    ("RIESGO_CALCULADO", "Riesgo calculado"),
)
FOLLOWUP_HEADERS = (
    ("ID_SEGUIMIENTO", "N.º seguimiento"), ("ID_INSCRIPCION", "Inscripción"), ("FECHA_CONTACTO", "Fecha"),
    ("HORA_CONTACTO", "Hora"), ("RESPONSABLE", "Responsable"), ("TIPO_CONTACTO", "Medio"),
    ("ACCION", "Acción"), ("RESULTADO_CONTACTO", "Resultado"), ("RESPUESTA_POSTULANTE", "Respuesta"),
    ("PROXIMA_ACCION", "Próxima acción"), ("ESTADO_CASO", "Estado final"), ("COMPROMISOS", "Compromisos"),
    ("RECOMENDACIONES", "Recomendaciones"), ("ID_EVIDENCIA", "Evidencia"), ("OBSERVACIONES", "Observaciones"),
)


def export_table(ctx, table, filename, title, columns, data, format):
    if len(data) > 10000:
        raise HTTPException(413, "El reporte supera 10.000 filas.")
    headings = [label for _, label in columns]
    values = [[row.get(key) for key, _ in columns] for row in data]
    if format == "csv":
        output = StringIO()
        writer = csv.writer(output)
        writer.writerow([key for key, _ in columns])
        writer.writerows([csv_safe(value) for value in row] for row in values)
        content, media_type = "\ufeff" + output.getvalue(), "text/csv"
    elif format == "xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        from openpyxl.utils import get_column_letter

        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Admisiones"
        sheet.append(headings)
        sheet.freeze_panes = "A2"
        for index, cell in enumerate(sheet[1], 1):
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="314489")
            sheet.column_dimensions[get_column_letter(index)].width = 23
        from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

        for index, row in enumerate(values, 2):
            row = [ILLEGAL_CHARACTERS_RE.sub("", value) if isinstance(value, str) else value for value in row]
            sheet.append(row)
            for cell in sheet[index]:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
        sheet.auto_filter.ref = sheet.dimensions
        output = BytesIO()
        workbook.save(output)
        content = output.getvalue()
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A3, landscape
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, TableStyle

        output = BytesIO()
        doc = SimpleDocTemplate(output, pagesize=landscape(A3), leftMargin=28, rightMargin=28, title=title)
        cell_style = ParagraphStyle("Celda", fontSize=8, leading=10, splitLongWords=True)
        header_style = ParagraphStyle("Encabezado", parent=cell_style, textColor=colors.white, fontName="Helvetica-Bold")
        pdf_rows = [[Paragraph(escape(value), header_style) for value in headings]]
        pdf_rows.extend([
            Paragraph(escape(value.isoformat(sep=" ") if isinstance(value, datetime) else
                             value.isoformat() if isinstance(value, (date, time)) else
                             str(value) if value is not None else "—"), cell_style)
            for value in row
        ] for row in values)
        grid = LongTable(pdf_rows, colWidths=[doc.width / len(columns)] * len(columns), repeatRows=1, splitInRow=1)
        grid.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#314489")),
                                  ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                  ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F1F4FA")])]))
        doc.build([Paragraph(title, getSampleStyleSheet()["Title"]), grid])
        content, media_type = output.getvalue(), "application/pdf"
    ctx.log(table, "reporte", "EXPORT", {"rows": len(data), "format": format})
    return Response(content, media_type=media_type, headers={
        "Content-Disposition": f'attachment; filename="{filename}.{format}"', "Cache-Control": "private, no-store",
    })


def followup_query(ctx):
    f, u, e = (ctx.tables[k] for k in ("SEGUIMIENTOS_TUTOR", "USUARIOS", "INSCRIPCIONES_CURSO"))
    query = (select(f, (u.c.NOMBRES + " " + u.c.APELLIDOS).label("RESPONSABLE"),
                    f.c.ID_EVIDENCIA_ASOCIADA.label("ID_EVIDENCIA"))
             .join(u, u.c.ID_USUARIO == f.c.ID_TUTOR)
             .where(f.c.ID_INSCRIPCION.in_(select(e.c.ID_INSCRIPCION).where(ctx.enrollment_scope(e)))))
    if ctx.role == "TUTOR":
        query = query.where(f.c.ID_TUTOR == ctx.actor_id)
    detail = ctx.tables.get("PORTAL_SEGUIMIENTO_DETALLE")
    if detail is not None:
        query = query.outerjoin(detail, detail.c.ID_SEGUIMIENTO == f.c.ID_SEGUIMIENTO).add_columns(detail.c.ACCION)
    return query


@router.get("/export/followups")
def export_followups(format: ReportFormat = "csv", enrollment_id: int | None = None, ctx=ctx_dep):
    ctx.require(*MANAGE, "TUTOR")
    f = ctx.tables["SEGUIMIENTOS_TUTOR"]
    query = followup_query(ctx)
    if enrollment_id is not None:
        ctx.enrollment(enrollment_id)
        query = query.where(f.c.ID_INSCRIPCION == enrollment_id)
    return export_table(ctx, "SEGUIMIENTOS_TUTOR", "seguimientos", "Informe de trazabilidad",
                        FOLLOWUP_HEADERS, rows(ctx.conn, query, f.c.ID_SEGUIMIENTO, limit=10001), format)


@router.get("/export/enrollments")
def export_enrollments(format: ReportFormat = "csv", enrollment_id: int | None = None, ctx=ctx_dep):
    ctx.require(*MANAGE, "TUTOR")
    if enrollment_id is not None:
        ctx.enrollment(enrollment_id)
    return export_table(ctx, "INSCRIPCIONES_CURSO", "inscripciones", "Matriz consolidada de seguimiento",
                        MATRIX_HEADERS, enrollments(ctx, limit=10001, identifier=enrollment_id), format)


@router.get("/enrollments/{identifier}/report.pdf")
def enrollment_report(identifier: int, ctx=ctx_dep):
    ctx.require(*MANAGE)
    enrollment = ctx.enrollment(identifier)
    return individual_report(ctx, enrollment["ID_POSTULANTE"], [enrollment], f"admision-{identifier}")


@router.get("/applicants/{identifier}/report.pdf")
def applicant_report(identifier: int, ctx=ctx_dep):
    ctx.require(*MANAGE, "TUTOR")
    e = ctx.tables["INSCRIPCIONES_CURSO"]
    records = rows(ctx.conn, select(e).where(e.c.ID_POSTULANTE == identifier, ctx.enrollment_scope(e)),
                   e.c.ID_INSCRIPCION, limit=10001)
    if not records:
        raise HTTPException(404, "Postulante no disponible.")
    if len(records) > 10000:
        raise HTTPException(413, "El reporte supera 10.000 inscripciones.")
    return individual_report(ctx, identifier, records, f"postulante-{identifier}")


def individual_report(ctx, applicant_id, enrollments, filename):
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate

    user = ctx.row("USUARIOS", "ID_USUARIO", applicant_id)
    profile = ctx.row("POSTULANTES_PERFIL", "ID_POSTULANTE", applicant_id) or {}
    t = ctx.tables
    a, ev, f = t["ACTIVIDADES_CURSO"], t["EVIDENCIAS_ENTREGA"], t["SEGUIMIENTOS_TUTOR"]
    style = getSampleStyleSheet()
    story = [Paragraph("Informe individual de Admisiones", style["Title"])]

    def block(title, values):
        story.append(Paragraph(title, style["Heading2"]))
        story.extend(Paragraph(f"{escape(label)}: {escape(str(value) if value is not None else 'Sin registro')}",
                               style["BodyText"]) for label, value in values)

    identity = [("Nombre", f"{user['NOMBRES']} {user['APELLIDOS']}"), ("Correo", user["EMAIL"])]
    if ctx.role in MANAGE:
        identity.extend((label, profile.get(key)) for label, key in (
            ("Identificación", "IDENTIFICACION"), ("Nacimiento", "FECHA_NACIMIENTO"), ("Ciudad", "CIUDAD"),
            ("Título de grado", "TITULO_GRADO"), ("Institución", "INSTITUCION_GRADO"),
        ))
    block("Postulante", identity)
    for enrollment in enrollments:
        identifier = enrollment["ID_INSCRIPCION"]
        course = ctx.row("CURSOS_PREPARATORIOS", "ID_CURSO", enrollment["ID_CURSO"])
        call = ctx.row("CONVOCATORIAS", "ID_CONVOCATORIA", course["ID_CONVOCATORIA"])
        program = ctx.row("PROGRAMAS_MAESTRIA", "ID_PROGRAMA", call["ID_PROGRAMA"])
        activities = ctx.conn.execute(select(a).where(a.c.ID_CURSO == course["ID_CURSO"])
                                      .order_by(a.c.ID_ACTIVIDAD)).mappings().all()
        evidence = ctx.conn.execute(select(ev).where(ev.c.ID_INSCRIPCION == identifier)
                                    .order_by(ev.c.ID_EVIDENCIA)).mappings().all()
        contacts = ctx.conn.execute(followup_query(ctx).where(f.c.ID_INSCRIPCION == identifier)
                                    .order_by(f.c.ID_SEGUIMIENTO)).mappings().all()
        approved = {row["ID_ACTIVIDAD"] for row in evidence if row["ESTADO_REVISION"] == "APROBADA"}
        block(f"Inscripción {identifier}", (("Programa", program["NOMBRE"]), ("Curso", course["NOMBRE"]),
              ("Fecha de inscripción", enrollment["FECHA_INSCRIPCION"]), ("Estado", enrollment["ESTADO_PROCESO"]),
              ("Avance", f"{enrollment['PORCENTAJE_AVANCE']} %"), ("Calificación", enrollment["CALIFICACION_ACTUAL"]),
              ("Riesgo registrado", enrollment["NIVEL_RIESGO"]), ("Días restantes", (course["FECHA_LIMITE"] - day_now()).days),
              ("Mínimo de avance", call["PORCENTAJE_MINIMO_AVANCE"]), ("Nota mínima", call["NOTA_MINIMA_APROBACION"])))
        block("Actividades", [(row["TITULO"], f"{row['FECHA_LIMITE']} · Ponderación {row['PONDERACION']} · "
              + ("Aprobada" if row["ID_ACTIVIDAD"] in approved else "Sin aprobación")) for row in activities])
        block("Evidencias", [(f"Evidencia {row['ID_EVIDENCIA']} · actividad {row['ID_ACTIVIDAD']}", " · ".join(
            str(row[key]) for key in ("NOMBRE_ARCHIVO", "FECHA_CARGA", "ESTADO_REVISION", "REVISADO_EN", "CALIFICACION", "OBSERVACIONES") if row.get(key) is not None
        )) for row in evidence])
        block("Seguimientos", [(f"{row['FECHA_CONTACTO']} · {row['RESPONSABLE']} · {row['TIPO_CONTACTO']}",
              " · ".join(str(row[key]) for key in ("ACCION", "RESULTADO_CONTACTO", "OBSERVACIONES",
                         "RESPUESTA_POSTULANTE", "COMPROMISOS", "RECOMENDACIONES", "PROXIMA_ACCION",
                         "ESTADO_CASO") if row.get(key))) for row in contacts])
    output = BytesIO()
    SimpleDocTemplate(output, title="Informe individual de Admisiones").build(story)
    ctx.log("INSCRIPCIONES_CURSO", filename, "EXPORT", {"enrollments": len(enrollments)})
    return Response(output.getvalue(), media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{filename}.pdf"', "Cache-Control": "private, no-store",
    })
