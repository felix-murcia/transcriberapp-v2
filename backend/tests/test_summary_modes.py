"""Summary modes have one source of truth: the prompts module (M5)."""
from backend.src.infrastructure.ai import prompts


def test_every_summary_mode_has_a_prompt_and_a_label():
    assert set(prompts.SUMMARY_MODES) == set(prompts.MODE_LABELS)
    for mode in prompts.SUMMARY_MODES:
        assert prompts.prompt_for(mode).strip()


def test_chat_is_a_prompt_but_not_a_summary_mode():
    assert "chat" not in prompts.SUMMARY_MODES
    assert prompts.prompt_for("chat")


def test_unknown_mode_falls_back_to_default():
    assert prompts.prompt_for("inventado") == prompts.prompt_for("resumen")


def test_label_falls_back_to_a_readable_name():
    assert prompts.label_for("resumen") == "Resumen general"
    assert prompts.label_for("mi_modo") == "Mi Modo"


# --- prompts live in Jinja2 templates (one .j2 per mode) ---
from pathlib import Path

TEMPLATES = Path(prompts.__file__).parent / "prompt_templates"


def test_every_mode_has_its_own_j2_template():
    expected = {f"{m}.j2" for m in prompts.SUMMARY_MODES} | {"chat.j2"}
    assert expected <= {p.name for p in TEMPLATES.glob("*.j2")}


def test_prompts_do_not_ask_for_the_text_inline():
    """The transcription arrives as user content, so no prompt ends waiting for it."""
    for mode in [*prompts.SUMMARY_MODES, "chat"]:
        assert "Texto a procesar" not in prompts.prompt_for(mode)


def test_rendered_prompts_have_no_leftover_template_syntax():
    for mode in [*prompts.SUMMARY_MODES, "chat"]:
        assert "{%" not in prompts.prompt_for(mode) and "{{" not in prompts.prompt_for(mode)


def test_shared_rules_come_from_partials_and_appear_in_every_team_prompt():
    for mode in ("refinamiento", "comparative", "product_manager", "project_manager", "quality_assurance"):
        text = prompts.prompt_for(mode)
        assert (TEMPLATES / "_markers.j2").read_text() in text
        assert (TEMPLATES / "_empty_section.j2").read_text() in text
        assert (TEMPLATES / "_output_only.j2").read_text() in text


def test_every_summary_prompt_sets_the_output_language():
    marker = (TEMPLATES / "_language.j2").read_text()
    for mode in prompts.SUMMARY_MODES:
        assert marker in prompts.prompt_for(mode)


def test_summary_prompts_use_one_heading_style():
    """Output sections are level-2 headings without bold, so every mode renders consistently."""
    import re
    for mode in prompts.SUMMARY_MODES:
        for line in prompts.prompt_for(mode).splitlines():
            if re.match(r"#{1,6} ", line):
                assert re.match(r"#{1,2} ", line) and "**" not in line, (mode, line)


def test_bullet_example_contains_only_title_and_bullets():
    lines = [l for l in prompts.prompt_for("bullet").split("# Título Breve y Descriptivo")[1].splitlines() if l.strip()]
    assert lines and all(l.startswith("- ") for l in lines[:3])
    assert not any(l.startswith("- *(") for l in lines)


def test_technical_prompt_does_not_ask_to_guess_versions():
    text = prompts.prompt_for("tecnico")
    assert "versión estable actual" not in text and "no la supongas" in text


def test_summary_prompts_stay_within_a_token_budget():
    """Guards against filler creeping back in: all summary prompts together stay under ~30k characters (examples included; raised for the second-reading, tasks and interview modes)."""
    assert sum(len(prompts.prompt_for(m)) for m in prompts.SUMMARY_MODES) <= 30000


def test_default_point_limits_are_unchanged():
    assert "no debe exceder los 12 puntos" in prompts.prompt_for("bullet")
    assert "(Máximo 6)" in prompts.prompt_for("ejecutivo")
    assert "Entre 3 y 7 puntos" in prompts.prompt_for("resumen")


def test_point_limits_can_be_overridden_per_call():
    assert "no debe exceder los 5 puntos" in prompts.prompt_for("bullet", max_points=5)
    assert "(Máximo 4)" in prompts.prompt_for("ejecutivo", max_points=4)
    assert "Entre 2 y 9 puntos" in prompts.prompt_for("resumen", min_points=2, max_points=9)


def test_overriding_does_not_leak_into_the_default_prompt():
    prompts.prompt_for("bullet", max_points=5)
    assert "12 puntos" in prompts.prompt_for("bullet")


def test_team_prompts_show_a_filled_example_row_for_their_main_table():
    for mode in ("comparative", "product_manager", "project_manager", "quality_assurance"):
        assert "Ejemplo de fila:" in prompts.prompt_for(mode), mode


def test_second_reading_is_a_requestable_mode_with_its_label():
    from backend.src.domain.modes import SummaryMode
    assert "segunda_lectura" in prompts.SUMMARY_MODES
    assert SummaryMode.parse("segunda_lectura").value == "segunda_lectura"
    assert prompts.label_for("segunda_lectura") == "Segunda lectura (lo que se pudo escapar)"


def test_second_reading_asks_for_evidence_and_looks_for_what_the_meeting_missed():
    text = prompts.prompt_for("segunda_lectura").lower()
    for needle in ("contradicc", "sin responsable", "dependencia", "riesgo", "pregunta", "cita"):
        assert needle in text, needle
    assert "no inventes" in text
    assert (TEMPLATES / "_markers.j2").read_text() in prompts.prompt_for("segunda_lectura")
    assert (TEMPLATES / "_output_only.j2").read_text() in prompts.prompt_for("segunda_lectura")


def test_tasks_mode_asks_for_a_machine_readable_json_array():
    from backend.src.domain.modes import SummaryMode
    assert SummaryMode.parse("tareas").value == "tareas" and "tareas" in prompts.SUMMARY_MODES
    assert prompts.label_for("tareas") == "Tareas estructuradas (exportables)"
    text = prompts.prompt_for("tareas")
    for field in ("titulo", "responsable", "criterios_aceptacion", "prioridad", "estimacion", "cita"):
        assert field in text, field
    assert "únicamente" in text and "JSON" in text and "no inventes" in text.lower()


def test_interview_is_a_requestable_mode_with_its_label():
    from backend.src.domain.modes import SummaryMode
    assert "entrevista" in prompts.SUMMARY_MODES
    assert SummaryMode.parse("entrevista").value == "entrevista"
    assert prompts.label_for("entrevista") == "Entrevista de trabajo (evaluación del candidato)"


def test_interview_reviews_every_question_strictly_and_with_evidence():
    text = prompts.prompt_for("entrevista").lower()
    for needle in (
        "cada pregunta", "candidato", "entrevistador", "puntos fuertes", "puntos débiles",
        "respuesta mejorada", "nota", "cita", "estricto", "honest",
    ):
        assert needle in text, needle
    assert "no inventes" in text
    assert (TEMPLATES / "_output_only.j2").read_text() in prompts.prompt_for("entrevista")
