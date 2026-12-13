#!/bin/sh
# Write a task grant with the RELEASED adapter container's own `grant` program, and nothing else.
#
#   sh grant.sh <name> <launch_grant arguments...>
#
# e.g.  sh grant.sh review --local-user eval.agent --documents evaluation-criteria \
#           --tools list_approved_documents,read_protected_document --ttl-seconds 900
#
# The grant is written inside the container's own volume as task/grant-<name>.json; an agent's session
# serves it with `... mcp-adapter stdio --grant <name>` (the name `stdio` is the one the agent plugin's
# server uses). Nothing is written on this machine.
set -eu
exec docker exec tricryption-agent-eval-mcp /usr/local/libexec/tricryption/mcp-adapter grant "$@"
