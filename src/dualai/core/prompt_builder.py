"""Prompt composition helpers converting structured RequestEnvelopes into transport prompts."""

from __future__ import annotations

from dualai.protocol.models import RequestEnvelope, RequestMode

_MODE_DIRECTIVES: dict[RequestMode, str] = {
    RequestMode.STANDARD: "",
    RequestMode.DEEP: (
        "[SYSTEM DIRECTIVE: DEEP THINKING & MAXIMUM REASONING MODE]\n"
        "Analyze the problem thoroughly step by step. Evaluate edge cases, failure modes, "
        "trade-offs, concurrency safety, and verification steps before giving the final answer."
    ),
    RequestMode.REVIEW: (
        "[REQUEST MODE: INDEPENDENT CODE & QUALITY REVIEW]\n"
        "Review critically for correctness bugs, edge cases, security flaws, and maintainability."
    ),
    RequestMode.ARCHITECTURE: (
        "[REQUEST MODE: ARCHITECTURE DESIGN & TRADE-OFF REVIEW]\n"
        "Evaluate architectural boundaries, failure modes, scalability, and simpler alternatives."
    ),
    RequestMode.RESEARCH: (
        "[REQUEST MODE: TECHNICAL RESEARCH & VERIFICATION]\n"
        "Provide accurate, verifiable technical facts and explicitly note assumptions or gaps."
    ),
    RequestMode.DEBUG: (
        "[REQUEST MODE: ROOT-CAUSE DEBUGGING]\n"
        "Identify root causes, reproduction conditions, minimal fixes, and regression checks."
    ),
}


def build_prompt_text(request: RequestEnvelope) -> str:
    """Render a RequestEnvelope with mode directives, context items, and attachments into text."""
    sections: list[str] = []

    directive = _MODE_DIRECTIVES.get(request.mode, "")
    if directive:
        sections.append(directive)

    if request.context:
        ctx_blocks: list[str] = ["## Shared Context"]
        for idx, item in enumerate(request.context, start=1):
            label = item.title or item.path or f"Context #{idx} ({item.kind})"
            header = f"### {label}"
            if item.path and item.title:
                header += f" (`{item.path}`)"
            ctx_blocks.append(header)
            if item.language:
                ctx_blocks.append(f"```{item.language}\n{item.content}\n```")
            elif item.kind in {"snippet", "diff", "structured_json"}:
                fence = (
                    "diff"
                    if item.kind == "diff"
                    else ("json" if item.kind == "structured_json" else "")
                )
                ctx_blocks.append(f"```{fence}\n{item.content}\n```")
            else:
                ctx_blocks.append(item.content)
        sections.append("\n\n".join(ctx_blocks))

    if request.attachments:
        att_lines = ["## Attached Files"]
        for att in request.attachments:
            size_info = f" ({att.size_bytes} bytes)" if att.size_bytes is not None else ""
            att_lines.append(f"- `{att.path}`{size_info}")
        sections.append("\n".join(att_lines))

    sections.append(request.prompt.strip())
    return "\n\n".join(sections)
