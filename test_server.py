#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end smoke test for the multi-engine MCP stdio server.

Spawns server.py, performs the MCP handshake, lists tools, calls web_search
with engine="all", and checks protocol-level errors.

Run:
    python test_server.py
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

SERVER = Path(__file__).with_name("server.py")


def main() -> int:
    messages = [
        # Malformed JSON should produce a -32700 parse error.
        "{not json",
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "smoke-test", "version": "1.0"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "web_search",
                "arguments": {
                    "query": "model context protocol",
                    "engine": "all",
                    "count": 1,
                    "market": "zh-CN",
                },
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "web_search",
                "arguments": {"query": "", "count": 1},
            },
        },
        {"jsonrpc": "2.0", "id": 5, "method": "does/not/exist"},
        {"jsonrpc": "2.0", "id": 6, "method": "ping"},
    ]
    stdin = "\n".join(
        item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)
        for item in messages
    ) + "\n"

    completed = subprocess.run(
        [sys.executable, str(SERVER)],
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )

    if completed.returncode != 0:
        print("server exited with", completed.returncode)
        print("stderr:", completed.stderr)
        return 1

    responses = []
    for line in completed.stdout.splitlines():
        line = line.strip()
        if line:
            responses.append(json.loads(line))

    print("responses:", len(responses))
    if len(responses) != 7:
        print("unexpected response count")
        print(completed.stdout)
        return 1

    parse_error, initialized, tools, call, bad_call, unknown, pong = responses
    assert parse_error["error"]["code"] == -32700, parse_error
    assert initialized["id"] == 1, initialized
    assert initialized["result"]["serverInfo"]["name"] == "cn-web-search"
    assert "tools" in initialized["result"]["capabilities"]

    assert tools["id"] == 2, tools
    tool_names = [tool["name"] for tool in tools["result"]["tools"]]
    assert "web_search" in tool_names, tool_names

    assert call["id"] == 3, call
    assert call["result"]["isError"] is False, call
    payload = json.loads(call["result"]["content"][0]["text"])
    assert payload["engine"] == "all", payload
    assert payload["count"] >= 1, payload
    assert "by_engine" in payload, payload
    successful_engines = [
        name for name, count in payload["by_engine"].items() if count > 0
    ]
    assert len(successful_engines) >= 2, payload
    for result in payload["results"]:
        assert result["title"] and result["url"], result
        assert result["engine"] in {"bing", "baidu", "so", "sogou"}, result
        assert result["engines"], result

    print("engines:", payload["by_engine"])
    if payload["errors"]:
        print("partial errors:", payload["errors"])
    for result in payload["results"]:
        print(" -", result["engine"], "|", result["title"])
        print("  ", result["url"])

    assert bad_call["id"] == 4, bad_call
    assert bad_call["result"]["isError"] is True, bad_call

    assert unknown["id"] == 5, unknown
    assert unknown["error"]["code"] == -32601, unknown

    assert pong["id"] == 6 and pong["result"] == {}, pong

    print("OK: MCP handshake, tools/list, multi-engine search, and errors passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
