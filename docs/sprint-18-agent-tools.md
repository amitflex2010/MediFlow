# Sprint 18 (part 1) — MCP tools for AI agents

Design: `docs/superpowers/specs/2026-12-16-agent-tools-design.md`. Part 2 (staff notices, without n8n) is at the end.

## Connecting an agent
1. In MediFlow open **AI agents** and create a key (read-only unless you let it prepare actions). It is shown once.
2. Install the backend requirements on the computer running the AI app, then add to its MCP configuration,
   using the full paths on that computer:

```json
{"mcpServers": {"mediflow": {
  "command": "<repo>/backend/.venv/Scripts/python",
  "args": ["-m", "mcp_server"],
  "env": {"PYTHONPATH": "<repo>/backend", "MEDIFLOW_URL": "http://localhost:8100",
          "MEDIFLOW_AGENT_KEY": "<your key>"}}}}
```
The key sits in that file in plain text: keep the file private and revoke the key when you stop using it.
`MEDIFLOW_URL` must be `https` except on localhost.

3. Staff only: a clinic admin switches **AI agents** on (Clinics). For a doctor to read a history, the patient
   also allows agents (Record sharing).

Ready-made prompts: patient appointments, reception desk, daily summary, patient history.

## Tools
Read: clinics, doctors, free slots, appointments, patient search, patient history (treating doctor), clinic day
counts, follow-up tasks; patients also their profiles and overview. Actions: booking, follow-up task,
appointment reminder.

## Confirmation
Every action is proposed first and runs once, within 10 minutes. If the AI app can prompt you itself, MediFlow
uses that and the model cannot confirm. If it cannot, the agent asks in chat, and **MediFlow cannot verify that
a person said yes**. The audit log records `prompt` or `chat`; a `prompt` entry is reported by the MCP program.

## Limits
100 tool calls per 10 minutes and 20 proposals per hour per user. Every call is audited without its arguments.
A crash in the middle of an action leaves it unrepeatable: check the result before proposing again.

## Not included
A remote (HTTP/OAuth) MCP server, payments, free-text messages.

## Staff notices (part 2)
A clinic admin switches them on under **Messages → Settings**: new registrations (at most hourly), a daily
summary at 20:00 clinic time, and an alert when patient emails fail. They go to clinic admins and
receptionists, in the app and by email, with counts only. The background worker sends them; n8n is not used.
Design: `docs/superpowers/specs/2026-12-16-staff-notices-design.md`.
