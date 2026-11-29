"""Backward-compatible file-bridge watcher for prompt.md -> report.md workflows."""

from __future__ import annotations

import hashlib
import signal
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from dualai.core.engine import DualAIEngine
from dualai.protocol.models import RequestMode, RequestStatus
from dualai.storage.atomic import atomic_write_text
from dualai.utils.logger import Logger

_PLACEHOLDER_PREFIXES: tuple[str, ...] = (
    "# Dual-AI Prompt Buffer",
    "# Bridge Initialized",
    "Enter your prompt",
)


def _is_placeholder(content: str) -> bool:
    stripped = content.strip()
    return not stripped or any(stripped.startswith(prefix) for prefix in _PLACEHOLDER_PREFIXES)


def process_bridge_once(
    engine: DualAIEngine,
    bridge_dir: Path,
    *,
    target: str = "chatgpt",
    last_digest: str | None = None,
) -> tuple[str | None, bool]:
    """Check `bridge_dir/prompt.md` once and process if new non-placeholder content exists."""
    prompt_file = bridge_dir / "prompt.md"
    report_file = bridge_dir / "report.md"
    if not prompt_file.exists():
        return last_digest, False

    raw = prompt_file.read_text(encoding="utf-8-sig", errors="replace").strip()
    if _is_placeholder(raw):
        return last_digest, False

    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    if digest == last_digest:
        return last_digest, False

    deep_requested = (
        "[SYSTEM DIRECTIVE: DEEP THINKING" in raw
        or raw[:32].lower().startswith("deep:")
    )
    mode = RequestMode.DEEP if deep_requested else RequestMode.STANDARD
    Logger.info(f"Bridge watcher detected prompt ({len(raw)} chars) for target '{target}'...")
    _, response = engine.submit(raw, target=target, source="file-watcher", mode=mode, wait=True)
    if response is None:
        return digest, False

    if response.status == RequestStatus.COMPLETED:
        atomic_write_text(report_file, response.content + "\n")
        Logger.success(f"Wrote verbatim response to {report_file} ({len(response.content)} chars).")
        return digest, True

    err_msg = response.error.message if response.error else response.status.value
    ts = datetime.now(timezone.utc).isoformat()
    atomic_write_text(
        report_file,
        f"# DualAI Bridge Error ({ts})\n\nStatus: `{response.status.value}`\n\n{err_msg}\n",
    )
    Logger.error(f"Bridge request failed: {err_msg}")
    return digest, False


def run_bridge_watcher(
    engine: DualAIEngine,
    bridge_dir: Path,
    *,
    target: str = "chatgpt",
    poll_interval: float = 1.0,
) -> int:
    """Run continuous file watcher loop until interrupted."""
    bridge_dir.mkdir(parents=True, exist_ok=True)
    prompt_file = bridge_dir / "prompt.md"
    report_file = bridge_dir / "report.md"
    if not prompt_file.exists():
        atomic_write_text(prompt_file, "# Dual-AI Prompt Buffer\n\nEnter your prompt here.\n")
    if not report_file.exists():
        atomic_write_text(report_file, "# Dual-AI Response Report\n")

    running = True

    def _stop(_signum: int, _frame: object) -> None:
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _stop)
    if sys.platform != "win32" and hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _stop)

    Logger.info(f"Bridge watcher listening on {prompt_file} -> {report_file} (target={target})")
    last_digest: str | None = None
    while running:
        try:
            last_digest, _ = process_bridge_once(
                engine,
                bridge_dir,
                target=target,
                last_digest=last_digest,
            )
            time.sleep(poll_interval)
        except KeyboardInterrupt:
            break
        except Exception as exc:
            Logger.error(f"Watcher cycle error: {exc}")
            time.sleep(max(1.0, poll_interval))
    Logger.info("Bridge watcher stopped cleanly.")
    return 0
