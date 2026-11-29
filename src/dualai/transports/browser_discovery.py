"""Cross-platform browser binary discovery for Linux, Windows, and macOS."""

from __future__ import annotations

import os
import shutil
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class BrowserCandidate:
    """Discovered local Chromium-family browser installation."""

    name: str
    executable_path: Path | None = None
    channel: str | None = None


def candidate_browser_paths(
    platform_name: str | None = None,
    env: Mapping[str, str] | None = None,
) -> list[tuple[str, str]]:
    """Return ordered `(browser_name, path_string)` candidates for the target OS."""
    plat = (platform_name or sys.platform).lower()
    env_map = os.environ if env is None else env

    if plat.startswith("win"):
        program_files = env_map.get("PROGRAMFILES", r"C:\Program Files")
        program_files_x86 = env_map.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
        local_appdata = env_map.get("LOCALAPPDATA", "")
        candidates: list[tuple[str, str]] = [
            ("Brave", rf"{program_files}\BraveSoftware\Brave-Browser\Application\brave.exe"),
            ("Brave", rf"{program_files_x86}\BraveSoftware\Brave-Browser\Application\brave.exe"),
            ("Chrome", rf"{program_files}\Google\Chrome\Application\chrome.exe"),
            ("Chrome", rf"{program_files_x86}\Google\Chrome\Application\chrome.exe"),
            ("Edge", rf"{program_files_x86}\Microsoft\Edge\Application\msedge.exe"),
            ("Edge", rf"{program_files}\Microsoft\Edge\Application\msedge.exe"),
        ]
        if local_appdata:
            candidates.insert(
                2,
                ("Brave", rf"{local_appdata}\BraveSoftware\Brave-Browser\Application\brave.exe"),
            )
            candidates.insert(
                5,
                ("Chrome", rf"{local_appdata}\Google\Chrome\Application\chrome.exe"),
            )
        return candidates

    if plat == "darwin" or plat == "macos":
        home = env_map.get("HOME", str(Path.home()))
        return [
            ("Brave", "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"),
            ("Brave", f"{home}/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"),
            ("Chrome", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            ("Chrome", f"{home}/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
            ("Edge", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
            ("Chromium", "/Applications/Chromium.app/Contents/MacOS/Chromium"),
        ]

    return [
        ("Brave", "/usr/bin/brave-browser"),
        ("Brave", "/usr/bin/brave"),
        ("Brave", "/snap/bin/brave"),
        ("Chrome", "/usr/bin/google-chrome"),
        ("Chrome", "/usr/bin/google-chrome-stable"),
        ("Chromium", "/usr/bin/chromium"),
        ("Chromium", "/usr/bin/chromium-browser"),
        ("Chromium", "/snap/bin/chromium"),
        ("Edge", "/usr/bin/microsoft-edge"),
        ("Edge", "/usr/bin/microsoft-edge-stable"),
    ]


def discover_browser(
    preferred: str | None = None,
    *,
    platform_name: str | None = None,
    env: Mapping[str, str] | None = None,
    exists_fn: Callable[[str], bool] = os.path.exists,
    which_fn: Callable[[str], str | None] = shutil.which,
) -> BrowserCandidate:
    """Locate an installed Chromium-family browser across Windows, macOS, and Linux."""
    candidates = candidate_browser_paths(platform_name=platform_name, env=env)
    if preferred:
        pref_lower = preferred.lower()
        candidates = sorted(
            candidates,
            key=lambda item: (0 if pref_lower in item[0].lower() else 1),
        )

    for name, raw_path in candidates:
        if exists_fn(raw_path):
            return BrowserCandidate(name=name, executable_path=Path(raw_path))

    plat = (platform_name or sys.platform).lower()
    if not plat.startswith("win") and plat not in {"darwin", "macos"}:
        for name, exe in (
            ("Brave", "brave-browser"),
            ("Brave", "brave"),
            ("Chrome", "google-chrome"),
            ("Chromium", "chromium"),
            ("Chromium", "chromium-browser"),
            ("Edge", "microsoft-edge"),
        ):
            found = which_fn(exe)
            if found:
                return BrowserCandidate(name=name, executable_path=Path(found))

    return BrowserCandidate(name="Playwright Chromium", executable_path=None, channel=None)
