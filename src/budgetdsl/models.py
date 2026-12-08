"Data structures for simulation results."

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Dict, List, Optional

from .money import Money


@dataclass
class TargetSnapshot:
    "Unified view of a Goal or a Debt at a point in the simulation."

    kind: str
    name: str
    currency: str
    current: Decimal
    target: Decimal
    priority: str = "low"
    extra: Dict = field(default_factory=dict)

    @property
    def remaining(self) -> Decimal:
        return max(
            Decimal(0),
            self.extra["balance"]
            if self.kind == "debt"
            else self.target - self.current,
        )

    @property
    def progress_pct(self) -> Decimal:
        if self.target == 0:
            return Decimal(100)
        pct = (self.current / self.target) * Decimal(100)
        return max(Decimal(0), min(Decimal(100), pct))

    @property
    def is_complete(self) -> bool:
        return self.remaining == 0


@dataclass
class AllocationRecord:
    target: str
    kind: str
    amount: Optional[Money]
    percent: Decimal
    status: str
    reason: str
    requested: Optional[Money] = None


@dataclass
class RuleFire:
    name: str
    active: bool
    messages: List[str] = field(default_factory=list)


@dataclass
class DebtMonthResult:
    name: str
    balance_start: Money
    payment_made: Money
    balance_end: Money
    paid_off_this_month: bool
    interest: Optional[Money] = None


@dataclass
class MonthlySnapshot:
    index: int
    date: date
    label: str
    income: Dict[str, Decimal]
    expenses: Dict[str, Decimal]
    remaining: Dict[str, Decimal]
    category_spending: Dict[str, Dict[str, Decimal]]
    goals: List[TargetSnapshot]
    debts: List[TargetSnapshot]
    debt_details: List[DebtMonthResult]
    allocations: List[AllocationRecord]
    rules: List[RuleFire]
    recommendations: List[str]
    remaining_in_base: Optional[Decimal] = None
    income_in_base: Optional[Decimal] = None
    expenses_in_base: Optional[Decimal] = None
    contributions_in_base: Optional[Decimal] = None
    warnings: List[str] = field(default_factory=list)
    accounts: Dict[str, Dict[str, Decimal]] = field(default_factory=dict)
    expense_details: List[dict] = field(default_factory=list)
    transactions: List[dict] = field(default_factory=list)


@dataclass
class SimulationResult:
    budget_name: str
    base_currency: Optional[str]
    months: List[MonthlySnapshot]
    start_date: date
    initial_accounts: Dict[str, Dict[str, Decimal]] = field(default_factory=dict)

    def goal_completion_month(self, goal_name: str) -> Optional[int]:
        for snap in self.months:
            for g in snap.goals:
                if g.name == goal_name and g.is_complete:
                    return snap.index
        return None

    def goal_completion_planned_month(self, goal_name: str) -> Optional[int]:
        from .calculations import schedule_deadline_month_index

        for goal in self.final.goals:
            if goal.name == goal_name:
                return schedule_deadline_month_index(
                    goal.extra.get("schedule_decl"), self.start_date
                )
        return None

    def debt_payoff_month(self, debt_name: str) -> Optional[int]:
        for snap in self.months:
            for d in snap.debts:
                if d.name == debt_name and d.is_complete:
                    return snap.index
        return None

    @property
    def final(self) -> MonthlySnapshot:
        return self.months[-1]
