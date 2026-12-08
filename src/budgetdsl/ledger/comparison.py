"""Poređenje prihoda, troškova, uplata za ciljeve i otplata dugova."""

from decimal import Decimal
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from ..exceptions import BudgetDSLError
from ..semantic import exchange_table, statements
from ..simulator import BudgetSimulator


def compare(budget, transactions, start, months):
    # Poredi mesečne iznose plana sa stvarnim Ledger stavkama.
    simulation = BudgetSimulator(budget).run(start, months)  # Dobija plan za izabrane mesece.
    fx = exchange_table(budget)  # Učitava osnovnu valutu i kurseve iz plana.
    categories = {  # Imena svih deklarisanih kategorija troškova.
        item.name
        for block in statements(budget, "expenseCategories")
        for item in block.categories
    }
    names = {  # Odvojeno pamti dozvoljena imena kategorija, ciljeva i dugova.
        "expense": categories,
        "goal": {item.name for item in statements(budget, "goal")},
        "debt": {item.name for item in statements(budget, "debt")},
    }

    def convert(amount, currency):
        # Sve iznose svodi na osnovnu valutu radi poređenja.
        converted = fx.convert(amount, currency, fx.base_currency)
        if converted is None:
            raise BudgetDSLError(f"Nedostaje kurs {currency} -> {fx.base_currency}.")
        return converted  # Vraća iznos u osnovnoj valuti.

    periods = {}  # Mesec YYYY-MM -> planirani i stvarni iznosi.
    for month in simulation.months:  # Prvo priprema podatke iz plana.
        planned = {  # Svaka deklarisana stavka počinje od nule.
            kind: {name: Decimal(0) for name in values}
            for kind, values in names.items()
        }
        for expense in month.expense_details:
            # Uzima pun planirani trošak, čak i kada nema dovoljno novca za plaćanje.
            planned["expense"][expense["category"]] += convert(
                expense["planned"], expense["currency"]
            )
        for allocation in month.allocations:
            if allocation.kind in ("goal", "debt"):  # Raspodele na obične račune ovde ne poredimo.
                payment = allocation.requested  # Tražena uplata pre ograničenja raspoloživim novcem.
                planned[allocation.kind][allocation.target] += convert(
                    payment.value, payment.currency
                )
        periods[month.date.strftime("%Y-%m")] = {  # Čuva podatke pod kalendarskim mesecom.
            "planned_income": sum(  # Sabira planirane prihode u osnovnoj valuti.
                (convert(value, currency) for currency, value in month.income.items()),
                Decimal(0),
            ),
            "actual_income": Decimal(0),  # Stvarni prihodi će se dodati iz CSV-a.
            "planned": planned,  # Planirani troškovi i uplate po imenima.
            "actual": {kind: {} for kind in names},  # Prazne grupe za stvarne iznose.
            "transactions": 0,  # Broj uključenih knjižnih stavki, ne celih transakcija.
        }

    ignored_postings = 0  # Broj stavki koje ne predstavljaju prihod, trošak ili uplatu.
    outside_period = 0  # Broj stavki van izabranih meseci.
    unmatched = []  # Stavke čije ime nije deklarisano u planu.
    for transaction in transactions:  # Zatim dodaje stvarne podatke.
        key = transaction.date.strftime("%Y-%m")  # Mesec ove stavke.
        if key not in periods:
            outside_period += 1
            continue  # Ne uključuje datum van perioda poređenja.
        if transaction.kind == "transfer":
            ignored_postings += 1
            continue  # Ne broji ponovo protivstavke tekućeg računa i slične stavke.
        period = periods[key]  # Nalazi grupu za odgovarajući mesec.
        amount = convert(transaction.amount, transaction.currency)  # Usklađuje valutu.
        period["transactions"] += 1  # Beleži jednu uključenu knjižnu stavku.
        if transaction.kind == "income":
            period["actual_income"] += amount  # Prihode poredi ukupno, bez razvrstavanja po imenima.
        else:
            category = transaction.category or "(bez kategorije)"  # Naziv stavke ili oznaka da nedostaje.
            actual = period["actual"][transaction.kind]  # Bira troškove, ciljeve ili dugove.
            actual[category] = actual.get(category, Decimal(0)) + amount  # Dodaje iznos na prethodni zbir.
            if transaction.category not in names[transaction.kind]:
                unmatched.append(transaction)  # Nepoznato ime ostaje vidljivo kao stavka van plana.

    def rows_for(period, kind):
        # Pravi redove tabele za jednu vrstu stavki u jednom mesecu.
        rows = []
        planned = period["planned"][kind]  # Planirani iznosi ove vrste.
        actual = period["actual"][kind]  # Stvarni iznosi ove vrste.
        for category in sorted(planned.keys() | actual.keys()):  # Uključuje imena iz oba izvora.
            expected, recorded = (
                planned.get(category, Decimal(0)),  # Nula ako stavka nije planirana.
                actual.get(category, Decimal(0)),  # Nula ako nije bilo stvarne uplate/troška.
            )
            rows.append(
                dict(
                    category=category,
                    kind=kind,
                    planned=expected,
                    actual=recorded,
                    # Kod dugovanja veća uplata treba da bude pozitivna.
                    difference=(recorded - expected if kind == "debt" else expected - recorded),
                    unplanned=category not in names[kind],  # Oznaka stavke van plana.
                )
            )
        return rows  # Redovi spremni za HTML tabelu.

    result = []  # Priprema jedan rezultat za svaki mesec.
    for key, period in periods.items():
        planned_total = sum(period["planned"]["expense"].values(), Decimal(0))  # Ukupni planirani troškovi.
        actual_total = sum(period["actual"]["expense"].values(), Decimal(0))  # Ukupni stvarni troškovi.
        result.append(
            dict(
                month=key,
                rows=rows_for(period, "expense"),  # Tabela troškova.
                goals=rows_for(period, "goal"),  # Tabela uplata za ciljeve.
                debts=rows_for(period, "debt"),  # Tabela otplata dugova.
                transactions=period["transactions"],
                planned_income=period["planned_income"],
                actual_income=period["actual_income"],
                income_difference=period["planned_income"] - period["actual_income"],
                planned_expenses=planned_total,
                actual_expenses=actual_total,
                expense_difference=planned_total - actual_total,
                planned_net=period["planned_income"] - planned_total,  # Planirani prihodi minus obični troškovi.
                actual_net=period["actual_income"] - actual_total,  # Isto za stvarne podatke; nije saldo računa.
            )
        )
    return dict(  # Vraća mesečne tabele i podatke za dodatne napomene.
        budget_name=budget.name,
        currency=fx.base_currency,
        months=result,
        unmatched=unmatched,
        ignored_postings=ignored_postings,
        outside_period=outside_period,
    )


def render_comparison(result):
    # Od podataka poređenja pravi gotov HTML izveštaj.
    environment = Environment(
        loader=FileSystemLoader(Path(__file__).resolve().parent.parent / "templates"),  # Šabloni ostaju van Ledger paketa.
        autoescape=select_autoescape(["html"]),  # Opise i nazive prikazuje kao tekst, ne kao HTML kod.
    )
    return environment.get_template("comparison.html").render(**result)  # Prosleđuje podatke šablonu.
