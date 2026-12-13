#!/usr/bin/env python3
"""Start the MCP server a plugin's .mcp.json names, AS WRITTEN, and ask it initialize and tools/list.

Standard library only (the client is the developer plugin's preflight's). No model is involved: the
probe speaks JSON-RPC itself and calls no tool.

    python3 checks/mcp_probe.py <path to .mcp.json> [--pin PIN.json] [--expect-tools a,b,c] [--timeout S]

It prints the server's name and version and the tools it lists. With --pin it also requires the
server's version to be the pin's tool contract and every listed tool to be one the pin names; with
--expect-tools, the listed tools to be exactly that set. Ends `MCP-PROBE: OK` (exit 0) or
`MCP-PROBE: FAILED <why>` (exit 1).
"""
import argparse
import importlib.util
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location(
    "preflight", os.path.join(ROOT, "plugins", "tricryption-integrate", "scripts", "preflight.py"))
preflight = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(preflight)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("mcp_json")
    ap.add_argument("--pin")
    ap.add_argument("--expect-tools")
    ap.add_argument("--timeout", type=float, default=60.0)
    a = ap.parse_args(argv)

    def failed(why):
        print("MCP-PROBE: FAILED %s" % why)
        return 1

    with open(a.mcp_json, encoding="utf-8") as fh:
        servers = json.load(fh).get("mcpServers") or {}
    if len(servers) != 1:
        return failed("%s names %d servers, not one" % (a.mcp_json, len(servers)))
    (name, spec), = servers.items()
    argv_ = [spec["command"]] + list(spec.get("args") or [])
    print("server %r: %s" % (name, " ".join(argv_)))
    s = preflight.StdioSession(argv_, a.timeout)
    try:
        try:
            init = s.initialize()
            tools = sorted(t.get("name") for t in s.list_tools())
        except preflight.McpError as e:
            return failed(str(e))
    finally:
        s.close()
    info = init.get("serverInfo") or {}
    print("initialize: %s %s (protocol %s)" % (info.get("name"), info.get("version"), init.get("protocolVersion")))
    print("tools/list: %s" % ", ".join(tools))
    if a.pin:
        with open(a.pin, encoding="utf-8") as fh:
            pin = json.load(fh)
        if info.get("version") != pin["toolContract"]:
            return failed("version %s, the pin's tool contract %s" % (info.get("version"), pin["toolContract"]))
        if info.get("name") != pin["server"]:
            return failed("server %s, the pin's %s" % (info.get("name"), pin["server"]))
        unknown = [t for t in tools if t not in pin["tools"]]
        if unknown:
            return failed("tools not in the pin: %s" % unknown)
    if a.expect_tools is not None:
        want = sorted(t for t in a.expect_tools.split(",") if t)
        if tools != want:
            return failed("tools %s, expected %s" % (tools, want))
    print("MCP-PROBE: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
