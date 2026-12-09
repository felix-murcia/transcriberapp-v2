"""Dependency rules of the hexagon, enforced from the import graph (C3/A1)."""
import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"


def imports_of(path: Path):
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.ImportFrom) and node.module:
            yield node.module
        elif isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name


def modules_under(*parts):
    return sorted((SRC.joinpath(*parts)).rglob("*.py"))


def violations(files, forbidden_prefixes):
    return [
        f"{f.relative_to(SRC)} -> {m}"
        for f in files for m in imports_of(f)
        if any(m == p or m.startswith(p + ".") for p in forbidden_prefixes)
    ]


def test_domain_depends_on_nothing_outside_itself():
    assert violations(modules_under("domain"), ["backend.src.infrastructure", "backend.src.application", "backend.src.runner", "backend.src.web", "fastapi", "sqlalchemy"]) == []


def test_application_does_not_depend_on_adapters():
    assert violations(modules_under("application"), ["backend.src.infrastructure", "backend.src.runner", "backend.src.web", "fastapi", "sqlalchemy"]) == []


def test_runner_does_not_touch_the_orm_or_repositories():
    forbidden = ["sqlalchemy", "backend.src.infrastructure.persistence.models", "backend.src.infrastructure.persistence.repositories"]
    assert violations([SRC / "runner" / "web.py"], forbidden) == []


def test_runner_does_not_do_file_or_process_io_itself():
    assert violations([SRC / "runner" / "web.py"], ["shutil", "subprocess", "httpx", "requests"]) == []


def test_runner_holds_no_database_globals():
    names = {t.id for n in ast.parse((SRC / "runner" / "web.py").read_text()).body
             if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
    assert not names & {"engine", "DATABASE_URL", "SessionLocal"}
