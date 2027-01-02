"""Reusable timestamp detection and humanization helpers."""

from __future__ import annotations

import calendar
import re
from abc import ABC, abstractmethod
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone


@dataclass(frozen=True)
class TimestampMatch:
    """A timestamp extracted from a span of text."""

    timestamp: datetime
    start: int
    end: int


class TimestampFormat(ABC):
    """Extract timestamps from text in one supported format."""

    @abstractmethod
    def find(self, text: str) -> list[TimestampMatch]:
        """Return all timestamp matches in the text."""


class RegexTimestampFormat(TimestampFormat):
    """Base class for regex-driven timestamp formats."""

    pattern: str = ""

    def __init__(self) -> None:
        self._regex = re.compile(self.pattern, re.IGNORECASE)

    @abstractmethod
    def _parse(self, match: re.Match[str]) -> datetime | None:
        """Convert a regex match into a UTC timestamp."""

    def find(self, text: str) -> list[TimestampMatch]:
        matches: list[TimestampMatch] = []
        for match in self._regex.finditer(text):
            try:
                timestamp = self._parse(match)
            except ValueError:
                continue
            if timestamp is not None:
                matches.append(
                    TimestampMatch(timestamp, match.start(), match.end())
                )
        return matches


class IsoTimestampFormat(RegexTimestampFormat):
    """Parse extended ISO-like timestamps such as 2027-01-01T18:18:29Z."""

    pattern = (
        r"(?<!\d)"
        r"(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?"
        r"(?:Z|[+-]\d{2}:\d{2})?)"
        r"(?!\d)"
    )

    def _parse(self, match: re.Match[str]) -> datetime | None:
        value = match.group(1).upper()
        if value.endswith("Z"):
            value = value[:-1] + "+00:00"
        timestamp = datetime.fromisoformat(value)
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        return timestamp.astimezone(timezone.utc)


class CompactTimestampFormat(RegexTimestampFormat):
    """Parse compact timestamps such as 20270101T181829Z."""

    pattern = (
        r"(?<!\d)"
        r"(\d{4})(\d{2})(\d{2})[T_](\d{2})(\d{2})(\d{2})Z?"
        r"(?!\d)"
    )

    def _parse(self, match: re.Match[str]) -> datetime | None:
        parts = [int(part) for part in match.groups()]
        return datetime(*parts, tzinfo=timezone.utc)


class DateTimestampFormat(RegexTimestampFormat):
    """Parse date timestamps such as 2027-01-01."""

    pattern = r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)"

    def _parse(self, match: re.Match[str]) -> datetime | None:
        year, month, day = (int(part) for part in match.groups())
        return datetime(year, month, day, tzinfo=timezone.utc)


class CompactDateTimestampFormat(RegexTimestampFormat):
    """Parse compact date timestamps such as 20270101."""

    pattern = r"(?<!\d)(\d{4})(\d{2})(\d{2})(?!\d)"

    def _parse(self, match: re.Match[str]) -> datetime | None:
        year, month, day = (int(part) for part in match.groups())
        return datetime(year, month, day, tzinfo=timezone.utc)


class YearMonthTimestampFormat(RegexTimestampFormat):
    """Parse year-month timestamps such as 2006-04."""

    pattern = r"(?<!\d)(\d{4})-(\d{2})(?!\d)"

    def _parse(self, match: re.Match[str]) -> datetime | None:
        year, month = (int(part) for part in match.groups())
        return datetime(year, month, 1, tzinfo=timezone.utc)


DEFAULT_TIMESTAMP_FORMATS: tuple[TimestampFormat, ...] = (
    IsoTimestampFormat(),
    CompactTimestampFormat(),
    DateTimestampFormat(),
    CompactDateTimestampFormat(),
    YearMonthTimestampFormat(),
)


class TimestampDetector:
    """Find and average timestamps embedded in text inputs."""

    def __init__(
        self, formats: Sequence[TimestampFormat] | None = None
    ) -> None:
        self._formats = tuple(
            formats if formats is not None else DEFAULT_TIMESTAMP_FORMATS
        )

    def find(self, texts: Iterable[str]) -> list[datetime]:
        """Return all unique timestamp matches across the texts."""
        timestamps: list[datetime] = []
        for text in texts:
            timestamps.extend(self._find_in_text(text))
        return timestamps

    def average(self, texts: Iterable[str]) -> datetime | None:
        """Return the average timestamp across all matches, if any."""
        timestamps = self.find(texts)
        if not timestamps:
            return None
        reference = datetime(1970, 1, 1, tzinfo=timezone.utc)
        seconds = sum(
            (timestamp - reference).total_seconds()
            for timestamp in timestamps
        )
        return reference + timedelta(seconds=seconds / len(timestamps))

    def _find_in_text(self, text: str) -> list[datetime]:
        matches: list[TimestampMatch] = []
        for timestamp_format in self._formats:
            matches.extend(timestamp_format.find(text))
        # Prefer longer matches so a date prefix is not counted twice.
        matches.sort(key=lambda match: (-(match.end - match.start), match.start))
        selected: list[TimestampMatch] = []
        for candidate in matches:
            if all(
                candidate.end <= chosen.start or candidate.start >= chosen.end
                for chosen in selected
            ):
                selected.append(candidate)
        selected.sort(key=lambda match: match.start)
        return [match.timestamp for match in selected]


class TimestampHumanizer:
    """Render detected timestamps for display."""

    def month_year(self, value: datetime) -> str:
        """Return a humanized month and year label."""
        return f"{calendar.month_name[value.month]} {value.year}"
