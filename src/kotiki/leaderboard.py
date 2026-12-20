"""Current UTC leaderboard totals backed by metering usage."""

from asyncio import Lock
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from time import monotonic
from typing import Literal

from pydantic import BaseModel

from kotiki.metering_usage import MeteringUsageClient

type LeaderboardPeriod = Literal["hour", "day", "week"]
CACHE_TTL_SECONDS = 5


class TeamTotals(BaseModel):
    """Cat placements per team in the selected period."""

    red: int
    blue: int


class LeaderboardSnapshot(BaseModel):
    """Public totals for the current UTC hour, day, or Monday-based week."""

    period: LeaderboardPeriod
    teams: TeamTotals


class Leaderboard:
    """Fetch team totals and briefly cache complete results for each period."""

    def __init__(self, usage: MeteringUsageClient) -> None:
        self._usage = usage
        self._locks: defaultdict[LeaderboardPeriod, Lock] = defaultdict(Lock)
        self._cache: dict[LeaderboardPeriod, tuple[datetime, float, TeamTotals]] = {}
        self._cache_generation = 0

    def invalidate(self) -> None:
        """Discard cached totals after Gohl accepts a placement batch."""
        self._cache_generation += 1
        self._cache.clear()

    async def current(self, period: LeaderboardPeriod) -> TeamTotals:
        """Return both teams' totals using the same Gohl interval."""
        async with self._locks[period]:
            start, end, granularity = current_interval(period, datetime.now(UTC))
            cached = self._cache.get(period)
            if cached is not None:
                cached_start, expires_at, totals = cached
                if cached_start == start and monotonic() < expires_at:
                    return totals

            generation = self._cache_generation
            totals = TeamTotals(
                red=await self._usage.total_quantity(
                    tenant_id="red", from_=start, to=end, granularity=granularity
                ),
                blue=await self._usage.total_quantity(
                    tenant_id="blue", from_=start, to=end, granularity=granularity
                ),
            )
            if generation == self._cache_generation:
                self._cache[period] = (start, monotonic() + CACHE_TTL_SECONDS, totals)
            return totals


def current_interval(
    period: LeaderboardPeriod, now: datetime
) -> tuple[datetime, datetime, str]:
    """Return the enclosing UTC range and its supported Gohl granularity."""
    if period == "hour":
        start = now.replace(minute=0, second=0, microsecond=0)
        return start, start + timedelta(hours=1), "hour"

    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "day":
        return day_start, day_start + timedelta(days=1), "day"

    week_start = day_start - timedelta(days=day_start.weekday())
    return week_start, week_start + timedelta(days=7), "day"
