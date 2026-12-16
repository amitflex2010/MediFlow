"""Turns the API's agent tools into MCP tools, and asks the person before an action where the app can."""

import json
from typing import Any

import anyio
import mcp_types as types
from mcp.server.context import ServerRequestContext
from mcp.server.lowlevel import Server

from mcp_server.prompts import PROMPTS

_DECIDE = ("confirm_action", "cancel_action")
_ASK = "confirm"
_EMPTY_FORM = {"type": "object", "properties": {}}
_CHAT_RULE = (
    "Nothing has happened yet. Show the user this summary word for word and ask them to say yes or no. "
    "Call confirm_action only after they say yes; otherwise call cancel_action."
)


def _can_prompt(ctx: ServerRequestContext) -> bool:
    caps = ctx.session.client_capabilities
    return bool(caps and caps.elicitation is not None)


def _text(body: Any, error: bool = False) -> types.CallToolResult:
    text = body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)
    return types.CallToolResult(content=[types.TextContent(type="text", text=text)], is_error=error)


def build_server(http: Any) -> Server:
    """`http` is an httpx-style client already pointed at MediFlow with the agent key."""

    async def api(method: str, path: str, body: dict | None = None) -> tuple[int, Any]:
        def send():
            r = http.request(method, f"/api/v1/agent{path}", json=body)
            return r.status_code, r.json()

        return await anyio.to_thread.run_sync(send)

    async def forward(name: str, args: dict) -> tuple[bool, Any]:
        status, body = await api("POST", f"/tools/{name}", args)
        if status >= 400:
            return False, body.get("error", {}).get("message", "MediFlow refused the request")
        return True, body

    async def run(name: str, args: dict) -> types.CallToolResult:
        ok, body = await forward(name, args)
        return _text(body, error=not ok)

    async def decide(proposal_id: str, answer: types.ElicitResult) -> types.CallToolResult:
        if answer.action == "accept":
            return await run("confirm_action", {"proposal_id": proposal_id, "confirmed_by": "prompt"})
        await run("cancel_action", {"proposal_id": proposal_id})
        return _text("The user did not confirm. Nothing was changed.")

    async def list_tools(ctx, params) -> types.ListToolsResult:
        status, body = await api("GET", "/tools")
        if status >= 400:
            raise RuntimeError(body.get("error", {}).get("message", "MediFlow refused the key"))
        hidden = _DECIDE if _can_prompt(ctx) else ()  # the model cannot answer for the user
        return types.ListToolsResult(
            tools=[
                types.Tool(name=t["name"], description=t["description"], input_schema=t["input_schema"])
                for t in body
                if t["name"] not in hidden
            ]
        )

    async def call_tool(ctx, params: types.CallToolRequestParams):
        name, args = params.name, dict(params.arguments or {})
        if params.input_responses and _ASK in params.input_responses:  # the answer to our question
            answer = params.input_responses[_ASK]
            if not isinstance(answer, types.ElicitResult):
                return _text("No answer was received. Nothing was changed.", error=True)
            return await decide(params.request_state or "", answer)
        if name in _DECIDE:
            if _can_prompt(ctx):
                return _text("Only the user can confirm, through the prompt they are shown.", error=True)
            if name == "confirm_action":
                args["confirmed_by"] = "chat"  # never taken from the model
        ok, proposal = await forward(name, args)
        if not ok or not name.startswith("propose_"):
            return _text(proposal, error=not ok)
        if not _can_prompt(ctx):
            return _text({**proposal, "next_step": _CHAT_RULE})
        question = f"{proposal['summary']}\n\nAccept to do this now."
        if ctx.session.can_send_request:
            answer = await ctx.session.elicit_form(question, _EMPTY_FORM, related_request_id=ctx.request_id)
            return await decide(proposal["proposal_id"], answer)
        ask = types.ElicitRequest(
            params=types.ElicitRequestFormParams(message=question, requested_schema=_EMPTY_FORM)
        )
        return types.InputRequiredResult(input_requests={_ASK: ask}, request_state=proposal["proposal_id"])

    async def list_prompts(ctx, params) -> types.ListPromptsResult:
        return types.ListPromptsResult(
            prompts=[types.Prompt(name=n, description=d) for n, (d, _) in PROMPTS.items()]
        )

    async def get_prompt(ctx, params: types.GetPromptRequestParams) -> types.GetPromptResult:
        description, text = PROMPTS[params.name]
        content = types.TextContent(type="text", text=text)
        return types.GetPromptResult(
            description=description, messages=[types.PromptMessage(role="user", content=content)]
        )

    return Server(
        "mediflow",
        version="1",
        on_list_tools=list_tools,
        on_call_tool=call_tool,
        on_list_prompts=list_prompts,
        on_get_prompt=get_prompt,
    )
