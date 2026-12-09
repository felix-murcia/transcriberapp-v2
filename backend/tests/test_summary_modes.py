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
