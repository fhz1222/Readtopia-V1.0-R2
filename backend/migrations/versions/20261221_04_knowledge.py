import sqlalchemy as sa
from alembic import op

revision = "20261221_04"
down_revision = "20261221_03"


def upgrade():
    op.create_table(
        "knowledge_cards",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("sha", sa.String(64), sa.ForeignKey("books.sha", ondelete="CASCADE"), nullable=False),
        sa.Column("source", sa.Text(), nullable=False, unique=True),
        sa.Column("anchor", sa.Text(), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("due", sa.String(), nullable=False),
        sa.Column("interval", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("level", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("round", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("skipped", sa.String()),
        sqlite_autoincrement=True,
    )
    op.create_table(
        "card_reviews",
        sa.Column("request", sa.String(36), primary_key=True),
        sa.Column("card", sa.Integer(), sa.ForeignKey("knowledge_cards.id", ondelete="CASCADE"), nullable=False),
        sa.Column("round", sa.Integer(), nullable=False),
        sa.Column("feedback", sa.String(), nullable=False),
        sa.Column("day", sa.String(), nullable=False),
    )
    op.create_index("ix_knowledge_cards_sha", "knowledge_cards", ["sha"])
    op.create_index("ix_card_reviews_card", "card_reviews", ["card"])


def downgrade():
    op.drop_table("card_reviews")
    op.drop_table("knowledge_cards")
