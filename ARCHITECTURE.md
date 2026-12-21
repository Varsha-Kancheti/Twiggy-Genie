# Architecture

## Request path
```mermaid
flowchart TD
  Web[React Genie] -->|authenticated SSE chat| API[FastAPI]
  External[External MCP client] -->|bearer token, /mcp| MCP[Official FastMCP Streamable HTTP]
  API --> Agent[Hybrid Genie orchestrator]
  Agent -->|optional typed search tool interpretation| Groq[Groq GPT-OSS or OpenAI]
  Agent -->|official MCP ClientSession| MCP
  MCP --> Service[Trusted commerce rules]
  API --> Service
  Service --> DB[(SQLite users, carts, confirmations, orders)]
  Service --> Seed[Official catalogue]
```

## Data and auth
Restaurant and dish records preserve official IDs; fields are loaded from the original JSON and copied into relational tables on startup. Users have random identifiers, unique emails, scrypt password hashes with per-user salts, and SHA-256 hashes of cryptographically random bearer tokens. Only token hashes are persisted. Login rotates the token. User identity is derived from the authenticated token, never a tool argument. Every cart, confirmation, order and chat state is scoped to that user. SQLite transactions serialize operations; order placement and confirmation consumption commit together. SQL uses placeholders. The demo's open eval-token endpoint creates a new independent profile per request.

## Safety invariants
- Reject incompatible diet, allergen intersection (normalized labels), closed restaurants, wrong city, unknown dish, invalid quantity and total above user budget.
- Search filters never loosen the profile. Search output omits untrusted descriptions completely. Menus expose eligibility but cart validation does not trust any model or client-provided label.
- Preview rechecks cart and creates a random five-minute confirmation ID with user ID and cart revision. Any cart/profile mutation changes revision. New preview supersedes old confirmation. Place verifies ownership, expiry, revision and high-value flag atomically; rechecks all item rules and consumes ID.
- High-value flag is required for total over ₹2,000. Genie stores first/second approval state and accepts explicit yes only. External MCP clients are responsible for obtaining actual human approval; no model can independently assert it.
- Model tool call is restricted to search interpretation. Genie executes tools over the actual remote MCP session; the model never gets an ordering tool or restaurant descriptions. The deterministic orchestrator alone handles placement.

## Agent decisions
Known natural-language patterns become structured search parameters. For an unfamiliar request, the configured GPT model may provide a search tool call; unknown/ambiguous requests ask one clarifying question. “Make it two” without one cart item asks which dish. “Swap” performs a transactional replacement and inherits prior request diet/allergen/ETA constraints. Checkout creates preview; explicit yes places, except high-value orders need a second yes. User limits apply to cart mutation. Results from search are grounded in catalogue; no-match returns clarification/alternative, never invented data.

## Simulator
Status progresses PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED in 15-second steps (configurable via SIM_STEP_SECONDS). State is derived from immutable creation time, so no background thread is needed; cancellation is stored permanently and only allowed before preparing. Browser polls order history every four seconds.

## Engineering tradeoffs
One Docker service simplifies same-origin auth and local MCP calls. SQLite suits a single-instance demo, not distributed deployments. Tokens are long-lived until rotation; production needs expiry, rate limits, monitoring, secrets management and more robust OAuth. Raw data includes injection text only in source files/seed table, not model-facing output. No real payments are processed.

## Provider adapter
AI_PROVIDER selects Groq (default GPT-OSS 20B) or direct OpenAI. The provider receives diet, allergens, city and budget, not the precise delivery address or coordinates. An unavailable provider falls back safely and records a non-secret diagnostic status. Mock HTTP tests exercise both provider contracts and failure handling. A real API-key test is still needed.
