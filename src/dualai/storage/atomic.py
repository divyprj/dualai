"""Cross-platform atomic file operations and advisory locking."""

from __future__ import annotations

import contextlib
import json
import os
import stat
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from filelock import FileLock, Timeout

from dualai.protocol.errors import StorageError
from dualai.security.guard import ensure_private_dir, set_private_file_permissions

T = TypeVar("T")

_WINDOWS_REPLACE_RETRIES = 5


def _replace_with_retry(src: Path, dst: Path) -> None:
    """Replace `dst` atomically with bounded PermissionError retries for Windows indexers."""
    delay = 0.02
    for attempt in range(_WINDOWS_REPLACE_RETRIES):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == _WINDOWS_REPLACE_RETRIES - 1:
                raise
            time.sleep(delay)
            delay *= 2


def _prepare_parent(parent: Path, *, private: bool) -> None:
    if private:
        ensure_private_dir(parent)
    else:
        parent.mkdir(parents=True, exist_ok=True)


def _resolve_non_private_mode(dst: Path) -> int:
    """Preserve existing file permissions when updating, or use standard 0644 for new files."""
    if dst.exists():
        with contextlib.suppress(OSError):
            return stat.S_IMODE(dst.stat().st_mode)
    return 0o644


def _write_temp_and_replace(dst: Path, content: str, *, private: bool) -> None:
    """Write content into a same-directory temp file, fsync, set mode, and replace atomically."""
    fd, raw_tmp = tempfile.mkstemp(
        dir=str(dst.parent),
        prefix=f".{dst.name}.",
        suffix=".tmp",
    )
    tmp_path = Path(raw_tmp)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        if private:
            set_private_file_permissions(tmp_path)
        elif os.name == "posix":
            target_mode = _resolve_non_private_mode(dst)
            with contextlib.suppress(OSError):
                tmp_path.chmod(target_mode)
        _replace_with_retry(tmp_path, dst)
        if private:
            set_private_file_permissions(dst)
    except BaseException:
        if tmp_path.exists():
            with contextlib.suppress(OSError):
                tmp_path.unlink()
        raise


def lock_for(path: Path, *, timeout: float = 10.0, private: bool = False) -> FileLock:
    """Return an advisory cross-platform FileLock associated with `path`."""
    _prepare_parent(path.parent, private=private)
    return FileLock(f"{path}.lock", timeout=timeout)


def atomic_write_text(
    path: Path,
    content: str,
    *,
    private: bool = False,
    lock_timeout: float = 10.0,
) -> None:
    """Write UTF-8 text atomically using advisory file locking and fsync + os.replace."""
    lock = lock_for(path, timeout=lock_timeout, private=private)
    try:
        with lock:
            _write_temp_and_replace(path, content, private=private)
    except Timeout as exc:
        raise StorageError(f"Timed out acquiring lock for '{path}'.") from exc
    except OSError as exc:
        raise StorageError(f"Failed atomic write to '{path}': {exc}") from exc


def atomic_write_json(
    path: Path,
    payload: Any,
    *,
    private: bool = False,
    lock_timeout: float = 10.0,
) -> None:
    """Serialize JSON deterministically and write atomically."""
    encoded = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    atomic_write_text(path, encoded, private=private, lock_timeout=lock_timeout)


def locked_read_json(path: Path, *, lock_timeout: float = 10.0) -> Any | None:
    """Read JSON under advisory lock, returning None if the file does not exist."""
    if not path.exists():
        return None
    lock = lock_for(path, timeout=lock_timeout, private=False)
    try:
        with lock:
            if not path.exists():
                return None
            with path.open("r", encoding="utf-8-sig") as handle:
                return json.load(handle)
    except Timeout as exc:
        raise StorageError(f"Timed out acquiring read lock for '{path}'.") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise StorageError(f"Failed reading JSON from '{path}': {exc}") from exc


def locked_update_json(
    path: Path,
    updater: Callable[[dict[str, Any] | None], dict[str, Any]],
    *,
    private: bool = False,
    lock_timeout: float = 10.0,
) -> dict[str, Any]:
    """Perform a read-modify-write cycle atomically under a single advisory lock."""
    lock = lock_for(path, timeout=lock_timeout, private=private)
    try:
        with lock:
            current: dict[str, Any] | None = None
            if path.exists():
                with path.open("r", encoding="utf-8-sig") as handle:
                    loaded = json.load(handle)
                if isinstance(loaded, dict):
                    current = loaded
                else:
                    raise StorageError(
                        f"Expected JSON object in '{path}', found {type(loaded).__name__}."
                    )

            updated = updater(current)
            encoded = json.dumps(updated, indent=2, ensure_ascii=False) + "\n"
            _write_temp_and_replace(path, encoded, private=private)
            return updated
    except Timeout as exc:
        raise StorageError(f"Timed out acquiring update lock for '{path}'.") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise StorageError(f"Failed atomic update of '{path}': {exc}") from exc
