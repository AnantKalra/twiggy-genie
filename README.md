---
title: Twiggy Genie
emoji: 🧞
colorFrom: yellow
colorTo: red
sdk: docker
app_port: 7860
pinned: false
---

# Twiggy Genie

Order food from any AI assistant, over MCP. Built for India AI Open 2026, Round 2 (AI Engineer · Build).

Three pieces in one FastAPI service:

- **Twiggy Commerce API**: restaurants, menus, carts, orders and an order-status simulator, seeded from the dataset.
- **Twiggy MCP server** at `/mcp`: remote Streamable HTTP, one bearer token per user.
- **Genie**: a web agent at `/` that streams replies, shows its tool calls and keeps a live cart panel. It uses the same MCP tools.

> Full documentation (setup, test token, evals, architecture) is in progress.

## Quick start (local)

```bash
uv sync
cp .env.example .env          # add GEMINI_API_KEY
uv run uvicorn app.main:app --reload
# open http://127.0.0.1:8000/  (Genie)  and  http://127.0.0.1:8000/docs  (API)
uv run python -m pytest -q
```

## Get a test token

```bash
curl -X POST https://<host>/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
# -> {"token": "tg_..."}   use it as:  Authorization: Bearer tg_...  on /mcp
```
