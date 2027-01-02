"""Months and card rounds. A round ends on the card's cut-off day and is named after that month."""
from calendar import monthrange
from datetime import date, timedelta

from config import CARD_CUTOFF_DAY


def shift(month: str, by: int) -> str:
    n = int(month[:4]) * 12 + int(month[5:7]) - 1 + by
    return f"{n // 12:04d}-{n % 12 + 1:02d}"


def round_of(day: str) -> str:
    return day[:7] if date.fromisoformat(day).day <= CARD_CUTOFF_DAY else shift(day[:7], 1)


def month_days(month: str) -> tuple[str, str]:
    """First and last day of a calendar month."""
    return f"{month}-01", f"{month}-{monthrange(int(month[:4]), int(month[5:7]))[1]:02d}"


def bounds(month: str) -> tuple[str, str]:
    """First and last day of a round."""
    previous_end = date.fromisoformat(f"{shift(month, -1)}-{CARD_CUTOFF_DAY:02d}")
    return (previous_end + timedelta(days=1)).isoformat(), f"{month}-{CARD_CUTOFF_DAY:02d}"


def pay_day(month: str) -> str:
    """The owner pays a round on the day after it closes."""
    return bounds(shift(month, 1))[0]
