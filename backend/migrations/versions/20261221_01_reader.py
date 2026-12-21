import sqlalchemy as sa
from alembic import op

revision = "20261221_01"
down_revision = None


def upgrade():
    op.create_table(
        "books",
        sa.Column("sha", sa.String(64), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(3), nullable=False),
    )
    op.create_table(
        "pages",
        sa.Column("sha", sa.String(64), sa.ForeignKey("books.sha", ondelete="CASCADE"), primary_key=True),
        sa.Column("page", sa.Integer(), primary_key=True),
        sa.Column("version", sa.Text(), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
    )
    op.create_table(
        "anchors",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("sha", sa.String(64), sa.ForeignKey("books.sha", ondelete="CASCADE"), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.UniqueConstraint("sha", "payload"),
    )


def downgrade():
    op.drop_table("anchors")
    op.drop_table("pages")
    op.drop_table("books")
