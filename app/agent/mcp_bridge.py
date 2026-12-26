"""Genie's connection to the Twiggy MCP server, as a normal MCP client with the user's token.

It converts MCP tool definitions into the "function calling" format LLMs understand,
and MCP tool results back into plain dicts.
"""
import sys
from contextlib import asynccontextmanager

from mcp import Client
from mcp.client.oauth import BearerAuth

from app.config import settings

if sys.platform == "win32":
    # Local Windows only: Smart App Control blocks the `rpds` DLL that the client uses to
    # re-validate tool results. The server validates its own outputs; skip the client check.
    from mcp.client.session import ClientSession

    async def _skip_validation(self, name, result):
        return None

    ClientSession.validate_tool_result = _skip_validation


_KEEP = {"type", "description", "properties", "required", "items", "enum", "minimum", "maximum", "default"}


def simplify_schema(s: dict) -> dict:
    """Reduce a JSON schema to the subset every LLM provider accepts (Gemini is the strictest).
    `anyOf: [{type: X}, {type: null}]` (an optional field) becomes just `{type: X}`."""
    if "anyOf" in s:
        non_null = [x for x in s["anyOf"] if x.get("type") != "null"]
        merged = {**(non_null[0] if non_null else {}), **{k: v for k, v in s.items() if k != "anyOf"}}
        return simplify_schema(merged)
    out = {k: v for k, v in s.items() if k in _KEEP and v is not None}
    if "properties" in out:
        out["properties"] = {k: simplify_schema(v) for k, v in out["properties"].items()}
    if "items" in out:
        out["items"] = simplify_schema(out["items"])
    return out


def to_llm_tools(mcp_tools) -> list[dict]:
    """MCP tool list -> OpenAI-style tool definitions (name, description, JSON-schema params)."""
    return [{  # (tool descriptions are kept: they tell the LLM when to use each tool)
        "type": "function",
        "function": {"name": t.name, "description": t.description or "",
                     "parameters": simplify_schema(t.input_schema or {"type": "object", "properties": {}})},
    } for t in mcp_tools]


@asynccontextmanager
async def connect(token: str):
    async with Client(settings.mcp_url, auth=BearerAuth(token)) as client:
        yield client


async def call(client: Client, name: str, args: dict) -> tuple[bool, dict | str]:
    """Run one tool. Returns (ok, data). On error, data is the error message string."""
    result = await client.call_tool(name, args)
    if result.is_error:
        text = " ".join(getattr(c, "text", "") for c in result.content)
        return False, text.replace(f"Error executing tool {name}: ", "")
    return True, result.structured_content or {}
