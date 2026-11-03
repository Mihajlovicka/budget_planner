from decimal import Decimal

from .helper import normalize_priority
from .models import TargetSnapshot
from .money import d


def build_targets(goals, debts, fx=None):
    targets = {}
    for kind, declarations in (("goal", goals), ("debt", debts)):
        for obj in declarations:
            current = getattr(obj, "current", None)
            saved = d(current.value) if current else Decimal(0)
            if current and fx:
                saved = fx.convert(saved, current.currency, obj.amount.currency)
            interest = getattr(obj, "interest", None)
            rate = d(interest.percent) / 100 if interest else Decimal(0)
            if interest and interest.period == "annual":
                rate /= 12
            targets[obj.name] = TargetSnapshot(
                kind,
                obj.name,
                obj.amount.currency,
                saved,
                d(obj.amount.value),
                normalize_priority(obj.priority),
                extra={
                    "schedule_decl": obj.schedule,
                    "payment": obj.payment,
                    "payFrom": getattr(obj.payFrom, "accounts", []),
                    "balance": d(obj.amount.value) if kind == "debt" else Decimal(0),
                    "monthlyRate": rate,
                    "totalInterestAccrued": Decimal(0),
                    "totalPaid": Decimal(0),
                },
            )
    return targets


def apply_payment(target, amount):
    if target.kind == "debt":
        target.extra["balance"] -= amount
        target.extra["paidThisMonth"] += amount
        target.extra["totalPaid"] += amount
        target.current = target.target - target.extra["balance"]
    else:
        target.current += amount
