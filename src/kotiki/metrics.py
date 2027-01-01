"""Prometheus exposition for committed placements and the metering outbox."""

from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass, field
from itertools import accumulate
from time import process_time

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

PROMETHEUS_CONTENT_TYPE = "text/plain; version=0.0.4"
KAFKA_OUTBOX_PHASE_SECONDS = "kotiki_kafka_outbox_phase_seconds"
KAFKA_OUTBOX_BUCKETS = (0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2, 5)
PENDING_OUTBOX = text("""
    SELECT count(*),
           GREATEST(0, EXTRACT(EPOCH FROM statement_timestamp() - min(occurred_at)))
    FROM outbox
    WHERE status = 'pending'
""")


@dataclass
class KafkaOutboxHistogram:
    buckets: list[int] = field(
        default_factory=lambda: [0] * (len(KAFKA_OUTBOX_BUCKETS) + 1)
    )
    total_seconds: float = 0

    def observe(self, seconds: float) -> None:
        self.buckets[bisect_left(KAFKA_OUTBOX_BUCKETS, seconds)] += 1
        self.total_seconds += seconds

    def exposition(self, phase: str) -> list[str]:
        name = KAFKA_OUTBOX_PHASE_SECONDS
        lines = [
            f'{name}_bucket{{phase="{phase}",le="{bound}"}} {count}'
            for bound, count in zip(
                (*KAFKA_OUTBOX_BUCKETS, "+Inf"), accumulate(self.buckets), strict=True
            )
        ]
        lines.append(f'{name}_sum{{phase="{phase}"}} {self.total_seconds:.9f}')
        lines.append(f'{name}_count{{phase="{phase}"}} {sum(self.buckets)}')
        return lines


class GameMetrics:
    """Track completed placements in the app process and scrape queue state."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine
        self._placements = {"red": 0, "blue": 0}
        self._kafka_outbox_phases: defaultdict[str, KafkaOutboxHistogram] = defaultdict(
            KafkaOutboxHistogram
        )

    def record_placement(self, team: str) -> None:
        """Count one successful placement after the transaction commits."""
        self._placements[team] += 1

    def record_kafka_outbox_publish(self, phases: dict[str, float]) -> None:
        """Record phase durations for a published and committed outbox row."""
        for phase, seconds in phases.items():
            self._kafka_outbox_phases[phase].observe(seconds)

    async def exposition(self) -> str:
        """Return current metrics in the Prometheus text format."""
        async with self._engine.connect() as connection:
            result = await connection.execute(PENDING_OUTBOX)
            pending, age = result.one()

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
                "# HELP process_cpu_seconds_total CPU time used by the app process.",
                "# TYPE process_cpu_seconds_total counter",
                f"process_cpu_seconds_total {process_time():.6f}",
                "# HELP kotiki_outbox_pending_events Placements awaiting metering.",
                "# TYPE kotiki_outbox_pending_events gauge",
                f"kotiki_outbox_pending_events {pending}",
                (
                    "# HELP kotiki_outbox_oldest_pending_age_seconds Age of the oldest "
                    "placement awaiting metering."
                ),
                "# TYPE kotiki_outbox_oldest_pending_age_seconds gauge",
                f"kotiki_outbox_oldest_pending_age_seconds {age:.6f}",
            ]
        )
        if self._kafka_outbox_phases:
            lines.extend(
                [
                    (
                        f"# HELP {KAFKA_OUTBOX_PHASE_SECONDS} Phase durations for "
                        "successful Kafka outbox publishes."
                    ),
                    f"# TYPE {KAFKA_OUTBOX_PHASE_SECONDS} histogram",
                ]
            )
            for phase, histogram in self._kafka_outbox_phases.items():
                lines.extend(histogram.exposition(phase))
        return "\n".join(lines) + "\n"
