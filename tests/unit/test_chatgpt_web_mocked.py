"""Unit tests for isolated optional ChatGPTWebTransport using mocked Playwright."""

from __future__ import annotations

import base64
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from dualai.config import BrowserConfig, resolve_paths
from dualai.protocol import AgentAvailability, RequestEnvelope, RequestStatus
from dualai.transports import chatgpt_web


class _FakeLocator:
    def __init__(self, *, visible: bool = False, enabled: bool = True, count: int = 0) -> None:
        self._visible = visible
        self._enabled = enabled
        self._count = count
        self.first = self
        self.filled: list[str] = []
        self.clicked = 0
        self.uploaded: list[list[str]] = []

    def wait_for(self, **_: Any) -> None:
        return None

    def is_visible(self) -> bool:
        return self._visible

    def is_enabled(self) -> bool:
        return self._enabled

    def count(self) -> int:
        return self._count

    def click(self, **_: Any) -> None:
        self.clicked += 1

    def fill(self, text: str) -> None:
        self.filled.append(text)

    def set_input_files(self, files: list[str]) -> None:
        self.uploaded.append(files)

    def all(self) -> list[_FakeLocator]:
        return [self] if self._visible or self._count > 0 else []

    def get_attribute(self, name: str) -> str:
        if name == "src":
            return "https://files.oaiusercontent.com/generated.png"
        return ""

    def element_handle(self) -> object:
        return object()


class _FakePage:
    def __init__(self, *, turns_sequence: list[int], stop_sequence: list[bool]) -> None:
        self.url = "https://chatgpt.com/c/conv-123"
        self._turns_seq = list(turns_sequence)
        self._stop_seq = list(stop_sequence)
        self.textarea = _FakeLocator(visible=True, enabled=True)
        self.login_btn = _FakeLocator(visible=False)
        self.send_btn = _FakeLocator(visible=True, enabled=True)
        self.copy_btn = _FakeLocator(visible=True)
        self.img_loc = _FakeLocator(visible=False, count=1)
        self.keyboard = SimpleNamespace(press=lambda _: None, insert_text=lambda _: None)

    def goto(self, url: str, **_: Any) -> None:
        self.url = url

    def locator(self, selector: str) -> _FakeLocator:
        if "prompt-textarea" in selector:
            return self.textarea
        if "login-button" in selector:
            return self.login_btn
        if "send-button" in selector:
            return self.send_btn
        if "stop-button" in selector:
            val = self._stop_seq.pop(0) if self._stop_seq else False
            return _FakeLocator(visible=val)
        if "data-message-author-role='assistant']" in selector and "img" not in selector:
            val = self._turns_seq.pop(0) if len(self._turns_seq) > 1 else self._turns_seq[0]
            return _FakeLocator(count=val)
        if "Copy" in selector:
            return self.copy_btn
        if "img" in selector:
            return self.img_loc
        return _FakeLocator(visible=False)

    def evaluate(self, script: str, arg: Any = None) -> Any:
        if "clipboard" in script:
            return (
                "# Verified Markdown\n\nCopy code\n"
                "ChatGPT can make mistakes. Check important info."
            )
        if "fetch(elem.src)" in script:
            raw = base64.b64encode(b"fake-png-bytes").decode("ascii")
            return f"data:image/png;base64,{raw}"
        return None


class _FakeContext:
    def __init__(self, page: _FakePage) -> None:
        self.pages = [page]
        self.closed = False

    def new_page(self) -> _FakePage:
        return self.pages[0]

    def close(self) -> None:
        self.closed = True


def test_chatgpt_web_probe_states(tmp_path: Path, monkeypatch: Any) -> None:
    paths = resolve_paths(base_dir=tmp_path)
    transport = chatgpt_web.ChatGPTWebTransport(BrowserConfig(), paths)

    monkeypatch.setattr(chatgpt_web, "is_playwright_installed", lambda: False)
    assert transport.probe().status == AgentAvailability.UNAVAILABLE

    monkeypatch.setattr(chatgpt_web, "is_playwright_installed", lambda: True)
    assert transport.probe().status == AgentAvailability.REGISTERED

    cookie_dir = transport.profile_dir("default") / "Default" / "Network"
    cookie_dir.mkdir(parents=True)
    (cookie_dir / "Cookies").write_bytes(b"sqlite")
    assert transport.probe().status == AgentAvailability.AVAILABLE


def test_chatgpt_web_execute_extracts_markdown_and_prevents_stale_turn(
    tmp_path: Path, monkeypatch: Any
) -> None:
    paths = resolve_paths(base_dir=tmp_path)
    transport = chatgpt_web.ChatGPTWebTransport(BrowserConfig(headless=True), paths)
    monkeypatch.setattr(chatgpt_web, "is_playwright_installed", lambda: True)
    monkeypatch.setattr(chatgpt_web.time, "sleep", lambda _: None)

    page = _FakePage(turns_sequence=[1, 2, 2], stop_sequence=[True, False, False])
    fake_ctx = _FakeContext(page)

    class _FakePW:
        def __enter__(self) -> Any:
            return SimpleNamespace(
                chromium=SimpleNamespace(launch_persistent_context=lambda **_: fake_ctx)
            )

        def __exit__(self, *_: Any) -> None:
            return None

    monkeypatch.setattr(chatgpt_web, "_import_sync_playwright", lambda: _FakePW)

    req = RequestEnvelope(target_agent="chatgpt", prompt="Summarize Raft")
    resp = transport.execute(req)
    assert resp.status == RequestStatus.COMPLETED
    assert resp.content == "# Verified Markdown"
    assert resp.external_ref == "https://chatgpt.com/"
    assert fake_ctx.closed is True
    assert len(resp.artifacts) == 1
    assert Path(resp.artifacts[0].path).read_bytes() == b"fake-png-bytes"

    # When no new assistant turn appears, execute must fail rather than returning a stale turn.
    stale_page = _FakePage(turns_sequence=[1, 1, 1], stop_sequence=[False] * 35)
    stale_ctx = _FakeContext(stale_page)

    class _StalePW:
        def __enter__(self) -> Any:
            return SimpleNamespace(
                chromium=SimpleNamespace(launch_persistent_context=lambda **_: stale_ctx)
            )

        def __exit__(self, *_: Any) -> None:
            return None

    monkeypatch.setattr(chatgpt_web, "_import_sync_playwright", lambda: _StalePW)
    stale_resp = transport.execute(req)
    assert stale_resp.status == RequestStatus.FAILED
    assert stale_resp.error is not None
    assert stale_resp.error.code == "generation_not_started"
    assert sys.version_info >= (3, 10)

    # Reject disallowed external_ref URLs (file://, localhost, foreign domain)
    for bad_url in ("file:///etc/passwd", "http://127.0.0.1:8080/", "https://evil.example/c/1"):
        bad_req = RequestEnvelope(
            target_agent="chatgpt",
            prompt="Hi",
            metadata={"external_ref": bad_url},
        )
        bad_resp = transport.execute(bad_req)
        assert bad_resp.status == RequestStatus.FAILED
        assert bad_resp.error is not None
        assert bad_resp.error.code == "security_violation"
