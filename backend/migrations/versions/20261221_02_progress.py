import sqlalchemy as sa
from alembic import op

revision = "20261221_02"
down_revision = "20261221_01"


def upgrade():
    op.create_table(
        "reading_progress",
        sa.Column("sha", sa.String(64), sa.ForeignKey("books.sha", ondelete="CASCADE"), primary_key=True),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("top", sa.Float(), nullable=False),
        sa.Column("left", sa.Float(), nullable=False),
        sa.Column("updated", sa.String(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )


def downgrade():
    op.drop_table("reading_progress")
