from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .academic_access import academic_user_roles
from .models import Program, User
from .security import current_user, db_session, require_origin

router = APIRouter(prefix="/programs", tags=["Programas"])


class ProgramInput(BaseModel):
    code: Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True,
                                           min_length=1, max_length=32,
                                           pattern=r"^[A-Za-z0-9]+(-[A-Za-z0-9]+)*$")]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""


class ProgramView(ProgramInput):
    model_config = ConfigDict(from_attributes=True)

    id: int
    active: bool


class ProgramPage(BaseModel):
    items: list[ProgramView]
    total: int


def require_program_access(user: User = Depends(current_user), db: Session = Depends(db_session)):
    if not {"administrador"}.intersection(academic_user_roles(db, user.id)):
        raise HTTPException(403, "No tienes permiso para gestionar programas.")


@router.get("", dependencies=[Depends(require_program_access)])
def list_programs(
    db: Session = Depends(db_session), offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
) -> ProgramPage:
    rows = db.scalars(select(Program).order_by(Program.id).offset(offset).limit(limit))
    return ProgramPage(
        items=[ProgramView.model_validate(row) for row in rows],
        total=db.scalar(select(func.count()).select_from(Program)),
    )


@router.post("", status_code=201, dependencies=[Depends(require_origin), Depends(require_program_access)])
def create_program(data: ProgramInput, db: Session = Depends(db_session)) -> ProgramView:
    program = Program(**data.model_dump())
    db.add(program)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if db.scalar(select(Program.id).where(Program.code == data.code)) is None:
            raise
        raise HTTPException(409, "Ya existe un programa con ese código.") from None
    return ProgramView.model_validate(program)
