"""Prompt catalogue and labels for every summary mode (single source of truth).

The prompt texts live in ``prompt_templates/<mode>.j2`` (Jinja2) so they can be edited and
reviewed as prose; this module only renders them and keeps the mode catalogue.
"""
import functools
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

_TEMPLATES_DIR = Path(__file__).parent / "prompt_templates"

# Modes with a prompt template. "chat" has one but is not a summary mode (see SUMMARY_MODES).
_MODES = (
    "resumen", "tecnico", "ejecutivo", "refinamiento", "bullet", "comparative",
    "product_manager", "project_manager", "quality_assurance", "chat",
)

_env = Environment(loader=FileSystemLoader(_TEMPLATES_DIR), undefined=StrictUndefined, autoescape=False)

MODE_LABELS = {
    "resumen": "Resumen general",
    "tecnico": "Análisis técnico",
    "ejecutivo": "Resumen ejecutivo",
    "refinamiento": "Refinamiento",
    "bullet": "Puntos clave (bullet points)",
    "comparative": "Análisis comparativo",
    "product_manager": "Perspectiva Product Manager",
    "project_manager": "Perspectiva Project Manager",
    "quality_assurance": "Perspectiva Quality Assurance",
}

# Modes a user can request; "chat" has a prompt but is not a summary mode.
SUMMARY_MODES = tuple(m for m in _MODES if m != "chat")


@functools.lru_cache(maxsize=None)
def prompt_for(mode: str) -> str:
    """Rendered prompt of a mode; unknown modes fall back to the default summary."""
    return _env.get_template(f"{mode if mode in _MODES else 'resumen'}.j2").render()


def label_for(mode: str) -> str:
    return MODE_LABELS.get(mode, mode.replace("_", " ").title())
