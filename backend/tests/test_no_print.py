"""Production code logs through `logging`, never `print` (B1)."""
import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"


def test_no_print_calls_in_backend_src():
    offenders = []
    for path in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "print":
                offenders.append(f"{path.relative_to(SRC)}:{node.lineno}")
    assert offenders == []
