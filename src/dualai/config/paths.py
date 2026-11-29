"""Cross-platform path resolution for DualAI configuration, data, state, and caches."""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath

from platformdirs import PlatformDirs


@dataclass(frozen=True)
class DualAIPaths:
    """Resolved runtime directories and files for a DualAI instance."""

    config_dir: Path
    data_dir: Path
    state_dir: Path
    cache_dir: Path
    config_file: Path

    @property
    def profiles_dir(self) -> Path:
        """Directory storing persistent browser profiles (when browser transport is enabled)."""
        return self.data_dir / "browser_profiles"

    @property
    def logs_dir(self) -> Path:
        """Directory storing diagnostic log files."""
        return self.state_dir / "logs"

    @property
    def requests_dir(self) -> Path:
        """Directory storing request envelopes."""
        return self.state_dir / "requests"

    @property
    def responses_dir(self) -> Path:
        """Directory storing response envelopes."""
        return self.state_dir / "responses"

    @property
    def agents_dir(self) -> Path:
        """Directory storing live agent status and heartbeat records."""
        return self.state_dir / "agents"

    @property
    def conversations_dir(self) -> Path:
        """Directory storing conversation references."""
        return self.state_dir / "conversations"

    @property
    def artifacts_dir(self) -> Path:
        """Directory storing response artifacts such as downloaded images."""
        return self.data_dir / "artifacts"


def platform_standard_dirs(
    platform_name: str,
    home: str,
    env: Mapping[str, str] | None = None,
) -> dict[str, PurePosixPath | PureWindowsPath]:
    """Compute canonical OS-specific config, data, state, and cache paths purely for any OS."""
    env_map = env or {}
    norm = platform_name.lower()

    if norm.startswith("win"):
        home_win = PureWindowsPath(home)
        local_appdata = PureWindowsPath(
            env_map.get("LOCALAPPDATA") or str(home_win / "AppData" / "Local")
        )
        base = local_appdata / "dualai"
        return {
            "config_dir": base,
            "data_dir": base,
            "state_dir": base / "state",
            "cache_dir": base / "Cache",
        }

    home_posix = PurePosixPath(home)
    if norm == "darwin" or norm == "macos":
        app_support = home_posix / "Library" / "Application Support" / "dualai"
        return {
            "config_dir": app_support,
            "data_dir": app_support,
            "state_dir": app_support / "state",
            "cache_dir": home_posix / "Library" / "Caches" / "dualai",
        }

    xdg_config = PurePosixPath(env_map.get("XDG_CONFIG_HOME") or str(home_posix / ".config"))
    xdg_data = PurePosixPath(
        env_map.get("XDG_DATA_HOME") or str(home_posix / ".local" / "share")
    )
    xdg_state = PurePosixPath(
        env_map.get("XDG_STATE_HOME") or str(home_posix / ".local" / "state")
    )
    xdg_cache = PurePosixPath(env_map.get("XDG_CACHE_HOME") or str(home_posix / ".cache"))
    return {
        "config_dir": xdg_config / "dualai",
        "data_dir": xdg_data / "dualai",
        "state_dir": xdg_state / "dualai",
        "cache_dir": xdg_cache / "dualai",
    }


def resolve_paths(
    *,
    base_dir: Path | str | None = None,
    state_dir: Path | str | None = None,
    config_path: Path | str | None = None,
    project_dir: Path | str | None = None,
    env: Mapping[str, str] | None = None,
) -> DualAIPaths:
    """Resolve runtime DualAI paths using explicit arguments, env vars, or OS defaults."""
    env_map = os.environ if env is None else env

    if base_dir is not None:
        root = Path(base_dir).expanduser().resolve()
        cfg_dir = root
        data_dir = root
        resolved_state = Path(state_dir).expanduser().resolve() if state_dir else root / "state"
        cache_dir = root / "cache"
    elif env_map.get("DUALAI_HOME"):
        root = Path(env_map["DUALAI_HOME"]).expanduser().resolve()
        cfg_dir = root
        data_dir = root
        resolved_state = Path(state_dir).expanduser().resolve() if state_dir else root / "state"
        cache_dir = root / "cache"
    else:
        effective_project = Path.cwd() if project_dir is None else Path(project_dir).expanduser()
        local_dualai = effective_project / ".dualai"
        if local_dualai.is_dir():
            root = local_dualai.resolve()
            cfg_dir = root
            data_dir = root
            resolved_state = (
                Path(state_dir).expanduser().resolve() if state_dir else root / "state"
            )
            cache_dir = root / "cache"
        else:
            dirs = PlatformDirs(appname="dualai", appauthor=False)
            cfg_dir = Path(dirs.user_config_dir)
            data_dir = Path(dirs.user_data_dir)
            state_base = (
                Path(dirs.user_state_dir)
                if sys.platform.startswith("linux")
                else Path(dirs.user_data_dir) / "state"
            )
            resolved_state = Path(state_dir).expanduser().resolve() if state_dir else state_base
            cache_dir = Path(dirs.user_cache_dir)

    if env_map.get("DUALAI_STATE_DIR") and state_dir is None:
        resolved_state = Path(env_map["DUALAI_STATE_DIR"]).expanduser().resolve()

    if config_path is not None:
        cfg_file = Path(config_path).expanduser().resolve()
        cfg_dir = cfg_file.parent
    elif env_map.get("DUALAI_CONFIG"):
        cfg_file = Path(env_map["DUALAI_CONFIG"]).expanduser().resolve()
        cfg_dir = cfg_file.parent
    else:
        cfg_file = cfg_dir / "config.json"

    return DualAIPaths(
        config_dir=cfg_dir,
        data_dir=data_dir,
        state_dir=resolved_state,
        cache_dir=cache_dir,
        config_file=cfg_file,
    )
