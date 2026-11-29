"""Configuration schema and persistence for DualAI."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from dualai.config.paths import DualAIPaths, resolve_paths
from dualai.storage.atomic import atomic_write_json, locked_read_json


class ProviderConfig(BaseModel):
    """Configuration for a direct CLI or HTTP provider backend."""

    model_config = ConfigDict(extra="ignore")

    kind: Literal["cli", "http"] = "http"
    enabled: bool = True
    command: str | None = None
    args: list[str] = Field(default_factory=list)
    input_mode: Literal["stdin", "arg"] | None = None
    json_output: bool | None = None
    base_url: str | None = None
    model: str | None = None
    api_key_env: str | None = None
    api_style: Literal["openai", "ollama"] | None = None
    extra_headers: dict[str, str] = Field(default_factory=dict)


class BrowserConfig(BaseModel):
    """Configuration for optional Playwright browser transports such as ChatGPT Web."""

    model_config = ConfigDict(extra="ignore")

    enabled: bool = True
    headless: bool = False
    active_thread_url: str = "https://chatgpt.com/"
    active_account: str = "default"
    preferred_browser: str | None = None
    accounts: dict[str, str] = Field(default_factory=dict)


class DualAIConfig(BaseModel):
    """Top-level configuration loaded from config.json or defaults."""

    model_config = ConfigDict(extra="ignore")

    version: str = "2.0.0"
    default_source_agent: str = "cli"
    default_target_agent: str | None = None
    default_timeout_seconds: int = Field(default=120, ge=1, le=3600)
    deep_timeout_seconds: int = Field(default=300, ge=1, le=3600)
    poll_interval_seconds: float = Field(default=0.25, ge=0.05, le=30.0)
    heartbeat_ttl_seconds: float = Field(default=90.0, ge=5.0, le=3600.0)
    max_attachment_bytes: int = Field(default=25 * 1024 * 1024, ge=1024)
    enable_mock_agent: bool = False
    providers: dict[str, ProviderConfig] = Field(default_factory=dict)
    browser: BrowserConfig = Field(default_factory=BrowserConfig)

    @classmethod
    def load(
        cls,
        config_path: Path | str | None = None,
        *,
        paths: DualAIPaths | None = None,
    ) -> DualAIConfig:
        """Load configuration from disk, returning defaults if missing."""
        resolved_paths = paths or resolve_paths(config_path=config_path)
        target = (
            Path(config_path).expanduser().resolve()
            if config_path
            else resolved_paths.config_file
        )
        raw = locked_read_json(target)
        if isinstance(raw, dict):
            return cls.model_validate(raw)
        return cls()

    def save(
        self,
        config_path: Path | str | None = None,
        *,
        paths: DualAIPaths | None = None,
    ) -> Path:
        """Persist configuration atomically with restrictive permissions."""
        resolved_paths = paths or resolve_paths(config_path=config_path)
        target = (
            Path(config_path).expanduser().resolve()
            if config_path
            else resolved_paths.config_file
        )
        atomic_write_json(target, self.model_dump(mode="json"), private=True)
        return target
