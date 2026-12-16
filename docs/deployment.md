# Running MediFlow on one server

For one Linux server with Docker and Docker Compose. A small clinic group fits on 2 CPUs and 4 GB of memory:
the whole stack used about 0.5 GB while idle after a load test.

## You need
- A domain name pointing at the server, with ports 80 and 443 open. HTTPS certificates are then automatic.
- A mail account that accepts SMTP on port 587 with STARTTLS. Without it nobody can be invited.
- An address to receive alerts.

## First start
```sh
git clone <repository> mediflow && cd mediflow
cp .env.prod.example .env.prod      # fill it in; `openssl rand -hex 32` for each secret
chmod 600 .env.prod
docker compose --env-file .env.prod -f docker-compose.prod.yml up -d --build
docker compose --env-file .env.prod -f docker-compose.prod.yml exec backend \
  python -m app.cli create-super-admin --email you@yourdomain.com
```
Below, `dc` stands for `docker compose --env-file .env.prod -f docker-compose.prod.yml`.

Sign in at `https://<your domain>`, create the organisation (its owner gets an activation email), and continue
in the application. Do not run `seed-demo`; it refuses outside development.

**Check that the application sees real addresses.** Sign in once from two different networks (a laptop and a
phone on mobile data), then run `dc logs backend | grep auth/login`: you should see two different public
addresses. If both show the same internal one, everyone shares one request limit (30 sign-ins in 10 minutes
for the whole installation). This can happen with IPv6 through Docker, or with a load balancer or Cloudflare
in front. Anything put in front of Caddy needs Caddy's `trusted_proxies` set.

## Backups
A backup of the database and uploaded files is made at start and then daily, into `BACKUP_DIR`, kept
`KEEP_DAYS` days. Make one now: `dc exec backup sh /deploy/backup.sh once`.

**Copy `BACKUP_DIR` off the server every day** (another machine or cloud storage). A backup on the same disk
does not survive losing the server. The files hold health records and are not encrypted: only root can read
them on the server (copy them with `sudo`), and the copy must be encrypted and restricted. Keep a separate, safe copy of `.env.prod`.

### Restore
This replaces all current data with the backup's.
```sh
dc stop web backend worker monitor backup
CONFIRM=yes dc run --rm restore <backup name>     # run without a name to list them
dc up -d
```
On a new server: clone the repository, put back `.env.prod` and the backup folder, run `dc up -d db`, then the
two commands after `dc stop` above. Try this once before you rely on it.

## Updating and rolling back
```sh
dc exec backup sh /deploy/backup.sh once          # always first
git pull && dc up -d --build                      # database changes apply on start
```
To roll back, return to the previous version and restore that backup, because an older program may not work
with a newer database:
```sh
dc stop web backend worker monitor backup
git checkout <previous commit>
CONFIRM=yes dc run --rm restore <backup name>
dc up -d --build
```
Anything entered after the backup is lost, so decide quickly after an update.

## Alerts and logs
The monitor checks every five minutes and emails `ALERT_EMAIL` when the application stops answering, the
background worker stops, no backup has succeeded for 26 hours, unexpected errors occurred, or the disk is over
90% full. It repeats daily while a problem remains.

**It cannot tell you the server itself is down**, and if mail is broken it can only log. Point an outside uptime
service at `https://<your domain>/api/v1/ready`.

Logs: `dc logs -f backend worker monitor` (kept to 50 MB per service).

## Load test
`LOAD_EMAIL=… LOAD_PASSWORD=… python deploy/load_test.py https://<your domain>` (needs `httpx`).

Measured on 2026-12-16, on a Windows laptop with Docker Desktop and an almost empty database: 20 clients
reading without pause got 71 requests a second with no failures; medians 0.2 to 0.4 s, 95th percentile under
0.9 s. It does not cover writes or large data. Run it again on the real server.

## Limits of this setup
One server is a single point of failure. Updates interrupt service for a minute or so. If the subnet
`172.30.250.0/24` is already used on the server, set `SUBNET`, `IP_RANGE` and `WEB_IP` in `.env.prod`.
