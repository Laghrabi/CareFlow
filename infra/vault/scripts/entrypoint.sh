#!/bin/sh
set -e

# 1. Start Vault in the background and wait for it to listen
vault server -config=/vault/config/vault.hcl &
VAULT_PID=$!

trap "kill -TERM $VAULT_PID 2>/dev/null" TERM INT

until wget -q -O - "http://127.0.0.1:8200/v1/sys/health?standbyok=true&uninitcode=200&sealedcode=200" >/dev/null 2>&1; do
  sleep 1
done

KEYS_FILE="/vault/keys/init-keys.json"
TOKEN_FILE="/vault/token/app-token"
mkdir -p /vault/keys /vault/token /vault/secrets/db /vault/secrets/grafana

# 2. Initialize Vault on first boot (keys stored in a dedicated vault-only volume)
if ! wget -qO- "http://127.0.0.1:8200/v1/sys/init" | grep -q '"initialized":true'; then
  vault operator init -address=http://127.0.0.1:8200 -key-shares=1 -key-threshold=1 -format=json > "${KEYS_FILE}.tmp"
  chmod 600 "${KEYS_FILE}.tmp"
  mv "${KEYS_FILE}.tmp" "$KEYS_FILE"
fi

UNSEAL_KEY=$(sed -n '/"unseal_keys_b64"/,/]/ s/.*"\([A-Za-z0-9+/=]\{30,\}\)".*/\1/p' "$KEYS_FILE")
ROOT_TOKEN=$(sed -n 's/.*"root_token": *"\([^"]*\)".*/\1/p' "$KEYS_FILE")

# 3. Unseal Vault if it is sealed
if vault status -address=http://127.0.0.1:8200 2>/dev/null | grep -q 'Sealed.*true'; then
  vault operator unseal -address=http://127.0.0.1:8200 "$UNSEAL_KEY"
fi

export VAULT_ADDR="http://127.0.0.1:8200"
export VAULT_TOKEN="$ROOT_TOKEN"

# 4. Enable KV v2 secrets engine if not already enabled
if ! vault secrets list 2>/dev/null | grep -q '^secret/'; then
  vault secrets enable -path=secret kv-v2
fi

if [ -f /run/bootstrap.env ]; then
  set -a
  . /run/bootstrap.env
  set +a
fi

# 5. Seed isolated secrets per service on first boot
if ! vault kv get secret/careflow/backend >/dev/null 2>&1; then
  GEN_DJANGO_KEY=$(head -c 32 /dev/urandom | base64 | tr -dc 'a-zA-Z0-9' | head -c 32)
  GEN_DB_PASS=$(head -c 24 /dev/urandom | base64 | tr -dc 'a-zA-Z0-9' | head -c 24)
  GEN_GRAFANA_PASS=$(head -c 24 /dev/urandom | base64 | tr -dc 'a-zA-Z0-9' | head -c 24)

  DB_PASS="${POSTGRES_PASSWORD:-$GEN_DB_PASS}"
  GRAFANA_PASS="${GRAFANA_ADMIN_PASSWORD:-$GEN_GRAFANA_PASS}"

  vault kv put secret/careflow/backend \
    DB_HOST="${DB_HOST:-db}" \
    DB_PORT="${DB_PORT:-5432}" \
    POSTGRES_DB="${POSTGRES_DB:-careflow_db}" \
    POSTGRES_USER="${POSTGRES_USER:-careflow_user}" \
    POSTGRES_PASSWORD="$DB_PASS" \
    DJANGO_SECRET_KEY="${DJANGO_SECRET_KEY:-$GEN_DJANGO_KEY}" \
    REDIS_URL="${REDIS_URL:-redis://redis:6379/0}" \
    DJANGO_SUPERUSER_EMAIL="${DJANGO_SUPERUSER_EMAIL:-}" \
    DJANGO_SUPERUSER_NAME="${DJANGO_SUPERUSER_NAME:-}" \
    DJANGO_SUPERUSER_PASSWORD="${DJANGO_SUPERUSER_PASSWORD:-}" \
    DEV_STAFF_PASSWORD="${DEV_STAFF_PASSWORD:-}"

  vault kv put secret/careflow/postgres \
    POSTGRES_DB="${POSTGRES_DB:-careflow_db}" \
    POSTGRES_USER="${POSTGRES_USER:-careflow_user}" \
    POSTGRES_PASSWORD="$DB_PASS"

  vault kv put secret/careflow/grafana \
    GRAFANA_ADMIN_USER="${GRAFANA_ADMIN_USER:-admin}" \
    GRAFANA_ADMIN_PASSWORD="$GRAFANA_PASS" \
    DISCORD_WEBHOOK_URL="${DISCORD_WEBHOOK_URL:-}"
elif [ -n "${DISCORD_WEBHOOK_URL:-}" ]; then
  vault kv patch secret/careflow/grafana DISCORD_WEBHOOK_URL="$DISCORD_WEBHOOK_URL" >/dev/null
fi

# 6. Write isolated password files for DB, postgres-exporter, and Grafana
vault kv get -field=POSTGRES_PASSWORD secret/careflow/postgres | tr -d '\n' > /vault/secrets/db/postgres_password
chown 70:65534 /vault/secrets/db/postgres_password
chmod 640 /vault/secrets/db/postgres_password

vault kv get -field=GRAFANA_ADMIN_PASSWORD secret/careflow/grafana | tr -d '\n' > /vault/secrets/grafana/admin_password
chown 472:0 /vault/secrets/grafana/admin_password
chmod 600 /vault/secrets/grafana/admin_password

vault kv get -field=DISCORD_WEBHOOK_URL secret/careflow/grafana | tr -d '\n' > /vault/secrets/grafana/discord_webhook_url
chown 472:0 /vault/secrets/grafana/discord_webhook_url
chmod 600 /vault/secrets/grafana/discord_webhook_url

# 7. Create a read-only token for backend (never give backend the root token)
vault policy write careflow-backend /vault/config/backend-policy.hcl
BACKEND_TOKEN=$(vault token create -policy=careflow-backend -field=token)

printf '%s' "$BACKEND_TOKEN" > "$TOKEN_FILE"
chown 10001:10001 "$TOKEN_FILE"
chmod 600 "$TOKEN_FILE"

wait $VAULT_PID
