"""Unit tests for markdown-preserving TextCleaner."""

from __future__ import annotations

from dualai.utils.text_cleaner import TextCleaner


def test_preserves_markdown_tables_and_code_blocks() -> None:
    core_markdown = (
        "# Architecture\n\n"
        "| Service | Role |\n"
        "|---|---|\n"
        "| Core | Routing |\n\n"
        "```python\n"
        "def demo():\n"
        '    return "Copy code"\n'
        "```"
    )
    sample = f"{core_markdown}\nCopy code\nChatGPT can make mistakes. Check important info.\n"
    cleaned = TextCleaner.clean_chatgpt_response(sample)
    assert cleaned == core_markdown
    assert TextCleaner.verify_integrity(core_markdown, cleaned)
    assert not TextCleaner.verify_integrity(core_markdown, core_markdown[:20])


def test_empty_input_handling() -> None:
    assert TextCleaner.clean_chatgpt_response("") == ""
    assert TextCleaner.verify_integrity("", "")
    assert not TextCleaner.verify_integrity("non-empty", "")
