from datetime import date
from decimal import Decimal

from .exceptions import SemanticErrorGroup
from .helper import normalize_priority
from .money import ExchangeRateTable, d


def statements(budget, kind):
    return [
        getattr(s, kind)
        for s in budget.statements
        if getattr(s, kind, None) is not None
    ]


def account_items(budget):
    return [item for block in statements(budget, "account") for item in block.items]


def default_account(budget):
    items = account_items(budget)
    return next(
        (item.name for item in items if item.isDefault),
        items[0].name if items else "Operating",
    )


def exchange_table(budget):
    base = getattr(getattr(budget, "baseCurrency", None), "currency", None)
    items = account_items(budget)
    if not base:
        amounts = [
            obj.amount
            for kind in ("income", "expense", "goal", "debt")
            for obj in statements(budget, kind)
        ]
        base = (
            items[0].amount.currency
            if items
            else (amounts[0].currency if amounts else "EUR")
        )
    fx = ExchangeRateTable(base)
    for rate in budget.exchangeRates:
        if d(rate.rate) > 0:
            fx.add_rate(getattr(rate, "from"), rate.to, rate.rate)
    return fx


def validate(budget):
    errors = []
    items = account_items(budget)
    accounts = {item.name: item for item in items}
    targets = statements(budget, "goal") + statements(budget, "debt")
    target_names = {item.name for item in targets}
    categories = [
        c for block in statements(budget, "expenseCategories") for c in block.categories
    ]
    plans = statements(budget, "plan")
    fx = exchange_table(budget)

    def unique(objects, kind):
        seen = set()
        for obj in objects:
            if obj.name in seen:
                errors.append(f"Duplicate {kind}: '{obj.name}'.")
            if not obj.name.strip():
                errors.append(f"{kind} name cannot be empty.")
            seen.add(obj.name)

    def percent(value, context):
        if not 0 <= d(value) <= 100:
            errors.append(f"{context}: percentage must be between 0 and 100.")

    def conversion(source, destination, context):
        if not fx.can_convert(source, destination):
            errors.append(
                f"{context}: missing exchange rate {source} -> {destination}."
            )

    def payment(spec, context):
        if spec.__class__.__name__ == "PercentOfIncome":
            percent(spec.percent, context)
        else:
            if d(spec.value) <= 0:
                errors.append(f"{context}: payment must be positive.")
            conversion(spec.currency, fx.base_currency, context)

    def schedule(obj):
        value = getattr(obj, "schedule", None)
        if value is None:
            return
        interval = getattr(getattr(value, "frequency", None), "interval", None)
        if interval is not None and int(interval.n or 1) <= 0:
            errors.append(f"{obj.name}: schedule interval must be positive.")
        dates = []
        for clause in (value.start, value.end):
            raw = getattr(clause, "date", None)
            if raw:
                try:
                    dates.append(date.fromisoformat(raw))
                except ValueError:
                    errors.append(f"{obj.name}: invalid date {raw}; use YYYY-MM-DD.")
        if len(dates) == 2 and dates[0] > dates[1]:
            errors.append(f"{obj.name}: schedule ends before it starts.")
        duration = getattr(value.end, "duration", None)
        if duration is not None and duration.n <= 0:
            errors.append(f"{obj.name}: schedule duration must be positive.")

    unique(items, "account")
    unique(targets, "goal/debt")
    unique(categories, "category")
    for kind in ("income", "expense", "rule", "plan"):
        unique(statements(budget, kind), kind)
    if sum(bool(item.isDefault) for item in items) > 1:
        errors.append("Only one default account is allowed.")
    if len(plans) > 1:
        errors.append("Only one plan is allowed per budget.")
    for name in target_names & accounts.keys():
        errors.append(f"'{name}' cannot name both an account and a goal/debt.")
    pairs = set()
    for rate in budget.exchangeRates:
        source, dest = getattr(rate, "from"), rate.to
        pair = frozenset((source, dest))
        if source == dest or d(rate.rate) <= 0:
            errors.append(
                "Exchange rates must be positive and connect different currencies."
            )
        if pair in pairs:
            errors.append(
                f"Duplicate exchange rate: {source}/{dest}; inverse rates are automatic."
            )
        pairs.add(pair)
    for obj in items + [
        o
        for kind in ("income", "expense", "goal", "debt")
        for o in statements(budget, kind)
    ]:
        if d(obj.amount.value) < 0 or (obj in targets and d(obj.amount.value) == 0):
            errors.append(f"{obj.name}: invalid amount.")
        conversion(obj.amount.currency, fx.base_currency, obj.name)
        schedule(obj)
        sources = getattr(getattr(obj, "payFrom", None), "accounts", [])
        destination = getattr(getattr(obj, "payTo", None), "account", None)
        for name in list(sources) + ([destination] if destination else []):
            if name not in accounts:
                errors.append(f"{obj.name}: unknown account '{name}'.")
        clause = getattr(obj, "payment", None)
        if clause:
            payment(clause.spec, obj.name)
        current = getattr(obj, "current", None)
        if current:
            conversion(current.currency, obj.amount.currency, obj.name)
            converted = fx.convert(
                d(current.value), current.currency, obj.amount.currency
            )
            if d(current.value) < 0 or (
                converted is not None and converted > d(obj.amount.value)
            ):
                errors.append(
                    f"{obj.name}: current must be between zero and the goal amount."
                )
        interest = getattr(obj, "interest", None)
        if interest and d(interest.percent) < 0:
            errors.append(f"{obj.name}: interest rate cannot be negative.")
    limits = statements(budget, "limit")
    limit_categories = set()
    for limit in limits:
        percent(limit.percent, "Category limit")
        if limit.category.name in limit_categories:
            errors.append(f"Duplicate limit: {limit.category.name}.")
        limit_categories.add(limit.category.name)
    for rule in statements(budget, "rule"):
        if not rule.whenBlocks:
            errors.append(f"{rule.name}: rule needs a when block.")
        for block in rule.whenBlocks:
            c = block.condition
            kind = c.__class__.__name__
            if not block.actions:
                errors.append(f"{rule.name}: when block needs an action.")
            if kind == "GoalProgressCondition":
                if c.target not in target_names:
                    errors.append(f"{rule.name}: unknown goal/debt {c.target}.")
                percent(c.percent, rule.name)
            elif (
                kind == "SpentVsLimit" and c.limitCategory.name not in limit_categories
            ):
                errors.append(
                    f"{rule.name}: category {c.limitCategory.name} needs a limit."
                )
            elif kind == "RemainingCondition":
                conversion(c.currency, fx.base_currency, rule.name)
                conversion(c.amount.currency, c.currency, rule.name)
    for plan in plans:
        for block in [plan] + list(plan.whenBlocks):
            seen_payments = set()
            for clause in block.payments:
                payment(clause.spec, plan.name)
                if clause.target not in target_names:
                    errors.append(
                        f"{plan.name}: payment needs a declared goal/debt target."
                    )
                if clause.target in seen_payments or any(
                    a.target == clause.target for a in block.allocations
                ):
                    errors.append(
                        f"{plan.name}: duplicate payment/allocation for {clause.target}."
                    )
                seen_payments.add(clause.target)
        for allocations in [plan.allocations] + [
            b.allocations for b in plan.whenBlocks
        ]:
            for basis in ("income", "remaining"):
                if (
                    sum(
                        (d(a.percent) for a in allocations if a.basis == basis),
                        Decimal(0),
                    )
                    > 100
                ):
                    errors.append(f"{plan.name}: allocations of {basis} exceed 100%.")
            for allocation in allocations:
                percent(allocation.percent, plan.name)
                if allocation.target not in target_names | accounts.keys():
                    errors.append(
                        f"{plan.name}: unknown allocation target {allocation.target}."
                    )
        for block in plan.whenBlocks:
            c = block.condition
            if (
                c.__class__.__name__ == "GoalCompleteCondition"
                and c.target not in target_names
            ):
                errors.append(f"{plan.name}: unknown condition target {c.target}.")
            if (
                c.__class__.__name__ == "MonthRangeCondition"
                and not 1 <= c.fromMonth <= c.toMonth
            ):
                errors.append(f"{plan.name}: invalid simulation month range.")
            if block.planPriority is not None and block.planPriority.value <= 0:
                errors.append(f"{plan.name}: block priority must be positive.")
        for attr in ("savingsRate", "discretionaryLimit"):
            clause = getattr(plan, attr, None)
            if clause:
                percent(clause.percent, plan.name)
        for cover in plan.coverShortfalls:
            item = accounts.get(cover.account)
            if item is None or not item.isSavings:
                errors.append(
                    f"{plan.name}: coverage account {cover.account} must be a declared savings account."
                )
            if any(
                normalize_priority(p) not in ("high", "must pay")
                for p in cover.priorities
            ):
                errors.append(
                    f"{plan.name}: savings coverage only supports high and must pay priorities."
                )
    return errors


def validate_or_raise(budget):
    errors = validate(budget)
    if errors:
        raise SemanticErrorGroup(errors)
