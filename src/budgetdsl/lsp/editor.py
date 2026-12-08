"""Zajednička analiza teksta za LSP server: validacija i opcioni HTML izveštaj.

Ovaj modul nema svoj komunikacioni protokol. LSP zahteve obrađuje server.py.
"""

from datetime import date

from textx import TextXError, get_children

from ..exceptions import BudgetDSLError
from ..parser import load_metamodel
from ..reports import render_html
from ..semantic import validate
from ..simulator import BudgetSimulator


def diagnostic(source, message, offset=0):
    """Pretvara pomeraj u tekstu u poruku sa redom i kolonom, počev od nule."""
    prefix = source[:offset]  # Tekst pre mesta greške.
    return {
        "message": message,  # Poruka koja se prikazuje korisnici.
        "line": prefix.count("\n"),  # Red greške, počev od nule.
        # VS Code kolone broji u UTF-16 jedinicama; neki znakovi, npr. emoji,
        # zauzimaju dve jedinice. Python inače broji takav znak kao jedan.
        "column": len(prefix.rsplit("\n", 1)[-1].encode("utf-16-le")) // 2,
    }


def analyze(request):
    """Parsira i validira tekst, pa po potrebi simulira budžet i vraća HTML."""
    source = request["text"]  # Tekst budžeta koji treba obraditi.
    try:
        model = load_metamodel().model_from_str(source)  # Gramatika pretvara tekst u model.
    except TextXError as error:  # Neispravna sintaksa ili nerešena referenca.
        # textX daje red/kolonu od 1; prvo nalazimo pomeraj radi funkcije diagnostic.
        lines = source.splitlines(keepends=True)  # Čuva i prelome redova zbog brojanja znakova.
        offset = sum(map(len, lines[: (error.line or 1) - 1])) + (error.col or 1) - 1
        return {"diagnostics": [diagnostic(source, str(error), offset)]}  # Prekida obradu i vraća grešku.

    budget = model.budget  # Izdvaja jedini budžet iz modela.
    # Imenovani elementi omogućavaju vezivanje semantičke poruke za deklaraciju.
    named = get_children(lambda obj: bool(getattr(obj, "name", None)), model)
    diagnostics = []  # Lista semantičkih grešaka.
    for message in validate(budget):  # Proverava značenje i pravila budžeta.
        # Validator vraća tekst, a ne objekte sa lokacijama. Poruku "Hrana: ..."
        # vezujemo za deklaraciju Hrana; opšte poruke idu na početak dokumenta.
        obj = next((obj for obj in named if message.startswith(f"{obj.name}:")), None)
        offset = obj._tx_position if obj is not None else 0  # Mesto deklaracije ili početak dokumenta.
        diagnostics.append(diagnostic(source, message, offset))  # Dodaje poruku sa lokacijom.

    response = {"diagnostics": diagnostics}  # Greške su uvek deo odgovora.
    if request.get("preview") and not diagnostics:  # Simulira samo kada je tražen pregled i kod je ispravan.
        # Bez grešaka može se pokrenuti simulator. validate=False izbegava ponovnu
        # semantičku proveru, jer je ista provera već izvršena iznad.
        try:
            start = (
                date.fromisoformat(request["startDate"])  # Pretvara YYYY-MM-DD tekst u datum.
                if request.get("startDate")
                else date.today()  # Bez zadatog datuma koristi današnji.
            )
            result = BudgetSimulator(budget, validate=False).run(  # Pokreće mesečnu simulaciju.
                start, request["months"]
            )
            response["html"] = render_html(result)  # Pretvara rezultat u HTML za panel.
        except (BudgetDSLError, ValueError) as error:  # Greška simulacije ili početnog datuma.
            response["diagnostics"] = [diagnostic(source, str(error))]  # Vraća poruku umesto HTML-a.
    return response  # Vraća greške i, kada uspe, HTML izveštaj.
