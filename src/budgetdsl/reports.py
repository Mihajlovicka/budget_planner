"Generate HTML and JSON reports from simulation results."

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .models import SimulationResult

D = Decimal

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"


def progress_bar(pct: Decimal, width: int = 20) -> str:
    pct = max(D(0), min(D(100), pct))
    filled = int((pct / D(100)) * width)
    return "█" * filled + "░" * (width - filled)


_TROUBLE_MARKERS = ("warning", "critical")


def compute_summary(result: SimulationResult) -> dict:
    "Render simulation results as user reports."
    months = result.months

    def _average(values):
        values = [v for v in values if v is not None]
        return (sum(values) / D(len(values))) if values else None

    avg_income = _average(m.income_in_base for m in months)
    avg_expenses = _average(m.expenses_in_base for m in months)
    avg_contributions = _average(m.contributions_in_base for m in months)

    has_trouble = any(
        marker in warning.lower()
        for m in months
        for warning in m.warnings
        for marker in _TROUBLE_MARKERS
    )

    return {
        "avg_income": avg_income,
        "avg_expenses": avg_expenses,
        "avg_contributions": avg_contributions,
        "status": "at_risk" if has_trouble else "on_track",
    }


def compute_chart_data(result: SimulationResult) -> dict:
    "Per-month series (in base currency) for the income/expenses/goal +debt line chart."
    labels, income, expenses, contributions = [], [], [], []
    for m in result.months:
        if (
            m.income_in_base is None
            and m.expenses_in_base is None
            and m.contributions_in_base is None
        ):
            continue
        labels.append(m.index)
        income.append(float(m.income_in_base or 0))
        expenses.append(float(m.expenses_in_base or 0))
        contributions.append(float(m.contributions_in_base or 0))
    return {
        "labels": labels,
        "income": income,
        "expenses": expenses,
        "contributions": contributions,
    }


def compute_month_notes(result: SimulationResult) -> list:
    "One list of note strings per simulated month: newly-completed goals, newly-paid-off debts, and any rule that fired."
    notes_per_month = []
    for m in result.months:
        notes = []

        for warning in m.warnings:
            notes.append(f"⚠ {warning}")

        def _was_complete_before(name, collection):
            if m.index == 1:
                return False
            prev = result.months[m.index - 2]
            prev_item = next((x for x in collection(prev) if x.name == name), None)
            return bool(prev_item and prev_item.is_complete)

        for dtgt in m.debts:
            if dtgt.is_complete and not _was_complete_before(
                dtgt.name, lambda s: s.debts
            ):
                notes.append(f"🎉 {dtgt.name} paid off")
        for g in m.goals:
            if g.is_complete and not _was_complete_before(g.name, lambda s: s.goals):
                notes.append(f"✅ {g.name} reached")
        for rule in m.rules:
            notes.extend(f"{rule.name}: {message}" for message in rule.messages)

        for recommendation in m.recommendations:
            notes.append(f"💡 {recommendation}")

        notes_per_month.append(notes)
    return notes_per_month


def render_html(result: SimulationResult, full_log: bool = False) -> str:
    "Render simulation results as user reports."
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html"]),
    )
    template = env.get_template("report.html")
    return template.render(
        result=result,
        expense_summary=expense_summary(result),
        first=result.months[0],
        last=result.months[-1],
        month_notes=compute_month_notes(result),
        progress_bar=progress_bar,
        goal_completion_month=result.goal_completion_month,
        goal_completion_planned_month=result.goal_completion_planned_month,
        debt_payoff_month=result.debt_payoff_month,
        full_log=full_log,
        summary=compute_summary(result),
        chart_data_json=json.dumps(compute_chart_data(result)),
    )


def _dec(x):
    return float(x) if isinstance(x, Decimal) else x


def render_jsonable(result):
    def target(t):
        return {
            "kind": t.kind,
            "name": t.name,
            "currency": t.currency,
            "current": _dec(t.current),
            "target": _dec(t.target),
            "progress_pct": _dec(t.progress_pct),
            "is_complete": t.is_complete,
            "priority": t.priority,
            "balance": _dec(t.remaining) if t.kind == "debt" else None,
            "total_interest_accrued": _dec(t.extra.get("totalInterestAccrued", D(0))),
            "total_paid": _dec(t.extra.get("totalPaid", D(0))),
        }

    result = {
        "budget_name": result.budget_name,
        "base_currency": result.base_currency,
        "initial_accounts": result.initial_accounts,
        "final_accounts": result.final.accounts,
        "months": [
            {
                "index": m.index,
                "date": m.date.isoformat(),
                "expense_details": m.expense_details,
                "transactions": m.transactions,
                "debt_details": [
                    dict(
                        name=t.name,
                        balance_start=t.balance_start.value,
                        interest=t.interest.value,
                        payment=t.payment_made.value,
                        balance_end=t.balance_end.value,
                        currency=t.balance_end.currency,
                    )
                    for t in m.debt_details
                ],
                "allocations": [
                    dict(
                        target=a.target,
                        kind=a.kind,
                        amount=a.amount.value if a.amount else None,
                        currency=a.amount.currency if a.amount else None,
                        status=a.status,
                    )
                    for a in m.allocations
                ],
                "income": {k: _dec(v) for k, v in m.income.items()},
                "expenses": {k: _dec(v) for k, v in m.expenses.items()},
                "remaining": {k: _dec(v) for k, v in m.remaining.items()},
                "income_in_base": _dec(m.income_in_base)
                if m.income_in_base is not None
                else None,
                "expenses_in_base": _dec(m.expenses_in_base)
                if m.expenses_in_base is not None
                else None,
                "contributions_in_base": _dec(m.contributions_in_base)
                if m.contributions_in_base is not None
                else None,
                "accounts": {
                    name: {k: _dec(v) for k, v in balances.items()}
                    for name, balances in m.accounts.items()
                },
                "goals": [target(g) for g in m.goals],
                "debts": [target(d) for d in m.debts],
                "rules": [
                    {"name": r.name, "active": r.active, "messages": r.messages}
                    for r in m.rules
                ],
                "recommendations": m.recommendations,
                "warnings": m.warnings,
            }
            for m in result.months
        ],
    }

    return json.dumps(result, indent=2, ensure_ascii=False, default=_dec)


def expense_summary(result):
    totals = {}
    for month in result.months:
        for detail in month.expense_details:
            row = totals.setdefault(
                detail["name"],
                dict(
                    name=detail["name"],
                    category=detail["category"],
                    currency=detail["currency"],
                    planned=D(0),
                    paid=D(0),
                    shortfall=D(0),
                ),
            )
            for key in ("planned", "paid", "shortfall"):
                row[key] += detail[key]
    return list(totals.values())
