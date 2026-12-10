"""Summary modes a user can request."""
from enum import Enum


class SummaryMode(str, Enum):
    RESUMEN = "resumen"
    TECNICO = "tecnico"
    REFINAMIENTO = "refinamiento"
    EJECUTIVO = "ejecutivo"
    BULLET = "bullet"
    COMPARATIVE = "comparative"
    PRODUCT_MANAGER = "product_manager"
    PROJECT_MANAGER = "project_manager"
    QUALITY_ASSURANCE = "quality_assurance"
    SEGUNDA_LECTURA = "segunda_lectura"
    TAREAS = "tareas"
    ENTREVISTA = "entrevista"

    @classmethod
    def parse(cls, value: str) -> "SummaryMode":
        return cls(value)
