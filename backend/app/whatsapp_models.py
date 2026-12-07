from datetime import date

from sqlalchemy import BigInteger, Boolean, Date, ForeignKey, Index, String, Unicode, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class PilotSection(Base):
    __tablename__ = "wa_pilot_sections"
    __table_args__ = (UniqueConstraint("subject", "section", "term"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    subject: Mapped[str] = mapped_column(Unicode(100))
    section: Mapped[str] = mapped_column(Unicode(40))
    term: Mapped[str] = mapped_column(Unicode(40))
    tutor: Mapped[str] = mapped_column(Unicode(120))
    invite_url: Mapped[str | None] = mapped_column(String(255))


class PilotEnrollment(Base):
    __tablename__ = "wa_pilot_enrollments"

    section_id: Mapped[int] = mapped_column(ForeignKey("wa_pilot_sections.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)


class PilotContact(Base):
    __tablename__ = "wa_pilot_contacts"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    number: Mapped[str] = mapped_column(String(16), unique=True)
    opted_in: Mapped[bool] = mapped_column(Boolean)
    last_link_id: Mapped[str | None] = mapped_column(String(24))


class PilotActivity(Base):
    __tablename__ = "wa_pilot_activities"

    id: Mapped[int] = mapped_column(primary_key=True)
    section_id: Mapped[int] = mapped_column(ForeignKey("wa_pilot_sections.id"), index=True)
    title: Mapped[str] = mapped_column(Unicode(160))
    due_on: Mapped[date] = mapped_column(Date)
    reminder_on: Mapped[date] = mapped_column(Date, index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    academic_item_id: Mapped[int | None] = mapped_column(
        ForeignKey("academic_items.id", name="fk_reminder_academic_item")
    )


class PilotNotice(Base):
    __tablename__ = "wa_pilot_notices"
    __table_args__ = (
        UniqueConstraint("activity_id", "user_id"),
        Index("ux_wa_pilot_notices_provider_id", "provider_id", unique=True,
              mssql_where=text("provider_id IS NOT NULL")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    activity_id: Mapped[int] = mapped_column(ForeignKey("wa_pilot_activities.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    body: Mapped[str] = mapped_column(Unicode(500))
    status: Mapped[str] = mapped_column(String(24), index=True)
    provider_id: Mapped[str | None] = mapped_column(String(255))


class PilotInbound(Base):
    __tablename__ = "wa_pilot_inbound"

    message_id: Mapped[str] = mapped_column(String(255), primary_key=True)


class PilotLink(Base):
    __tablename__ = "wa_pilot_links"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    number: Mapped[str] = mapped_column(String(16))
    digest: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[int] = mapped_column(BigInteger)
