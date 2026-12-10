"""Materiales, respuestas y recordatorios vinculados a actividades."""
from alembic import op
import sqlalchemy as sa

revision = "0005_academic_delivery"
down_revision = "0004_academic_roles"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("academic_items", sa.Column("deleted", sa.Boolean, nullable=False, server_default=sa.false()))
    op.add_column("wa_pilot_activities", sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.true()))
    op.add_column("wa_pilot_activities", sa.Column("academic_item_id", sa.Integer))
    with op.batch_alter_table("wa_pilot_activities") as batch:
        batch.create_foreign_key("fk_reminder_academic_item", "academic_items", ["academic_item_id"], ["id"])
    op.create_table(
        "academic_files",
        sa.Column("item_id", sa.Integer, sa.ForeignKey("academic_items.id"), primary_key=True),
        sa.Column("filename", sa.Unicode(160), nullable=False),
        sa.Column("media_type", sa.String(32), nullable=False),
        sa.Column("data", sa.LargeBinary, nullable=False),
    )
    op.create_table(
        "academic_submissions",
        sa.Column("item_id", sa.Integer, sa.ForeignKey("academic_items.id"), primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("body", sa.UnicodeText, nullable=False),
        sa.Column("submitted_at", sa.BigInteger, nullable=False),
    )


def downgrade():
    op.drop_table("academic_submissions")
    op.drop_table("academic_files")
    with op.batch_alter_table("wa_pilot_activities") as batch:
        batch.drop_constraint("fk_reminder_academic_item", type_="foreignkey")
        batch.drop_column("academic_item_id")
        batch.drop_column("enabled")
    op.drop_column("academic_items", "deleted")
