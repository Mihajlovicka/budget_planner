from .models import RuleFire
from .money import MoneyBag, d, total_in_currency

OPS = {
    ">": lambda a, b: a > b,
    ">=": lambda a, b: a >= b,
    "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b,
    "==": lambda a, b: a == b,
}


def evaluate_rules(
    rules,
    limits,
    income_bag,
    expense_bag,
    category_spending,
    targets,
    remaining,
    fx,
    reported_rules=None,
):
    if reported_rules is None:
        reported_rules = set()
    results = []
    for rule in rules:
        messages = []
        for block in rule.whenBlocks:
            c = block.condition
            kind = c.__class__.__name__
            if kind == "SpentVsLimit":
                limit = next(
                    limit
                    for limit in limits
                    if limit.category.name == c.limitCategory.name
                )
                basis = income_bag if limit.basis == "income" else expense_bag
                left = total_in_currency(
                    category_spending.get(c.category.name, MoneyBag()),
                    fx.base_currency,
                    fx,
                )
                right = (
                    total_in_currency(basis, fx.base_currency, fx)
                    * d(limit.percent)
                    / 100
                )
            elif kind == "GoalProgressCondition":
                left, right = targets[c.target].progress_pct, d(c.percent)
            else:
                left = total_in_currency(remaining, c.currency, fx)
                right = fx.convert(d(c.amount.value), c.amount.currency, c.currency)
            if OPS[c.op](left, right):
                messages.extend(a.message for a in block.actions)
        active = bool(messages)
        if getattr(rule, "reporting", "") == "once" and rule.name in reported_rules:
            messages = []
        if messages:
            reported_rules.add(rule.name)
        results.append(RuleFire(rule.name, active, messages))
    return results
