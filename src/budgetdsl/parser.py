from pathlib import Path

from textx import language, metamodel_from_file
from textx.exceptions import TextXError

from .exceptions import ParseError

DEFAULT_GRAMMAR = Path(__file__).with_name("grammar.tx")


def load_metamodel():
    return metamodel_from_file(str(DEFAULT_GRAMMAR))


def parse_file(dsl_path):
    try:
        return load_metamodel().model_from_file(str(dsl_path))
    except (TextXError, OSError) as error:
        raise ParseError(str(error)) from error


def load_budget(dsl_path):
    model = parse_file(dsl_path)
    return model.budget


@language("budgetdsl", "*.budget")
def budgetdsl_language():
    return load_metamodel()


budgetdsl_language.description = "Language for household budget planning and simulation."
