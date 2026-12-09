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


def test_summary_prompts_end_by_asking_for_the_text_to_process():
    for mode in prompts.SUMMARY_MODES:
        assert prompts.prompt_for(mode).rstrip().endswith("Texto a procesar:")


def test_chat_prompt_is_not_a_summary_prompt():
    assert "Texto a procesar" not in prompts.prompt_for("chat")


def test_rendered_prompts_have_no_leftover_template_syntax():
    for mode in [*prompts.SUMMARY_MODES, "chat"]:
        assert "{%" not in prompts.prompt_for(mode) and "{{" not in prompts.prompt_for(mode)
