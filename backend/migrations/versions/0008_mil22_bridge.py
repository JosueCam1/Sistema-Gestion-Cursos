"""Map native SQL Server admissions records to the academic portal."""


from alembic import op
import sqlalchemy as sa

revision = "0008_mil22_bridge"
down_revision = "0007_whatsapp_link"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("mil22_source", sa.Column("key", sa.Integer, primary_key=True, autoincrement=False),
                    sa.Column("label", sa.String(80), nullable=False))
    op.create_table("mil22_links",
                    sa.Column("entity", sa.String(20), primary_key=True),
                    sa.Column("source_id", sa.Integer, primary_key=True, autoincrement=False),
                    sa.Column("portal_id", sa.Integer, nullable=False),
                    sa.UniqueConstraint("entity", "portal_id", name="uq_mil22_portal"))
    op.create_table("mil22_courses",
                    sa.Column("section_id", sa.Integer, sa.ForeignKey("wa_pilot_sections.id"), primary_key=True),
                    sa.Column("program_id", sa.Integer, sa.ForeignKey("programs.id"), nullable=False),
                    sa.Column("source_call_id", sa.Integer, nullable=False),
                    sa.Column("code", sa.Unicode(30), nullable=False),
                    sa.Column("call_name", sa.Unicode(120), nullable=False),
                    sa.Column("deadline", sa.Date, nullable=False),
                    sa.Column("requirements", sa.UnicodeText, nullable=False))
    op.create_table("mil22_enrollments",
                    sa.Column("section_id", sa.Integer, sa.ForeignKey("wa_pilot_sections.id"), primary_key=True),
                    sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), primary_key=True),
                    sa.Column("source_id", sa.Integer, nullable=False, unique=True),
                    sa.Column("status", sa.String(25), nullable=False),
                    sa.Column("risk", sa.String(10), nullable=False),
                    sa.Column("progress", sa.Numeric(5, 2), nullable=False),
                    sa.Column("grade", sa.Numeric(5, 2), nullable=False),
                    sa.Column("open_alerts", sa.Integer, nullable=False),
                    sa.Column("latest_contact", sa.Date))
    op.create_table("mil22_tutors",
                    sa.Column("section_id", sa.Integer, sa.ForeignKey("wa_pilot_sections.id"), primary_key=True),
                    sa.Column("student_id", sa.Integer, sa.ForeignKey("users.id"), primary_key=True),
                    sa.Column("tutor_id", sa.Integer, sa.ForeignKey("users.id"), primary_key=True))
    op.create_table("mil22_activities",
                    sa.Column("item_id", sa.Integer, sa.ForeignKey("academic_items.id"), primary_key=True),
                    sa.Column("weight", sa.Numeric(5, 2), nullable=False),
                    sa.Column("source_type", sa.String(20), nullable=False),
                    sa.Column("requires_pdf", sa.Boolean, nullable=False))

    op.create_table("mil22_evidence",
                    sa.Column("item_id", sa.Integer, sa.ForeignKey("academic_items.id"), primary_key=True),
                    sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), primary_key=True),
                    sa.Column("source_id", sa.Integer, nullable=False, unique=True),
                    sa.Column("status", sa.String(20), nullable=False),
                    sa.Column("grade", sa.Numeric(5, 2)))
    op.create_table("academic_submission_files",
                    sa.Column("item_id", sa.Integer, primary_key=True),
                    sa.Column("user_id", sa.Integer, primary_key=True),
                    sa.Column("filename", sa.Unicode(160), nullable=False),
                    sa.Column("data", sa.LargeBinary, nullable=False),
                    sa.ForeignKeyConstraint(["item_id", "user_id"],
                                            ["academic_submissions.item_id", "academic_submissions.user_id"]))


def downgrade():
    for name in ("academic_submission_files", "mil22_evidence", "mil22_activities", "mil22_tutors", "mil22_enrollments", "mil22_courses", "mil22_links", "mil22_source"):
        op.drop_table(name)
