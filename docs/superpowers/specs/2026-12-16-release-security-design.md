# Release security (Sprint 20, pull request 1 of 3)

Deployment target: one server with Docker Compose (pull request 2). No cloud platform chosen.

## Found while reviewing
Outside development, account invitations and password resets were never sent: the link was only returned to
the screen in development. No new staff member could sign in to a real installation.

## Changes
- **Account email.** New staff, doctors and organisation owners are emailed their activation link; password
  reset emails a reset link, or a fresh activation link to someone not yet activated (the only way to resend).
  Sent after the response, so timing does not reveal whether an address exists. A mail failure is logged, not
  shown.
- **Request limits** per network address, kept in the database so several server processes share them:
  sign-in 30 per 10 minutes, patient sign-up 10 per hour, reset request 10 per hour (and 3 per hour per
  email), setting a password 20 per hour. Addresses are stored hashed.
- **Headers** on every API answer: no sniffing, no framing, no referrer, no caching. API docs are off outside
  development. Browser rules for the web pages belong to the web server (pull request 2).
- **Refusing unsafe settings** outside development: default JWT secret or database password, insecure
  cookies, a non-https `APP_URL`, or no mail server.
- **Access matrix test:** every API operation, called by no one and by each role, compared with a recorded
  table (`backend/tests/access_matrix.txt`), so a permission change has to be deliberate.
- **CI:** dependency audits (`pip-audit`, `npm audit`) and type checking of the MCP program.

## For pull request 2
The limits are only per person once the server passes on the real address: uvicorn needs
`--forwarded-allow-ips` set to the web server's address, never `*`, or a caller could fake it. In the
development setup everyone arrives from one address, so the limits there are multiplied by ten. A clinic
whose staff and waiting room share one internet connection also shares a limit.

## Not included
Multi-factor sign-in, data deletion and retention workflows, an outside penetration test.
