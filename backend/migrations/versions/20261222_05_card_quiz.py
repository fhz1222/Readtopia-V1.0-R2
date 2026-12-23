import sqlalchemy as sa
from alembic import op

revision = "20261222_05"
down_revision = "20261221_04"


def upgrade():
    op.add_column("knowledge_cards", sa.Column("quiz", sa.Text()))


def downgrade():
    with op.batch_alter_table("knowledge_cards") as batch:
        batch.drop_column("quiz")
