"""Direktan uvoz standardnog izvoza komande `ledger csv` (bez zaglavlja)."""

import csv
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from ..exceptions import BudgetDSLError


@dataclass  # Automatski pravi konstruktor koji prima navedena polja.
class Transaction:
    date: date  # Datum knjižne stavke.
    kind: str  # Prihod, trošak, cilj, dug ili izostavljena stavka.
    category: str  # Kategorija troška ili ime cilja/duga.
    amount: Decimal  # Iznos bez gubitka preciznosti zbog decimalnog zapisa.
    currency: str  # Valuta iznosa.
    description: str = ""  # Opis iz Ledger dnevnika.


def read_transactions(path):
    # Učitava standardni Ledger CSV i prepoznaje značenje računa.
    transactions = []  # Ovde skupljamo učitane stavke.
    with open(path, encoding="utf-8-sig", newline="") as stream:  # Prihvata UTF-8 i UTF-8 sa BOM-om.
        for line, row in enumerate(csv.reader(stream), start=1):  # Pamti broj reda za poruku o grešci.
            if not row:
                continue  # Preskače prazne redove.
            try:
                if len(row) != 8:  # Standardni Ledger izvoz ima osam kolona, bez zaglavlja.
                    raise ValueError(
                        "očekivano je 8 kolona iz komande ledger csv, bez zaglavlja"
                    )
                day, code, payee, account, currency, value, state, note = row  # Razdvaja kolone.
                account = account.strip()  # Uklanja razmake oko naziva računa.
                amount = Decimal(value)  # Tekstualni iznos pretvara u decimalni broj.
                if not amount.is_finite():
                    raise ValueError("iznos mora biti konačan broj")  # Odbija NaN i beskonačnost.
                # Ispred dvotačke je ključna reč DSL-a, a iza nje naziv stavke.
                kind, _, category = account.partition(":")
                if not category or kind not in ("income", "expense", "goal", "debt"):
                    kind, category = "transfer", account
                elif kind == "income":
                    amount = -amount  # Ledger prihode obično knjiži negativno; ovde su pozitivni.
                elif kind == "debt" and amount <= 0:
                    kind, category = "transfer", account  # Zaduženje nije otplata.
                transactions.append(  # Čuva prepoznatu stavku u zajedničkom obliku.
                    Transaction(
                        date=date.fromisoformat(day.replace("/", "-")),  # Prihvata YYYY/MM/DD i YYYY-MM-DD.
                        kind=kind,
                        category=category,
                        amount=amount,
                        currency=currency.strip(),  # Čisti razmake oko valute.
                        description=payee,  # Zadržava opis primaoca/transakcije.
                    )
                )
            except (ValueError, InvalidOperation) as error:  # Neispravan datum, broj ili oblik reda.
                raise BudgetDSLError(f"CSV, red {line}: {error}.") from error  # Dodaje broj problematičnog reda.
    return transactions  # Vraća stavke za poređenje sa planom.
