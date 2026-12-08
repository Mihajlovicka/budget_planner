"Command-line interface for the Budget DSL toolchain."

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import click

from .exceptions import BudgetDSLError
from .ledger.cli import compare_cmd
from .parser import load_budget
from .reports import render_html, render_jsonable
from .semantic import validate
from .simulator import BudgetSimulator


@click.group(
    help="Budget DSL — a textX-based language for simulating a household budget."
)
@click.version_option(package_name="budgetdsl")
def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


@main.command(
    name="validate",
    help="Parse and semantically validate a .budget file without simulating it.",
)
@click.argument("dsl_file", type=click.Path(exists=True, dir_okay=False))
def validate_cmd(dsl_file):
    try:
        budget = load_budget(dsl_file)
    except BudgetDSLError as e:
        raise click.ClickException(str(e))

    errors = validate(budget)
    if errors:
        click.secho(f"✗ {len(errors)} problem(s) found:", fg="red", bold=True)
        for e in errors:
            click.echo(f"  - {e}")
        sys.exit(1)

    click.secho(f"✓ '{budget.name}' is valid.", fg="green", bold=True)


@main.command(
    name="run",
    help="Simulate a .budget file month by month and produce a report.",
)
@click.argument("dsl_file", type=click.Path(exists=True, dir_okay=False))
@click.option(
    "--months",
    type=click.IntRange(1, 1200),
    default=12,
    help="Number of months to simulate (default: 12).",
)
@click.option(
    "--start-date",
    type=click.DateTime(formats=["%Y-%m-%d"]),
    default=lambda: date.today().strftime("%Y-%m-%d"),
    help="Simulation start date (default: current day).",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["html", "json"]),
    default="html",
    help="Output format.",
)
@click.option(
    "--output",
    "-o",
    type=click.Path(),
    default=None,
    help="Write the report to this file instead of stdout.",
)
@click.option(
    "--full-log",
    is_flag=True,
    help="Include a detailed section for every simulated month (HTML only).",
)
def run(dsl_file, months, start_date, fmt, output, full_log):
    try:
        if hasattr(start_date, "date"):
            start_date = start_date.date()
        budget = load_budget(dsl_file)
        simulator = BudgetSimulator(budget, validate=True)
        result = simulator.run(start_date, months)
    except BudgetDSLError as e:
        raise click.ClickException(str(e))

    if fmt == "html":
        content = render_html(result, full_log=full_log)
    else:
        content = render_jsonable(result)
    if output:
        try:
            Path(output).parent.mkdir(parents=True, exist_ok=True)
            Path(output).write_text(content, encoding="utf-8")
        except OSError as error:
            raise click.ClickException(str(error)) from error
        click.secho(f"✓ Report written to {output}", fg="green")
    else:
        click.echo(content)


main.add_command(compare_cmd)  # Ledger komanda je implementirana u posebnom paketu.


if __name__ == "__main__":
    main()
