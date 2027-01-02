"""Tests for reusable timestamp detection helpers."""

from datetime import datetime, timezone

from microgallery.timestamps import TimestampDetector, TimestampHumanizer


def utc(*args: int) -> datetime:
    """Build a UTC datetime for assertions."""
    return datetime(*args, tzinfo=timezone.utc)


def test_timestamp_detector_parses_supported_formats() -> None:
    """Compact, extended, date, and year-month formats are recognized."""
    detector = TimestampDetector()

    assert detector.find(["pics-20270101T181829Z-1.zip"]) == [
        utc(2027, 1, 1, 18, 18, 29)
    ]
    assert detector.find(["2024-03-05T10:20:30Z"]) == [
        utc(2024, 3, 5, 10, 20, 30)
    ]
    assert detector.find(["scan-2024-03-05.jpg"]) == [utc(2024, 3, 5)]
    assert detector.find(["2006-04"]) == [utc(2006, 4, 1)]


def test_timestamp_detector_deduplicates_overlapping_matches() -> None:
    """A date prefix of a full timestamp is not counted twice."""
    detector = TimestampDetector()

    assert detector.find(["2024-01-02T03:04:05Z"]) == [
        utc(2024, 1, 2, 3, 4, 5)
    ]
    assert detector.find(["20240102T030405Z"]) == [
        utc(2024, 1, 2, 3, 4, 5)
    ]


def test_timestamp_detector_averages_all_items() -> None:
    """Average timestamps are computed across all matching filenames."""
    detector = TimestampDetector()

    average = detector.average(
        [
            "pics-20270101T000000Z-a.zip",
            "pics-20270103T000000Z-b.zip",
        ]
    )

    assert average == utc(2027, 1, 2)


def test_timestamp_detector_ignores_invalid_dates() -> None:
    """Invalid numeric date candidates are ignored."""
    detector = TimestampDetector()

    assert detector.find(["photo-20241399-01.jpg"]) == []


def test_timestamp_humanizer_formats_month_and_year() -> None:
    """Detected timestamps render as a readable month and year."""
    assert TimestampHumanizer().month_year(utc(2006, 4, 15)) == "April 2006"
