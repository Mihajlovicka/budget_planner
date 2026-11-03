from decimal import Decimal

from .models import DebtMonthResult
from .money import Money, round_money


def accrue_interest(target, active=True):
    start = target.extra["balance"]
    interest = (
        round_money(start * target.extra["monthlyRate"]) if active else Decimal(0)
    )
    target.extra.update(
        balanceStart=start, interestThisMonth=interest, paidThisMonth=Decimal(0)
    )
    target.extra["balance"] += interest
    target.extra["totalInterestAccrued"] += interest
    target.current = target.target - target.extra["balance"]


def step_debt(target):
    currency = target.currency
    start = target.extra["balanceStart"]
    end = target.extra["balance"]
    return DebtMonthResult(
        target.name,
        Money(start, currency),
        Money(target.extra["paidThisMonth"], currency),
        Money(end, currency),
        start > 0 and end == 0,
        Money(target.extra["interestThisMonth"], currency),
    )
