class BudgetDSLError(Exception):
    pass


class ParseError(BudgetDSLError):
    pass


class SemanticError(BudgetDSLError):
    "Raised when the file is syntactically legal textX, but violates a rule of the language's *meaning* (e.g."


class SemanticErrorGroup(SemanticError):

    def __init__(self, errors: list[str]):
        self.errors = errors
        message = "\n".join(f"  - {e}" for e in errors)
        super().__init__(f"Found {len(errors)} semantic error(s):\n{message}")
