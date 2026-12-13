#!/usr/bin/env python3
"""Check a Tricryption evaluation stack before an MCP host is pointed at it.

Standard library only: it runs before anything is installed. It checks, in order, and stops at the
FIRST check that fails:

    DOCKER_PRESENT        the docker CLI is on PATH and its engine answers
    ADAPTER_CONTAINER     the MCP adapter's container is running (default tricryption-agent-eval-mcp)
    MCP_INITIALIZE        one stdio MCP session through `docker exec -i <container> ... stdio` answers initialize
    TOOL_CONTRACT_PINNED  the server's version is the tool contract the pin names
    TOOLS_LISTED          tools/list answers at least one tool, and every tool it lists is one the pin names

It prints one line per check and ends `PREFLIGHT: OK` (exit 0), or `PREFLIGHT: FAILED <check>` (exit 1).
It sends no tool call: it reads nothing protected and writes nothing.

    python3 preflight.py [--container NAME] [--pin PIN.json] [--timeout SECONDS]
"""
import argparse
import json
import os
import queue
import shutil
import subprocess
import sys
import threading

ENTRY = "/usr/local/libexec/tricryption/mcp-adapter"
DEFAULT_CONTAINER = "tricryption-agent-eval-mcp"
PROTOCOL_VERSION = "2025-11-25"
CLIENT_INFO = {"name": "tricryption-preflight", "version": "1"}


class McpError(Exception):
    pass


class StdioSession:
    """A minimal MCP client over a child process's stdin/stdout: newline-delimited JSON-RPC 2.0."""

    def __init__(self, argv, timeout):
        self.timeout = timeout
        self.proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True, encoding="utf-8")
        self.lines = queue.Queue()
        self.err = []
        threading.Thread(target=self._pump, args=(self.proc.stdout, self.lines), daemon=True).start()
        threading.Thread(target=self._drain, daemon=True).start()
        self.next_id = 0

    @staticmethod
    def _pump(stream, q):
        for line in stream:
            q.put(line)
        q.put(None)

    def _drain(self):
        for line in self.proc.stderr:
            self.err.append(line.rstrip("\n"))

    def _send(self, msg):
        try:
            self.proc.stdin.write(json.dumps(msg) + "\n")
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError) as e:
            raise McpError("the server closed its input (%s)" % e)

    def request(self, method, params=None):
        self.next_id += 1
        rid = self.next_id
        self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}})
        while True:
            try:
                line = self.lines.get(timeout=self.timeout)
            except queue.Empty:
                raise McpError("no answer to %s within %ss" % (method, self.timeout))
            if line is None:
                self.proc.wait(timeout=5)
                tail = " | ".join(self.err[-3:])
                raise McpError("the server exited (rc %s) before answering %s%s"
                               % (self.proc.returncode, method, (": " + tail[-300:]) if tail else ""))
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                raise McpError("not JSON-RPC on stdout: %r" % line[:120])
            if msg.get("id") != rid:
                continue  # a notification or a server request: not ours
            if "error" in msg:
                raise McpError("%s answered error %s" % (method, msg["error"]))
            return msg.get("result", {})

    def notify(self, method, params=None):
        self._send({"jsonrpc": "2.0", "method": method, "params": params or {}})

    def initialize(self):
        r = self.request("initialize", {"protocolVersion": PROTOCOL_VERSION, "capabilities": {},
                                        "clientInfo": CLIENT_INFO})
        self.notify("notifications/initialized")
        return r

    def list_tools(self):
        tools, cursor = [], None
        while True:
            r = self.request("tools/list", {"cursor": cursor} if cursor else {})
            tools.extend(r.get("tools", []))
            cursor = r.get("nextCursor")
            if not cursor:
                return tools

    def close(self):
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()


def find_pin(path):
    if path:
        return path
    here = os.path.dirname(os.path.abspath(__file__))
    cand = os.path.normpath(os.path.join(here, "..", "..", "..", "PIN.json"))
    return cand if os.path.isfile(cand) else None


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check an evaluation stack's MCP adapter before a host is pointed at it.")
    ap.add_argument("--container", default=DEFAULT_CONTAINER)
    ap.add_argument("--pin", help="the repository's PIN.json (default: the one three directories up)")
    ap.add_argument("--timeout", type=float, default=60.0)
    a = ap.parse_args(argv)

    def fail(check, why):
        print("  %-21s FAIL  %s" % (check, why))
        print("PREFLIGHT: FAILED %s" % check)
        return 1

    def ok(check, what):
        print("  %-21s ok    %s" % (check, what))

    pin_path = find_pin(a.pin)
    if not pin_path or not os.path.isfile(pin_path):
        print("preflight: no PIN.json (give --pin)")
        return 2
    with open(pin_path, encoding="utf-8") as fh:
        pin = json.load(fh)

    docker = shutil.which("docker")
    if not docker:
        return fail("DOCKER_PRESENT", "no docker on PATH")
    r = subprocess.run([docker, "version", "--format", "{{.Server.Version}}"], capture_output=True, text=True)
    if r.returncode != 0 or not r.stdout.strip():
        return fail("DOCKER_PRESENT", "the engine does not answer: %s" % (r.stderr.strip()[-200:] or "rc %d" % r.returncode))
    ok("DOCKER_PRESENT", "engine %s" % r.stdout.strip())

    r = subprocess.run([docker, "inspect", "-f", "{{.State.Running}}", a.container], capture_output=True, text=True)
    if r.returncode != 0 or r.stdout.strip() != "true":
        return fail("ADAPTER_CONTAINER", "%s is %s" % (a.container, "not running" if r.returncode == 0 else "absent"))
    ok("ADAPTER_CONTAINER", "%s running" % a.container)

    s = StdioSession([docker, "exec", "-i", a.container, ENTRY, "stdio"], a.timeout)
    try:
        try:
            init = s.initialize()
        except McpError as e:
            return fail("MCP_INITIALIZE", str(e))
        info = init.get("serverInfo") or {}
        ok("MCP_INITIALIZE", "%s %s (protocol %s)" % (info.get("name"), info.get("version"), init.get("protocolVersion")))

        if info.get("version") != pin["toolContract"]:
            return fail("TOOL_CONTRACT_PINNED", "the server says %s, the pin %s" % (info.get("version"), pin["toolContract"]))
        ok("TOOL_CONTRACT_PINNED", "tool contract %s" % pin["toolContract"])

        try:
            names = sorted(t.get("name") for t in s.list_tools())
        except McpError as e:
            return fail("TOOLS_LISTED", str(e))
        unknown = [n for n in names if n not in pin["tools"]]
        if not names or unknown:
            return fail("TOOLS_LISTED", "listed %s; not in the pin: %s" % (names, unknown))
        ok("TOOLS_LISTED", "%d tool(s): %s" % (len(names), ", ".join(names)))
    finally:
        s.close()
    print("PREFLIGHT: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
