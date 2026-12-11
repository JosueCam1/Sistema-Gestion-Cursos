"""Permission-scoped admissions reports."""
import csv
from io import BytesIO, StringIO
from xml.sax.saxutils import escape

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from sqlalchemy import select

from .admissions import MANAGE, csv_safe, ctx_dep, day_now, rows

router = APIRouter()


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
def export_followups(ctx=ctx_dep):
    ctx.require(*MANAGE, "TUTOR")
    f = ctx.tables["SEGUIMIENTOS_TUTOR"]
    data = rows(ctx.conn, followup_query(ctx), f.c.ID_SEGUIMIENTO, limit=10001)
    if len(data) > 10000:
        raise HTTPException(413, "El reporte supera 10.000 filas.")
    keys = ("ID_SEGUIMIENTO", "ID_INSCRIPCION", "FECHA_CONTACTO", "HORA_CONTACTO", "RESPONSABLE",
            "TIPO_CONTACTO", "ACCION", "RESULTADO_CONTACTO", "RESPUESTA_POSTULANTE", "PROXIMA_ACCION",
            "ESTADO_CASO", "COMPROMISOS", "RECOMENDACIONES", "ID_EVIDENCIA", "OBSERVACIONES")
    report = StringIO()
    writer = csv.writer(report)
    writer.writerow(keys)
    writer.writerows([csv_safe(row.get(key)) for key in keys] for row in data)
    ctx.log("SEGUIMIENTOS_TUTOR", "reporte", "EXPORT", {"rows": len(data)})
    return Response("\ufeff" + report.getvalue(), media_type="text/csv", headers={
        "Content-Disposition": 'attachment; filename="seguimientos.csv"', "Cache-Control": "private, no-store",
    })


@router.get("/enrollments/{identifier}/report.pdf")
def enrollment_report(identifier: int, ctx=ctx_dep):
    ctx.require(*MANAGE)
    enrollment = ctx.enrollment(identifier)
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate

    user = ctx.row("USUARIOS", "ID_USUARIO", enrollment["ID_POSTULANTE"])
    profile = ctx.row("POSTULANTES_PERFIL", "ID_POSTULANTE", enrollment["ID_POSTULANTE"]) or {}
    course = ctx.row("CURSOS_PREPARATORIOS", "ID_CURSO", enrollment["ID_CURSO"])
    call = ctx.row("CONVOCATORIAS", "ID_CONVOCATORIA", course["ID_CONVOCATORIA"])
    program = ctx.row("PROGRAMAS_MAESTRIA", "ID_PROGRAMA", call["ID_PROGRAMA"])
    t = ctx.tables
    a, ev, f = t["ACTIVIDADES_CURSO"], t["EVIDENCIAS_ENTREGA"], t["SEGUIMIENTOS_TUTOR"]
    activities = rows(ctx.conn, select(a).where(a.c.ID_CURSO == course["ID_CURSO"]), a.c.ID_ACTIVIDAD)
    evidence = rows(ctx.conn, select(ev).where(ev.c.ID_INSCRIPCION == identifier), ev.c.ID_EVIDENCIA)
    contacts = rows(ctx.conn, followup_query(ctx).where(f.c.ID_INSCRIPCION == identifier), f.c.ID_SEGUIMIENTO)
    style = getSampleStyleSheet()
    story = [Paragraph("Informe individual de Admisiones", style["Title"])]

    def block(title, values):
        story.append(Paragraph(title, style["Heading2"]))
        story.extend(Paragraph(f"{escape(label)}: {escape(str(value) if value is not None else 'Sin registro')}",
                               style["BodyText"]) for label, value in values)

    block("Postulante", (("Nombre", f"{user['NOMBRES']} {user['APELLIDOS']}"), ("Correo", user["EMAIL"]),
                         ("Identificación", profile.get("IDENTIFICACION")), ("Ciudad", profile.get("CIUDAD"))))
    block("Inscripción", (("Programa", program["NOMBRE"]), ("Curso", course["NOMBRE"]),
                          ("Fecha de inscripción", enrollment["FECHA_INSCRIPCION"]),
                          ("Estado", enrollment["ESTADO_PROCESO"]), ("Avance", f"{enrollment['PORCENTAJE_AVANCE']} %"),
                          ("Calificación", enrollment["CALIFICACION_ACTUAL"]), ("Riesgo registrado", enrollment["NIVEL_RIESGO"]),
                          ("Días restantes", (course["FECHA_LIMITE"] - day_now()).days),
                          ("Mínimo de avance", call["PORCENTAJE_MINIMO_AVANCE"]), ("Nota mínima", call["NOTA_MINIMA_APROBACION"])))
    block("Actividades", [(row["TITULO"], f"{row['FECHA_LIMITE']} · Ponderación {row['PONDERACION']}") for row in activities])
    block("Evidencias", [(f"Evidencia {row['ID_EVIDENCIA']} · actividad {row['ID_ACTIVIDAD']}", " · ".join(
        str(row[key]) for key in ("ESTADO_REVISION", "CALIFICACION", "OBSERVACIONES") if row.get(key) is not None
    )) for row in evidence])
    block("Seguimientos", [(f"{row['FECHA_CONTACTO']} · {row['RESPONSABLE']} · {row['TIPO_CONTACTO']}",
                            " · ".join(str(row[key]) for key in ("ACCION", "RESULTADO_CONTACTO", "OBSERVACIONES",
                                "RESPUESTA_POSTULANTE", "COMPROMISOS", "RECOMENDACIONES",
                                "PROXIMA_ACCION", "ESTADO_CASO") if row.get(key))) for row in contacts])
    output = BytesIO()
    SimpleDocTemplate(output, title="Informe individual de Admisiones").build(story)
    ctx.log("INSCRIPCIONES_CURSO", identifier, "EXPORT")
    return Response(output.getvalue(), media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="admision-{identifier}.pdf"', "Cache-Control": "private, no-store",
    })
