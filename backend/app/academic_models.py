from sqlalchemy import BigInteger, Boolean, ForeignKey, LargeBinary, String, Unicode, UnicodeText
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class TeachingAssignment(Base):
    __tablename__ = "academic_teachers"

    section_id: Mapped[int] = mapped_column(ForeignKey("wa_pilot_sections.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)


class AcademicItem(Base):
    __tablename__ = "academic_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    section_id: Mapped[int] = mapped_column(ForeignKey("wa_pilot_sections.id"), index=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("academic_items.id"))
    kind: Mapped[str] = mapped_column(String(24))
    title: Mapped[str] = mapped_column(Unicode(160))
    body: Mapped[str] = mapped_column(UnicodeText)
    starts_at: Mapped[int | None] = mapped_column(BigInteger)
    published: Mapped[bool] = mapped_column(Boolean, default=False)
    deleted: Mapped[bool] = mapped_column(Boolean, default=False)


class AcademicComment(Base):
    __tablename__ = "academic_comments"

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("academic_items.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    body: Mapped[str] = mapped_column(UnicodeText)
    created_at: Mapped[int] = mapped_column(BigInteger)


class AcademicNotice(Base):
    __tablename__ = "academic_inbox"

    id: Mapped[int] = mapped_column(primary_key=True)
    section_id: Mapped[int] = mapped_column(ForeignKey("wa_pilot_sections.id"))
    sender_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    recipient_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    source: Mapped[str] = mapped_column(String(24))
    title: Mapped[str] = mapped_column(Unicode(160))
    body: Mapped[str] = mapped_column(UnicodeText)
    created_at: Mapped[int] = mapped_column(BigInteger)


class AcademicGrade(Base):
    __tablename__ = "academic_grades"

    item_id: Mapped[int] = mapped_column(ForeignKey("academic_items.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    score: Mapped[int]
    rubric: Mapped[str] = mapped_column(UnicodeText)
    feedback: Mapped[str] = mapped_column(UnicodeText)


class AcademicAttendance(Base):
    __tablename__ = "academic_attendance"

    item_id: Mapped[int] = mapped_column(ForeignKey("academic_items.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    status: Mapped[str] = mapped_column(String(16))


class AcademicCover(Base):
    __tablename__ = "academic_covers"

    section_id: Mapped[int] = mapped_column(ForeignKey("wa_pilot_sections.id"), primary_key=True)
    proposed_url: Mapped[str | None] = mapped_column(Unicode(500))
    approved_url: Mapped[str | None] = mapped_column(Unicode(500))


class AcademicFile(Base):
    __tablename__ = "academic_files"

    item_id: Mapped[int] = mapped_column(ForeignKey("academic_items.id"), primary_key=True)
    filename: Mapped[str] = mapped_column(Unicode(160))
    media_type: Mapped[str] = mapped_column(String(32))
    data: Mapped[bytes] = mapped_column(LargeBinary)


class AcademicSubmission(Base):
    __tablename__ = "academic_submissions"

    item_id: Mapped[int] = mapped_column(ForeignKey("academic_items.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    body: Mapped[str] = mapped_column(UnicodeText)
    submitted_at: Mapped[int] = mapped_column(BigInteger)