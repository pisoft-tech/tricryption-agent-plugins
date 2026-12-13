#!/usr/bin/env python3
"""The repository's static checks: one named rule each, standard library only.

    python3 checks/static_checks.py [--root DIR] [--release RELEASE_DIR] [--snapshot TOOLS_JSON]

Rules:
  MANIFESTS            every plugin has a Claude Code and a Codex manifest that parse, with ONE name (its
                       directory's) and ONE version across both hosts, the license Apache-2.0, and every
                       skills/<name>/SKILL.md a front matter whose name is <name> and whose description is set
  SKILL_NAMES_PINNED   every tool name and refusal code the agent plugin's skill spells is one PIN.json names
  PIN_MATCHES_RELEASE  PIN.json has its fields; with --release, its hashes and versions equal the release's
                       index/SHA256SUMS, RELEASE.txt and the archives under images/; with --snapshot, its
                       tool names, refusal codes and versions equal that tool-contract snapshot's
  AGENT_PLUGIN_INERT   the agent plugin holds manifests, one .mcp.json and skills -- no script, hook, command
                       or executable -- and its .mcp.json names ONE server: the adapter container's stdio route
  DEVELOPER_NO_MCP     the developer plugin has no .mcp.json and no MCP server in either manifest
  NEVER_LIST           nothing the repository must never hold: a release artefact, a credential or key, a
                       grant or config.json, a file named like the engine's own, a home-directory or drive
                       path, an account id, an address other than loopback, a tracker key, a planning name,
                       a person's or another project's name, an e-mail address, a model transcript
  WORDING              no sentence the project does not say about these plugins

Ends `STATIC: PASS` (exit 0) or `STATIC: FAIL <rules>` (exit 1). The patterns below are written so that
none of them matches its own source text.
"""
import argparse
import hashlib
import json
import os
import re
import stat
import sys

AGENT = "tricryption-protected-data"
DEVELOPER = "tricryption-integrate"
CONTAINER = "tricryption-agent-eval-mcp"
ROUTE = ["exec", "-i", CONTAINER, "/usr/local/libexec/tricryption/mcp-adapter", "stdio"]
HOSTS = (".claude-plugin", ".codex-plugin")
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
CODE_RE = re.compile(r"\b[A-Z][A-Z\d]*(?:_[A-Z\d]+)+\b")
TOOL_RE = re.compile(r"`([a-z]+(?:_[a-z]+)+)`")
SCRIPT_EXT = (".py", ".sh", ".bash", ".js", ".mjs", ".cjs", ".ts", ".ps1", ".cmd", ".bat", ".exe", ".rb", ".pl")

# NEVER_LIST: file names and suffixes
NEVER_NAMES = {"config.json", "client.py", "server.py", "requirements.lock", "manifest.json"}
NEVER_NAME_RE = [re.compile(p) for p in (
    r"^grant.*\.json$", r"^tools-\d.*\.json$", r"^openapi.*\.ya?ml$", r"^SHA256SUMS", r"^RELEASE\.txt$",
    r"\.(pem|key|p12|pfx|crt|der|whl|deb|rpm|msi|tar|tgz|gz|zip|lock|jsonl|sqlite|db)$")]
# NEVER_LIST: content
NEVER_TEXT = [(n, re.compile(p)) for n, p in (
    ("a home-directory path", r"/hom[e]/|/User[s]/|(?:^|[\s\"'(=])~/"),
    ("a drive path", r"\b[A-Za-z]:[\\/](?![\\/])"),
    ("a tracker key", r"\b(?!(?:SHA|UTF|ISO|RFC|TLS|AES|RSA|EC|ES|PS|HS|RS|LICENSE)-)[A-Z][A-Z\d]{1,9}-\d+\b"),
    ("a planning name", r"\b[Ww]\d{2,3}\b|\b(?:[Ww]ave|[Rr]ound)\s+\d+\b"),
    ("an e-mail address", r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    ("an account id", r"(?<![\w.])\d{12}(?![\w.])"),
    ("an address other than loopback", r"\b(?!127\.0\.0\.1\b)(?:\d{1,3}\.){3}\d{1,3}\b"),
    ("a host of ours", r"pi-sof[t]\.tec[h]|\.interna[l]\b|te-clou[d]"),
    ("a private key", r"-----BEGIN [A-Z ]*PRIVAT[E] KEY"),
    ("a token", r"\bgh[pousr]_[A-Za-z\d]{20,}|sk-an[t]-|\bAKI[A][\dA-Z]{16}\b|\beyJ[\w-]{10,}\.[\w-]{10,}"),
    ("a model transcript", r"\"rol[e]\"\s*:\s*\"(?:assistant|user)\""),
)]
# words that must never appear (people, other projects, our machines), as sha256 of the lowercase word,
# so that the list itself names nobody
DENIED_WORDS = {
    "a27d6fe29184d35eb8a103c02c8fad6bbb74b39b1299c4f45e78278c4d06f6ea",
    "7bd860cb96d64e8d5d6d13f19ea7abec4d7fa442cb708064767191ac27bb9c1b",
    "2b4c915dfa4f4b96f6e17a73d1f7cabd8ec2aa0ce10250b44433cc6e6bec6376",
    "14bcfd959277cdb90399e59f9be73bd8c5e72f23d5577d7a066889e18086eb91",
    "25bef6afb1fa06f48eadc5ed2eed60bebec5832ac89d6da39bc5518d32e7770d",
    "ca58343497c433cab00baad665aa2621d2cbc913dad68ad1e0984e76258c4390",
    "a73ac2fa81a0c3e442b439a251edd9c125d88b112e0beed6b9b41767425695dc",
    "140803264e338f4c43f13e9c28c99cc300488aea248b1f553ec1bf957946e140",
    "0336a377b9a49738fb166f31b15d3b359655ed7a22d9fc1cbee681a185b9fcb0",
    "083c1f68bf46291e716c2176b86d1ddbc6b03a4cb2e4bb3195f76f2d5275bcc1",
}
# WORDING: what is not said about these plugins (case-insensitive)
WORDING_TEXT = [(n, re.compile(p, re.I)) for n, p in (
    ("a native-protocol claim", r"\bMCP[-\s]?nativ[e]"),
    ("a listing claim", r"\b(?:listed|available|published|distributed)\s+(?:in|on|from|through|via)\b[^.\n]{0,50}?"
                        r"\b(?:director[y]|registr[y]|marketplac[e]|catalo[g]|stor[e])\b"),
    ("a tested-with or works-with claim", r"\b(?:tested|works|compatible|verified)\s+wit[h]\b"),
    ("a time to install", r"\b(?:in|within|under|about)\s+(?:\d+|a\s+few|one|two|three|five|ten)\s+(?:second|minute|hour)s?\b"
                          r"|\b(?:second|minute)s?\s+to\s+instal[l]"),
    ("a network-serving claim",r"\b(?:serves?|serving|listens?|listening|exposes?)\b[^.\n]{0,40}\bnetwor[k]"),
    ("a claim about what a skill makes an agent or a model do",
     r"\b(?:makes?|teach(?:es)?|lets?|causes?|forces?|guarantees?|ensures?)\s+(?:the\s+|an?\s+|your\s+|any\s+)?"
     r"(?:agent|model)s?\s+(?:to\s+)?(?:do|follow|behave|refuse|never|always|call|use|read|obey)\b"),
)]
WORDING_SKIP = {"LICENSE"}  # the license's own text is not our wording


class Rules:
    def __init__(self):
        self.out = []

    def rule(self, name, problems, ok_note=""):
        self.out.append((name, problems))
        if problems:
            print("RULE %s: FAIL" % name)
            for p in problems:
                print("    - %s" % p)
        else:
            print("RULE %s: PASS%s" % (name, (" (%s)" % ok_note) if ok_note else ""))


def files(root):
    for d, dirs, fs in os.walk(root):
        dirs[:] = sorted(x for x in dirs if x != ".git")
        for f in sorted(fs):
            p = os.path.join(d, f)
            yield os.path.relpath(p, root).replace(os.sep, "/"), p


def text(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return fh.read()
    except (UnicodeDecodeError, OSError):
        return None


def load_json(p, problems, what):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        problems.append("%s: missing" % what)
    except ValueError as e:
        problems.append("%s: not JSON (%s)" % (what, e))
    return None


def front_matter(t):
    m = re.match(r"^---\n(.*?)\n---\n", t or "", re.S)
    if not m:
        return None
    fm = {}
    for line in m.group(1).splitlines():
        k, _, v = line.partition(":")
        if _ and k.strip():
            fm[k.strip()] = v.strip()
    return fm


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def check_manifests(root):
    problems = []
    pdir = os.path.join(root, "plugins")
    plugins = sorted(d for d in os.listdir(pdir)) if os.path.isdir(pdir) else []
    if sorted(plugins) != sorted([AGENT, DEVELOPER]):
        problems.append("plugins/ holds %s, not exactly %s and %s" % (plugins, AGENT, DEVELOPER))
    for name in plugins:
        versions = set()
        for host in HOSTS:
            what = "plugins/%s/%s/plugin.json" % (name, host)
            m = load_json(os.path.join(pdir, name, host, "plugin.json"), problems, what)
            if m is None:
                continue
            if m.get("name") != name:
                problems.append("%s: name %r, not its directory's %r" % (what, m.get("name"), name))
            if not SEMVER.match(str(m.get("version", ""))):
                problems.append("%s: version %r is not x.y.z" % (what, m.get("version")))
            versions.add(m.get("version"))
            if not str(m.get("description", "")).strip():
                problems.append("%s: no description" % what)
            if m.get("license") != "Apache-2.0":
                problems.append("%s: license %r, not Apache-2.0" % (what, m.get("license")))
        if len(versions) > 1:
            problems.append("plugins/%s: the two hosts' manifests disagree on the version: %s" % (name, sorted(map(str, versions))))
        sk = os.path.join(pdir, name, "skills")
        skills = sorted(os.listdir(sk)) if os.path.isdir(sk) else []
        if not skills:
            problems.append("plugins/%s: no skill" % name)
        for s in skills:
            what = "plugins/%s/skills/%s/SKILL.md" % (name, s)
            fm = front_matter(text(os.path.join(sk, s, "SKILL.md")))
            if fm is None:
                problems.append("%s: missing, or no front matter" % what)
            elif fm.get("name") != s or not fm.get("description"):
                problems.append("%s: front matter name %r (want %r), description %s"
                                % (what, fm.get("name"), s, "set" if fm.get("description") else "MISSING"))
    lic = text(os.path.join(root, "LICENSE")) or ""
    if "Apache License" not in lic or "Version 2.0" not in lic:
        problems.append("LICENSE: not the Apache License 2.0")
    return problems


def check_skill_names(root, pin):
    problems = []
    if pin is None:
        return ["PIN.json unreadable"]
    codes = set(c for v in pin.get("refusalCodes", {}).values() for c in v)
    tools = set(pin.get("tools", []))
    sk = os.path.join(root, "plugins", AGENT, "skills")
    n = 0
    for rel, p in files(sk) if os.path.isdir(sk) else []:
        t = text(p) or ""
        for c in sorted(set(CODE_RE.findall(t))):
            n += 1
            if c not in codes:
                problems.append("skills/%s spells %s, which PIN.json names as no refusal code" % (rel, c))
        for tool in sorted(set(TOOL_RE.findall(t))):
            n += 1
            if tool not in tools:
                problems.append("skills/%s spells `%s`, which PIN.json names as no tool" % (rel, tool))
    return problems, n


def check_pin(root, pin, release, snapshot):
    problems, notes = [], []
    if pin is None:
        return ["PIN.json unreadable"], ""
    for k in ("release", "tag", "gatewayContract", "toolContract", "server", "wheel", "lock", "images", "tools", "refusalCodes"):
        if k not in pin:
            problems.append("PIN.json: no %r" % k)
    if problems:
        return problems, ""
    if pin["tag"] != "release-" + pin["release"]:
        problems.append("PIN.json: tag %r is not release-<release>" % pin["tag"])
    for k in ("gatewayContract", "toolContract"):
        if not SEMVER.match(pin[k]):
            problems.append("PIN.json: %s %r is not x.y.z" % (k, pin[k]))
    hashes = [("wheel", pin["wheel"]), ("lock", pin["lock"])] + [("image", i) for i in pin["images"]]
    for what, e in hashes:
        if not re.match(r"^[0-9a-f]{64}$", e.get("sha256", "")):
            problems.append("PIN.json: %s %s has no full sha256" % (what, e.get("name") or e.get("archive")))
    if release:
        txt = text(os.path.join(release, "RELEASE.txt")) or ""
        sums = {}
        for line in (text(os.path.join(release, "index", "SHA256SUMS")) or "").splitlines():
            h, _, n = line.partition("  ")
            sums[n] = h
        arte = dict((p, h) for h, p in re.findall(r"^([0-9a-f]{64})  (\S+)$", txt, re.M))

        def line_of(rx):
            m = re.search(rx, txt, re.M)
            return m.group(1) if m else None
        if line_of(r"^version: (\S+)$") != pin["release"]:
            problems.append("RELEASE.txt version %r, PIN.json %r" % (line_of(r"^version: (\S+)$"), pin["release"]))
        if line_of(r"^REST Gateway contract: (\S+)") != pin["gatewayContract"]:
            problems.append("RELEASE.txt REST Gateway contract %r, PIN.json %r"
                            % (line_of(r"^REST Gateway contract: (\S+)"), pin["gatewayContract"]))
        if line_of(r"^MCP adapter tool contract: (\S+)") != pin["toolContract"]:
            problems.append("RELEASE.txt tool contract %r, PIN.json %r"
                            % (line_of(r"^MCP adapter tool contract: (\S+)"), pin["toolContract"]))
        for k in ("wheel", "lock"):
            n, h = pin[k]["name"], pin[k]["sha256"]
            got = {"index/SHA256SUMS": sums.get(n), "RELEASE.txt": arte.get("dist/" + n)}
            f = os.path.join(release, "dist", n)
            got["dist/" + n] = sha256(f) if os.path.isfile(f) else None
            for src, v in got.items():
                if v != h:
                    problems.append("%s %s: PIN.json %s, %s %s" % (k, n, h, src, v or "absent"))
        idir = os.path.join(release, "images")
        on_disk = sorted(os.listdir(idir)) if os.path.isdir(idir) else []
        pinned = sorted(i["archive"] for i in pin["images"])
        if on_disk != pinned:
            problems.append("images/ holds %s, PIN.json names %s" % (on_disk, pinned))
        for i in pin["images"]:
            f = os.path.join(idir, i["archive"])
            for src, v in (("RELEASE.txt", arte.get("images/" + i["archive"])),
                           ("images/" + i["archive"], sha256(f) if os.path.isfile(f) else None)):
                if v != i["sha256"]:
                    problems.append("image %s: PIN.json %s, %s %s" % (i["archive"], i["sha256"], src, v or "absent"))
        notes.append("against the release at %s: %d hash(es), 3 versions" % (os.path.basename(os.path.normpath(release)), len(hashes)))
    if snapshot:
        with open(snapshot, encoding="utf-8") as fh:
            snap = json.load(fh)
        c = snap.get("codes", {})
        want = {
            "toolContract": snap.get("version"),
            "server": snap.get("server"),
            "tools": sorted(t["name"] for t in snap.get("tools", [])),
            "refusalCodes": {"adapter": sorted(c.get("adapter", [])),
                             "gateway": sorted(c.get("gateway", {}).get("namedByTheAdapter", [])),
                             "keyserver": sorted(c.get("keyserver", {}).get("relayedAsKeyserver", []))},
        }
        for k, v in want.items():
            if pin.get(k) != v:
                problems.append("PIN.json %s differs from the snapshot's" % k)
        for layer in ("gateway", "keyserver"):
            pt = c.get(layer, {}).get("passedThrough")
            if pt != "Gateway contract " + pin["gatewayContract"]:
                problems.append("the snapshot's %s codes pass through %r, PIN.json's Gateway contract is %s"
                                % (layer, pt, pin["gatewayContract"]))
        notes.append("against the snapshot: %d tools, %d codes" % (len(want["tools"]), sum(len(v) for v in want["refusalCodes"].values())))
    if not release and not snapshot:
        notes.append("its fields only: no --release and no --snapshot given")
    return problems, "; ".join(notes)


def check_agent_inert(root):
    problems = []
    base = os.path.join(root, "plugins", AGENT)
    allowed = {".claude-plugin/plugin.json", ".codex-plugin/plugin.json", ".mcp.json"}
    for rel, p in files(base) if os.path.isdir(base) else []:
        if rel not in allowed and not (rel.startswith("skills/") and rel.endswith(".md")):
            problems.append("plugins/%s/%s: the agent plugin holds only manifests, .mcp.json and skills" % (AGENT, rel))
        if rel.endswith(SCRIPT_EXT) or os.stat(p).st_mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH):
            problems.append("plugins/%s/%s: a script or an executable" % (AGENT, rel))
    for host in HOSTS:
        m = load_json(os.path.join(base, host, "plugin.json"), [], "")
        for k in ("hooks", "commands", "agents"):
            if m and k in m:
                problems.append("plugins/%s/%s/plugin.json names %r" % (AGENT, host, k))
        if m and "mcpServers" in m and m["mcpServers"] != "./.mcp.json":
            problems.append("plugins/%s/%s/plugin.json: mcpServers %r, not ./.mcp.json" % (AGENT, host, m["mcpServers"]))
    mj = load_json(os.path.join(base, ".mcp.json"), problems, "plugins/%s/.mcp.json" % AGENT)
    if mj is not None:
        servers = mj.get("mcpServers") or {}
        if set(mj) != {"mcpServers"} or len(servers) != 1:
            problems.append(".mcp.json: %d server(s), keys %s -- want ONE server under mcpServers" % (len(servers), sorted(mj)))
        for name, s in servers.items():
            if set(s) != {"command", "args"} or s.get("command") != "docker" or s.get("args") != ROUTE:
                problems.append(".mcp.json server %r: %s %s (keys %s) -- want docker %s and nothing else"
                                % (name, s.get("command"), s.get("args"), sorted(s), " ".join(ROUTE)))
    return problems


def check_developer_no_mcp(root):
    problems = []
    base = os.path.join(root, "plugins", DEVELOPER)
    for rel, _p in files(base) if os.path.isdir(base) else []:
        if os.path.basename(rel) == ".mcp.json":
            problems.append("plugins/%s/%s: the developer plugin has no MCP server" % (DEVELOPER, rel))
    for host in HOSTS:
        m = load_json(os.path.join(base, host, "plugin.json"), [], "")
        if m and "mcpServers" in m:
            problems.append("plugins/%s/%s/plugin.json names mcpServers" % (DEVELOPER, host))
    return problems


def check_never(root):
    problems = []
    for rel, p in files(root):
        b = os.path.basename(rel)
        if b in NEVER_NAMES or any(r.search(b) for r in NEVER_NAME_RE):
            problems.append("%s: a file this repository never holds (a release artefact, credential, grant, "
                            "configuration or engine file)" % rel)
        t = text(p)
        if t is None:
            problems.append("%s: not UTF-8 text" % rel)
            continue
        for n, rx in NEVER_TEXT:
            for m in rx.finditer(t):
                problems.append("%s:%d: %s (%r)" % (rel, t.count("\n", 0, m.start()) + 1, n, m.group(0).strip()[:40]))
        for i, line in enumerate(t.splitlines(), 1):
            for w in re.findall(r"[a-z\d]+", line.lower()):
                if hashlib.sha256(w.encode()).hexdigest() in DENIED_WORDS:
                    problems.append("%s:%d: a denied name (a person, another project or one of our machines)" % (rel, i))
    return problems


def check_wording(root):
    problems = []
    for rel, p in files(root):
        if rel in WORDING_SKIP:
            continue
        t = text(p)
        if t is None:
            continue
        for n, rx in WORDING_TEXT:
            for m in rx.finditer(t):
                problems.append("%s:%d: %s (%r)" % (rel, t.count("\n", 0, m.start()) + 1, n, m.group(0)[:50]))
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument("--release", help="a release directory: RELEASE.txt, index/, dist/, images/")
    ap.add_argument("--snapshot", help="the release's tool-contract snapshot (tools-<version>.json)")
    a = ap.parse_args(argv)
    root = os.path.abspath(a.root)
    r = Rules()
    r.rule("MANIFESTS", check_manifests(root))
    pin = load_json(os.path.join(root, "PIN.json"), [], "PIN.json")
    sp, n = check_skill_names(root, pin) if pin is not None else (["PIN.json unreadable"], 0)
    r.rule("SKILL_NAMES_PINNED", sp, "%d name(s) and code(s) spelled, each pinned" % n)
    pp, note = check_pin(root, pin, a.release, a.snapshot)
    r.rule("PIN_MATCHES_RELEASE", pp, note)
    r.rule("AGENT_PLUGIN_INERT", check_agent_inert(root))
    r.rule("DEVELOPER_NO_MCP", check_developer_no_mcp(root))
    r.rule("NEVER_LIST", check_never(root))
    r.rule("WORDING", check_wording(root))
    failed = [n for n, p in r.out if p]
    print("STATIC: %s" % ("PASS" if not failed else "FAIL " + " ".join(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
