"""Minimal data-quality gate for one delivered site-day. Pure functions.

Peak alerts are only as good as the data. This scores each delivery (completeness, estimated
share, gaps, suspect spikes) and grades it, so a glitch or a hole cannot silently produce a
false BREACH or hide a real one. Deliberately small: no ML, no root-cause analysis.
"""
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from app import config
from app.services.demand import day_window

MISSING = "MISSING"
ESTIMATED = "ESTIMATED"


def elapsed_blocks(day: date, tz: str, now: datetime) -> int:
    """Blocks of `day` that have fully ended by `now`: 96 for a past day, fewer for today, 0 for the future."""
    start, end = day_window(tz, day)
    if now >= end:
        return config.BLOCKS_PER_DAY
    if now <= start:
        return 0
    return int((now - start) / timedelta(minutes=config.INTERVAL_MINUTES))


def is_day_complete(day: date, tz: str, now: datetime) -> bool:
    return now >= day_window(tz, day)[1]


def find_spikes(kvas: list[float | None], warn_kva: float, factor: float = config.SPIKE_FACTOR) -> set[int]:
    """Indexes of isolated implausible readings.

    A block is suspect when it is above the site's warning level AND more than `factor` times
    the average of its neighbours. A real sustained rise has high neighbours, so it is not flagged.
    At the day's edges or next to a missing block, the one available neighbour is used;
    with no usable neighbour nothing can be judged, so the block is not flagged.
    """
    suspect = set()
    for i, kva in enumerate(kvas):
        if kva is None or kva <= warn_kva:
            continue
        neighbours = [kvas[j] for j in (i - 1, i + 1) if 0 <= j < len(kvas) and kvas[j] is not None]
        if neighbours and kva > factor * (sum(neighbours) / len(neighbours)):
            suspect.add(i)
    return suspect


@dataclass(frozen=True)
class QualityMetrics:
    expected: int
    valid: int       # OK + ESTIMATED: a value was delivered
    estimated: int
    missing: int
    longest_gap: int  # longest run of consecutive MISSING blocks
    suspect: int

    @property
    def completeness(self) -> float:
        return self.valid / self.expected if self.expected else 1.0


def quality_metrics(statuses: list[str], suspect: set[int]) -> QualityMetrics:
    """`statuses` holds one validation status per expected block, in time order."""
    longest = run = 0
    for s in statuses:
        run = run + 1 if s == MISSING else 0
        longest = max(longest, run)
    missing = statuses.count(MISSING)
    return QualityMetrics(
        expected=len(statuses),
        valid=len(statuses) - missing,
        estimated=statuses.count(ESTIMATED),
        missing=missing,
        longest_gap=longest,
        suspect=len(suspect),
    )


def grade(m: QualityMetrics) -> str:
    """GOOD / FAIR / POOR (OWNER DECISION thresholds in config.py).

    GOOD: completeness >= GRADE_GOOD_MIN_COMPLETENESS (95%) and no suspect reading.
    POOR: completeness < GRADE_POOR_BELOW_COMPLETENESS (80%) or at least GRADE_POOR_MIN_SUSPECT
          (1) suspect reading: either can make the day's peak wrong.
    FAIR: anything in between.
    Estimated share is reported but not graded: estimated values are still the provider's best value.
    """
    if m.completeness < config.GRADE_POOR_BELOW_COMPLETENESS or m.suspect >= config.GRADE_POOR_MIN_SUSPECT:
        return "POOR"
    if m.completeness >= config.GRADE_GOOD_MIN_COMPLETENESS:
        return "GOOD"
    return "FAIR"
