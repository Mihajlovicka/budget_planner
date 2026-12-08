"""Komanda za poređenje Budget DSL plana sa Ledger CSV izvozom."""

from pathlib import Path

import click

from ..exceptions import BudgetDSLError
from ..parser import load_budget
from .comparison import compare, render_comparison
from .importer import read_transactions


@click.command(  # Registruje terminalsku komandu compare.
    name="compare", help="Uporedi plan sa direktnim CSV izvozom Ledger CLI-ja."
)
@click.argument("dsl_file", type=click.Path(exists=True, dir_okay=False))  # Putanja do .budget plana.
@click.option(  # Obavezna putanja do Ledger CSV izvoza.
    "--actual",
    required=True,
    type=click.Path(exists=True, dir_okay=False),
    help="Standardni ledger csv izvoz, bez zaglavlja.",
)
@click.option(  # Obavezan prvi mesec poređenja, u obliku YYYY-MM.
    "--month",
    required=True,
    type=click.DateTime(formats=["%Y-%m"]),
    help="Prvi mesec poređenja, YYYY-MM.",
)
@click.option("--months", default=1, type=click.IntRange(1, 1200), show_default=True)  # Broj meseci poređenja.
@click.option(  # Putanja izlaznog HTML-a; -o je skraćeni naziv opcije.
    "--output",
    "-o",
    default="comparison.html",
    type=click.Path(dir_okay=False),
    show_default=True,
)
def compare_cmd(dsl_file, actual, month, months, output):
    """Učitava plan i stvarne stavke, pa čuva HTML poređenje."""
    try:
        budget = load_budget(dsl_file)  # Učitava plan iz .budget fajla.
        transactions = read_transactions(actual)  # Učitava stvarne Ledger stavke.
        result = compare(budget, transactions, month.date(), months)  # Računa mesečne razlike.
        # Izveštaj može biti sačuvan i kada izabrani meseci ne obuhvataju CSV podatke.
        if not any(period["transactions"] for period in result["months"]):
            actual_months = sorted({item.date.strftime("%Y-%m") for item in transactions if item.kind != "transfer"})
            message = "Upozorenje: nema evidentiranih stavki u izabranom periodu."
            if actual_months:
                message += " Meseci u CSV-u: " + ", ".join(actual_months) + "."
            click.echo(message, err=True)
        if result["unmatched"]:
            names = sorted({item.category or "(bez kategorije)" for item in result["unmatched"]})
            click.echo("Upozorenje: nazivi iz Ledgera nisu deklarisani u planu: " + ", ".join(names) + ".", err=True)
        destination = Path(output)  # Pretvara izlaznu putanju u Path objekat.
        destination.parent.mkdir(parents=True, exist_ok=True)  # Pravi izlazni folder ako nedostaje.
        destination.write_text(render_comparison(result), encoding="utf-8")  # Generiše i čuva HTML.
    except (BudgetDSLError, ValueError, OSError) as error:  # Greška podataka, obrade ili fajla.
        raise click.ClickException(str(error)) from error  # Prikazuje čitljivu poruku u terminalu.
    click.echo(f"Poređenje je sačuvano: {output}")  # Ispisuje gde je rezultat sačuvan.
