from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Dict, Optional, Tuple

D = Decimal
CENTS = Decimal("0.01")


def d(value) -> Decimal:
    return D(str(value))


def round_money(value: Decimal) -> Decimal:
    return value.quantize(CENTS, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Money:
    value: Decimal
    currency: str

    def __post_init__(self):
        object.__setattr__(self, "value", d(self.value))

    def __add__(self, other: "Money") -> "Money":

        if other.currency != self.currency:
            raise ValueError(
                f"Cannot add {self.currency} and {other.currency} directly; "
                f"use an ExchangeRateTable to convert first."
            )
        return Money(self.value + other.value, self.currency)

    def __sub__(self, other: "Money") -> "Money":
        if other.currency != self.currency:
            raise ValueError(
                f"Cannot subtract {other.currency} from {self.currency} directly; "
                f"use an ExchangeRateTable to convert first."
            )
        return Money(self.value - other.value, self.currency)

    def __str__(self) -> str:
        return f"{round_money(self.value)} {self.currency}"


class ExchangeRateTable:
    "Currency-aware money values and conversion."

    def __init__(self, base_currency: Optional[str] = None):
        self.base_currency = base_currency
        self._rates: Dict[Tuple[str, str], Decimal] = {}

    def add_rate(self, frm: str, to: str, rate) -> None:
        rate = d(rate)
        self._rates[(frm, to)] = rate
        if rate != 0:
            self._rates.setdefault((to, frm), D(1) / rate)

    def rate(self, frm: str, to: str) -> Optional[Decimal]:
        if frm == to:
            return D(1)
        pending = [(frm, D(1))]
        visited = {frm}
        for currency, accumulated in pending:
            for (source, destination), rate in self._rates.items():
                if source != currency or destination in visited:
                    continue
                combined = accumulated * rate
                if destination == to:
                    return combined
                visited.add(destination)
                pending.append((destination, combined))
        return None

    def can_convert(self, frm: str, to: str) -> bool:
        return self.rate(frm, to) is not None

    def convert(self, amount: Decimal, frm: str, to: str) -> Optional[Decimal]:
        r = self.rate(frm, to)
        if r is None:
            return None
        return amount * r

    def convert_money(self, money: Money, to: str) -> Optional[Money]:
        converted = self.convert(money.value, money.currency, to)
        if converted is None:
            return None
        return Money(round_money(converted), to)

    def to_base(self, money: Money) -> Optional[Money]:
        if self.base_currency is None:
            return None
        return self.convert_money(money, self.base_currency)


@dataclass
class MoneyBag:

    totals: Dict[str, Decimal] = field(default_factory=dict)

    def add(self, money: Money) -> None:
        self.totals[money.currency] = (
            self.totals.get(money.currency, D(0)) + money.value
        )

    def subtract(self, money: Money) -> None:
        self.totals[money.currency] = (
            self.totals.get(money.currency, D(0)) - money.value
        )

    def get(self, currency: str) -> Decimal:
        return self.totals.get(currency, D(0))

    def set(self, currency: str, value: Decimal) -> None:
        self.totals[currency] = value

    def currencies(self):
        return list(self.totals.keys())

    def as_money_list(self):
        return [Money(v, c) for c, v in self.totals.items()]

    def total_in_base(self, fx: ExchangeRateTable) -> Optional[Decimal]:
        if fx.base_currency is None:
            return None
        total = D(0)
        for currency, value in self.totals.items():
            converted = fx.convert(value, currency, fx.base_currency)
            if converted is None:
                return None
            total += converted
        return total

    def copy(self) -> "MoneyBag":
        return MoneyBag(dict(self.totals))


def total_in_currency(bag, currency, fx):
    total = D(0)
    for source, amount in bag.totals.items():
        converted = fx.convert(amount, source, currency)
        if converted is None:
            from .exceptions import SemanticError

            raise SemanticError(f"Missing exchange rate {source} -> {currency}.")
        total += converted
    return total
