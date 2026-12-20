"""Prometheus exposition for committed placements and the metering outbox."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

PROMETHEUS_CONTENT_TYPE = "text/plain; version=0.0.4"
PENDING_OUTBOX = text("""
    SELECT count(*), min(occurred_at), statement_timestamp()
    FROM outbox
    WHERE status = 'pending'
""")


class GameMetrics:
    """Track completed placements in the app process and scrape queue state."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine
        self._placements = {"red": 0, "blue": 0}

    def record_placement(self, team: str) -> None:
        """Count one successful placement after the transaction commits."""
        self._placements[team] += 1

    async def exposition(self) -> str:
        """Return current metrics in the Prometheus text format."""
        async with self._engine.connect() as connection:
            result = await connection.execute(PENDING_OUTBOX)
            pending, oldest, sampled_at = result.one()

        age = max(0.0, (sampled_at - oldest).total_seconds()) if oldest else 0.0
        lines = [
            "# HELP kotiki_cat_placements_total Committed cat placements by team.",
            "# TYPE kotiki_cat_placements_total counter",
        ]
        lines.extend(
            f'kotiki_cat_placements_total{{team="{team}"}} {total}'
            for team, total in self._placements.items()
        )
        lines.extend(
            [
                "# HELP kotiki_outbox_pending_events Placements awaiting metering.",
                "# TYPE kotiki_outbox_pending_events gauge",
                f"kotiki_outbox_pending_events {pending}",
                "# HELP kotiki_outbox_oldest_pending_age_seconds Age of the oldest "
                "placement awaiting metering.",
                "# TYPE kotiki_outbox_oldest_pending_age_seconds gauge",
                f"kotiki_outbox_oldest_pending_age_seconds {age:.6f}",
            ]
        )
        return "\n".join(lines) + "\n"
