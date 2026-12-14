#!/bin/bash
set -e

TOKEN_FILE="/vault/token/app-token"
SECRETS_JSON=$(curl -s -f -H "X-Vault-Token: $(cat "$TOKEN_FILE")" http://vault:8200/v1/secret/data/careflow/backend)

eval "$(echo "$SECRETS_JSON" | python3 -c '
import sys, json, shlex
data = json.load(sys.stdin).get("data", {}).get("data", {})
for k, v in data.items():
    print(f"export {k}={shlex.quote(str(v))}")
')"

if [ $# -gt 0 ]; then
  exec "$@"
fi
