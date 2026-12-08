"""Predlozi iz stvarne textX gramatike, bez druge liste ključnih reči."""

import json
import re

from arpeggio import StrMatch
from textx import TextXSyntaxError

from ..parser import load_metamodel

# Prepoznavanje komentara, stringa i delimične reči. Dozvoljeni nastavak određuje parser.
TOKENS = re.compile(
    r'//[^\n]*|/\*[\s\S]*?(?:\*/|$)|"(?:\\.|[^"\\])*(?:"|$)'
    r"|'(?:\\.|[^'\\])*(?:'|$)|[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?|[^\W\d]\w*|[^\s]"
)


def snippet_text(body):
    """Razrešava početne vrednosti naših snippet polja radi provere gramatike."""
    values = {}  # Pamti početne vrednosti polja, npr. 1 -> Plata.

    def field(match):  # Obrađuje jedno pronađeno snippet polje.
        if match[1]:  # Polje sa početnom vrednošću, npr. ${1:Plata}.
            values[match[1]] = match[2]  # Pamti vrednost pod brojem polja.
            return match[2]  # Umesto oznake ubacuje početni tekst.
        return values.get(match[3], "")  # Za $1 ponavlja tekst; za $0 ubacuje prazno.

    # Spaja redove šablona i zamenjuje oznake polja njihovim tekstom.
    return re.sub(r"\$\{(\d+):([^}]*)\}|\$(\d+)", field, "\n".join(body))


def complete(request):
    """Vraća dozvoljene literale i reference na mestu kursora, sa opsegom zamene."""
    prefix = request["prefix"]  # Tekst pre kursora.
    tokens = list(TOKENS.finditer(prefix))  # Pronalazi reči, brojeve, stringove i komentare.
    start = len(prefix)  # Početak zamene je za sada mesto kursora.
    quoted = False  # Pamti da li korisnica upravo piše string.
    if tokens and tokens[-1].end() == len(prefix):  # Poslednji deo teksta dodiruje kursor.
        last = tokens[-1]  # Poslednji pronađeni deo teksta.
        value = last.group()  # Njegov sadržaj.
        if value.startswith("//") or (
            value.startswith("/*") and not value.endswith("*/")
        ):
            return []  # Ne nudimo predloge unutar komentara.
        # Proverava da li string već ima završni navodnik.
        closed_string = re.fullmatch(
            r""""(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*' """, value, re.VERBOSE
        )
        if value[0] in "\"'" and not closed_string:  # String je započet, ali nije zatvoren.
            start, quoted = last.start(), True  # Zamena obuhvata i početni navodnik.
        elif re.fullmatch(r"[^\W\d]\w*", value):  # Korisnica piše reč, npr. ev.
            start = last.start()  # Predlog treba da zameni celu tu reč.

    metamodel = load_metamodel()  # Učitava pravila jezika iz grammar.tx.
    try:
        # Nedozvoljeni završni znak tera parser da prijavi šta očekuje.
        metamodel.model_from_str(prefix[:start] + "§")
    except TextXSyntaxError as error:
        rules = error.expected_rules  # Pravila koja parser očekuje na mestu greške.
        # Višerečni literal, npr. must pay, može početi pre poslednje reči.
        start = min(start, error.__cause__.position)
    else:
        return []  # Bez očekivanih pravila nema predloga.

    partial = prefix[start:]  # Već otkucani deo koji predlog zamenjuje.
    # Tekst pre zamene bez komentara: služi za prepoznavanje vrste reference.
    context = " ".join(
        token.group()
        for token in TOKENS.finditer(prefix[:start])
        if not token.group().startswith(("//", "/*"))
    )
    # Ceo dokument bez komentara: iz njega čitamo deklarisana imena.
    source = " ".join(
        token.group()
        for token in TOKENS.finditer(request["text"])
        if not token.group().startswith(("//", "/*"))
    )
    candidates = [  # Od očekivanih doslovnih reči i znakova pravi početne predloge.
        (rule.to_match, rule.to_match, "keyword")
        for rule in rules
        if isinstance(rule, StrMatch) and rule.to_match
    ]
    expected = {rule.rule_name for rule in rules}  # Nazivi očekivanih pravila, npr. ID ili STRING.
    if "ID" in expected and re.search(r"\bcategory\s*\(?$", context):  # Ovde se očekuje kategorija.
        categories = re.findall(r"\bexpense\s+categories\s*\{([^}]*)\}", source)  # Čita blokove kategorija.
        candidates += [  # Dodaje imena kategorija kao reference.
            (name, name, "reference")
            for block in categories
            for name in re.findall(r"[A-Za-z_]\w*", block)
        ]

    if "STRING" in expected:  # Gramatika ovde očekuje tekst u navodnicima.
        # Postojeća imena nudimo samo na referencama, ne pri novoj deklaraciji.
        names = []  # Imena dozvoljena u ovom kontekstu.
        account_pattern = (  # Prepoznaje ime računa, početni iznos, valutu i oznake.
            r"""["']([^"']+)["']\s+[-+\d.eE]+\s+(?:EUR|RSD|USD|GBP|CHF)\b([^{}"']*)"""
        )
        targets = re.findall(r"""\b(?:goal|debt)\s+["']([^"']+)["']\s*\{""", source)  # Imena ciljeva i dugova.
        accounts = re.findall(account_pattern, source)  # Imena računa i njihove oznake.
        # pay from, pay to i coverShortfallsFrom očekuju ime računa.
        if re.search(
            r"\bpay (?:from|to)(?:\s+[\"'][^\"']*[\"']\s*,)*$|\bcoverShortfallsFrom$",
            context,
        ):
            names = [  # Za pokrivanje manjka ostavlja samo štedne račune.
                name
                for name, flags in accounts
                if not context.endswith("coverShortfallsFrom")
                or "savings" in flags.split()
            ]
        elif re.search(r"\ballocate\b[^{}]*\bto$", context):  # Odredište raspodele novca.
            names = [name for name, flags in accounts] + targets  # Računi, ciljevi i dugovi.
        elif re.search(r"\bpayment$|\bwhen$|\bwhen goal$", context):  # Uplata ili uslov za cilj/dug.
            names = targets  # Ovde ne nudimo račune.
        candidates += [  # Dodaje reference sa pravilno zapisanim navodnicima.
            (name, json.dumps(name, ensure_ascii=False), "reference") for name in names
        ]

    result = []  # Konačni predlozi sa tekstom i opsegom zamene.
    seen = set()  # Pamti nazive da se ne ponavljaju.
    for label, text, kind in candidates:
        typed = partial[1:] if quoted else partial  # Za poređenje uklanja početni navodnik.
        if not label.startswith(typed) or label in seen:  # Odbacuje nepoklapanja i duplikate.
            continue
        seen.add(label)  # Pamti prihvaćeni naziv.
        # VS Code pomeraje izražava u UTF-16 jedinicama, a ne u Python znakovima.
        begin = len(prefix[:start].encode("utf-16-le")) // 2  # Početak dela koji menjamo.
        end = len(prefix.encode("utf-16-le")) // 2  # Kraj dela koji menjamo.
        if quoted and request.get("suffix", "").startswith(partial[0]):
            end += 1  # Zamenjuje i automatski dodat završni navodnik.
        if start and prefix[start - 1].isalnum() and text[0].isalnum():
            text = " " + text  # Razdvaja novu reč od prethodnog broja ili reči.
        item = dict(label=label, text=text, kind=kind, start=begin, end=end)  # Sastavlja predlog.
        # Ista reč može imati različite uloge: goal u uslovu nije goal deklaracija.
        # Snippet nudimo samo ako parser prihvata ceo njegov početni tekst ovde.
        body = request.get("snippets", {}).get(label)  # Traži šablon za ovu ključnu reč.
        if body and kind == "keyword":  # Reference ne pretvaramo u šablone.
            sample = prefix[:start] + snippet_text(body)  # Probno ubacuje šablon na ovo mesto.
            try:
                metamodel.model_from_str(sample + "§")
            except TextXSyntaxError as error:
                item["snippet"] = error.__cause__.position >= len(sample)  # Dozvoljen je ako je parser prošao ceo šablon.
        result.append(item)  # Dodaje završeni predlog.
    return result  # Vraća listu serveru, koji je pretvara u LSP objekte.
