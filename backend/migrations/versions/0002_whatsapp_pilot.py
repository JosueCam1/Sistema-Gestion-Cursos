"""Datos provisionales del piloto local de WhatsApp."""
from alembic import op
import sqlalchemy as sa

revision = "0002_whatsapp_pilot"
down_revision = "0001_session_programs"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "wa_pilot_sections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("subject", sa.Unicode(100), nullable=False),
        sa.Column("section", sa.Unicode(40), nullable=False),
        sa.Column("term", sa.Unicode(40), nullable=False),
        sa.Column("tutor", sa.Unicode(120), nullable=False),
        sa.Column("invite_url", sa.String(255)),
        sa.UniqueConstraint("subject", "section", "term"),
    )
    op.create_table(
        "wa_pilot_enrollments",
        sa.Column("section_id", sa.Integer(), sa.ForeignKey("wa_pilot_sections.id"), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), primary_key=True),
    )
    op.create_table(
        "wa_pilot_contacts",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("number", sa.String(16), nullable=False, unique=True),
        sa.Column("opted_in", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "wa_pilot_activities",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("section_id", sa.Integer(), sa.ForeignKey("wa_pilot_sections.id"), nullable=False),
        sa.Column("title", sa.Unicode(160), nullable=False),
        sa.Column("due_on", sa.Date(), nullable=False),
        sa.Column("reminder_on", sa.Date(), nullable=False),
    )
    op.create_index("ix_wa_pilot_activities_section_id", "wa_pilot_activities", ["section_id"])
    op.create_index("ix_wa_pilot_activities_reminder_on", "wa_pilot_activities", ["reminder_on"])
    op.create_table(
        "wa_pilot_notices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("activity_id", sa.Integer(), sa.ForeignKey("wa_pilot_activities.id"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("body", sa.Unicode(500), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("provider_id", sa.String(255)),
        sa.UniqueConstraint("activity_id", "user_id"),
    )
    op.create_index("ix_wa_pilot_notices_status", "wa_pilot_notices", ["status"])
    op.create_index("ux_wa_pilot_notices_provider_id", "wa_pilot_notices", ["provider_id"],
                    unique=True, mssql_where=sa.text("provider_id IS NOT NULL"))


    op.create_table(
        "wa_pilot_inbound",
        sa.Column("message_id", sa.String(255), primary_key=True),
    )


def downgrade():
    op.drop_table("wa_pilot_inbound")
    op.drop_table("wa_pilot_notices")
    op.drop_table("wa_pilot_activities")
    op.drop_table("wa_pilot_contacts")
    op.drop_table("wa_pilot_enrollments")
    op.drop_table("wa_pilot_sections")
