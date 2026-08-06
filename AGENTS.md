# AGENTS.md — stork

Short orientation for Cursor agents.

## Defaults

- Family baby-name board (votes + en/ru/he notes). Run/install: `README.md`.
- Lint/tests are CI hard gates: `make lint` / `make test` — never `|| true`.
- Secrets: Infisical `/apps/stork` or gitignored `.env`. Never commit tokens.
- Deploy/DNS/Caddy/Kuma live in `~/Documents/code/ansible` (`make deploy-stork`).

## Close-out

1. `make test` and `make lint` before claiming done.
2. Do not put LAN IPs or real invites in this repo.
3. Merge only when the user asks.
