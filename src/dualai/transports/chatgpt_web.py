"""Optional Playwright-backed ChatGPT Web transport isolated from DualAI core."""

from __future__ import annotations

import base64
import contextlib
import importlib.util
import time
import urllib.parse
from pathlib import Path
from typing import Any

from dualai.config.paths import DualAIPaths
from dualai.config.settings import BrowserConfig
from dualai.core.prompt_builder import build_prompt_text
from dualai.protocol.errors import SecurityViolationError
from dualai.protocol.models import (
    AgentAvailability,
    AgentKind,
    AgentRecord,
    ArtifactRef,
    Capability,
    ErrorDetail,
    RequestEnvelope,
    RequestStatus,
    ResponseEnvelope,
    utc_now,
)
from dualai.security.guard import ensure_private_dir, redact_secrets, sanitize_identifier
from dualai.transports.base import AgentTransport
from dualai.transports.browser_discovery import discover_browser
from dualai.utils.logger import Logger
from dualai.utils.text_cleaner import TextCleaner

_POPUP_TEXTS: tuple[str, ...] = (
    "Stay logged in",
    "Dismiss",
    "Next",
    "Done",
    "Okay",
    "Let's go",
    "Got it",
    "Continue",
    "Accept",
    "Close",
)

_BROWSER_CAPS: list[Capability] = [
    Capability.CHAT,
    Capability.DEEP_THINKING,
    Capability.IMAGE_GENERATION,
    Capability.VISION,
    Capability.MULTI_TURN,
]


def is_playwright_installed() -> bool:
    """Return True when the optional `playwright` package is available."""
    return importlib.util.find_spec("playwright") is not None


def _import_sync_playwright() -> Any:
    """Import Playwright lazily so DualAI core stays Playwright-free unless used."""
    from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]

    return sync_playwright


_ALLOWED_CHATGPT_HOSTS = ("chatgpt.com", "chat.openai.com")
_ALLOWED_IMAGE_HOSTS = (
    "oaiusercontent.com",
    "chatgpt.com",
    "chat.openai.com",
    "oaistatic.com",
)


def _host_matches(host: str | None, allowed: tuple[str, ...]) -> bool:
    if not host:
        return False
    lowered = host.lower()
    return any(lowered == domain or lowered.endswith(f".{domain}") for domain in allowed)


def _validate_chatgpt_url(url: str) -> str:
    """Allow only HTTPS navigation to verified ChatGPT hostnames."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not _host_matches(parsed.hostname, _ALLOWED_CHATGPT_HOSTS):
        raise SecurityViolationError(
            f"Unsupported ChatGPT target URL {url!r}: only https://chatgpt.com/ or "
            "https://chat.openai.com/ URLs are permitted."
        )
    return url


def _is_allowed_image_src(src: str) -> bool:
    """Allow only blob: or trusted OpenAI CDN HTTPS image sources."""
    parsed = urllib.parse.urlparse(src)
    if parsed.scheme == "blob":
        return True
    if parsed.scheme != "https":
        return False
    return _host_matches(parsed.hostname, _ALLOWED_IMAGE_HOSTS)


class ChatGPTWebTransport(AgentTransport):
    """Isolated Playwright Web automation adapter for ChatGPT with persistent profiles."""

    agent_id = "chatgpt"

    def __init__(self, browser_config: BrowserConfig, paths: DualAIPaths) -> None:
        self._config = browser_config
        self._paths = paths

    def profile_dir(self, account_id: str | None = None) -> Path:
        """Return the private persistent Chromium user-data directory for `account_id`."""
        acct = sanitize_identifier(
            account_id or self._config.active_account or "default",
            field_name="account_id",
        )
        return ensure_private_dir(self._paths.profiles_dir / acct)

    def has_saved_session(self, account_id: str | None = None) -> bool:
        """Check whether persistent browser cookies exist for the active profile."""
        default_dir = self.profile_dir(account_id) / "Default"
        if not default_dir.exists():
            return False
        cookie_matches = list(default_dir.glob("*Cookie*")) + list(
            default_dir.glob("Network/Cookies*")
        )
        return len(cookie_matches) > 0

    def probe(self) -> AgentRecord:
        now = utc_now()
        if not self._config.enabled:
            return AgentRecord(
                agent_id=self.agent_id,
                name="ChatGPT Web (Playwright)",
                kind=AgentKind.BROWSER,
                environment="browser",
                status=AgentAvailability.UNAVAILABLE,
                protocols=["playwright-web"],
                capabilities=_BROWSER_CAPS,
                supports_conversations=True,
                config_detected=True,
                last_verified_at=now,
                notes="Disabled in configuration.",
            )

        if not is_playwright_installed():
            return AgentRecord(
                agent_id=self.agent_id,
                name="ChatGPT Web (Playwright)",
                kind=AgentKind.BROWSER,
                environment="browser",
                status=AgentAvailability.UNAVAILABLE,
                protocols=["playwright-web"],
                capabilities=_BROWSER_CAPS,
                supports_conversations=True,
                config_detected=False,
                last_verified_at=now,
                notes="Optional 'playwright' package not installed (install dualai[browser]).",
            )

        has_session = self.has_saved_session()
        browser = discover_browser(self._config.preferred_browser)
        status = AgentAvailability.AVAILABLE if has_session else AgentAvailability.REGISTERED
        note = (
            f"Persistent browser profile ready ({browser.name})."
            if has_session
            else (
                f"Playwright ready ({browser.name}), but browser session requires login "
                "via 'dualai auth chatgpt'."
            )
        )
        return AgentRecord(
            agent_id=self.agent_id,
            name="ChatGPT Web (Playwright)",
            kind=AgentKind.BROWSER,
            environment="browser",
            status=status,
            protocols=["playwright-web"],
            capabilities=_BROWSER_CAPS,
            supports_conversations=True,
            config_detected=True,
            last_verified_at=now,
            notes=note,
            metadata={"browser": browser.name, "account": self._config.active_account},
        )

    def authenticate_interactive(self, account_id: str | None = None) -> Path:
        """Open a visible persistent browser window for manual ChatGPT login."""
        if not is_playwright_installed():
            raise RuntimeError(
                "Playwright is not installed. "
                "Install with: pip install 'dualai[browser]' && playwright install chromium"
            )
        sync_playwright = _import_sync_playwright()

        target_profile = self.profile_dir(account_id)
        browser = discover_browser(self._config.preferred_browser)
        Logger.info(
            f"Opening {browser.name} for ChatGPT login (profile: {target_profile})"
        )

        with sync_playwright() as p:
            kwargs = self._build_launch_kwargs(target_profile, headless=False, browser=browser)
            context = self._launch_context_with_fallback(p, kwargs)
            try:
                page = context.pages[0] if context.pages else context.new_page()
                page.goto("https://chatgpt.com/", timeout=60000)
                while len(context.pages) > 0:
                    time.sleep(1.0)
            except KeyboardInterrupt:
                Logger.info("Authentication window interrupted by user.")
            finally:
                with contextlib.suppress(Exception):
                    context.close()
        return target_profile

    def _build_launch_kwargs(
        self,
        profile_path: Path,
        *,
        headless: bool,
        browser: Any,
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "user_data_dir": str(profile_path),
            "headless": headless,
            "args": ["--disable-blink-features=AutomationControlled", "--start-maximized"],
            "permissions": ["clipboard-read", "clipboard-write"],
            "viewport": None,
        }
        if browser.executable_path is not None:
            kwargs["executable_path"] = str(browser.executable_path)
        elif browser.channel:
            kwargs["channel"] = browser.channel
        return kwargs

    @staticmethod
    def _launch_context_with_fallback(playwright_obj: Any, kwargs: dict[str, Any]) -> Any:
        try:
            return playwright_obj.chromium.launch_persistent_context(**kwargs)
        except Exception as exc:
            Logger.warn(
                f"System browser launch failed ({redact_secrets(str(exc))}); "
                "falling back to Chromium."
            )
            fallback = dict(kwargs)
            fallback.pop("executable_path", None)
            fallback.pop("channel", None)
            return playwright_obj.chromium.launch_persistent_context(**fallback)

    @staticmethod
    def _dismiss_popups(page: Any) -> None:
        for text in _POPUP_TEXTS:
            with contextlib.suppress(Exception):
                selector = f"button:has-text('{text}'), div[role='button']:has-text('{text}')"
                btn = page.locator(selector).first
                if btn.is_visible():
                    btn.click()
                    time.sleep(0.3)

    def execute(self, request: RequestEnvelope) -> ResponseEnvelope:
        start = time.monotonic()
        if not is_playwright_installed():
            return ResponseEnvelope(
                request_id=request.request_id,
                responder_agent=self.agent_id,
                status=RequestStatus.FAILED,
                content="",
                conversation_id=request.conversation_id,
                error=ErrorDetail(
                    code="playwright_not_installed",
                    message=(
                        "Playwright is not installed. "
                        "Install with: pip install 'dualai[browser]'"
                    ),
                    retryable=False,
                ),
                latency_ms=int((time.monotonic() - start) * 1000),
            )

        sync_playwright = _import_sync_playwright()

        profile_path = self.profile_dir()
        browser = discover_browser(self._config.preferred_browser)
        raw_target_url = str(
            request.metadata.get("external_ref")
            or self._config.active_thread_url
            or "https://chatgpt.com/"
        )
        try:
            target_url = _validate_chatgpt_url(raw_target_url)
        except SecurityViolationError as exc:
            return ResponseEnvelope(
                request_id=request.request_id,
                responder_agent=self.agent_id,
                status=RequestStatus.FAILED,
                content="",
                conversation_id=request.conversation_id,
                error=ErrorDetail(
                    code="security_violation",
                    message=str(exc),
                    retryable=False,
                ),
                latency_ms=int((time.monotonic() - start) * 1000),
            )
        prompt_text = build_prompt_text(request)
        artifacts: list[ArtifactRef] = []

        try:
            with sync_playwright() as p:
                kwargs = self._build_launch_kwargs(
                    profile_path,
                    headless=self._config.headless,
                    browser=browser,
                )
                context = self._launch_context_with_fallback(p, kwargs)
                try:
                    page = context.pages[0] if context.pages else context.new_page()
                    page.goto(target_url, timeout=60000)
                    time.sleep(2.0)
                    self._dismiss_popups(page)

                    login_sel = "button:has-text('Log in'), button[data-testid='login-button']"
                    login_btn = page.locator(login_sel).first
                    textarea = page.locator(
                        "#prompt-textarea, div[contenteditable='true']"
                    ).first
                    try:
                        textarea.wait_for(state="attached", timeout=15000)
                    except Exception as exc:
                        if login_btn.is_visible():
                            return ResponseEnvelope(
                                request_id=request.request_id,
                                responder_agent=self.agent_id,
                                status=RequestStatus.FAILED,
                                content="",
                                conversation_id=request.conversation_id,
                                error=ErrorDetail(
                                    code="authentication_required",
                                    message=(
                                        "ChatGPT Web session is not logged in. "
                                        "Run 'dualai auth chatgpt'."
                                    ),
                                    retryable=False,
                                ),
                                latency_ms=int((time.monotonic() - start) * 1000),
                            )
                        raise RuntimeError(f"Prompt textarea did not appear: {exc}") from exc

                    if request.attachments:
                        valid_files = [
                            att.path for att in request.attachments if Path(att.path).exists()
                        ]
                        if valid_files:
                            file_input = page.locator("input[type='file']").first
                            file_input.set_input_files(valid_files)
                            time.sleep(2.5)

                    textarea.click(force=True)
                    time.sleep(0.3)
                    try:
                        textarea.fill(prompt_text)
                    except Exception:
                        page.keyboard.insert_text(prompt_text)
                    time.sleep(0.5)

                    turn_sel = "[data-message-author-role='assistant']"
                    initial_turns = page.locator(turn_sel).count()
                    send_sel = "button[data-testid='send-button'], button[aria-label*='Send']"
                    send_btn = page.locator(send_sel).first
                    for _ in range(20):
                        if send_btn.is_visible() and send_btn.is_enabled():
                            break
                        time.sleep(0.5)

                    if send_btn.is_visible() and send_btn.is_enabled():
                        send_btn.click()
                    else:
                        page.keyboard.press("Enter")

                    stop_selector = "button[data-testid='stop-button'], button[aria-label*='Stop']"
                    generation_started = False
                    for _ in range(30):
                        has_stop = page.locator(stop_selector).is_visible()
                        turns_now = page.locator(turn_sel).count()
                        if has_stop or turns_now > initial_turns:
                            generation_started = True
                            break
                        time.sleep(0.5)

                    if not generation_started:
                        return ResponseEnvelope(
                            request_id=request.request_id,
                            responder_agent=self.agent_id,
                            status=RequestStatus.FAILED,
                            content="",
                            conversation_id=request.conversation_id,
                            error=ErrorDetail(
                                code="generation_not_started",
                                message="ChatGPT did not start generating a new assistant turn.",
                                retryable=True,
                            ),
                            latency_ms=int((time.monotonic() - start) * 1000),
                        )

                    deadline = time.monotonic() + request.timeout_seconds
                    timed_out = True
                    while time.monotonic() < deadline:
                        if not page.locator(stop_selector).is_visible():
                            time.sleep(1.5)
                            if not page.locator(stop_selector).is_visible():
                                timed_out = False
                                break
                        time.sleep(1.0)

                    if timed_out:
                        return ResponseEnvelope(
                            request_id=request.request_id,
                            responder_agent=self.agent_id,
                            status=RequestStatus.TIMED_OUT,
                            content="",
                            conversation_id=request.conversation_id,
                            error=ErrorDetail(
                                code="request_timeout",
                                message=(
                                    f"ChatGPT Web response timed out "
                                    f"after {request.timeout_seconds}s."
                                ),
                                retryable=True,
                            ),
                            latency_ms=int((time.monotonic() - start) * 1000),
                        )

                    turns_final = page.locator(turn_sel).count()
                    if turns_final <= initial_turns:
                        return ResponseEnvelope(
                            request_id=request.request_id,
                            responder_agent=self.agent_id,
                            status=RequestStatus.FAILED,
                            content="",
                            conversation_id=request.conversation_id,
                            error=ErrorDetail(
                                code="missing_new_turn",
                                message=(
                                    "No new assistant turn appeared after generation completed."
                                ),
                                retryable=True,
                            ),
                            latency_ms=int((time.monotonic() - start) * 1000),
                        )

                    raw_text = self._extract_markdown_or_dom(page)
                    artifacts.extend(self._extract_generated_images(page, request.request_id))
                    candidate_url = page.url or target_url
                    try:
                        final_url = _validate_chatgpt_url(candidate_url)
                    except SecurityViolationError:
                        final_url = target_url
                finally:
                    with contextlib.suppress(Exception):
                        context.close()
        except Exception as exc:
            return ResponseEnvelope(
                request_id=request.request_id,
                responder_agent=self.agent_id,
                status=RequestStatus.FAILED,
                content="",
                conversation_id=request.conversation_id,
                error=ErrorDetail(
                    code="browser_error",
                    message=redact_secrets(str(exc)),
                    retryable=True,
                ),
                latency_ms=int((time.monotonic() - start) * 1000),
            )

        cleaned = TextCleaner.clean_chatgpt_response(raw_text or "")
        if not cleaned and not artifacts:
            return ResponseEnvelope(
                request_id=request.request_id,
                responder_agent=self.agent_id,
                status=RequestStatus.FAILED,
                content="",
                conversation_id=request.conversation_id,
                error=ErrorDetail(
                    code="empty_response",
                    message="Failed to extract assistant response from ChatGPT page.",
                    retryable=True,
                ),
                latency_ms=int((time.monotonic() - start) * 1000),
            )

        return ResponseEnvelope(
            request_id=request.request_id,
            responder_agent=self.agent_id,
            status=RequestStatus.COMPLETED,
            content=cleaned or f"Generated {len(artifacts)} image artifact(s).",
            format="markdown",
            conversation_id=request.conversation_id,
            external_ref=final_url,
            artifacts=artifacts,
            latency_ms=int((time.monotonic() - start) * 1000),
        )

    @staticmethod
    def _extract_markdown_or_dom(page: Any) -> str | None:
        """Prefer native Copy button (full Markdown fidelity), falling back to DOM text."""
        with contextlib.suppress(Exception):
            copy_sel = "button[aria-label*='Copy'], button[data-testid*='copy']"
            copy_btns = page.locator(copy_sel).all()
            if copy_btns:
                copy_btns[-1].click(force=True, timeout=2500)
                time.sleep(0.5)
                copied = page.evaluate("() => navigator.clipboard.readText()")
                if isinstance(copied, str) and copied.strip():
                    return copied.strip()

        try:
            script = """() => {
                const turns = document.querySelectorAll('[data-message-author-role="assistant"]');
                if (turns.length > 0) {
                    const last = turns[turns.length - 1];
                    const md = last.querySelector('.markdown') || last;
                    const text = (md.innerText || md.textContent || "").trim();
                    if (text) return text;
                }
                return null;
            }"""
            dom_text = page.evaluate(script)
            return str(dom_text).strip() if dom_text else None
        except Exception:
            return None

    def _extract_generated_images(self, page: Any, request_id: str) -> list[ArtifactRef]:
        artifacts: list[ArtifactRef] = []
        try:
            safe_id = sanitize_identifier(request_id, field_name="request_id")
            images = page.locator(
                "[data-message-author-role='assistant'] img, img[alt*='Generated image']"
            ).all()
            if not images:
                return artifacts
            out_dir = ensure_private_dir(self._paths.artifacts_dir / safe_id)
            for idx, img in enumerate(reversed(images)):
                src = img.get_attribute("src") or ""
                if not _is_allowed_image_src(src):
                    continue
                data_url = page.evaluate(
                    """async (elem) => {
                        const res = await fetch(elem.src);
                        const blob = await res.blob();
                        return new Promise((resolve) => {
                            const reader = new FileReader();
                            reader.onloadend = () => resolve(reader.result);
                            reader.readAsDataURL(blob);
                        });
                    }""",
                    img.element_handle(),
                )
                if (
                    isinstance(data_url, str)
                    and data_url.startswith("data:image/")
                    and ";base64," in data_url
                ):
                    raw = base64.b64decode(data_url.split(";base64,", 1)[1])
                    out_file = out_dir / f"generated_{idx}.png"
                    out_file.write_bytes(raw)
                    artifacts.append(
                        ArtifactRef(
                            kind="image",
                            path=str(out_file),
                            mime_type="image/png",
                            size_bytes=len(raw),
                        )
                    )
                    break
        except Exception as exc:
            Logger.warn(f"Image artifact extraction notice: {redact_secrets(str(exc))}")
        return artifacts
