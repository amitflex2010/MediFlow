# Production setup (Sprint 20, pull request 2 of 3)

Operating instructions: `docs/deployment.md`.

## Decisions
- One server with Docker Compose, in a separate file (`docker-compose.prod.yml`) and project name, so it can
  never share volumes with development.
- **Caddy** serves the built web pages and forwards `/api`: it obtains and renews HTTPS certificates itself.
- Only the web server is reachable. It has a fixed address, the one the application trusts to report the
  caller's address, so request limits cannot be dodged with a forged header.
- No default passwords: Compose stops if a secret is missing and the application refuses unsafe settings.
- Backups: `pg_dump` plus an archive of uploaded files, daily, into a folder on the host.
- Alerts by email from a small monitor process, using signs of life the worker and backup leave in a shared
  folder. No outside monitoring service is built in.
- Also fixed: `create-super-admin` accepted addresses that sign-in rejects.

## Not included
Off-server backup copies, backup encryption, more than one server, container registry or automated deployment.
