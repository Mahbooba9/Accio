# API reference

Unless noted otherwise, protected REST and MCP requests require `Authorization: Bearer <JWT>`. REST errors use FastAPI's `{"detail":"..."}` shape. MCP tool errors are returned as failed tool results. The complete REST schema is also available at `/openapi.json` and `/docs`.

## Authentication

### `POST /api/eval/token`

Creates a fresh user and returns an MCP-compatible access token.

```json
{"diet":"veg","allergens":[],"city":"Vijayawada","budget":500}
```

Allowed diet values: `veg`, `nonveg`, `jain`, `eggetarian`. `city` is required and non-empty; `budget` is 1–100,000; allergens are limited to 30 strings of at most 100 characters each.
Allergen values are normalized to the exact dataset vocabulary (`dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`, `tree_nut`); common variants such as `peanuts`, `soya`, and `tree nuts` are normalized. Unknown values are rejected instead of silently disabling a safety check.

Response: `{"token":"<JWT>"}`.

### `POST /api/auth/register`

Body: `email`, `password` (10–128 characters), plus the same profile fields as the eval endpoint. Returns `{"token":"...","profile":{...}}`. Duplicate email returns 409.

### `POST /api/auth/login`

Body: `{"email":"...","password":"..."}`. Returns token and profile; incorrect credentials return 401.

### Profile and addresses

- `GET /api/profile`, `PUT /api/profile`: authenticated profile fields (`diet`, `allergens`, `city`, `budget`).
- `GET /api/addresses`
- `POST /api/addresses`: `label`, `line`, `city`, optional `lat`/`lng`, `is_default`.
- `DELETE /api/addresses/{address_id}`: only an owner's address can be deleted.

## Commerce

- `POST /api/restaurants/search`: optional `city`, `cuisine`, `vegetarian`, `max_price`, `min_rating`, `max_eta`, `query`, and `limit` (1–50). Price means maximum eligible dish price. ETA is preparation time plus coordinate-based travel time.
- `GET /api/restaurants/{restaurant_id}/menu`: full menu and a server-computed `available_for_profile` boolean for every item. Descriptions/instructions from restaurant data are not included.
- `GET /api/cart`
- `POST /api/cart/items`: `{"dish_id":"D0001","quantity":1,"replace_quantity":false}`. A cart can contain one restaurant; setting `replace_quantity` changes an existing line's count.
- `DELETE /api/cart/items/{dish_id}`, `DELETE /api/cart`
- `POST /api/orders/preview`: optional `address_id`, `user_reconfirmed_over_2000` boolean, and `reconfirmation_id`. Returns line items, subtotal, delivery fee, total, restaurant, address, `requires_reconfirmation`, nullable `confirmation_id`, and nullable `reconfirmation_id`. A first preview above ₹2,000 returns only a user-bound, cart/address-bound, ten-minute reconfirmation challenge. A second preview must present that challenge and the explicit reconfirmation flag; the challenge is single-use.
- `POST /api/orders`: `{"confirmation_id":"..."}`. Rejects absent, invalid, foreign, expired, reused, or cart-mismatched IDs. Successful response includes `order_id`, `status`, and server total.
- `GET /api/orders`, `GET /api/orders/{order_id}`
- `POST /api/orders/{order_id}/cancel`: allowed only in PLACED or ACCEPTED.
- `POST /api/simulator/advance`: advances only the authenticated user's active orders by one state.

Lifecycle: `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`; cancellation is terminal.

## Genie

### `POST /api/agent/chat`

Requires a valid JWT and `GEMINI_API_KEY`.

```json
{
  "message":"Find me something vegetarian under ₹300",
  "history":[{"role":"user","content":"..."}],
  "tool_context":[]
}
```

History is limited to 16 user/assistant turns; recent tool context is limited to 12 calls/60,000 characters; each message is limited to 6,000 characters. The frontend sends prior MCP results so multi-turn edits and explicit confirmations can use the actual previous preview. The server still validates every action and confirmation independently. Response: `reply`, `tool_calls` (name, arguments, result/error), and the current `cart`. Without a Gemini key the route returns 503; MCP/commerce remain available.

## MCP (`/mcp`)

Official MCP Streamable HTTP endpoint. Authentication is required for initialize, tool listing, and every tool request.

| Tool | Inputs | Purpose |
|---|---|---|
| `search_restaurants` | city?, cuisine?, vegetarian?, max_price?, min_rating?, max_eta?, query?, limit? | Filter restaurants and eligible catalogue items. |
| `get_menu` | restaurant_id | Return menu and user-specific eligibility. |
| `add_to_cart` | dish_id, quantity?, replace_quantity? | Add an eligible dish to the authenticated cart. |
| `view_cart` | none | Return server totals and cart lines. |
| `preview_order` | address_id?, user_reconfirmed_over_2000?, reconfirmation_id? | Return full preview; high totals require a prior single-use reconfirmation challenge before a placeable confirmation ID is issued. |
| `place_order` | confirmation_id | Place only the previewed, unchanged cart; ID is user-bound/single-use. |
| `track_order` | order_id | Read an owned order and items. |
| `cancel_order` | order_id | Cancel an owned order before preparation. |

Outputs are Pydantic models, used by FastMCP to publish output schemas. No other MCP tools are registered.
