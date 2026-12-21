"""Create the transactional outbox for Kafka events."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "kafka_outbox",
        sa.Column("event_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("topic", sa.String(), nullable=False),
        sa.Column("partition_key", sa.String(), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("event_id", name="pk_kafka_outbox"),
    )


def downgrade() -> None:
    op.drop_table("kafka_outbox")
