# Least-privilege policy: backend can ONLY read its own secrets
path "secret/data/careflow/backend" {
  capabilities = ["read"]
}
