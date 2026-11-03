from datetime import date
from pathlib import Path

import click
from textx import generator
from textx.registration import GeneratorParam

from .exceptions import BudgetDSLError
from .reports import render_html, render_jsonable, render_markdown
from .simulator import BudgetSimulator

PARAMETERS = [
    GeneratorParam("months", "Simulation months (default 12)", False),
    GeneratorParam("start_date", "Start date YYYY-MM-DD", False),
]


def generate_report(model, output_path, overwrite, fmt, **options):
    try:
        if len(model.budgets) != 1:
            raise ValueError("Define exactly one budget per file.")
        months = int(options.get("months", 12))
        start = date.fromisoformat(options.get("start_date", date.today().isoformat()))
        result = BudgetSimulator(model.budgets[0]).run(start, months)
        source = Path(model._tx_filename)
        destination = Path(output_path) if output_path else source.parent
        output = destination / (source.stem + "." + fmt)
        if output.exists() and not overwrite:
            raise ValueError(f"{output} exists; use --overwrite to replace it.")
        content = {"html": render_html, "md": render_markdown, "json": render_jsonable}[
            fmt
        ](result)
        destination.mkdir(parents=True, exist_ok=True)
        output.write_text(content, encoding="utf-8")
        click.echo(f"Report written to {output}")
    except (BudgetDSLError, ValueError, OSError) as error:
        raise click.ClickException(str(error)) from error


@generator("budgetdsl", "html", PARAMETERS)
def html_generator(metamodel, model, output_path, overwrite, debug, **options):
    generate_report(model, output_path, overwrite, "html", **options)


@generator("budgetdsl", "md", PARAMETERS)
def md_generator(metamodel, model, output_path, overwrite, debug, **options):
    generate_report(model, output_path, overwrite, "md", **options)


@generator("budgetdsl", "json", PARAMETERS)
def json_generator(metamodel, model, output_path, overwrite, debug, **options):
    generate_report(model, output_path, overwrite, "json", **options)


html_generator.description = "Generate an offline HTML budget report."
md_generator.description = "Generate a Markdown budget report."
json_generator.description = "Generate a JSON budget report."
