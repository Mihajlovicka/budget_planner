"""Budget DSL LSP server: sinhronizacija teksta, greške, predlozi i HTML pregled.

Pokretanje: python -m budgetdsl.lsp. pygls vodi JSON-RPC komunikaciju
preko stdin/stdout; ovde ne ispisujemo tekst jer bi pokvario LSP poruke.
"""

from lsprotocol import types
from pygls.lsp.server import LanguageServer
from pygls.workspace.position_codec import ServerTextPosition

from .completion import complete
from .editor import analyze


class BudgetLanguageServer(LanguageServer):
    """Jedan proces čuva otvorene dokumente; njihove izmene održava pygls."""

    def __init__(self):
        super().__init__("budgetdsl-lsp", "0.3.1")
        self.snippets = {}


server = BudgetLanguageServer()


@server.feature(types.INITIALIZE)
def initialize(ls: BudgetLanguageServer, params: types.InitializeParams):
    """Klijent prosleđuje snippet-e; drugi LSP klijenti ih mogu izostaviti."""
    ls.snippets = (params.initialization_options or {}).get("snippets", {})


def publish_diagnostics(ls, uri):
    """Pretvara postojeću validaciju u standardnu LSP listu grešaka."""
    document = ls.workspace.get_text_document(uri)
    result = analyze({"text": document.source})
    diagnostics = []
    for item in result["diagnostics"]:
        offset = (
            len("".join(document.lines[: item["line"]]).encode("utf-16-le")) // 2
            + item["column"]
        ) #sabira duzinu i kolone i sve da bi dobio polozaj greske u dokumentu
        start = position_at_utf16(document, offset) #pozicioniranje u dokumentu
        diagnostics.append(
            types.Diagnostic( #pravi objekat greske
                range=types.Range(#sta se podvlaci
                    start=start, end=position_at_utf16(document, offset + 1)
                ),
                message=item["message"],
                severity=types.DiagnosticSeverity.Error,
                source="Budget DSL",
            )
        )
    ls.text_document_publish_diagnostics( #salje greske klijentu/editoru
        types.PublishDiagnosticsParams(
            uri=uri,
            version=document.version,
            diagnostics=diagnostics,
        )
    )


@server.feature(types.TEXT_DOCUMENT_DID_OPEN) #izvrsava se kada editor  obavesti lsp server da je dokument otvoren
def did_open(ls: BudgetLanguageServer, params: types.DidOpenTextDocumentParams):
    """Proverava dokument čim ga klijent otvori."""
    publish_diagnostics(ls, params.text_document.uri)


@server.feature(types.TEXT_DOCUMENT_DID_CHANGE)
def did_change(ls: BudgetLanguageServer, params: types.DidChangeTextDocumentParams):
    """pygls je već primenio izmene; proveravamo njegov aktuelni tekst."""
    publish_diagnostics(ls, params.text_document.uri)


@server.feature(types.TEXT_DOCUMENT_DID_CLOSE)
def did_close(ls: BudgetLanguageServer, params: types.DidCloseTextDocumentParams):
    """Zatvoren dokument više ne treba da ima poruke u Problems panelu."""
    ls.text_document_publish_diagnostics(
        types.PublishDiagnosticsParams(
            uri=params.text_document.uri,
            diagnostics=[],
        )
    )


def position_at_utf16(document, offset):
    """Pomeraj iz completion.py pretvara u položaj koji koristi LSP klijent."""
    before = document.source.encode("utf-16-le")[: offset * 2].decode(
        "utf-16-le", errors="ignore"
    )
    position = ServerTextPosition(before.count("\n"), len(before.rsplit("\n", 1)[-1]))
    return document.position_to_client_units(position)


@server.feature(
    types.TEXT_DOCUMENT_COMPLETION,  # Povezuje funkciju sa zahtevom editora za predloge.
    types.CompletionOptions(trigger_characters=[" ", '"', "("]),  # I ovi znakovi pokreću predloge.
)
def completion(ls: BudgetLanguageServer, params: types.CompletionParams):
    """Uzima dozvoljene predloge i priprema ih za prikaz u editoru."""
    # ls je naš server, a params sadrži adresu dokumenta i položaj kursora.
    # Uzimamo trenutni tekst iz memorije servera, uključujući nesačuvane izmene.
    document = ls.workspace.get_text_document(params.text_document.uri)
    # Red i kolonu kursora pretvaramo u broj znakova od početka dokumenta.
    offset = document.offset_at_position(params.position)
    # complete proverava gramatiku i vraća ono što sme da se napiše na ovom mestu.
    candidates = complete(
        dict(
            text=document.source,  # Ceo tekst dokumenta.
            prefix=document.source[:offset],  # Tekst pre kursora.
            suffix=document.source[offset:],  # Tekst posle kursora.
            snippets=ls.snippets,  # Dostupni šabloni koda.
        )
    )
    items = []  # Ovde skupljamo predloge u obliku koji editor razume.
    for candidate in candidates:
        # Ako je ovde dozvoljen snippet, uzimamo njegov šablon; inače body ostaje None.
        body = ls.snippets.get(candidate["label"]) if candidate.get("snippet") else None
        # Redove šablona spajamo u tekst. Za običan predlog uzimamo njegov tekst.
        text = "\n".join(body) if body else candidate["text"]
        # Vrsta predloga određuje njegovu ikonicu u listi editora.
        kind = (
            types.CompletionItemKind.Snippet  # Šablon sa poljima kroz koja prolazimo tasterom Tab.
            if body
            else (
                types.CompletionItemKind.Reference  # Ime već deklarisanog računa, cilja ili kategorije.
                if candidate["kind"] == "reference"
                else types.CompletionItemKind.Keyword  # Ključna reč ili znak iz gramatike.
            )
        )
        # Pravimo jedan LSP predlog i dodajemo ga u listu.
        items.append(
            types.CompletionItem(
                label=candidate["label"],  # Naziv koji korisnica vidi u listi.
                kind=kind,  # Vrsta predloga koju smo izabrali iznad.
                # Snippet format omogućava Tab polja; običan tekst se ubacuje doslovno.
                insert_text_format=types.InsertTextFormat.Snippet
                if body
                else types.InsertTextFormat.PlainText,
                # Određujemo deo dokumenta koji će izabrani predlog zameniti.
                text_edit=types.TextEdit(
                    range=types.Range(
                        # Početak zamene, npr. početak već otkucanog "ev".
                        start=position_at_utf16(document, candidate["start"]),
                        # Kraj zamene, obično kursor, a nekad i već dodat završni navodnik.
                        end=position_at_utf16(document, candidate["end"]),
                    ),
                    new_text=text,  # Tekst koji će se ubaciti umesto tog dela, npr. "every".
                ),
            )
        )
    return items  # Šaljemo listu editoru; korisnica bira koji predlog prihvata.


@server.feature("budgetdsl/preview")
def preview(ls: BudgetLanguageServer, params): 
    """Dodatni zahtev za HTML; koristi isti nesačuvani dokument kao i validacija."""
    # Nepoznate dodatne LSP poruke pygls pretvara u objekte sa imenovanim poljima.
    document = ls.workspace.get_text_document(params.uri)
    result = analyze(
        dict(
            text=document.source,
            preview=True,
            months=getattr(params, "months", 12),
            startDate=getattr(params, "startDate", ""),
        )
    )
    return dict(result, version=document.version)


def main():
    """Pokreće standardni LSP server preko stdin/stdout transporta."""
    server.start_io()


if __name__ == "__main__":
    main()
