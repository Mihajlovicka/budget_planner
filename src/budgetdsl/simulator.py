from dataclasses import replace
from datetime import date
from decimal import Decimal

from dateutil.relativedelta import relativedelta

from .calculations import (
    _schedule_start_date,
    _schedule_window,
    occurrence_count,
    remaining_occurrences,
)
from .debts import accrue_interest, step_debt
from .exceptions import SemanticError
from .helper import normalize_priority, priority_rank
from .models import AllocationRecord, MonthlySnapshot, SimulationResult
from .money import Money, MoneyBag, d, round_money, total_in_currency
from .planner import execute_plan
from .rules import evaluate_rules
from .semantic import (
    account_items,
    default_account,
    exchange_table,
    statements,
    validate_or_raise,
)
from .targets import apply_payment, build_targets

D = Decimal


class BudgetSimulator:
    def __init__(self, budget, validate=True):
        if validate:
            validate_or_raise(budget)
        self.budget = budget
        self.fx = exchange_table(budget)
        self.default_account = default_account(budget)
        self.plans = statements(budget, "plan")
        self.plan = self.plans[0] if self.plans else None

    def _totals(self):
        bag = MoneyBag()
        for balance in self.accounts.values():
            for currency, amount in balance.totals.items():
                bag.add(Money(amount, currency))
        return bag

    def _convert(self, amount, source, destination):
        value = self.fx.convert(amount, source, destination)
        if value is None:
            raise SemanticError(f"Missing exchange rate {source} -> {destination}.")
        return value

    def _withdraw(self, amount, currency, sources, name, kind):
        left = amount
        for source in sources:
            bag = self.accounts[source]
            account_currency = bag.currencies()[0]
            available = bag.get(account_currency)
            taken = min(left, self._convert(available, account_currency, currency))
            if taken <= 0:
                continue
            debit = self._convert(taken, currency, account_currency)
            bag.set(account_currency, max(D(0), available - debit))
            self.transactions.append(
                dict(
                    source=source,
                    target=name,
                    kind=kind,
                    source_amount=debit,
                    source_currency=account_currency,
                    amount=taken,
                    currency=currency,
                )
            )
            left -= taken
            if left <= D("0.00000001"):
                left = D(0)
                break
        return amount - left

    def _fund(self, name, kind, amount, currency, priority, sources):
        sources = sources or [self.default_account]
        funded = self._withdraw(amount, currency, sources, name, kind)
        if self.plan and priority in ("high", "must pay"):
            for cover in self.plan.coverShortfalls:
                if funded >= amount:
                    break
                if priority not in cover.priorities or cover.account in sources:
                    continue
                covered = self._withdraw(
                    amount - funded, currency, [cover.account], name, kind
                )
                if covered:
                    self.warnings.append(
                        f"WARNING: {kind} '{name}' used {covered:.2f} {currency} from savings '{cover.account}'."
                    )
                    funded += covered
        if funded + D("0.00000001") < amount:
            level = "CRITICAL" if priority == "must pay" else "WARNING"
            self.warnings.append(
                f"{level}: {kind} '{name}' shortfall {amount - funded:.2f} {currency} (paid {funded:.2f}/{amount:.2f})."
            )
        return funded

    def _pay_target(self, target, requested, percent=D(0)):
        requested = min(max(D(0), requested), target.remaining)
        funded = self._fund(
            target.name,
            target.kind,
            requested,
            target.currency,
            target.priority,
            target.extra["payFrom"],
        )
        apply_payment(target, funded)
        self.contributions.add(Money(funded, target.currency))
        self.allocations.append(
            AllocationRecord(
                target.name,
                target.kind,
                Money(funded, target.currency),
                percent,
                "allocated" if funded else "skipped",
                f"{target.name}: {funded:.2f} {target.currency}",
                requested=Money(requested, target.currency),
            )
        )

    def _payment_amount(self, spec, target):
        if spec.__class__.__name__ == "PercentOfIncome":
            return (
                total_in_currency(self.income, target.currency, self.fx)
                * d(spec.percent)
                / 100
            )
        count = occurrence_count(target.extra["schedule_decl"], self.month, self.start)
        return self._convert(d(spec.value) * count, spec.currency, target.currency)

    def _contribute(self, target):
        schedule = target.extra["schedule_decl"]
        count = occurrence_count(schedule, self.month, self.start)
        payment = target.extra["payment"]
        if payment:
            amount = self._payment_amount(payment.spec, target)
        else:
            occurrences = remaining_occurrences(schedule, self.month, self.start)
            if not occurrences:
                if not target.extra.get("missingPaymentNotice"):
                    self.warnings.append(
                        f"WARNING: {target.kind} '{target.name}' needs a payment, plan allocation or schedule deadline."
                    )
                    target.extra["missingPaymentNotice"] = True
                return
            amount = target.remaining * D(count) / D(occurrences)
        self._pay_target(target, round_money(amount))

    def _allocate(self, allocation):
        name = allocation.target
        target = self.targets.get(name)
        if hasattr(allocation, "spec"):
            self._pay_target(
                target, round_money(self._payment_amount(allocation.spec, target))
            )
            return
        currency = target.currency if target else self.accounts[name].currencies()[0]
        sources = (target.extra["payFrom"] if target else []) or [self.default_account]
        basis = self.income if allocation.basis == "income" else MoneyBag()
        if allocation.basis == "remaining":
            for source in sources:
                for cur, amount in self.accounts[source].totals.items():
                    basis.add(Money(amount, cur))
        amount = round_money(
            total_in_currency(basis, currency, self.fx) * d(allocation.percent) / 100
        )
        if target:
            self._pay_target(target, amount, d(allocation.percent))
        elif name != self.default_account:
            funded = self._withdraw(
                amount, currency, [self.default_account], name, "account"
            )
            self.accounts[name].add(Money(funded, currency))
            self.allocations.append(
                AllocationRecord(
                    name,
                    "account",
                    Money(funded, currency),
                    d(allocation.percent),
                    "allocated" if funded else "skipped",
                    f"Transfer to {name}: {funded:.2f} {currency}",
                )
            )
            if funded < amount:
                self.warnings.append(
                    f"WARNING: transfer to '{name}' shortfall {amount - funded:.2f} {currency}."
                )

    def _eligible(self, target):
        return (
            not target.is_complete
            and occurrence_count(target.extra["schedule_decl"], self.month, self.start)
            > 0
        )

    def run(self, start_date: date, months=None):
        months = 12 if months is None else months
        if (
            not isinstance(months, int)
            or isinstance(months, bool)
            or not 1 <= months <= 1200
        ):
            raise SemanticError("Months must be an integer between 1 and 1200.")
        self.start = start_date.date() if hasattr(start_date, "date") else start_date
        self.accounts = {
            item.name: MoneyBag({item.amount.currency: d(item.amount.value)})
            for item in account_items(self.budget)
        }
        if not self.accounts:
            self.accounts = {"Operating": MoneyBag({self.fx.base_currency: D(0)})}
        self.targets = build_targets(
            statements(self.budget, "goal"), statements(self.budget, "debt"), self.fx
        )
        initial_accounts = {
            name: dict(bag.totals) for name, bag in self.accounts.items()
        }
        reported_rules = set()
        snapshots = []
        for self.month in range(1, months + 1):
            self.transactions, self.warnings, self.allocations = [], [], []
            self.income, self.contributions = MoneyBag(), MoneyBag()
            month_date = self.start.replace(day=1) + relativedelta(
                months=self.month - 1
            )
            for income in statements(self.budget, "income"):
                count = occurrence_count(income.schedule, self.month, self.start)
                amount = d(income.amount.value) * count
                if not count:
                    continue
                currency = income.amount.currency
                destination = (
                    getattr(income.payTo, "account", None) or self.default_account
                )
                dest_currency = self.accounts[destination].currencies()[0]
                credited = self._convert(amount, currency, dest_currency)
                self.accounts[destination].add(Money(credited, dest_currency))
                self.income.add(Money(amount, currency))
                self.transactions.append(
                    dict(
                        source=income.name,
                        target=destination,
                        kind="income",
                        source_amount=amount,
                        source_currency=currency,
                        amount=credited,
                        currency=dest_currency,
                    )
                )
            expenses, categories, expense_details = MoneyBag(), {}, []
            for expense in sorted(
                statements(self.budget, "expense"),
                key=lambda e: priority_rank(e.priority),
            ):
                count = occurrence_count(expense.schedule, self.month, self.start)
                if not count:
                    continue
                required = d(expense.amount.value) * count
                currency = expense.amount.currency
                priority = normalize_priority(expense.priority)
                before = len(self.transactions)
                paid = self._fund(
                    expense.name,
                    "expense",
                    required,
                    currency,
                    priority,
                    getattr(expense.payFrom, "accounts", []),
                )
                expenses.add(Money(paid, currency))
                categories.setdefault(expense.category.name, MoneyBag()).add(
                    Money(paid, currency)
                )
                expense_details.append(
                    dict(
                        name=expense.name,
                        category=expense.category.name,
                        priority=priority,
                        currency=currency,
                        planned=required,
                        paid=paid,
                        shortfall=required - paid,
                        sources=[dict(t) for t in self.transactions[before:]],
                    )
                )
            for target in self.targets.values():
                if target.kind == "debt":
                    anchor = _schedule_start_date(
                        target.extra["schedule_decl"], self.start
                    )
                    accrue_interest(
                        target, anchor < month_date + relativedelta(months=1)
                    )
            execute_plan(
                self.plan,
                self.targets,
                self.month,
                self._allocate,
                self._contribute,
                self._eligible,
            )
            remaining = self._totals()
            rules = evaluate_rules(
                statements(self.budget, "rule"),
                statements(self.budget, "limit"),
                self.income,
                expenses,
                categories,
                self.targets,
                remaining,
                self.fx,
                reported_rules,
            )
            for limit in statements(self.budget, "limit"):
                basis = self.income if limit.basis == "income" else expenses
                allowed = (
                    total_in_currency(basis, self.fx.base_currency, self.fx)
                    * d(limit.percent)
                    / 100
                )
                spent = total_in_currency(
                    categories.get(limit.category.name, MoneyBag()),
                    self.fx.base_currency,
                    self.fx,
                )
                if spent > allowed:
                    self.warnings.append(
                        f"WARNING: category {limit.category.name} exceeds its limit by {spent - allowed:.2f} {self.fx.base_currency}."
                    )
            for target in self.targets.values():
                schedule = target.extra["schedule_decl"]
                end = _schedule_window(
                    schedule, _schedule_start_date(schedule, self.start)
                )
                if (
                    end
                    and end < month_date + relativedelta(months=1)
                    and not target.is_complete
                    and not target.extra.get("deadlineNotice")
                ):
                    self.warnings.append(
                        f"WARNING: {target.kind} '{target.name}' deadline reached; {target.remaining:.2f} {target.currency} remains."
                    )
                    target.extra["deadlineNotice"] = True
            self._plan_advice(expenses)
            copies = [replace(t, extra=dict(t.extra)) for t in self.targets.values()]
            snapshots.append(
                MonthlySnapshot(
                    index=self.month,
                    date=month_date,
                    label=month_date.strftime("%Y-%m"),
                    income=dict(self.income.totals),
                    expenses=dict(expenses.totals),
                    remaining=dict(remaining.totals),
                    category_spending={
                        k: dict(v.totals) for k, v in categories.items()
                    },
                    goals=[t for t in copies if t.kind == "goal"],
                    debts=[t for t in copies if t.kind == "debt"],
                    debt_details=[
                        step_debt(t) for t in self.targets.values() if t.kind == "debt"
                    ],
                    allocations=self.allocations,
                    rules=rules,
                    recommendations=[],
                    warnings=self.warnings,
                    accounts={
                        name: dict(bag.totals) for name, bag in self.accounts.items()
                    },
                    income_in_base=self.income.total_in_base(self.fx),
                    expenses_in_base=expenses.total_in_base(self.fx),
                    remaining_in_base=remaining.total_in_base(self.fx),
                    contributions_in_base=self.contributions.total_in_base(self.fx),
                    expense_details=expense_details,
                    transactions=self.transactions,
                )
            )
        return SimulationResult(
            self.budget.name,
            self.fx.base_currency,
            snapshots,
            self.start,
            initial_accounts,
        )

    def _plan_advice(self, expenses):
        if not self.plan:
            return
        base = self.fx.base_currency
        savings_rate = self.plan.savingsRate
        if savings_rate:
            saved = sum(
                (
                    self._convert(t["amount"], t["currency"], base)
                    for t in self.transactions
                    if t["kind"] == "goal"
                ),
                D(0),
            )
            savings_accounts = {
                a.name for a in account_items(self.budget) if a.isSavings
            }
            saved += sum(
                (
                    self._convert(t["amount"], t["currency"], base)
                    for t in self.transactions
                    if t["kind"] == "account" and t["target"] in savings_accounts
                ),
                D(0),
            )
            expected = (
                total_in_currency(self.income, base, self.fx)
                * d(savings_rate.percent)
                / 100
            )
            if saved < expected:
                self.warnings.append(
                    f"WARNING: savingsRate target shortfall {expected - saved:.2f} {base}."
                )
        limit = self.plan.discretionaryLimit
        if limit:
            spent = sum(
                (
                    self._convert(t["amount"], t["currency"], base)
                    for t in self.transactions
                    if t["kind"] == "expense"
                    and any(
                        e.name == t["target"]
                        and normalize_priority(e.priority) in ("medium", "low")
                        for e in statements(self.budget, "expense")
                    )
                ),
                D(0),
            )
            basis = self.income if limit.basis == "income" else self._totals()
            allowed = total_in_currency(basis, base, self.fx) * d(limit.percent) / 100
            if spent > allowed:
                self.warnings.append(
                    f"WARNING: discretionaryLimit exceeded by {spent - allowed:.2f} {base}."
                )


def run_simulation(budget, start_date, months=None):
    return BudgetSimulator(budget).run(start_date, months)
