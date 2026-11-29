"""Markdown-preserving response cleaning and integrity checks."""

from __future__ import annotations

import re

_UI_ARTIFACT_LINES: tuple[re.Pattern[str], ...] = (
    re.compile(r"^\s*ChatGPT can make mistakes\. Check important info\.\s*$"),
    re.compile(r"^\s*Was this response better or worse\?\s*$"),
    re.compile(r"^\s*Regenerate response\s*$"),
    re.compile(r"^\s*Copy code\s*$"),
)


class TextCleaner:
    """Clean browser UI artifacts conservatively without corrupting code blocks or markdown."""

    @staticmethod
    def clean_chatgpt_response(raw_text: str) -> str:
        """Strip known standalone web UI lines while preserving markdown and code fences."""
        if not raw_text:
            return ""

        normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")
        lines = normalized.split("\n")
        cleaned_lines: list[str] = []
        in_fence = False

        for line in lines:
            stripped = line.lstrip()
            if stripped.startswith("```") or stripped.startswith("~~~"):
                in_fence = not in_fence
                cleaned_lines.append(line)
                continue

            if not in_fence and any(pattern.match(line) for pattern in _UI_ARTIFACT_LINES):
                continue

            cleaned_lines.append(line)

        result = "\n".join(cleaned_lines)
        result = re.sub(r"\n{4,}", "\n\n\n", result)
        return result.strip()

    @staticmethod
    def verify_integrity(original: str, cleaned: str, *, min_ratio: float = 0.85) -> bool:
        """Return True when cleaned text retains at least `min_ratio` of non-empty source text."""
        if not original.strip():
            return not cleaned.strip()
        if not cleaned.strip():
            return False
        ratio = len(cleaned) / len(original)
        return ratio >= min_ratio
