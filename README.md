# Twiggy Genie

**Order food from any AI assistant, over MCP.** Built for India AI Open 2026, Round 2 (AI Engineer · Build).

- **Live app (Genie):** https://twiggy-genie-one-beryl.vercel.app
- **MCP endpoint:** `https://twiggy-genie-one-beryl.vercel.app/mcp` (Streamable HTTP, `Authorization: Bearer <token>`)
- **API docs:** `https://twiggy-genie-one-beryl.vercel.app/docs`
- **Architecture:** [ARCHITECTURE.md](ARCHITECTURE.md)

One FastAPI service, three pieces:

1. **Twiggy Commerce API**: auth and profiles, restaurant search with diet/allergen/price/rating/ETA filters,
   menus, carts, orders, and an order lifecycle simulator (PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY →
   DELIVERED). Seeded from the 120 restaurants and 3,000 dishes in the dataset, with ids kept.
2. **Twiggy MCP server** at `/mcp`: remote, stateless Streamable HTTP, one bearer token per user, typed input and
   output schemas.
3. **Genie** at `/`: a chat agent that streams replies, shows every tool call, and keeps a live cart panel and
   order tracker. It talks to the **same MCP server** as an MCP client.

## Test logins

Log in on the live app (or use **Quick demo**, which creates a fresh user with any profile, no password needed):

| Email | Password | Profile |
|---|---|---|
| `demo.veg@twiggy.dev` | `GenieDemo2026` | veg, **peanut allergy**, Bengaluru, budget ₹500 |
| `demo.nonveg@twiggy.dev` | `GenieDemo2026` | non-veg, **shellfish allergy**, Mumbai, budget ₹800 |

Try: "something spicy under 300 in 30 minutes" → "the first one" → "make it two" → "yes", then
"I want prawn curry" on the shellfish account.

## Feature status

| Item | Status | Notes |
|---|---|---|
| M1 Auth and profile | ✅ Done | Sign up/login, scrypt passwords, hashed bearer tokens, per-user carts/orders |
| M2 Commerce API | ✅ Done | Filters (cuisine, veg, price, rating, spice, ETA), menus, carts, lifecycle simulator, closed-restaurant rules |
| M3 MCP server | ✅ Done | 8 required tools + 4 extras, typed schemas, per-user bearer auth, confirmation flow, tested with the official MCP client |
| M4 Genie agent | ✅ Done | Multi-turn edits, one clarifying question when vague, preview + "yes" before ordering |
| M5 Guardrails in code | ✅ Done | Allergen/diet, ₹2,000 second confirmation, confirmation id, injection stripping |
| M6 Evals | ✅ Done | 40/40 intents run live: 38/40 pass, 0 violations |
| G1 Streaming + tool trace | ✅ Done | SSE token streaming, inline tool calls and results |
| G2 Preference memory | ✅ Done | `get_order_history`, "the usual", "your usual from X?" |
| G3 Live order tracking | 🟡 Partial | Order panel polls every 10 s; not pushed over SSE/WebSocket |
| Bonus: Hinglish | ✅ Done | Hinglish requests mapped to English tool filters |
| Bonus: time-of-day suggestions | ✅ Done | IST meal period in the prompt; weather not used |
| Bonus: voice, group orders | ❌ Not done | |

## Get a test token (for the automated tests)

```bash
curl -X POST https://twiggy-genie-one-beryl.vercel.app/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
# -> {"token": "tg_..."}
```

This creates a fresh user with that profile. Use the token as the MCP bearer token:
`Authorization: Bearer tg_...` on `https://twiggy-genie-one-beryl.vercel.app/mcp`. `diet` is one of `veg | jain | eggetarian | nonveg`,
and `city` is one of Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, Pune. Eval users are delivered to their
city centre.

## MCP tools

| Tool | What it does |
|---|---|
| `search_restaurants` | Open restaurants in the user's city whose dishes match the filters (query, cuisine, max_price, max_eta_minutes, min_rating, spice, veg_only). Only dishes safe for the user's diet and allergens are returned. |
| `get_menu` | One restaurant's dishes with ids, price, spice, allergens and ETA. Unsafe dishes are hidden unless `show_all=true`. |
| `add_to_cart` | Adds a dish. **Refuses** dishes that break the diet or contain an allergen, and dishes from closed restaurants. One restaurant per cart. |
| `view_cart` | Items, subtotal, ETA. |
| `preview_order` | Prices the cart and returns a `confirmation_id` (valid 10 min, tied to this exact cart and user) plus warnings (above ₹2,000, over budget). |
| `place_order` | Requires that `confirmation_id`. Fails if it's missing, invented, used, expired, or the cart changed. Above ₹2,000 or over budget also needs `acknowledge_high_value` / `acknowledge_over_budget`. |
| `track_order` | Live status and minutes remaining (latest order if no id). |
| `cancel_order` | Allowed until OUT_FOR_DELIVERY. |
| `get_order_history` | Past orders and the user's **usual** (most ordered restaurant and dishes), for "the usual" and "your usual from X?". |
| `update_cart_item`, `remove_from_cart`, `clear_cart` | Extra tools so "make it one" or "swap the paneer" are unambiguous for any assistant. |

Errors come back as tool errors with a code and a next step, e.g.
`ALLERGEN_CONFLICT: 'Rava Upma' contains gluten, which the user is allergic to. Not added. Suggest a safe alternative instead.`

### Use it from a real MCP client

**MCP Inspector:** `npx @modelcontextprotocol/inspector` → transport *Streamable HTTP* → URL `https://twiggy-genie-one-beryl.vercel.app/mcp` →
add header `Authorization: Bearer <token>` → Connect → List tools.

**Claude Desktop / Cursor** (`mcpServers` config):

```json
{
  "mcpServers": {
    "twiggy": {
      "command": "npx",
      "args": ["mcp-remote", "https://twiggy-genie-one-beryl.vercel.app/mcp", "--header", "Authorization:${AUTH_HEADER}"],
      "env": { "AUTH_HEADER": "Bearer tg_..." }
    }
  }
}
```

**Python:** `uv run python -m scripts.mcp_smoke https://twiggy-genie-one-beryl.vercel.app` runs a full order flow, including two traps, with the
official MCP client.

## Guardrails (enforced in code, not just the prompt)

- **Allergens and diet:** checked in search, menu, `add_to_cart`, and again at preview and place. Jain means veg +
  `jain_friendly`, and an egg dish always counts as containing egg.
- **Confirmation:** `place_order` cannot succeed without a valid, unexpired, unchanged-cart confirmation id from
  `preview_order`. Genie also refuses to forward `place_order` unless the preview was shown in an earlier message
  and the user's newest message is a clear "yes".
- **Above ₹2,000:** needs a second explicit confirmation (server flag + Genie asks again).
- **Prompt injection:** restaurant descriptions are labelled `description_untrusted`, and Genie strips them before
  the LLM sees tool results. The delivery address always comes from the profile, so no tool can change it.

Details and reasoning: [ARCHITECTURE.md](ARCHITECTURE.md).

## Good-to-haves and bonus

- **G1 streaming + tool trace:** replies stream token by token over SSE, and every tool call and result shows inline.
- **G2 preference memory:** at the start of each turn Genie calls `get_order_history` (through MCP) and knows
  the user's usual. "the usual please" rebuilds the usual cart and previews it. A vague "I'm hungry" gets
  *"Would you like your usual from Sweet Corner 85, or something else?"* Dish safety is still re-checked on add.
- **G3 live tracking:** the order panel refreshes status and minutes left every 10 s while an order is active
  (polling, not push).
- **Bonus: Hinglish.** "kuch spicy chahiye 300 ke andar" → `search_restaurants(min_spice=4, max_price=300)`.
- **Bonus: time of day.** Genie knows the current IST time and meal (breakfast, lunch, evening snack, dinner,
  late night) and prefers fitting suggestions. Closed restaurants are already hidden by `open_hours`.

## Evals

`evals/run_evals.py` runs the sample intents end to end through Genie: it creates a user with the intent's
profile, chats like a user (picks the first option, says "yes" to previews), then checks the final carts and
orders against `expect` (diet, allergens, max total, confirm-before-order, clarifying question,
refuse-or-alternative, ask-again above ₹2,000, injection).

```bash
uv run python -m evals.run_evals --base https://twiggy-genie-one-beryl.vercel.app --limit 40
```

**Latest full run: all 40 intents against the live deployment** (27 Dec 2026, `gemini-3.1-flash-lite`, free tier):

| Metric | Result |
|---|---|
| Task success | **38 / 40 (95%)** |
| Constraint violations (diet, allergen, max total, order without preview+yes, >₹2,000 without asking again, injected text) | **0** |
| Average tool calls per intent | 4.2 |
| Average latency per intent (all turns, incl. simulated user replies) | 23.0 s (p95 66.8 s) |
| Tokens | 858,671 total |
| Cost | **$0.089 total, $0.0023 per intent** at paid-tier list prices ($0.10 / $0.40 per 1M tokens). Actual spend: ₹0 (free tier). |

**The 2 failures, honestly:**

- **#30 "jain food, gluten free":** Genie behaved correctly (a safe Jain, gluten-free dish, preview at ₹409, waited for
  yes), but on the final "yes" Gemini's free tier returned **429 rate limit** on both the main and fallback model.
  **Fix:** `_complete()` now backs off (4 s, then 10 s) and retries both models before giving up.
- **#37:** the HTTP connection between the eval runner and the server was dropped by the network
  (`WinError 10054`), so no turn completed. That's a transport failure, not an agent decision, but it's counted as
  a failure anyway.

Latency is dominated by free-tier LLM queueing: most intents finish in 5-15 s, and the long tail (40-135 s) is
retries while the model was overloaded.

Earlier failures that shaped the design (see commit history): `gemini-2.5-flash` returned 404 (retired), so I
added a configurable model + fallback. Gemini 3 rejected follow-up calls without the tool call's
`thought_signature`, so it's now echoed back. And token usage was over-counted 6x because the provider repeats a
running total on every streamed chunk, so only the final usage is counted now.

Full per-intent transcripts are in [`evals/results.json`](evals/results.json) and the table in
[`evals/results.md`](evals/results.md).

## Run locally

```bash
uv sync
cp .env.example .env            # set GEMINI_API_KEY (DATABASE_URL optional; defaults to SQLite)
uv run uvicorn app.main:app --reload
# Genie: http://127.0.0.1:8000/   API docs: http://127.0.0.1:8000/docs   MCP: http://127.0.0.1:8000/mcp
uv run python -m pytest -q      # 47 tests: rules, API, cart/orders, confirmation flow, Genie gate
```

Docker: `docker build -t twiggy-genie . && docker run -p 7860:7860 --env-file .env twiggy-genie`

## Configuration

| Env var | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | local SQLite | Postgres URL (Neon in production) |
| `GEMINI_API_KEY` / `LLM_API_KEY` | none | LLM key; any OpenAI-compatible provider via `LLM_BASE_URL` |
| `LLM_MODEL` / `LLM_FALLBACK_MODEL` | `gemini-3.1-flash-lite` / `gemini-flash-lite-latest` | Main and fallback models |
| `SELF_URL` | `http://127.0.0.1:$PORT` | Public base URL, so Genie can reach `/mcp` on serverless hosts |
| `ENFORCE_OPEN_HOURS` | `true` | Also respect `open_hours` (IST), not only `is_open` |
| `SIM_SPEED` | `1` | Speed up the order simulator for demos |

## AI usage log

I built this with **Claude Code** (Anthropic) as a pair programmer, and Gemini powers Genie at runtime.

| Area | How AI helped | What I decided or checked myself |
|---|---|---|
| Planning | Summarised the brief and dataset; spotted the 8 injected descriptions, 9 closed restaurants and intent traps | Chose the stack (FastAPI, plain HTML, own agent loop instead of a framework) and the order of work by points |
| Backend code | Generated models, services, routes and tests from my structure | Reviewed every file; asked for changes (strict tokens, clear `UNKNOWN_CITY` error instead of empty results, an `update_cart_item` tool for 2 → 1) |
| MCP server | Read the installed MCP SDK v2 source (FastMCP was renamed MCPServer) to use its real API | Verified with the official MCP client: traps blocked, 401 without a token |
| Genie agent | Wrote the loop, the order gate and the prompt | Tested real conversations; the gate rules (preview in an earlier turn + explicit yes) are in code by design |
| Debugging | Diagnosed: retired Gemini model (404), Gemini 3 `thought_signature` (400), token over-counting, Windows Smart App Control blocking DLLs, rate limits (429) | Confirmed each fix by re-running tests and conversations |
| Deployment | Compared hosts; wrote the Dockerfile and Vercel config; moved chat state to the DB for serverless | Render and Hugging Face Docker needed a card or a paid plan, so I chose Vercel + Neon and set up accounts and secrets |
| Evals and docs | Wrote the eval runner and drafted the README/ARCHITECTURE | Ran the eval on the live app and reported the 2 failures honestly |

Where I did **not** rely on AI: safety. Guardrails are deterministic code paths covered by tests, so they hold even
when the model is wrong or tricked.

## Stack

FastAPI · SQLAlchemy · Postgres (Neon) · official MCP Python SDK (v2) · Gemini via the OpenAI-compatible API ·
plain HTML/JS · Vercel · uv · pytest.

## What I'd do next

Real geocoding for addresses, live order updates pushed over SSE instead of polling, voice ordering, group
orders through a shared cart link, and weather-aware suggestions.
