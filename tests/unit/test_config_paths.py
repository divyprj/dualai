"""Unit tests for cross-platform path resolution and DualAIConfig persistence."""

from __future__ import annotations

from pathlib import Path, PurePosixPath, PureWindowsPath

from dualai.config import DualAIConfig, platform_standard_dirs, resolve_paths


def test_platform_standard_dirs_across_all_desktop_oses() -> None:
    win_dirs = platform_standard_dirs(
        "win32",
        r"C:\Users\alice",
        env={"LOCALAPPDATA": r"C:\Users\alice\AppData\Local"},
    )
    assert isinstance(win_dirs["config_dir"], PureWindowsPath)
    assert str(win_dirs["config_dir"]) == r"C:\Users\alice\AppData\Local\dualai"
    assert str(win_dirs["cache_dir"]) == r"C:\Users\alice\AppData\Local\dualai\Cache"

    mac_dirs = platform_standard_dirs("darwin", "/Users/alice")
    assert isinstance(mac_dirs["config_dir"], PurePosixPath)
    assert str(mac_dirs["config_dir"]) == "/Users/alice/Library/Application Support/dualai"
    assert str(mac_dirs["cache_dir"]) == "/Users/alice/Library/Caches/dualai"

    linux_dirs = platform_standard_dirs(
        "linux",
        "/home/alice",
        env={"XDG_CONFIG_HOME": "/home/alice/.cfg", "XDG_STATE_HOME": "/home/alice/.st"},
    )
    assert str(linux_dirs["config_dir"]) == "/home/alice/.cfg/dualai"
    assert str(linux_dirs["state_dir"]) == "/home/alice/.st/dualai"


def test_resolve_paths_precedence_and_config_roundtrip(tmp_path: Path) -> None:
    home_dir = tmp_path / "dualai_home"
    paths = resolve_paths(env={"DUALAI_HOME": str(home_dir)})
    assert paths.config_dir == home_dir.resolve()
    assert paths.state_dir == (home_dir / "state").resolve()
    assert paths.config_file == (home_dir / "config.json").resolve()

    cfg = DualAIConfig(default_source_agent="cursor", default_timeout_seconds=90)
    saved = cfg.save(paths=paths)
    assert saved.exists()
    loaded = DualAIConfig.load(paths=paths)
    assert loaded.default_source_agent == "cursor"
    assert loaded.default_timeout_seconds == 90


def test_project_local_dualai_dir_discovery(tmp_path: Path) -> None:
    proj = tmp_path / "repo"
    (proj / ".dualai").mkdir(parents=True)
    paths = resolve_paths(project_dir=proj, env={})
    assert paths.config_dir == (proj / ".dualai").resolve()
