---
name: tricryption-integrate
description: Use when setting up a Tricryption evaluation stack for an agent host - bring up the Compose instance named agent from a release, add the MCP adapter, check the stack with the preflight, write a task grant with the adapter container's own program, and point a host at the tricryption-protected-data plugin. For the developer or operator; never installed where the agent runs.
---

# Setting up a Tricryption evaluation stack for an agent host

This plugin is for the person who sets the stack up. **It is never installed where the agent runs**:
it can write grants, and the agent must not be able to. The agent's host gets the other plugin,
`tricryption-protected-data`, which carries no credential, no grant writer and no script.

The release this repository is pinned to is named in `PIN.json` at the repository's root (its
version, the MCP adapter wheel's and lock's sha256, each image archive's sha256, the tool contract
and the REST Gateway contract). Placeholders below: `<release-dir>` is the release's directory,
`<kit-dir>` a checkout of the release's tag.

## 1. Check the release, and check out its tag

```sh
(cd <release-dir>/index && sha256sum -c SHA256SUMS)
git worktree add --detach <kit-dir> release-<version>
```

Every line of the index must say `OK`. The Compose kit is the tag's own, under `<kit-dir>/deploy/compose/`.

## 2. Bring up the instance `agent` and add the adapter

```sh
bash <kit-dir>/deploy/compose/te-compose.sh up --instance agent --debs <release-dir>/debs
bash <kit-dir>/deploy/compose/te-compose.sh mcp --instance agent --seed
bash <kit-dir>/deploy/compose/te-compose.sh check --instance agent
```

`up` builds the release's images from its packages and starts the instance (its ports from
`127.0.0.1:29890`). `mcp --seed` adds the adapter's container, `tricryption-agent-eval-mcp`,
registers its service, seeds synthetic documents and writes the agent's grant, `stdio`. `check` must
end `CHECK: OK` with a line `mcp=on`.

## 3. Run the preflight

```sh
python3 plugins/tricryption-integrate/scripts/preflight.py
```

Standard library only. It checks `DOCKER_PRESENT`, `ADAPTER_CONTAINER`, `MCP_INITIALIZE`,
`TOOL_CONTRACT_PINNED` (the server's version is the pin's tool contract) and `TOOLS_LISTED`, and ends
`PREFLIGHT: OK`, or `PREFLIGHT: FAILED <check>` naming the first one that failed. Fix that one first:
`ADAPTER_CONTAINER` means the adapter is not running (`mcp --instance agent --seed` adds it).

## 4. Write a grant

```sh
sh plugins/tricryption-integrate/scripts/grant.sh <name> --local-user <user> --documents <id,id> \
    --tools <tool,tool> --ttl-seconds <seconds>
```

The wrapper runs the adapter container's own `grant` program and nothing else; the grant is written
inside the container's volume as `task/grant-<name>.json`, never on this machine. The agent plugin's
server serves the grant named `stdio` (the one `mcp --seed` wrote); writing a grant with that name
replaces what the agent is given. A grant names tools, documents and destinations; the adapter's
tools grant READ and nothing else.

## 5. Point a host at the agent plugin

Install `plugins/tricryption-protected-data` in the agent's host as the host's plugin documentation
describes. Its `.mcp.json` names one server, started as
`docker exec -i tricryption-agent-eval-mcp /usr/local/libexec/tricryption/mcp-adapter stdio`, so the
host must run on the machine where the instance runs and be allowed to run `docker`. Docker passes
none of the host's environment to the server.

To see what the host will be offered, without any host:

```sh
python3 checks/mcp_probe.py plugins/tricryption-protected-data/.mcp.json --pin PIN.json
```

## Taking it down

```sh
bash <kit-dir>/deploy/compose/te-compose.sh mcp --instance agent --off
bash <kit-dir>/deploy/compose/te-compose.sh purge --instance agent
```

`mcp --off` removes the adapter's container and keeps its volume; `purge` removes the instance, its
volumes and every key in it.
