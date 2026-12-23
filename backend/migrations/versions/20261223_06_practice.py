import sqlalchemy as sa
from alembic import op

revision = "20261223_06"
down_revision = "20261222_05"


def upgrade():
    op.create_table(
        "practice_questions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("sha", sa.String(64), sa.ForeignKey("books.sha", ondelete="CASCADE"), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("selection", sa.Text(), nullable=False),
        sa.Column("question_key", sa.Text(), nullable=False),
        sa.Column("quiz", sa.Text(), nullable=False),
        sa.UniqueConstraint("sha", "source", "question_key"),
        sqlite_autoincrement=True,
    )
    op.execute("""
        INSERT INTO practice_questions (sha,source,selection,question_key,quiz)
        SELECT sha,source,json_array(json(anchor)),rtrim(json_extract(quiz,'$.question'),'？?'),quiz
        FROM knowledge_cards WHERE quiz IS NOT NULL ORDER BY id
    """)
    op.drop_column("knowledge_cards", "quiz")


def downgrade():
    op.add_column("knowledge_cards", sa.Column("quiz", sa.Text()))
    op.execute("""
        UPDATE knowledge_cards SET quiz=(
            SELECT p.quiz FROM practice_questions p
            WHERE p.sha=knowledge_cards.sha AND p.source=knowledge_cards.source ORDER BY p.id LIMIT 1
        )
    """)
    op.drop_table("practice_questions")
