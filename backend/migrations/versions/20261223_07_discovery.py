import sqlalchemy as sa
from alembic import op

revision = "20261223_07"
down_revision = "20261223_06"


def upgrade():
    op.create_table(
        "discovery_letters",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("sha", sa.String(64), sa.ForeignKey("books.sha", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("title_key", sa.Text(), nullable=False),
        sa.Column("hint", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("anchors", sa.Text(), nullable=False),
        sa.Column("source_key", sa.Text(), nullable=False),
        sa.Column("rule_version", sa.Integer(), nullable=False),
        sa.Column("requires_full", sa.Boolean(), nullable=False),
        sa.Column("shown_at", sa.Integer()),
        sa.UniqueConstraint("sha", "title_key"),
        sa.UniqueConstraint("sha", "source_key"),
        sqlite_autoincrement=True,
    )
    op.create_index("discovery_letters_shown", "discovery_letters", ["shown_at"])
    op.create_table(
        "discovery_full_books",
        sa.Column("sha", sa.String(64), sa.ForeignKey("books.sha", ondelete="CASCADE"), primary_key=True),
    )


def downgrade():
    op.drop_table("discovery_full_books")
    op.drop_table("discovery_letters")
