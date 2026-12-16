# Sprint 18 (part 1) — MCP tools for AI agents: design

## Decisions
- Approved: "approve actions in the MediFlow agent chat, go ahead". Read as: actions are confirmed in the chat of
  the connected agent, not on a separate MediFlow screen. n8n follows as a second pull request.
- A small MCP program runs on the user's machine (stdio) and only forwards to MediFlow. Every rule is enforced by
  the server.
- An **agent key** (hashed, shown once, expiring, revocable, read-only unless "may act") works only on
  `/api/v1/agent/*`, never on the normal API. It stops working if the user is suspended or sessions are revoked.
- Staff tools need the clinic's **AI agents** switch (separate from AI assistance). A doctor reading a patient's
  history also needs that patient's **agent** consent (separate from the OpenAI consent), only while
  `records_open`, and it appears in the patient's access history. Patients reading their own data with their own
  key need no clinic consent. Names in staff lists are shortened to first name and initial.
- Actions (book, follow-up task, reminder) are proposed, then confirmed: single use, 10 minutes, bound to the key
  and the stored parameters. Where the agent app can prompt the user itself, the model is never given the confirm
  tool. Otherwise the agent asks in chat; MediFlow cannot verify that a person said yes. The audit row records
  which.
- Limits per user: 100 tool calls per 10 minutes, 20 proposals per hour. Every call is audited without arguments.

## Not included
Remote (HTTP/OAuth) MCP transport, payments through agents, free-text messages to patients, n8n (part 2).
