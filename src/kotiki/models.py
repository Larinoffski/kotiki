"""SQLAlchemy Core table definitions for the first release."""

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB

metadata = MetaData()

players = Table(
    "players",
    metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    Column("name", String, nullable=False),
    Column("team", String, nullable=False),
    Column("session_expires_at", DateTime(timezone=True), nullable=False),
    Column("last_placed_at", DateTime(timezone=True), nullable=True),
)

cats = Table(
    "cats",
    metadata,
    Column("x", Integer, primary_key=True),
    Column("y", Integer, primary_key=True),
    Column("color", String, nullable=False),
    Column("team", String, nullable=False),
    Column(
        "player_id",
        Uuid(as_uuid=True),
        ForeignKey("players.id", name="fk_cats_player_id_players"),
        nullable=False,
    ),
    Column("event_id", Uuid(as_uuid=True), nullable=True),
    Column(
        "placed_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    ),
)

outbox = Table(
    "outbox",
    metadata,
    Column("event_id", Uuid(as_uuid=True), primary_key=True),
    Column("tenant_id", String(128), nullable=False),
    Column("subject_id", String(128), nullable=False),
    Column("meter", String(64), nullable=False),
    Column("quantity", BigInteger, nullable=False),
    Column("occurred_at", DateTime(timezone=True), nullable=False),
    Column("status", String(16), nullable=False, server_default="pending"),
    Column("attempts", Integer, nullable=False, server_default="0"),
    CheckConstraint(
        "quantity BETWEEN 0 AND 9007199254740991", name="ck_outbox_quantity_range"
    ),
    CheckConstraint("status IN ('pending', 'sent', 'failed')", name="ck_outbox_status"),
    CheckConstraint("attempts >= 0", name="ck_outbox_attempts_nonnegative"),
)

Index(
    "ix_outbox_pending_occurred_at",
    outbox.c.occurred_at,
    postgresql_where=outbox.c.status == "pending",
)

kafka_outbox = Table(
    "kafka_outbox",
    metadata,
    Column("event_id", Uuid(as_uuid=True), primary_key=True),
    Column("topic", String, nullable=False),
    Column("partition_key", String, nullable=False),
    Column("payload", JSONB, nullable=False),
)
