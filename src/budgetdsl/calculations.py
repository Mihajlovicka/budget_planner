from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Dict, List, Tuple

from dateutil.relativedelta import relativedelta

from .money import Money, MoneyBag, d


def _parse_date(value):
    if value is None:
        return None
    if hasattr(value, "date"):
        value = value.date()
    text = str(value).strip().strip('"')
    if not text:
        return None
    return date.fromisoformat(text)


def _schedule_start_date(schedule, reference_start_date: date) -> date:
    if schedule is None:
        return reference_start_date
    start = getattr(schedule, "start", None)
    if start is None:
        return reference_start_date
    parsed = _parse_date(getattr(start, "date", None))
    return parsed or reference_start_date


def _schedule_end_date(schedule):
    if schedule is None:
        return None
    end = getattr(schedule, "end", None)
    if end is None:
        return None
    return _parse_date(getattr(end, "date", None))


def _schedule_duration_end(schedule, start_date: date):
    if schedule is None:
        return None
    end = getattr(schedule, "end", None)
    if end is None:
        return None
    duration = getattr(end, "duration", None)
    if duration is None:
        return None
    n = int(getattr(duration, "n", None) or 0)
    unit = str(getattr(duration, "unit", ""))
    if n <= 0:
        return start_date
    if unit in ("month", "months"):
        return start_date + relativedelta(months=n)
    if unit in ("year", "years"):
        return start_date + relativedelta(years=n)
    if unit in ("week", "weeks"):
        return start_date + relativedelta(weeks=n)
    return None


def _advance_by_unit(current: date, step: int, unit: str) -> date:
    if unit in ("month", "months"):
        return current + relativedelta(months=step)
    if unit in ("year", "years"):
        return current + relativedelta(years=step)
    if unit in ("week", "weeks"):
        return current + relativedelta(weeks=step)
    return current


def _schedule_window(schedule, start_date: date):
    until_date = _schedule_end_date(schedule)
    duration_end = _schedule_duration_end(schedule, start_date)
    if until_date is not None and duration_end is not None:
        return min(until_date, duration_end)
    return until_date or duration_end


def _occurrence_is_allowed(occurrence_date: date, schedule, start_date: date) -> bool:
    if schedule is None:
        return True
    window_end = _schedule_window(schedule, start_date)
    if window_end is not None and occurrence_date > window_end:
        return False
    duration_end = _schedule_duration_end(schedule, start_date)
    if duration_end is not None and occurrence_date >= duration_end:
        return False
    return True


def schedule_occurrences(
    schedule,
    start_date: date,
    *,
    month_start: date | None = None,
    month_end: date | None = None,
    respect_deadline: bool = True,
) -> List[date]:
    if schedule is None:
        return []

    start_date = _parse_date(start_date)
    anchor = _parse_date(_schedule_start_date(schedule, start_date))
    if month_start is not None:
        month_start = _parse_date(month_start)
    if month_end is not None:
        month_end = _parse_date(month_end)
    frequency = getattr(schedule, "frequency", None)
    if frequency is not None and getattr(frequency, "interval", None) is None:
        allowed = (
            _occurrence_is_allowed(anchor, schedule, anchor)
            if respect_deadline
            else True
        )
        if month_start is not None and month_end is not None:
            return [anchor] if month_start <= anchor < month_end and allowed else []
        return [anchor] if allowed else []
    interval = getattr(frequency, "interval", None)
    step = int(interval.n or 1) if interval else 1
    unit = str(interval.unit) if interval else "month"
    if step <= 0:
        raise ValueError("Schedule interval must be positive.")

    if month_start is None:
        month_start = start_date
    if month_end is None:
        month_end = start_date + relativedelta(months=120)

    limit = _schedule_window(schedule, anchor) if respect_deadline else None
    if limit is not None:
        month_end = min(month_end, limit + relativedelta(days=1))

    occurrences: List[date] = []
    current = anchor
    occurrence_index = 0
    while current < month_end:
        allowed = (
            _occurrence_is_allowed(current, schedule, anchor)
            if respect_deadline
            else True
        )
        if current >= month_start and allowed:
            occurrences.append(current)
        occurrence_index += 1
        current = _advance_by_unit(anchor, step * occurrence_index, unit)
        if limit is not None and current > limit:
            break
    return occurrences


def _month_window(simulation_start_date: date, month_index: int):
    simulation_start_date = _parse_date(simulation_start_date)
    month_start = simulation_start_date.replace(day=1)
    month_start = month_start + relativedelta(months=month_index - 1)
    month_end = month_start + relativedelta(months=1)
    return month_start, month_end


def is_active(schedule, month_index: int, simulation_start_date: date) -> bool:
    if schedule is None:
        return True
    simulation_start_date = _parse_date(simulation_start_date)
    month_start, month_end = _month_window(simulation_start_date, month_index)
    return bool(
        schedule_occurrences(
            schedule,
            simulation_start_date,
            month_start=month_start,
            month_end=month_end,
        )
    )


def is_active_ignoring_deadline(
    schedule, month_index: int, simulation_start_date: date
) -> bool:
    if schedule is None:
        return True
    simulation_start_date = _parse_date(simulation_start_date)
    month_start, month_end = _month_window(simulation_start_date, month_index)
    return bool(
        schedule_occurrences(
            schedule,
            simulation_start_date,
            month_start=month_start,
            month_end=month_end,
            respect_deadline=False,
        )
    )


def occurrence_count(schedule, month_index: int, simulation_start_date: date) -> int:
    if schedule is None:
        return 1
    simulation_start_date = _parse_date(simulation_start_date)
    month_start, month_end = _month_window(simulation_start_date, month_index)
    return len(
        schedule_occurrences(
            schedule,
            simulation_start_date,
            month_start=month_start,
            month_end=month_end,
        )
    )


def occurrence_count_ignoring_deadline(
    schedule, month_index: int, simulation_start_date: date
) -> int:
    if schedule is None:
        return 1
    simulation_start_date = _parse_date(simulation_start_date)
    month_start, month_end = _month_window(simulation_start_date, month_index)
    return len(
        schedule_occurrences(
            schedule,
            simulation_start_date,
            month_start=month_start,
            month_end=month_end,
            respect_deadline=False,
        )
    )


def deadline_has_passed(
    schedule, month_index: int, simulation_start_date: date
) -> bool:
    if schedule is None:
        return False
    return is_active_ignoring_deadline(
        schedule, month_index, simulation_start_date
    ) and not is_active(schedule, month_index, simulation_start_date)


def remaining_occurrences(schedule, month_index: int, simulation_start_date: date):
    if schedule is None:
        return None
    simulation_start_date = _parse_date(simulation_start_date)
    anchor = _schedule_start_date(schedule, simulation_start_date)
    window_end = _schedule_window(schedule, anchor)
    if window_end is None:
        return None
    month_start, _ = _month_window(simulation_start_date, month_index)
    occurrences = schedule_occurrences(
        schedule,
        simulation_start_date,
        month_start=month_start,
        month_end=window_end + relativedelta(days=1),
    )
    return len(occurrences)


def total_scheduled_occurrences(schedule, simulation_start_date: date):
    "Calculate scheduled occurrences."
    if schedule is None:
        return None
    simulation_start_date = _parse_date(simulation_start_date)
    anchor = _schedule_start_date(schedule, simulation_start_date)
    window_end = _schedule_window(schedule, anchor)
    if window_end is None:
        return None
    occurrences = schedule_occurrences(
        schedule,
        simulation_start_date,
        month_start=anchor,
        month_end=window_end + relativedelta(days=1),
    )
    return len(occurrences)


def schedule_deadline_month_index(schedule, simulation_start_date: date):
    if schedule is None:
        return None
    simulation_start_date = _parse_date(simulation_start_date)
    anchor = _schedule_start_date(schedule, simulation_start_date)
    window_end = _schedule_window(schedule, anchor)
    if window_end is None:
        return None
    if _schedule_duration_end(schedule, anchor) is not None:
        window_end -= relativedelta(days=1)
    sim_month_start = simulation_start_date.replace(day=1)
    delta = (window_end.year - sim_month_start.year) * 12 + (
        window_end.month - sim_month_start.month
    )
    return delta + 1


def monthly_incomes(incomes, month_index: int, simulation_start_date: date) -> MoneyBag:
    bag = MoneyBag()
    for income in incomes:
        count = occurrence_count(
            getattr(income, "schedule", None), month_index, simulation_start_date
        )
        if count:
            bag.add(Money(d(income.amount.value) * count, str(income.amount.currency)))
    return bag


def monthly_expenses(
    expenses, month_index: int, simulation_start_date: date
) -> Tuple[MoneyBag, Dict[str, MoneyBag]]:
    bag = MoneyBag()
    by_category: Dict[str, MoneyBag] = {}

    for expense in expenses:
        schedule = getattr(expense, "schedule", None)
        count = occurrence_count(schedule, month_index, simulation_start_date)
        if not count:
            continue
        money = Money(d(expense.amount.value) * count, str(expense.amount.currency))
        bag.add(money)
        category = expense.category.name
        by_category.setdefault(category, MoneyBag())
        by_category[category].add(money)

    return bag, by_category


def basis_amount(
    basis, income_bag: MoneyBag, expense_bag: MoneyBag, currency: str
) -> Decimal:
    if str(basis) == "income":
        return income_bag.get(currency)
    return expense_bag.get(currency)
