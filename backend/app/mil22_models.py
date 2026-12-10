"""Links between the native admissions data and the connected academic portal."""
from sqlalchemy import UnicodeText, Date, ForeignKey, ForeignKeyConstraint, Integer, LargeBinary, Numeric, String, Unicode, UniqueConstraint
from datetime import date
from decimal import Decimal
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class MilSource(Base):
    __tablename__ = "mil22_source"
    key: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    label: Mapped[str] = mapped_column(String(80))


class MilLink(Base):
    __tablename__ = "mil22_links"
    __table_args__ = (UniqueConstraint("entity", "portal_id", name="uq_mil22_portal"),)
    entity: Mapped[str] = mapped_column(String(20), primary_key=True)
    source_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    portal_id: Mapped[int] = mapped_column(Integer)


class MilCourse(Base):
    __tablename__ = "mil22_courses"
    section_id: Mapped[int] = mapped_column(ForeignKey("wa_pilot_sections.id"), primary_key=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id"))
    source_call_id: Mapped[int] = mapped_column(Integer)
    code: Mapped[str] = mapped_column(Unicode(30))
    call_name: Mapped[str] = mapped_column(Unicode(120))
    deadline: Mapped[date] = mapped_column(Date)
    requirements: Mapped[str] = mapped_column(UnicodeText)


class MilEnrollment(Base):
    __tablename__ = "mil22_enrollments"
    section_id: Mapped[int] = mapped_column(ForeignKey("wa_pilot_sections.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    source_id: Mapped[int] = mapped_column(Integer, unique=True)
    status: Mapped[str] = mapped_column(String(25))
    risk: Mapped[str] = mapped_column(String(10))
    progress: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    grade: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    open_alerts: Mapped[int]
    latest_contact: Mapped[date | None] = mapped_column(Date)


class MilTutor(Base):
    __tablename__ = "mil22_tutors"
    section_id: Mapped[int] = mapped_column(ForeignKey("wa_pilot_sections.id"), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    tutor_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)


class MilActivity(Base):
    __tablename__ = "mil22_activities"
    item_id: Mapped[int] = mapped_column(ForeignKey("academic_items.id"), primary_key=True)
    weight: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    source_type: Mapped[str] = mapped_column(String(20))
    requires_pdf: Mapped[bool]


class MilEvidence(Base):
    __tablename__ = "mil22_evidence"
    item_id: Mapped[int] = mapped_column(ForeignKey("academic_items.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    source_id: Mapped[int] = mapped_column(Integer, unique=True)
    status: Mapped[str] = mapped_column(String(20))
    grade: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))


class PortalEvidenceFile(Base):
    __tablename__ = "academic_submission_files"
    __table_args__ = (ForeignKeyConstraint(["item_id", "user_id"],
                                            ["academic_submissions.item_id", "academic_submissions.user_id"]),)
    item_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    filename: Mapped[str] = mapped_column(Unicode(160))
    data: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
