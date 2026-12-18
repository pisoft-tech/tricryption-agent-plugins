# Tricryption agent plugins

Two plugins for agent hosts, written for **Claude Code** and **Codex** over one layout: each plugin
directory carries a Claude Code manifest (`.claude-plugin/plugin.json`) and a Codex manifest
(`.codex-plugin/plugin.json`) for the same skills.

| plugin | for | what it carries |
|---|---|---|
| [`tricryption-protected-data`](plugins/tricryption-protected-data) | the **agent's** host | one skill for working through the Tricryption MCP adapter's tools and reading a refusal by its layer, and an `.mcp.json` naming one server: the adapter of a Tricryption evaluation stack's instance `agent`, over stdio. **No credential, no grant writer, no script.** |
| [`tricryption-integrate`](plugins/tricryption-integrate) | the **developer or operator** who sets the stack up | one skill for bringing up the instance, adding the adapter, checking the stack and writing a grant; `scripts/preflight.py`, which checks a stack before a host is pointed at it; and `scripts/grant.sh`, which runs the released adapter container's own `grant` program. No MCP server. |

**The deployment rule: `tricryption-integrate` is never installed where the agent runs.** It can
write grants; the agent must not be able to. The agent's host gets `tricryption-protected-data` only.

The adapter's tools grant READ and nothing else.

## The release this repository is pinned to

[`PIN.json`](PIN.json) names the Tricryption release these plugins were built and checked against,
`8.1.0+4591.g73726518` (its tag `release-8.1.0+4591.g73726518`): the MCP adapter wheel's and its
lock's sha256, each image archive's sha256 as the release records it, the adapter's tool contract
(**1.6.0**), the REST Gateway contract its refusal codes pass through from (**1.15.0**), and the tool
names and refusal codes of that tool contract.

## From the release to the adapter's tools

Placeholders: `<release-dir>` is the release's directory, `<kit-dir>` a checkout of its tag, `<name>`,
`<user>`, `<id>` and `<tool>` your own choices. Run the commands from this repository's root unless
they name `<kit-dir>`.

1. **Check the release and check out its tag.** Every line must say `OK`.

   ```sh
   (cd <release-dir>/index && sha256sum -c SHA256SUMS)
   git worktree add --detach <kit-dir> release-8.1.0+4591.g73726518
   ```

2. **Bring up the instance `agent` and add the adapter.** `check` ends `CHECK: OK`, with a line
   `mcp=on (idle): tricryption-agent-eval-mcp running`.

   ```sh
   bash <kit-dir>/deploy/compose/te-compose.sh up --instance agent --debs <release-dir>/debs
   bash <kit-dir>/deploy/compose/te-compose.sh mcp --instance agent --seed
   bash <kit-dir>/deploy/compose/te-compose.sh check --instance agent
   ```

3. **Run the preflight.** Standard library only; it ends `PREFLIGHT: OK`, or names the first check
   that failed (`DOCKER_PRESENT`, `ADAPTER_CONTAINER`, `MCP_INITIALIZE`, `TOOL_CONTRACT_PINNED`,
   `TOOLS_LISTED`).

   ```sh
   python3 plugins/tricryption-integrate/scripts/preflight.py
   ```

4. **Write a grant, if the seeded one is not the task.** The grant is written by the adapter
   container's own program, inside its volume; the agent plugin's server serves the grant named
   `stdio`.

   ```sh
   sh plugins/tricryption-integrate/scripts/grant.sh <name> --local-user <user> --documents <id> \
       --tools <tool>,<tool> --ttl-seconds 900
   ```

5. **See what a host will be offered.** The probe starts the server the agent plugin's `.mcp.json`
   names, exactly as written, and asks it `initialize` and `tools/list`:

   ```sh
   python3 checks/mcp_probe.py plugins/tricryption-protected-data/.mcp.json --pin PIN.json
   ```

   It prints `initialize: tricryption-protected-documents 1.6.0` and the tools of the grant.

6. **Point the agent's host at `plugins/tricryption-protected-data`**, as the host's plugin
   documentation describes. The host must run on the machine where the instance runs and be allowed
   to run `docker`; Docker passes none of the host's environment to the server. A first tool call is
   `list_approved_documents`.

7. **Take it down.** `mcp --off` removes the adapter's container and keeps its volume; `purge`
   removes the instance, its volumes and every key in it.

   ```sh
   bash <kit-dir>/deploy/compose/te-compose.sh mcp --instance agent --off
   bash <kit-dir>/deploy/compose/te-compose.sh purge --instance agent
   ```

## How these plugins are checked

No model session checks anything here.

- [`checks/static_checks.py`](checks/static_checks.py), run on every push by
  [`.github/workflows/checks.yml`](.github/workflows/checks.yml) (no third-party action, no secret but
  the run's own token): the manifests, the agent plugin's inertness, the developer plugin's lack of an
  MCP server, the pin, and what this repository must never hold or say. With `--release
  <release-dir> --snapshot <tools-1.6.0.json>` it also compares `PIN.json` with the release's own
  index and archives, and with the tool contract's snapshot.
- [`checks/mcp_probe.py`](checks/mcp_probe.py) and the preflight, against a running instance.
- Each host's own manifest validator, where it runs without a sign-in.

## License

[Apache-2.0](LICENSE).
