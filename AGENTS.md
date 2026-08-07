# AGENTS.md — stork

Short orientation for Cursor agents.

## Defaults

- Multi-board baby-name app (`/b/<uid>` share links). Run/install: `README.md`.
- Lint/tests are CI hard gates: `make lint` / `make test` — never `|| true`.
- Secrets: gitignored `.env` or deploy host `.env`. Never commit tokens.
- Deploy/DNS/Caddy/Kuma live in `~/Documents/code/ansible` (`make deploy-stork`).

## Close-out

1. `make test` and `make lint` before claiming done.
2. Do not put LAN IPs or real invites/board ids in this repo.
3. Merge only when the user asks (or when they explicitly say merge when green).
