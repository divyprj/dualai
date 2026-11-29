"""Loader and validator for the portable DualAI Agent Skill (`SKILL.md`)."""

from __future__ import annotations

from importlib import resources
from pathlib import Path

import yaml

from dualai.protocol.errors import ProtocolValidationError
from dualai.storage.atomic import atomic_write_text


def load_skill_markdown() -> str:
    """Load the canonical DualAI `SKILL.md` from package resources or source tree."""
    try:
        pkg_file = resources.files("dualai").joinpath("_bundled_skills/dualai/SKILL.md")
        if pkg_file.is_file():
            return pkg_file.read_text(encoding="utf-8")
    except (FileNotFoundError, ModuleNotFoundError, OSError):
        pass

    repo_skill = Path(__file__).resolve().parents[3] / "skills" / "dualai" / "SKILL.md"
    if repo_skill.is_file():
        return repo_skill.read_text(encoding="utf-8")

    raise FileNotFoundError("DualAI canonical skills/dualai/SKILL.md could not be located.")


def validate_skill_markdown(content: str) -> dict[str, object]:
    """Validate Agent Skills (`agentskills.io`) frontmatter requirements."""
    if not content.startswith("---\n"):
        raise ProtocolValidationError("SKILL.md must begin with YAML frontmatter '---'.")
    parts = content.split("\n---\n", 1)
    if len(parts) != 2:
        raise ProtocolValidationError("SKILL.md YAML frontmatter closing '---' not found.")
    raw_yaml = parts[0][4:]
    meta = yaml.safe_load(raw_yaml)
    if not isinstance(meta, dict):
        raise ProtocolValidationError("SKILL.md frontmatter must parse as a YAML mapping.")
    name = meta.get("name")
    description = meta.get("description")
    if not isinstance(name, str) or not (1 <= len(name) <= 64):
        raise ProtocolValidationError("SKILL.md 'name' must be a 1-64 char string.")
    if not isinstance(description, str) or not (1 <= len(description) <= 1024):
        raise ProtocolValidationError("SKILL.md 'description' must be a 1-1024 char string.")
    return dict(meta)


def install_skill_to_dir(skill_parent_dir: Path, *, dry_run: bool = False) -> Path:
    """Install `dualai/SKILL.md` inside `skill_parent_dir` atomically."""
    content = load_skill_markdown()
    validate_skill_markdown(content)
    target_file = skill_parent_dir / "dualai" / "SKILL.md"
    if not dry_run:
        atomic_write_text(target_file, content)
    return target_file
