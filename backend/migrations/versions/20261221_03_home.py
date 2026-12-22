import json

import sqlalchemy as sa
from alembic import op

revision = "20261221_03"
down_revision = "20261221_02"

INITIAL = {
    "balance": 10,
    "inventory": {"sunflower": 1, "carrot": 1, "flowers": 0, "carrots": 0},
    "plots": [None] * 6,
    "animals": {"mochi": 0, "moss": 0, "blue": 0},
    "reading": 0,
    "carry": 0,
    "companion": None,
    "companion_seconds": 0,
    "companion_day": None,
    "bookmark_owned": False,
    "bookmark_style": "plain",
    "bookmark_wait": None,
    "lease": None,
}


def upgrade():
    state = op.create_table(
        "home_state",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("payload", sa.Text(), nullable=False),
    )
    op.bulk_insert(state, [{"id": 1, "payload": json.dumps(INITIAL)}])
    op.create_table(
        "home_events",
        sa.Column("key", sa.String(), primary_key=True),
        sa.Column("day", sa.String(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("delta", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("detail", sa.Text()),
    )
    op.create_index("home_events_daily", "home_events", ["day", "kind"])


def downgrade():
    op.drop_table("home_events")
    op.drop_table("home_state")
