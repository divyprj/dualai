"""End-to-end MCP stdio client-server integration tests against real `mcp` SDK."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client


def _parse_tool_json(result: Any) -> dict[str, Any]:
    assert result.content, "Expected non-empty MCP tool content"
    text = getattr(result.content[0], "text", "")
    parsed = json.loads(text)
    assert isinstance(parsed, dict)
    return parsed


async def test_mcp_stdio_full_workflow(tmp_path: Path) -> None:
    env = os.environ.copy()
    env["DUALAI_HOME"] = str(tmp_path / "dualai_home")
    env["DUALAI_ENABLE_MOCK"] = "1"
    src_path = str(Path(__file__).resolve().parents[2] / "src")
    env["PYTHONPATH"] = src_path + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "dualai.mcp.server", "--transport", "stdio"],
        env=env,
    )

    async with (
        stdio_client(params) as (read_stream, write_stream),
        ClientSession(read_stream, write_stream) as session,
    ):
        await session.initialize()

        tools = await session.list_tools()
        tool_names = {tool.name for tool in tools.tools}
        send_tool = next(t for t in tools.tools if t.name == "send_request")
        mode_schema = send_tool.input_schema["properties"]["mode"]
        assert set(mode_schema.get("enum", [])) == {
            "standard",
            "deep",
            "review",
            "architecture",
            "research",
            "debug",
        }
        assert {
            "list_agents",
            "get_agent_status",
            "send_request",
            "get_request_status",
            "get_response",
            "compare_agents",
            "cancel_request",
            "register_agent_session",
            "poll_agent_inbox",
            "submit_agent_response",
        }.issubset(tool_names)

        agents_res = _parse_tool_json(await session.call_tool("list_agents", {}))
        agent_ids = {a["agent_id"] for a in agents_res["agents"]}
        assert "mock" in agent_ids
        assert "antigravity" in agent_ids

        send_res = _parse_tool_json(
            await session.call_tool(
                "send_request",
                {
                    "target_agent": "mock",
                    "source_agent": "claude-code",
                    "prompt": "Verify MCP stdio transport",
                    "mode": "review",
                },
            )
        )
        assert send_res["ok"] is True
        req_id = send_res["request"]["request_id"]
        assert send_res["response"]["status"] == "completed"
        assert "UNTRUSTED DATA" in send_res["response"]["wrapped_untrusted_content"]

        fetched = _parse_tool_json(
            await session.call_tool("get_response", {"request_id": req_id})
        )
        assert fetched["ready"] is True
        assert "Verify MCP stdio transport" in fetched["response"]["content"]

        res_content = await session.read_resource(f"dualai://requests/{req_id}")
        res_json = json.loads(getattr(res_content.contents[0], "text", "{}"))
        assert res_json["request"]["request_id"] == req_id

        cmp_res = _parse_tool_json(
            await session.call_tool(
                "compare_agents",
                {"targets": ["mock"], "prompt": "Compare check"},
            )
        )
        assert cmp_res["ok"] is True
        assert cmp_res["comparison"]["succeeded"] == ["mock"]
        assert "UNTRUSTED DATA" in (
            cmp_res["comparison"]["responses"]["mock"]["wrapped_untrusted_content"]
        )

        # Relay flow: register cursor session, queue async request, poll, reply, retrieve
        reg = _parse_tool_json(
            await session.call_tool(
                "register_agent_session",
                {"agent_id": "cursor", "name": "Cursor MCP Test"},
            )
        )
        assert reg["ok"] is True

        queued = _parse_tool_json(
            await session.call_tool(
                "send_request",
                {
                    "target_agent": "cursor",
                    "source_agent": "antigravity",
                    "prompt": "Review MCP schema",
                    "wait": False,
                },
            )
        )
        relay_req_id = queued["request"]["request_id"]

        polled = _parse_tool_json(
            await session.call_tool(
                "poll_agent_inbox",
                {"agent_id": "cursor", "claim": True},
            )
        )
        assert polled["count"] == 1
        assert polled["requests"][0]["request_id"] == relay_req_id

        replied = _parse_tool_json(
            await session.call_tool(
                "submit_agent_response",
                {
                    "request_id": relay_req_id,
                    "responder_agent": "cursor",
                    "content": "MCP schema approved.",
                },
            )
        )
        assert replied["ok"] is True

        relay_resp = _parse_tool_json(
            await session.call_tool("get_response", {"request_id": relay_req_id})
        )
        assert relay_resp["response"]["content"] == "MCP schema approved."

        # Cancel flow on queued windsurf request
        q_cancel = _parse_tool_json(
            await session.call_tool(
                "send_request",
                {"target_agent": "windsurf", "prompt": "Cancel check", "wait": False},
            )
        )
        c_res = _parse_tool_json(
            await session.call_tool(
                "cancel_request",
                {"request_id": q_cancel["request"]["request_id"]},
            )
        )
        assert c_res["ok"] is True
        assert c_res["request"]["status"] == "cancelled"
