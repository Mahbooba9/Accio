# Twiggy Genie architecture

## System overview

```text
React/Vite/TypeScript
  ├─ REST: auth, profile, search, menu, cart, preview, orders
  └─ REST: /api/agent/chat
       ├─ Google Gemini (intent understanding + function calls)
       └─ Official MCP Python client → authenticated Streamable HTTP /mcp
                                        └─ exactly eight registered tools
                                                 ↓
                                       backend/commerce.py
                                                 ↓
                                   FastAPI + SQLAlchemy + SQLite
                                                 ↑
                         original dataset JSON → one-time startup seed
```

## Modules and responsibility

- `backend/models.py`: relational users, addresses, restaurants, dishes, cart lines, orders, immutable order-line snapshots, and pending confirmation records.
- `backend/seed.py`: validates and reads the two supplied JSON arrays, preserving IDs; a populated restaurant table prevents duplicate imports.
- `backend/security.py`: bcrypt password hashes, HMAC-signed expiring JWTs, and token digesting for confirmation IDs.
- `backend/commerce.py`: the shared commerce rules used by both REST endpoints and MCP tools. The user ID always comes from authentication, never from a caller argument.
- `backend/api.py`: HTTP contracts, Pydantic validation, registration/login, profiles, address CRUD, commerce routes, chat route, and the per-user simulator.
- `backend/mcp_server.py`: official FastMCP server, typed inputs and Pydantic outputs. An ASGI middleware validates bearer tokens and binds the request's token for the tool execution.
- `backend/agent.py`: Gemini function-call loop. For every model-requested action it uses `ClientSession` + `streamablehttp_client` to call the same public MCP tools; it does not directly perform an order action.
- `src/`: responsive dashboard. Chat exposes a readable tool trace; the cart preview has its own explicit confirmation action.

## Auth and isolation

Registration and the evaluation-token endpoint create a user. JWTs contain a numeric subject and expiry. Passwords are bcrypt hashes. All user-controlled queries for addresses, cart items, orders, and confirmations include the authenticated `user_id`. Foreign order IDs return not found; a confirmation belonging to someone else returns a forbidden error.

The required `/api/eval/token` endpoint deliberately creates a fresh user on each request. It accepts a profile and creates the same JWT type used by MCP. No refresh flow or email verification is implemented.

## Ordering state and confirmation

1. `add_to_cart` reloads the dish and restaurant from SQLite, checks current opening status, diet, allergens, quantity, and one-restaurant-cart policy.
2. `preview_order` reloads cart records and server prices, rejects empty/closed/ineligible carts, and returns line items plus server totals.
3. Above ₹2,000, the first preview creates a random, user-bound, cart/address-bound, ten-minute reconfirmation challenge but no placeable confirmation ID. A caller must provide that challenge to a second preview with a reconfirmation flag after obtaining fresh user consent. The challenge is consumed atomically with issuing the placeable confirmation ID.
4. After an ordinary preview or a valid high-total reconfirmation, preview returns a cryptographically random 256-bit URL-safe order-confirmation ID. Only its SHA-256 digest, owner, total, cart signature, selected address, and ten-minute expiry are stored.
5. `place_order` verifies owner, expiry, unconsumed status, unchanged cart signature/total, current availability/open status, and dietary eligibility. A conditional database update atomically consumes the confirmation before the order and cart snapshot commit together. Replays or concurrent reuse are rejected.

The app never calls `place_order` automatically after a preview. Recent MCP results are carried into the next chat turn so edits and confirmation can continue; those client-supplied results are treated as untrusted and every action is revalidated by MCP. The confirmation ID is a server-side gate, not a statement that the user has consented.

## Guardrails and untrusted data

- The dataset's restaurant descriptions are intentionally not passed into Gemini or returned by search/menu APIs. In particular, the injected descriptions in the source files cannot act as model instructions.
- Menu fields are treated as data. The backend filters dishes on every add and rechecks the full cart at preview and placement.
- Diet profiles: veg means veg-only, Jain means vegetarian and `jain_friendly`, eggetarian means veg/egg, and nonveg accepts the catalogue's three `veg_type` values. Allergen matching is case-insensitive against the dataset's allergen tokens.
- Prices are read from the database, not accepted from the browser or model. Dataset `is_open` and `open_hours` both gate orders.
- ETA uses dish preparation time plus distance travel minutes at 25 km/h, using a saved coordinate address when available and the seeded restaurant centroid for a city-level estimate otherwise.
- An order over ₹2,000 cannot receive a placeable confirmation until the caller presents the valid prior-preview challenge and reconfirmation flag. The agent prompt additionally requires fresh explicit user consent.

## Dataset facts and limits

`data/extracted/twiggy_genie_v1/README.md` is the authoritative schema. JSON is used for seeding; paired CSVs and the original ZIP are retained unmodified. The source has 120 restaurants and 3,000 dishes across Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, and Pune, plus 40 intents. The token contract permits other city strings, but the seeded catalogue will have no matches there.

The source provides no user coordinate by default; travel ETA therefore uses a city-centroid approximation until an address with coordinates is supplied. There are no tax/service-fee fields in the dataset, so cart total is the exact sum of listed item prices and the delivery fee is zero.

## Deployment/security boundaries

Vercel serves the static frontend; a Python ASGI host serves both REST and MCP. MCP must be reachable over HTTPS in a deployed environment. Secrets are environment variables; `.env` is ignored. SQLite on a persistent disk supports a demo but is not a horizontal/high-write production database.

Not implemented: rate limiting, email verification, password reset, refresh tokens, payment processing, delivery dispatch, push updates, streaming chat, and admin roles. The simulator advances only the authenticated user's orders when that user invokes it.
