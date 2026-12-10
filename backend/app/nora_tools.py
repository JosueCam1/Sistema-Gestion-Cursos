"""Read-only tool planner for Nora. The model proposes names, never SQL or identities."""
from collections import defaultdict
from datetime import datetime, timedelta
import json
from os import environ
import re

import httpx
from sqlalchemy import case, select, true

from . import nora_chat as chat
from .academic import ASSESSMENTS, section_scope
from .academic_models import AcademicGrade, AcademicItem, AcademicNotice, AcademicSubmission, TeachingAssignment
from .mil22_models import MilEvidence
from .models import User
from .whatsapp_models import PilotSection

PLANNER = (
    "Clasifica la intención del estudiante para un asistente universitario. No contestes la pregunta. "
    "Devuelve de uno a tres códigos de esta lista, separados por +, sin palabras extra: "
    "TAREAS = buscar tareas, asignaciones, entregas o pendientes, aun sin fecha; "
    "AGENDA = clases, horario, calendario; NOTAS = calificaciones o puntajes; "
    "DOCENTES = quién imparte mis cursos, nombres de profesores (no horario); "
    "CURSOS = mis materias o cursos inscritos; AVISOS = notificaciones y anuncios; "
    "GUIA = qué haces, cómo usar el portal o qué puedes consultar; "
    "MATERIAL = explicar un tema, apuntes y ejemplos; FUERA = preguntas no académicas. "
    "Ejemplo: 'Me ayudas encontrando mis asignaciones?' => TAREAS. "
    "'¿Qué tengo que entregar?' => TAREAS. '¿Qué puedes hacer?' => GUIA. "
    "'¿Qué clases tengo mañana?' => AGENDA. 'Explícame el alcance de un proyecto' => MATERIAL. "
    "Ejemplos: ¿Qué profesores me dan clase? => DOCENTES. Mis notas y quién imparte cada materia => NOTAS+DOCENTES. "
    "La frase anterior solo aclara repreguntas. Devuelve solo los códigos."
)
COMMANDS = {"TAREAS", "AGENDA", "NOTAS", "DOCENTES", "CURSOS", "AVISOS", "GUIA", "MATERIAL", "FUERA"}
PAGE_MAP = {"TAREAS": "tareas", "AGENDA": "calendario", "NOTAS": "cursos", "DOCENTES": "cursos", "CURSOS": "cursos", "AVISOS": "avisos"}
SECTION_NAMES = {"TAREAS": "Mis entregas", "AGENDA": "Plazos", "NOTAS": "Mis cursos", "DOCENTES": "Mis cursos", "CURSOS": "Mis cursos", "AVISOS": "Avisos"}


def model_plan(question, previous):
    model = environ.get("NORA_OLLAMA_MODEL", "").strip()
    port = environ.get("NORA_OLLAMA_PORT", "11434")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,90}", model):
        return None
    if not re.fullmatch(r"[0-9]{1,5}", port) or not 1 <= int(port) <= 65535:
        return None
    if not chat.SLOTS.acquire(blocking=False):
        return None
    try:
        with httpx.Client(timeout=httpx.Timeout(18.0, connect=1.5), trust_env=False) as client:
            resp = client.post(f"http://127.0.0.1:{int(port)}/api/chat", json={
                "model": model, "stream": False,
                "messages": [{"role": "system", "content": PLANNER},
                             {"role": "user", "content": json.dumps({
                                 "pregunta_actual": chat.clean(question, 550),
                                 "pregunta_anterior": chat.clean(previous or "", 260),
                             }, ensure_ascii=False)}],
                "options": {"temperature": 0, "num_predict": 25},
            })
            resp.raise_for_status()
            raw = resp.json()["message"]["content"]
        if not isinstance(raw, str):
            return None
        raw = raw.strip(" \n\r\t`\"'.:").upper()
        parts = tuple(part.strip() for part in raw.split("+"))
        return raw if 1 <= len(parts) <= 3 and all(p in COMMANDS for p in parts) else None
    except (httpx.HTTPError, ValueError, TypeError, KeyError):
        return None
    finally:
        chat.SLOTS.release()


def reliable_intent(question):
    """Keep core portal lookups usable if inference is down or misclassifies a clear query."""
    q = chat.plain(question)
    tokens = chat.words(q)
    if re.search(r"\b(?:tu funcion|para que sirves|que puedes (?:hacer|consultar)|que sabes hacer|como funciona nora)\b", q):
        return "GUIA"
    if teacher_query(q, tokens):
        return "DOCENTES"
    if tokens & chat.GRADE_WORDS and ("sacar" not in tokens or "mis" in tokens):
        return "NOTAS"
    if tokens & {"avisos", "notificaciones", "anuncios", "aviso", "anuncio"}:
        return "AVISOS"
    if re.search(r"\b(?:mis|que) (?:materias|cursos|asignaturas)\b|\binscrit[oa]\b", q) and not tokens & chat.TERMS_OBLIG:
        return "CURSOS"
    if tokens & {"clases", "horario", "agenda", "calendario", "horarios"} and not tokens & chat.TERMS_OBLIG:
        return "AGENDA"
    if tokens & chat.TERMS_OBLIG and not re.search(r"\b(?:explicame|explica|ejemplo|significa|define)\b", q):
        return "TAREAS"
    return None


def teacher_query(q, tokens):
    if re.search(r"\b(?:quien|quienes)\s+(?:me )?(?:da|dan|imparte|imparten|dicta|dictan|ensena|ensenan)\b", q):
        return True
    return bool(tokens & {"profesor", "profesora", "profesores", "profesoras", "docente", "docentes"}) and (
        not tokens & {"cuando", "horario", "hora", "horarios", "fecha"} or
        bool(tokens & {"quien", "quienes", "cual", "cuales", "nombres"} | chat.GRADE_WORDS)
    )


def explicit_tools(question):
    q = chat.plain(question)
    tokens = chat.words(question)
    tools = []
    if tokens & chat.GRADE_WORDS:
        tools.append("NOTAS")
    if teacher_query(q, tokens):
        tools.append("DOCENTES")
    if tools and re.search(r"\b(?:horario|agenda|calendario|que clases)\b", q):
        tools.append("AGENDA")
    return tools


def course_directory(db, scope, user_id, sections, include_notes, include_teachers):
    visible_ids = [c.id for c in sections]
    if not visible_ids:
        return chat.reply("No veo cursos asociados a tu cuenta para esa consulta.", "records")
    teachers = defaultdict(list)
    if include_teachers:
        for sid, name in db.execute(select(TeachingAssignment.section_id, User.name)
            .join(User, User.id == TeachingAssignment.user_id)
            .where(TeachingAssignment.section_id.in_(visible_ids), User.active == true())
            .order_by(TeachingAssignment.section_id, User.name)):
            teachers[sid].append(chat.clean(name, 85))
    grades = defaultdict(list)
    sources = []
    if include_notes:
        for row in db.execute(scope.add_columns(AcademicItem.section_id.label("section_id"), AcademicGrade.score)
            .join(AcademicGrade, (AcademicGrade.item_id == AcademicItem.id) & (AcademicGrade.user_id == user_id))
            .where(AcademicItem.section_id.in_(visible_ids), AcademicItem.kind.in_(ASSESSMENTS))
            .order_by(AcademicItem.section_id, AcademicItem.starts_at, AcademicItem.id)):
            grades[row.section_id].append(row)
    title = ("Tus calificaciones y docentes por curso:" if include_teachers and include_notes else
             "Tus calificaciones por curso:" if include_notes else "Quién imparte cada uno de tus cursos:")
    blocks = []
    for c in sections:
        fields = [f"{chat.clean(c.subject, 100)} · paralelo {chat.clean(c.section, 30)}"]
        if include_teachers:
            fields.append("Docentes: " + (", ".join(dict.fromkeys(teachers[c.id])) if teachers[c.id]
                                           else "No hay docentes asignados en el portal."))
        if include_notes:
            entries = grades[c.id]
            if entries:
                fields.extend(f"- {chat.clean(row.title, 110)}: {row.score}/100." for row in entries)
                sources.extend(entries[:max(0, 10 - len(sources))])
            else:
                fields.append("Calificaciones: aún no hay notas publicadas.")
        blocks.append("\n".join(fields))
    return chat.reply(title + "\n\n" + "\n\n".join(blocks), "records", sources)


def date_window(tokens, now):
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    day = timedelta(days=1)
    if "manana" in tokens:
        return midnight + day, midnight + 2 * day
    if "hoy" in tokens:
        return midnight, midnight + day
    if "semana" in tokens:
        start = midnight - now.weekday() * day
        if tokens & {"proxima", "siguiente", "viene"}:
            start += 7 * day
        return start, start + 7 * day
    return None


def matching_sections(question, sections):
    text = " ".join(re.findall(r"[a-z0-9]+", chat.plain(question)))
    matched = set()
    for row in sections:
        subject = " ".join(re.findall(r"[a-z0-9]+", chat.plain(row.subject)))
        if subject and f" {subject} " in f" {text} ":
            matched.add(row.id)
    return matched


def lookup(db, scope, user_id, command, tokens, item_id, sections, picked):
    sections = [c for c in sections if not picked or c.id in picked]
    if command == "CURSOS":
        lines = [f"- {chat.clean(c.subject, 100)} · paralelo {chat.clean(c.section, 30)}." for c in sections]
        return chat.reply("Tus cursos inscritos:\n" + "\n".join(lines) if lines
                          else "No veo cursos activos asociados a tu cuenta.", "records")
    if command == "AVISOS":
        names = {c.id: chat.clean(c.subject, 100) for c in sections}
        seen = db.execute(select(AcademicNotice.title, AcademicNotice.body, AcademicNotice.section_id)
            .where(AcademicNotice.recipient_id == user_id, AcademicNotice.section_id.in_(tuple(names)),
                   AcademicNotice.source.in_(("profesor", "administrador")))
            .order_by(AcademicNotice.created_at.desc(), AcademicNotice.id.desc()).limit(4)).all()
        lines = [f"- {chat.clean(row.title, 130)} ({names[row.section_id]}): {chat.clean(row.body or '', 220)}" for row in seen]
        return chat.reply("Estos son tus avisos recientes:\n" + "\n".join(lines) if lines
                          else "No encontré avisos recientes para esa consulta.", "records")
    if picked:
        scope = scope.where(AcademicItem.section_id.in_(tuple(picked)))
    if item_id:
        scope = scope.where(AcademicItem.id == item_id)
    if command == "NOTAS":
        return chat.grade_answer(db, scope, user_id, set())
    now = datetime.now(chat.EC)
    time_window = date_window(tokens, now)
    if time_window:
        start, end = time_window
        scope = scope.where(AcademicItem.starts_at >= int(start.timestamp()),
                            AcademicItem.starts_at < int(end.timestamp()))
    if command == "AGENDA":
        scope = scope.where(AcademicItem.kind == "clase")
        if not time_window:
            scope = scope.where(AcademicItem.starts_at >= int(now.timestamp()))
        rows = db.execute(scope.order_by(AcademicItem.starts_at, AcademicItem.id).limit(7)).all()
        heading = "Tus clases programadas (hora de Ecuador):"
        if not rows:
            return chat.reply("No encontré clases programadas para ese periodo.", "records")
        return chat.reply(heading + "\n" + "\n".join(
            f"- {chat.clean(r.title, 130)} ({chat.clean(r.subject, 100)}): {datetime.fromtimestamp(r.starts_at, chat.EC):%d/%m/%Y %H:%M}."
            for r in rows), "records", rows)
    done = (
        select(AcademicSubmission.item_id).where(AcademicSubmission.user_id == user_id, AcademicSubmission.item_id == AcademicItem.id).exists()
        | select(AcademicGrade.item_id).where(AcademicGrade.user_id == user_id, AcademicGrade.item_id == AcademicItem.id).exists()
        | select(MilEvidence.item_id).where(MilEvidence.user_id == user_id, MilEvidence.item_id == AcademicItem.id,
                                             MilEvidence.status != "RECHAZADA").exists()
    )
    scope = scope.where(AcademicItem.kind.in_(ASSESSMENTS))
    if tokens & {"entregadas", "entregados", "enviadas", "enviados", "entregue", "envie"}:
        scope = scope.where(done)
        status = "entregadas"
    else:
        scope = scope.where(~done)
        status = "pendientes"
    if tokens & {"vencidas", "vencidos", "atrasadas", "atrasados", "atrasada"}:
        scope = scope.where(AcademicItem.starts_at < int(now.timestamp()))
    rows = db.execute(scope.order_by(case((AcademicItem.starts_at.is_(None), 2),
                            (AcademicItem.starts_at < int(now.timestamp()), 1), else_=0),
                            AcademicItem.starts_at, AcademicItem.id).limit(9)).all()
    if not rows:
        return chat.reply(f"No encontré asignaciones {status} que coincidan con esa consulta.", "records")
    more = len(rows) > 8
    rows = rows[:8]
    lines = []
    for r in rows:
        deadline = datetime.fromtimestamp(r.starts_at, chat.EC) if r.starts_at is not None else None
        when = deadline.strftime("%d/%m/%Y %H:%M") if deadline else "Sin fecha publicada"
        if deadline and deadline < now and status == "pendientes":
            when += " (atrasada)"
        lines.append(f"- {chat.clean(r.title, 130)} ({chat.clean(r.subject, 100)}): {when}.")
    return chat.reply(f"Tus asignaciones {status} (hora de Ecuador):\n" + "\n".join(lines) +
                        ("\nHay más resultados en Mis entregas." if more else ""), "records", rows)


def handle(db, store, user, question, previous=None, item_id=None):
    tokens = chat.words(question)
    plan = model_plan(question, previous)
    proposed = [p.strip() for p in (plan or "").split("+") if p.strip() in COMMANDS]
    known = reliable_intent(question)
    explicit = explicit_tools(question)
    is_followup = previous and len(question.split()) <= 12 and re.match(r"^(?:[¿?\s]*y\b|[¿?\s]*ahora\b|[¿?\s]*[sS]olo\b)", chat.plain(question))
    if not known and is_followup and not chat.FOLLOW_UP.search(chat.plain(question)):
        known = reliable_intent(previous)
        explicit = explicit_tools(previous)
        if not date_window(tokens, datetime.now(chat.EC)) and not tokens & {"atrasadas", "entregadas", "vencidas", "pendientes"}:
            tokens |= chat.words(previous) & {"hoy", "manana", "semana", "proxima", "siguiente"}
    identified = bool(re.search(r"\b(?:quien eres|como te llamas|tu funcion|que eres|para que sirves)\b", chat.plain(question)))
    if (known == "GUIA" or identified or (not known and not explicit and "GUIA" in proposed)):
        return chat.reply("Soy Nora, la asistente académica del portal. Puedo consultar tus asignaciones, fechas, "
                          "clases, avisos, notas y docentes, además de explicarte el material publicado. "
                          "Solo leo la información disponible en tu cuenta.")
    if not explicit and known:
        explicit = [known]
    elif known in PAGE_MAP and known not in explicit:
        explicit.append(known)
    # The planner handles indirect language and can request several reads;
    # explicit requests are not dropped if the model chooses only one.
    commands = list(dict.fromkeys(explicit or proposed))[:3]
    commands = [cmd for cmd in commands if cmd in PAGE_MAP]
    if not commands:
        return None
    if "NOTAS" in commands and re.search(r"\b(?:companero|companera|ajenas?|de otro|de otra)\b", chat.plain(question)):
        return chat.reply("No puedo consultar notas de otras personas.")
    sections = db.scalars(select(PilotSection).where(PilotSection.id.in_(
        section_scope(["estudiante"], user.id))).order_by(PilotSection.subject, PilotSection.id).limit(100)).all()
    picked = matching_sections(question, sections)
    if not picked and is_followup:
        picked = matching_sections(previous, sections)
    visible_sections = [c for c in sections if not picked or c.id in picked]
    scope = chat.item_scope(db, store, user)
    if item_id:
        # Full-course questions must not inherit the currently opened task.
        if not re.search(r"\b(?:todas|todos|mis materias|mis cursos)\b", chat.plain(question)):
            scope = scope.where(AcademicItem.id == item_id)
    parts = []
    if {"DOCENTES", "NOTAS"} & set(commands):
        parts.append(course_directory(db, scope, user.id, visible_sections, "NOTAS" in commands, "DOCENTES" in commands))
    for command in commands:
        if command not in {"DOCENTES", "NOTAS"}:
            parts.append(lookup(db, scope, user.id, command, tokens, None, sections, picked))
    output = chat.reply("\n\n".join(part["reply"] for part in parts), "records")
    output["sources"] = list({r["id"]: r for part in parts for r in part["sources"]}.values())[:12]
    output["action"] = {"page": PAGE_MAP[commands[0]], "label": SECTION_NAMES[commands[0]]}
    output["lookup"] = "model" if set(commands).issubset(proposed) else "portal"
    return output
