"""Cuentas, roles, sesiones y programas."""
from alembic import op
import sqlalchemy as sa

revision = "0001_session_programs"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "users",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("email", sa.Unicode(254), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("name", sa.Unicode(160), nullable=False),
        sa.Column("active", sa.Boolean, nullable=False),
    )
    roles = op.create_table("roles", sa.Column("name", sa.String(32), primary_key=True))
    op.bulk_insert(roles, [
        {"name": "administrador"}, {"name": "coordinador"},
        {"name": "tutor"}, {"name": "postulante"},
    ])
    op.create_table(
        "user_roles",
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("role", sa.String(32), sa.ForeignKey("roles.name"), primary_key=True),
    )
    op.create_table(
        "login_sessions",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("expires_at", sa.BigInteger, nullable=False),
    )
    op.create_index("ix_sessions_expiration", "login_sessions", ["expires_at"])
    op.create_table(
        "programs",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("code", sa.String(32), nullable=False, unique=True),
        sa.Column("name", sa.Unicode(160), nullable=False),
        sa.Column("description", sa.Unicode(1000), nullable=False),
        sa.Column("active", sa.Boolean, nullable=False),
    )


def downgrade():
    op.drop_table("programs")
    op.drop_index("ix_sessions_expiration", table_name="login_sessions")
    op.drop_table("login_sessions")
    op.drop_table("user_roles")
    op.drop_table("roles")
    op.drop_table("users")
