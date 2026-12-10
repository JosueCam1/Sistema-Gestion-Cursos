"""Add the distinct coordinator role for the native admissions module."""

from alembic import op

revision = "0009_native_coordinator"
down_revision = "0008_mil22_bridge"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("INSERT INTO roles (name) VALUES ('coordinador')")


def downgrade():
    op.execute("DELETE FROM user_roles WHERE role = 'coordinador'")
    op.execute("DELETE FROM roles WHERE name = 'coordinador'")
