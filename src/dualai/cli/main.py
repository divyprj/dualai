"""Unified cross-platform CLI for DualAI."""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import json
import platform
import sys
from pathlib import Path
from typing import Any

from dualai import __version__
from dualai.cli.watcher import run_bridge_watcher
from dualai.core.engine import DualAIEngine
from dualai.integrations import default_registry
from dualai.mcp.server import run_mcp_server
from dualai.protocol.errors import DualAIError
from dualai.protocol.models import RequestMode, RequestStatus
from dualai.security.guard import (
    format_untrusted_envelope,
    redact_secrets,
    sanitize_untrusted_text,
)
from dualai.transports.browser_discovery import discover_browser
from dualai.transports.chatgpt_web import ChatGPTWebTransport


def _configure_stdio_utf8() -> None:
    """Ensure UTF-8 console output on Windows terminals without failing mypy."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            with contextlib.suppress(OSError):
                reconfigure(encoding="utf-8", errors="replace")


def _print_json(payload: Any) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def _cmd_agents(engine: DualAIEngine, args: argparse.Namespace) -> int:
    records = engine.list_agents(only_available=args.available)
    if args.json:
        _print_json([r.model_dump(mode="json") for r in records])
        return 0

    if not records:
        print("No matching agents found.")
        return 0

    for rec in records:
        protos = ",".join(rec.protocols)
        print(
            f"{rec.agent_id:16s} {rec.status.value:20s} "
            f"{rec.kind.value:10s} [{protos}] {rec.notes}"
        )
    return 0


def _cmd_status(engine: DualAIEngine, args: argparse.Namespace) -> int:
    if args.agent_id:
        rec = engine.get_agent_status(args.agent_id)
        if args.json:
            _print_json(rec.model_dump(mode="json"))
        else:
            print(f"Agent:  {rec.agent_id} ({rec.name})")
            print(f"Kind:   {rec.kind.value}")
            print(f"Status: {rec.status.value}")
            print(f"Notes:  {rec.notes}")
        return 0

    agents = engine.list_agents()
    recent = engine.list_requests(limit=10)
    paths_info = {
        "config_file": str(engine.paths.config_file),
        "data_dir": str(engine.paths.data_dir),
        "state_dir": str(engine.paths.state_dir),
        "cache_dir": str(engine.paths.cache_dir),
    }
    ready_count = len(
        [
            a
            for a in agents
            if a.status.value in {"available", "connected", "actively_responsive"}
        ]
    )
    payload: dict[str, Any] = {
        "version": __version__,
        "platform": sys.platform,
        "paths": paths_info,
        "agents_total": len(agents),
        "agents_ready": ready_count,
        "recent_requests": len(recent),
    }
    if args.json:
        _print_json(payload)
    else:
        print(f"DualAI {__version__} ({sys.platform})")
        print(f"Config: {paths_info['config_file']}")
        print(f"State:  {paths_info['state_dir']}")
        print(f"Agents: {ready_count}/{len(agents)} ready")
    return 0


def _cmd_ask(engine: DualAIEngine, args: argparse.Namespace) -> int:
    prompt = " ".join(args.prompt).strip()
    mode = RequestMode.DEEP if args.deep else RequestMode(args.mode)
    req, resp = engine.submit(
        prompt,
        target=args.target,
        source=args.source,
        mode=mode,
        attachments=args.attach,
        conversation_id=args.conversation,
        timeout_seconds=args.timeout,
        idempotency_key=args.idempotency_key,
        wait=not args.async_mode,
    )
    if args.json:
        _print_json(
            {
                "request": req.model_dump(mode="json"),
                "response": resp.model_dump(mode="json") if resp else None,
            }
        )
        if resp is not None and resp.status != RequestStatus.COMPLETED:
            return 1
        return 0

    if args.async_mode or resp is None:
        print(f"Queued request {req.request_id} -> {req.target_agent} (status={req.status.value})")
        return 0

    if resp.status == RequestStatus.COMPLETED:
        if args.raw:
            print(sanitize_untrusted_text(resp.content))
        else:
            print(format_untrusted_envelope(resp))
        return 0

    err_msg = resp.error.message if resp.error else f"Request ended with {resp.status.value}"
    print(f"Error ({resp.status.value}): {redact_secrets(err_msg)}", file=sys.stderr)
    return 1


def _cmd_compare(engine: DualAIEngine, args: argparse.Namespace) -> int:
    targets = [item.strip() for item in args.targets.split(",") if item.strip()]
    prompt = " ".join(args.prompt).strip()
    result = engine.compare(
        prompt,
        targets=targets,
        source=args.source,
        mode=RequestMode(args.mode),
        timeout_seconds=args.timeout,
    )
    if args.json:
        _print_json(result.model_dump(mode="json"))
        return 0 if result.succeeded else 1

    print(
        f"Compared {len(result.targets)} agents in {result.elapsed_ms}ms "
        f"(succeeded={result.succeeded}, failed={result.failed})"
    )
    for target in result.targets:
        resp = result.responses[target]
        print(f"\n=== {target} [{resp.status.value}] ===")
        if resp.status == RequestStatus.COMPLETED:
            if args.raw:
                print(sanitize_untrusted_text(resp.content))
            else:
                print(format_untrusted_envelope(resp))
        else:
            msg = resp.error.message if resp.error else "Unknown error"
            print(f"ERROR: {redact_secrets(msg)}")
    return 0 if result.succeeded else 1


def _cmd_request(engine: DualAIEngine, args: argparse.Namespace) -> int:
    if args.req_action == "get":
        req = engine.get_request(args.request_id)
        resp = engine.get_response(args.request_id)
        if args.json:
            _print_json(
                {
                    "request": req.model_dump(mode="json"),
                    "response": resp.model_dump(mode="json") if resp else None,
                }
            )
            return 0
        print(f"Request: {req.request_id} ({req.source_agent} -> {req.target_agent})")
        print(f"Status:  {req.status.value}")
        if resp is not None:
            print(format_untrusted_envelope(resp) if resp.content else str(resp.error))
        return 0

    if args.req_action == "list":
        parsed_status = RequestStatus(args.status) if args.status else None
        items = engine.list_requests(
            status=parsed_status,
            target_agent=args.target,
            limit=args.limit,
        )
        if args.json:
            _print_json([item.model_dump(mode="json") for item in items])
            return 0
        for item in items:
            print(
                f"{item.request_id} {item.status.value:10s} "
                f"{item.source_agent} -> {item.target_agent}: {item.prompt[:60]}"
            )
        return 0

    if args.req_action == "cancel":
        cancelled = engine.cancel_request(args.request_id)
        if args.json:
            _print_json(cancelled.model_dump(mode="json"))
        else:
            print(f"Request {cancelled.request_id} status: {cancelled.status.value}")
        return 0

    return 2


def _cmd_inbox(engine: DualAIEngine, args: argparse.Namespace) -> int:
    if args.inbox_action == "register":
        rec = engine.register_session(
            args.agent_id,
            name=args.name,
            environment=args.environment,
        )
        if args.json:
            _print_json(rec.model_dump(mode="json"))
        else:
            print(f"Registered active session '{rec.agent_id}' ({rec.status.value})")
        return 0

    if args.inbox_action == "poll":
        items = engine.poll_inbox(args.agent_id, claim=args.claim)
        if args.json:
            _print_json([item.model_dump(mode="json") for item in items])
            return 0
        if not items:
            print(f"No pending requests for '{args.agent_id}'.")
            return 0
        for item in items:
            print(
                f"{item.request_id} [{item.status.value}] "
                f"from {item.source_agent}: {item.prompt}"
            )
        return 0

    if args.inbox_action == "reply":
        content = " ".join(args.content).strip()
        resp = engine.submit_response(
            args.request_id,
            responder_agent=args.agent,
            content=content,
            status=RequestStatus.FAILED if args.failed else RequestStatus.COMPLETED,
            error_message=content if args.failed else None,
        )
        if args.json:
            _print_json(resp.model_dump(mode="json"))
        else:
            print(f"Submitted response for {resp.request_id} ({resp.status.value})")
        return 0

    return 2


def _cmd_doctor(engine: DualAIEngine, args: argparse.Namespace) -> int:
    deps = ("pydantic", "mcp", "filelock", "platformdirs", "yaml", "tomli_w", "playwright")
    dep_status = {name: (importlib.util.find_spec(name) is not None) for name in deps}
    browser = discover_browser(engine.config.browser.preferred_browser)
    agents = engine.list_agents()
    paths_info = {
        "config_file": str(engine.paths.config_file),
        "data_dir": str(engine.paths.data_dir),
        "state_dir": str(engine.paths.state_dir),
        "cache_dir": str(engine.paths.cache_dir),
    }
    report: dict[str, Any] = {
        "version": __version__,
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "machine": platform.machine(),
        "paths": paths_info,
        "dependencies": dep_status,
        "browser_discovered": {
            "name": browser.name,
            "executable": str(browser.executable_path) if browser.executable_path else None,
        },
        "agents": [
            {"agent_id": a.agent_id, "status": a.status.value, "kind": a.kind.value}
            for a in agents
        ],
    }
    if args.json:
        _print_json(report)
        return 0

    print(f"DualAI Doctor (v{__version__})")
    print(f"Python:   {report['python']} on {report['platform']} ({report['machine']})")
    print(f"Config:   {paths_info['config_file']}")
    print(f"State:    {paths_info['state_dir']}")
    print(f"Browser:  {browser.name} ({browser.executable_path or 'bundled/fallback'})")
    mods = ", ".join(f"{k}={'OK' if v else 'missing'}" for k, v in dep_status.items())
    print(f"Modules:  {mods}")
    print(f"Agents:   {len(agents)} known")
    return 0


def _cmd_auth(engine: DualAIEngine, args: argparse.Namespace) -> int:
    if args.provider != "chatgpt":
        print(f"Unsupported interactive auth provider: {args.provider}", file=sys.stderr)
        return 1
    transport = ChatGPTWebTransport(engine.config.browser, engine.paths)
    profile = transport.authenticate_interactive(account_id=args.account)
    print(f"Saved ChatGPT browser profile in {profile}")
    return 0


def _cmd_integrate(args: argparse.Namespace) -> int:
    registry = default_registry()
    if args.int_action == "list":
        rows = []
        for adapter in registry.list_adapters():
            detected = adapter.detect()
            rows.append(
                {
                    "agent_id": adapter.spec.agent_id,
                    "display_name": adapter.spec.display_name,
                    "category": adapter.spec.category,
                    "detected": detected,
                    "mcp": adapter.spec.supports_mcp,
                    "skills": adapter.spec.supports_skills,
                    "cli_invoke": adapter.spec.supports_cli_invoke,
                    "scopes": list(adapter.spec.supported_scopes),
                    "verification_status": adapter.spec.verification_status,
                }
            )
        if args.json:
            _print_json(rows)
            return 0
        for row in rows:
            det = "detected" if row["detected"] else "not-detected"
            print(
                f"{row['agent_id']:16s} {det:14s} "
                f"status={row['verification_status']} ({row['display_name']})"
            )
        return 0

    if args.int_action == "show":
        adapter = registry.get(args.agent_id)
        project_dir = Path(args.project_dir) if args.project_dir else None
        cfg_path = adapter.resolve_mcp_config_path(args.scope, project_dir=project_dir)
        skill_dir = adapter.resolve_skill_dir(args.scope, project_dir=project_dir)
        snippet = adapter.render_mcp_snippet(command=args.mcp_command, args=args.mcp_args)
        payload = {
            "agent_id": adapter.spec.agent_id,
            "scope": args.scope,
            "config_path": str(cfg_path) if cfg_path else None,
            "skill_dir": str(skill_dir) if skill_dir else None,
            "snippet": snippet,
            "cli_hint": adapter.spec.cli_add_hint,
        }
        if args.json:
            _print_json(payload)
            return 0
        print(f"Agent:      {adapter.spec.display_name} ({adapter.spec.agent_id})")
        print(f"ConfigPath: {payload['config_path']}")
        if payload["skill_dir"]:
            print(f"SkillDir:   {payload['skill_dir']}")
        print(f"\n{snippet}")
        return 0

    if args.int_action == "install":
        adapter = registry.get(args.agent_id)
        project_dir = Path(args.project_dir) if args.project_dir else None
        result = adapter.install(
            args.scope,
            command=args.mcp_command,
            args=args.mcp_args,
            project_dir=project_dir,
            dry_run=args.dry_run,
            install_skill=not args.no_skill,
        )
        if args.json:
            _print_json(result.model_dump(mode="json"))
        else:
            print(result.message)
            if result.skill_path:
                print(f"Skill:  {result.skill_path}")
            if result.backup_path:
                print(f"Backup: {result.backup_path}")
        return 0

    if args.int_action == "uninstall":
        adapter = registry.get(args.agent_id)
        project_dir = Path(args.project_dir) if args.project_dir else None
        result = adapter.uninstall(
            args.scope,
            project_dir=project_dir,
            dry_run=args.dry_run,
        )
        if args.json:
            _print_json(result.model_dump(mode="json"))
        else:
            print(result.message)
        return 0

    if args.int_action == "verify":
        project_dir = Path(args.project_dir) if args.project_dir else None
        targets = (
            [registry.get(args.agent_id)]
            if args.agent_id
            else registry.list_adapters()
        )
        results = []
        for adapter in targets:
            scope_ok = {
                sc: adapter.verify(sc, project_dir=project_dir)
                for sc in adapter.spec.supported_scopes
            }
            results.append(
                {
                    "agent_id": adapter.spec.agent_id,
                    "detected": adapter.detect(project_dir=project_dir),
                    "verified_scopes": scope_ok,
                    "verified": any(scope_ok.values()),
                }
            )
        if args.json:
            _print_json(results)
            return 0
        for item in results:
            print(
                f"{item['agent_id']:16s} verified={item['verified']} "
                f"scopes={item['verified_scopes']}"
            )
        return 0

    return 2


def build_parser() -> argparse.ArgumentParser:
    """Construct the root CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="dualai",
        description="DualAI — Universal cross-platform AI-to-AI coordination CLI",
    )
    parser.add_argument("--version", action="version", version=f"dualai {__version__}")
    parser.add_argument("--base-dir", default=None, help="Override DualAI config/state directory")
    parser.add_argument("--config", default=None, help="Override DualAI config.json file path")

    sub = parser.add_subparsers(dest="command", required=True)

    p_agents = sub.add_parser("agents", help="List known agents and availability status")
    p_agents.add_argument("--available", action="store_true", help="Show only ready/live agents")
    p_agents.add_argument("--json", action="store_true", help="Emit JSON output")

    p_status = sub.add_parser("status", help="Inspect DualAI status or one specific agent")
    p_status.add_argument("agent_id", nargs="?", default=None, help="Optional target agent ID")
    p_status.add_argument("--json", action="store_true", help="Emit JSON output")

    p_ask = sub.add_parser("ask", help="Send a prompt to an agent")
    p_ask.add_argument("target", help="Target agent ID (e.g. chatgpt, opencode, claude, cursor)")
    p_ask.add_argument("prompt", nargs="+", help="Prompt text")
    p_ask.add_argument("--source", default="cli", help="Source agent identifier")
    p_ask.add_argument(
        "--mode",
        choices=[m.value for m in RequestMode],
        default=RequestMode.STANDARD.value,
        help="Normalized request mode",
    )
    p_ask.add_argument("--deep", action="store_true", help="Shortcut for --mode deep")
    p_ask.add_argument("--conversation", default=None, help="Conversation ID to continue")
    p_ask.add_argument("--attach", action="append", default=[], help="Attach local file path")
    p_ask.add_argument("--timeout", type=int, default=None, help="Timeout in seconds")
    p_ask.add_argument("--idempotency-key", default=None, help="Deduplication key")
    p_ask.add_argument(
        "--async",
        dest="async_mode",
        action="store_true",
        help="Queue without waiting",
    )
    p_ask.add_argument("--raw", action="store_true", help="Print raw response text without wrapper")
    p_ask.add_argument("--json", action="store_true", help="Emit JSON output")

    p_cmp = sub.add_parser("compare", help="Compare responses across multiple agents")
    p_cmp.add_argument("prompt", nargs="+", help="Prompt text")
    p_cmp.add_argument("--targets", required=True, help="Comma-separated list of agent IDs")
    p_cmp.add_argument("--source", default="cli", help="Source agent identifier")
    p_cmp.add_argument(
        "--mode",
        choices=[m.value for m in RequestMode],
        default=RequestMode.STANDARD.value,
    )
    p_cmp.add_argument("--timeout", type=int, default=None, help="Timeout in seconds")
    p_cmp.add_argument("--raw", action="store_true", help="Print sanitized text without boundary")
    p_cmp.add_argument("--json", action="store_true", help="Emit JSON output")

    p_req = sub.add_parser("request", help="Inspect or manage tracked requests")
    req_sub = p_req.add_subparsers(dest="req_action", required=True)
    req_get = req_sub.add_parser("get", help="Get request and response details")
    req_get.add_argument("request_id")
    req_get.add_argument("--json", action="store_true")

    req_list = req_sub.add_parser("list", help="List recent requests")
    req_list.add_argument("--status", choices=[s.value for s in RequestStatus], default=None)
    req_list.add_argument("--target", default=None)
    req_list.add_argument("--limit", type=int, default=20)
    req_list.add_argument("--json", action="store_true")

    req_cancel = req_sub.add_parser("cancel", help="Cancel a queued or running request")
    req_cancel.add_argument("request_id")
    req_cancel.add_argument("--json", action="store_true")

    p_inbox = sub.add_parser("inbox", help="Operate as a connected relay agent")
    inbox_sub = p_inbox.add_subparsers(dest="inbox_action", required=True)
    in_reg = inbox_sub.add_parser("register", help="Register active relay session")
    in_reg.add_argument("agent_id")
    in_reg.add_argument("--name", default=None)
    in_reg.add_argument("--environment", default="ide")
    in_reg.add_argument("--json", action="store_true")

    in_poll = inbox_sub.add_parser("poll", help="Poll pending requests for an agent")
    in_poll.add_argument("agent_id")
    in_poll.add_argument(
        "--claim",
        action="store_true",
        help="Atomically claim next queued request",
    )
    in_poll.add_argument("--json", action="store_true")

    in_rep = inbox_sub.add_parser("reply", help="Submit response to a relay request")
    in_rep.add_argument("request_id")
    in_rep.add_argument("--agent", required=True, help="Responder agent ID")
    in_rep.add_argument("--failed", action="store_true", help="Mark request as failed")
    in_rep.add_argument("--json", action="store_true")
    in_rep.add_argument("content", nargs="+", help="Response content or error message")

    p_mcp = sub.add_parser("mcp", help="Run the DualAI MCP server")
    p_mcp.add_argument(
        "--transport",
        choices=("stdio", "streamable-http", "sse"),
        default="stdio",
    )
    p_mcp.add_argument("--host", default="127.0.0.1")
    p_mcp.add_argument("--port", type=int, default=8765)

    p_auth = sub.add_parser("auth", help="Authenticate optional interactive backends")
    p_auth.add_argument("provider", choices=("chatgpt",))
    p_auth.add_argument("--account", default="default")

    p_watch = sub.add_parser("watch", help="Run legacy bridge/prompt.md -> report.md watcher")
    p_watch.add_argument("--bridge-dir", default="bridge")
    p_watch.add_argument("--target", default="chatgpt")
    p_watch.add_argument("--interval", type=float, default=1.0)

    p_doc = sub.add_parser("doctor", help="Inspect environment, paths, dependencies, and agents")
    p_doc.add_argument("--json", action="store_true")

    p_int = sub.add_parser("integrate", help="Configure external AI agents to use DualAI")
    int_sub = p_int.add_subparsers(dest="int_action", required=True)

    int_list = int_sub.add_parser("list", help="List supported agent integrations")
    int_list.add_argument("--json", action="store_true")

    int_show = int_sub.add_parser("show", help="Preview integration path and MCP snippet")
    int_show.add_argument("agent_id")
    int_show.add_argument("--scope", choices=("user", "project"), default="user")
    int_show.add_argument("--project-dir", default=None)
    int_show.add_argument("--command", dest="mcp_command", default=None)
    int_show.add_argument("--arg", dest="mcp_args", action="append", default=None)
    int_show.add_argument("--json", action="store_true")

    int_inst = int_sub.add_parser("install", help="Install DualAI MCP config and skill")
    int_inst.add_argument("agent_id")
    int_inst.add_argument("--scope", choices=("user", "project"), default="user")
    int_inst.add_argument("--project-dir", default=None)
    int_inst.add_argument("--command", dest="mcp_command", default=None)
    int_inst.add_argument("--arg", dest="mcp_args", action="append", default=None)
    int_inst.add_argument("--dry-run", action="store_true")
    int_inst.add_argument("--no-skill", action="store_true")
    int_inst.add_argument("--json", action="store_true")

    int_uninst = int_sub.add_parser("uninstall", help="Remove DualAI MCP config from an agent")
    int_uninst.add_argument("agent_id")
    int_uninst.add_argument("--scope", choices=("user", "project"), default="user")
    int_uninst.add_argument("--project-dir", default=None)
    int_uninst.add_argument("--dry-run", action="store_true")
    int_uninst.add_argument("--json", action="store_true")

    int_ver = int_sub.add_parser("verify", help="Verify installed agent configurations")
    int_ver.add_argument("agent_id", nargs="?", default=None)
    int_ver.add_argument("--project-dir", default=None)
    int_ver.add_argument("--json", action="store_true")

    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for `dualai`."""
    _configure_stdio_utf8()
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "mcp":
        try:
            run_mcp_server(
                transport=args.transport,
                host=args.host,
                port=args.port,
                base_dir=args.base_dir,
                config_path=args.config,
            )
            return 0
        except KeyboardInterrupt:
            return 0
        except Exception as exc:
            print(f"DualAI MCP server error: {redact_secrets(str(exc))}", file=sys.stderr)
            return 1

    if args.command == "integrate":
        try:
            return _cmd_integrate(args)
        except DualAIError as exc:
            print(f"Error [{exc.code}]: {redact_secrets(str(exc))}", file=sys.stderr)
            return 1

    from dualai.config import DualAIConfig, resolve_paths

    paths = resolve_paths(base_dir=args.base_dir, config_path=args.config)
    config = DualAIConfig.load(paths=paths)
    engine = DualAIEngine(config=config, paths=paths)

    try:
        if args.command == "agents":
            return _cmd_agents(engine, args)
        if args.command == "status":
            return _cmd_status(engine, args)
        if args.command == "ask":
            return _cmd_ask(engine, args)
        if args.command == "compare":
            return _cmd_compare(engine, args)
        if args.command == "request":
            return _cmd_request(engine, args)
        if args.command == "inbox":
            return _cmd_inbox(engine, args)
        if args.command == "doctor":
            return _cmd_doctor(engine, args)
        if args.command == "auth":
            return _cmd_auth(engine, args)
        if args.command == "watch":
            return run_bridge_watcher(
                engine,
                Path(args.bridge_dir).expanduser().resolve(),
                target=args.target,
                poll_interval=args.interval,
            )
    except DualAIError as exc:
        print(f"Error [{exc.code}]: {redact_secrets(str(exc))}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
