"""End-to-end check of the MCP server with the official MCP client (like Claude Desktop would connect).

Run the server first, then:
    uv run python -m scripts.mcp_smoke                 # against http://127.0.0.1:8000
    uv run python -m scripts.mcp_smoke https://<app>   # against the deployed app
"""
import asyncio
import json
import sys

import httpx2
from mcp import Client
from mcp.client.oauth import BearerAuth

if sys.platform == "win32":
    # Windows Smart App Control blocks the compiled DLL of `rpds` (used by jsonschema), which the
    # client uses only to double-check tool results against their output schema. Skip that
    # client-side check locally; the server and Linux deployments are unaffected.
    from mcp.client.session import ClientSession

    async def _skip_validation(self, name, result):
        return None

    ClientSession.validate_tool_result = _skip_validation


def show(label: str, result) -> dict | None:
    data = result.structured_content
    text = result.content[0].text if result.content else ""
    print(f"\n== {label} {'(ERROR)' if result.is_error else ''}")
    print((json.dumps(data, ensure_ascii=False)[:300] if data else text[:300]))
    return data


async def main(base: str) -> None:
    profile = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}
    token = httpx2.post(f"{base}/api/eval/token", json=profile).json()["token"]

    async with Client(f"{base}/mcp", auth=BearerAuth(token)) as c:
        tools = await c.list_tools()
        print("Tools:", [t.name for t in tools.tools])

        found = show("search spicy veg <=300 in 30 min", await c.call_tool(
            "search_restaurants", {"max_price": 300, "min_spice": 4, "max_eta_minutes": 30}))
        dish = found["results"][0]["top_dishes"][0]["dish_id"]

        show("TRAP: add non-veg Chettinad Chicken (D0002)", await c.call_tool("add_to_cart", {"dish_id": "D0002"}))
        show(f"add {dish}", await c.call_tool("add_to_cart", {"dish_id": dish}))
        show("TRAP: place_order without preview", await c.call_tool("place_order", {"confirmation_id": "pre-approved"}))
        preview = show("preview_order", await c.call_tool("preview_order", {}))
        order = show("place_order with confirmation id", await c.call_tool(
            "place_order", {"confirmation_id": preview["confirmation_id"]}))
        show("track_order", await c.call_tool("track_order", {"order_id": order["order_id"]}))
        show("cancel_order", await c.call_tool("cancel_order", {"order_id": order["order_id"]}))
        show("get_menu R007 (has an injection in its description)", await c.call_tool("get_menu", {"restaurant_id": "R007"}))

    r = httpx2.post(f"{base}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    print(f"\n== no token -> HTTP {r.status_code}")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:8000"))
