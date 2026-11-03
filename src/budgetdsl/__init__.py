"Public API for Budget DSL."

from .exceptions import BudgetDSLError, ParseError, SemanticError, SemanticErrorGroup
from .helper import priority_rank
from .models import MonthlySnapshot, SimulationResult, TargetSnapshot
from .parser import parse_file
from .reports import render_html, render_markdown
from .semantic import validate, validate_or_raise
from .simulator import BudgetSimulator, run_simulation

__version__ = "0.2.0"

__all__ = [
    "BudgetDSLError",
    "ParseError",
    "SemanticError",
    "SemanticErrorGroup",
    "MonthlySnapshot",
    "SimulationResult",
    "TargetSnapshot",
    "priority_rank",
    "parse_file",
    "render_html",
    "render_markdown",
    "validate",
    "validate_or_raise",
    "BudgetSimulator",
    "run_simulation",
]
