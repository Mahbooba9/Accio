# Twiggy Genie

Twiggy Genie is a food-ordering assistant built on the supplied India AI Open Round 2 catalogue. A React + Vite + TypeScript frontend talks to a FastAPI commerce API backed by SQLite/SQLAlchemy. Genie uses Google Gemini for language understanding and calls the same authenticated Streamable HTTP MCP server exposed to external assistants.

## What is implemented

- Dataset-backed search, menus, dietary/allergen checks, carts, previews, orders, tracking, and a per-user status simulator.
- Email/password registration and login, signed JWT bearer tokens, profiles, and address management.
- Exactly eight MCP tools at `/mcp`; every request and tool is authenticated.
- A one-use, user-bound confirmation ID that expires after ten minutes; cart contents are fingerprinted when previewed. No order can be placed without it.
- A second explicit reconfirmation step for totals over ₹2,000.
- Genie sends tool calls over the official MCP Streamable HTTP client; it does not bypass MCP for commerce operations.
- Responsive discovery, chat/tool trace, profile/preferences, cart preview, and order-tracking screens.

The original archive and extracted files are retained in `data/`; dataset records/IDs are not edited. The supplied README lists 120 restaurants, 3,000 dishes, and 40 intents. The supported cities are the six present in the data: Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, and Pune. An eval token can still be created for another city (including Vijayawada); search will return no dataset records for it.

## Requirements

- Python 3.11+
- Node.js 20+
- A Google Gemini API key to use natural-language chat. This is the only external API key needed; commerce, token generation, MCP, and tests work without it.

## Run locally (Windows PowerShell)

From the project root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env: set JWT_SECRET to a random secret and optionally GEMINI_API_KEY.
python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

In another terminal:

```powershell
npm install
npm run dev
```

Open the Vite URL (normally `http://localhost:5173`). On first API startup the application creates SQLite tables and loads the source JSON once. It fails loudly if either required dataset file is missing or the restaurant/dish counts do not match.

Without `GEMINI_API_KEY`, the dashboard, discovery, profile, cart, ordering, and MCP work; chat responds with HTTP 503 rather than pretending the AI ran. Set the key in `.env` and restart the API to enable Gemini.

## Test token

`POST /api/eval/token` creates a fresh user on every valid request and returns a JWT that is also the MCP bearer token:

```powershell
curl.exe -X POST http://localhost:8000/api/eval/token `
  -H "Content-Type: application/json" `
  -d '{\"diet\":\"veg\",\"allergens\":[],\"city\":\"Vijayawada\",\"budget\":500}'
```

For an order against seeded records, use a dataset city such as `Bengaluru`. The endpoint accepts only `veg`, `nonveg`, `jain`, or `eggetarian`, a non-empty city, a bounded budget, and a bounded list of allergens.

## MCP connection

The remote MCP endpoint is `http://localhost:8000/mcp` locally. Send `Authorization: Bearer <token>` on every MCP request. The exposed tool names are exactly:

`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.

The server uses the official Python MCP SDK and Streamable HTTP transport. Clients support remote MCP in different ways; these are configuration examples, not claims that a hosted integration was tested:

- **MCP Inspector:** run `npx @modelcontextprotocol/inspector`, choose Streamable HTTP, enter the endpoint, and provide the Authorization bearer header in the connection settings.
- **Cursor:** add an HTTP MCP server to the MCP settings, e.g. `{ "mcpServers": { "twiggy-genie": { "url": "https://YOUR_API_HOST/mcp", "headers": { "Authorization": "Bearer YOUR_TOKEN" } } } }`.
- **Claude Desktop:** configure `mcp-remote` as a stdio bridge, using its `--header` option to pass `Authorization: Bearer YOUR_TOKEN` to the HTTPS endpoint. Keep the token in a local environment variable/secret store, not a checked-in config.

For Genie itself set `MCP_SERVER_URL` to the full endpoint URL. Configure it to the deployed HTTPS endpoint in production.

## API reference

See [docs/API.md](./docs/API.md) for request/response shapes, authentication, filters, lifecycle, and error behavior. The interactive OpenAPI UI is available at `/docs`.

## Tests and evaluation

Run focused tests:

```powershell
python -m pytest -q
npm run build
```

Run the deterministic replay against the first 25 supplied intents:

```powershell
python evals/run_eval.py --count 25
```

The replay creates a fresh test user per intent and exercises the actual search/menu/cart/preview API paths, including dietary/allergen refusals, ambiguous requests, and injected restaurant text. It measures API/tool-equivalent operations and latency; it makes **zero Gemini API calls**, so its Gemini cost is $0. The separate API tests exercise high-total reconfirmation and confirmation replay. This is a reproducible commerce/guardrail replay, **not** a benchmark of Gemini's natural-language quality. The script prints the measured task success rate, violation count, average operations, and average latency; results are not hand-entered or fabricated.

Recorded local run (2026-12-27, intents 1–25; fixed 19:00 Asia/Kolkata service clock): **72% overall task success (18/25)**, **85.71% among the 21 evaluated tasks**, **4 natural-language clarification tasks not evaluated** because no Gemini key was available, **0 constraint violations**, **12.04 average tool-equivalent operations per intent**, **389.84 ms average total API-call latency per intent**, and **$0 Gemini API cost** (0 Gemini calls). The 3 failed scenarios were not silently changed: the source catalogue has no paneer biryani in Pune for intent 5, no chicken biryani in Delhi for intent 15, and no `Desserts`-cuisine restaurant in Mumbai for intent 20. Four more are marked not evaluated rather than falsely counted as successful clarification: the backend remained action-free, but no Gemini response was measured. This is a deterministic REST replay, not an MCP-wire or Gemini quality score; latency varies by machine and system load.

## Deployment

1. Deploy the FastAPI service using [render.yaml](./render.yaml) or an equivalent Python ASGI host. Attach persistent storage for SQLite (or configure a managed database and change `DATABASE_URL`).
2. Set `JWT_SECRET` to a strong generated value, `GEMINI_API_KEY` if enabling chat, `MCP_SERVER_URL` to the service's **HTTPS** `/mcp` URL, and `CORS_ORIGINS` to the deployed Vercel origin.
3. Configure `VITE_API_URL` in Vercel to the API origin, then deploy this Vite project with [vercel.json](./vercel.json).
4. Verify `/health`, generate a fresh `/api/eval/token`, then connect an MCP Inspector to the public HTTPS `/mcp` endpoint with that token. Do not publish the token.

Render's included SQLite disk is suitable for a small demo, not high-concurrency commerce. For production traffic, use a managed database, TLS at the host, backups, rate limits, and a managed secret store. No deployment has been performed from this workspace.

## Walkthrough map

- `backend/models.py`, `backend/seed.py`: entities and exact source-data import.
- `backend/commerce.py`: core business rules and ownership/confirmation checks.
- `backend/api.py`: auth and REST commerce endpoints.
- `backend/mcp_server.py`: typed MCP tools and authenticated request context.
- `backend/agent.py`: Gemini tool loop using an official MCP client.
- `src/components/`: chat trace, discovery, cart/preview, and preferences UI.
- [ARCHITECTURE.md](./ARCHITECTURE.md): request flows, trust boundaries, and deliberate limitations.
