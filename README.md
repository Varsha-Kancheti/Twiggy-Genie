# Twiggy Genie
A food-ordering assistant with a React web client, FastAPI commerce service and official MCP Streamable HTTP service, seeded using the India AI Open Round 2 dataset.

## Quick start (Windows)
1. Install Python 3.11 or 3.12 and Node.js 20+ (check with `python --version` and `node --version`).
2. Extract this ZIP, open its `twiggy-genie` folder in VS Code, and open a terminal (PowerShell).
3. Run these commands one at a time:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   cd frontend
   npm ci
   npm run build
   cd ..
   ```
4. Optional: turn on Groq-hosted OpenAI GPT-OSS tool calling for requests not handled by the deterministic interpreter. Get a key from https://console.groq.com/keys and keep it private.
   ```powershell
   $env:AI_PROVIDER="groq"
   $env:GROQ_API_KEY="YOUR_REAL_GROQ_KEY"
   $env:GROQ_MODEL="openai/gpt-oss-20b"
   ```
   Do not put the key in Git, frontend code, screenshots or chat. Model availability depends on your Groq account; change the model if needed. Without a key, the deterministic interpreter works without a paid model.
5. Start the server:
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
   ```
6. Open http://localhost:8000. Register, choose Bengaluru/veg/peanut allergy and try the demo below.
7. To stop the server, press Ctrl+C. The SQLite database persists in the project directory. Do not upload the database.

On Linux/macOS use `python3 -m venv .venv` and `.venv/bin/python` instead. For frontend hot reloading use `cd frontend; npm run dev` in a second terminal (Vite proxies API requests).

## Demo flow
- Create an account, city Bengaluru, vegetarian, peanut allergen, budget ₹500.
- Enter: **order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian**.
- Watch MCP tool events, review the cart, and say yes.
- Track recent order status in the right panel (updates every four seconds); send “track order” in chat.
- Enter “my usual” to repeat the latest non-cancelled order; all items are rechecked.
- Start another order and ask “make it two” or “swap the paneer for something less spicy”.
- Try an allergen trap or a vegetarian request for chicken. No unsafe item should enter the cart.
- Voice input/read-aloud are browser features (availability, mic permission, and language support vary).

## MCP client / required evaluator contract
Endpoint: `POST /api/eval/token` creates a fresh isolated synthetic user, returning a bearer token. Example PowerShell:
```powershell
$profile = @{diet="veg"; allergens=@("peanut"); city="Bengaluru"; budget=500} | ConvertTo-Json
$token = (Invoke-RestMethod -Uri "http://localhost:8000/api/eval/token" -Method POST -ContentType "application/json" -Body $profile).token
$token
```
For normal users, use the token returned by `/api/signup` or `/api/login`. Login rotates the token and invalidates the old one.

Run MCP Inspector:
```powershell
npx @modelcontextprotocol/inspector
```
Select Streamable HTTP; URL `http://127.0.0.1:8000/mcp`; add custom header `Authorization: Bearer YOUR_TOKEN` in the connection settings, then Connect and List Tools. Inspector UI labels may vary by version.

Example Cursor MCP config (replace token; do not commit):
```json
{"mcpServers":{"twiggy":{"url":"http://127.0.0.1:8000/mcp","headers":{"Authorization":"Bearer YOUR_TOKEN"}}}}
```
For external clients, replace localhost with the deployed HTTPS origin. Client must support Streamable HTTP and custom bearer headers (not all consumer assistants support arbitrary remote servers). No claim of Claude Desktop, Gemini or ChatGPT direct integration testing.

All tools have SDK-generated typed input and structured output schemas:
| Tool | Sample input |
|---|---|
| search_restaurants | {"query":"dosa","max_price":300,"max_eta_minutes":30,"exclude_allergens":["peanut"]} |
| get_menu | {"restaurant_id":"R001"} |
| add_to_cart | {"dish_id":"D0001","quantity":1} |
| view_cart | {} |
| preview_order | {} |
| place_order | {"confirmation_id":"ID_FROM_PREVIEW"} |
| track_order | {"order_id":"ID_FROM_PLACE"} |
| cancel_order | {"order_id":"ID_FROM_PLACE"} |

Use an eligible dish returned by search instead of assuming D0001 fits your profile. Cart actions: add, set, remove, clear, replace (with replace_dish_id). For high-value purchases, the caller must show the preview, obtain explicit approval twice, then pass confirm_high_value=true. Confirmation IDs expire after five minutes; any cart/profile revision invalidates them; they are single-use and user-bound. The backend cannot independently verify the human's yes when an arbitrary external MCP client supplies a valid ID, so external clients must honor the confirmation protocol.

The authenticated REST API provides search, menu, cart edits, preview, placement, tracking, cancellation, profile, order history and streaming chat. See http://localhost:8000/docs.

## Deployment and public GitHub repo (required by competition)
Create a new GitHub repo yourself after the brief unlocks (do not reuse an old repo).
From the extracted project:
```powershell
git init
git add .
git commit -m "Build Twiggy Genie commerce and MCP agent"
gh auth login
gh repo create twiggy-genie --public --source=. --remote=origin --push
```
If Git asks for identity, run `git config user.name "Your Name"` and `git config user.email "YOUR_EMAIL"`. Verify the repo is public and no secrets/database are present.

Deploy one container (frontend and backend same origin) on a Docker-compatible service such as Render:
1. Create a new Web Service from your public GitHub repository, select Docker runtime.
2. Add AI_PROVIDER=groq, optional GROQ_API_KEY and GROQ_MODEL=openai/gpt-oss-20b under environment settings. The Docker entrypoint sets MCP_URL to the container-local port automatically.
3. Deploy. Set TWIGGY_DB to a persistent writable disk path (e.g. /var/data/twiggy.sqlite3) if your hosting plan supports persistent disks. Otherwise all user/cart/order data may disappear on redeploy.
4. Check HTTPS /api/health, website, and remote /mcp using Inspector or the included integration script. Keep one instance for SQLite. Do not expose a real payment/order fulfilment system: this is a simulator.
5. Submit public GitHub URL and deployed HTTPS URL to the competition.

Docker local: `docker build -t twiggy-genie .` then `docker run --rm -p 8000:8000 twiggy-genie`. Add a volume and TWIGGY_DB for persistence.

## Evaluation: reproduce
With server running from a separate terminal:
```powershell
.\.venv\Scripts\python.exe -m tests.unit
.\.venv\Scripts\python.exe -m tests.model_adapter
.\.venv\Scripts\python.exe -m tests.integration
.\.venv\Scripts\python.exe evaluate.py --limit 40 --output eval_results.json
```
For hosted API: use `evaluate.py --base https://YOUR-SERVICE`. For integration tests set TEST_BASE to that origin. Tests create fresh synthetic users. Use a separate testing database if possible. The evaluator runs every official intent, checks cart contents, confirmation before order, and explicitly confirms previewed orders through the web agent to verify placement. Tool calls are agent tool invocations (not MCP handshake/list requests). Latency includes user creation, network calls and confirmation turns. Cost is zero in deterministic mode; when model is used token counts are reported and monetary cost is uncomputed unless the applicable provider prices are supplied. Results are in eval_results.json, test_results.txt, and unit_results.txt.

## Known boundaries
- SQLite is intentionally simple and persistent for a single-instance demo; use Postgres and a real migration system for horizontal scaling. Catalogue JSON is loaded into memory and seeded into SQLite; source JSON is authoritative for the catalogue.
- ETA is prep time + Haversine distance / 25 km/h + 4 minutes overhead. Address coordinates are optional; otherwise city centroid is explicitly the estimate. No geocoder or actual rider routing.
- Dataset's is_open flag is authoritative; open_hours is informational. Simulator derives status from elapsed time rather than writing each transition. Real food fulfilment and payments are not part of this challenge implementation.
- Safety follows dataset allergen labels only; real kitchen cross-contact cannot be guaranteed. Diet and allergen filters are enforced again on every cart mutation and placement.
- Groq-hosted GPT-OSS language interpretation is optional. The adapter request/response contract was tested with mocked HTTP, not a live model key. OpenAI direct usage returned insufficient credits during local configuration. No live model success is claimed. Recognized requests run through deterministic intent parsing, and unknown ones can ask Groq to call the search tool. This is a hybrid agent, not a general autonomous LLM planner. Streaming events show live tool progress and final response (not LLM token-by-token).
- Profile editing clears cart and confirmation state. Budget changes require explicit profile edit; large requests with low budgets ask for budget review. For arbitrary external MCP clients the confirmation ID alone does not prove human consent; Genie enforces explicit yes in code.
- Voice input and output are included but not tested with a real microphone. Order updates use polling, not SSE push; group ordering and weather suggestions are not implemented.
- Test token endpoint is intentionally public for competition scoring. It only creates fresh users; production should rate-limit it, add token expiry/revocation controls, and disable it when evaluation ends.

## Measured results (local deterministic mode)

- Official sample intents tested: **25**.
- Passed: **23/25 (92.0%)**.
- Failed: **2** (intents 15 and 20).
- Detected constraint violations: **0**.
- Average tool calls: **3.12**.
- Average end-to-end latency: **520.84 ms**.
- LLM tokens reported by application telemetry: **0**.
- Estimated LLM cost based on reported tokens: **US$0.00**. Provider billing was not independently verified.
- Unit tests: **6 passed**.
- Integration tests: **8 passed**.
- Total unit and integration tests: **14 passed**.

The two failed intents requested chicken biryani in Delhi and a dessert under ₹150 in Mumbai. The supplied dataset contains no matching dishes for these requests. The agent returned safe alternatives instead of inventing menu items or making unsafe substitutions.

These results are from local testing against the supplied sample dataset. They are not official hidden-test results or a production benchmark.

## Deployment verification and model diagnostics
Verified public repository: https://github.com/Varsha-Kancheti/Twiggy-Genie
Verified original deployment: https://twiggy-genie-2w7g.onrender.com
Health: /api/health. MCP: /mcp. A remote smoke test issued a fresh eval token, fetched its profile, initialized MCP, listed all eight tools and called view_cart successfully. This does not establish live LLM access.

Default model is OpenAI GPT-OSS 20B through Groq (AI_PROVIDER=groq); API usage is subject to provider limits. To use the hosted OpenAI API instead, set AI_PROVIDER=openai and OPENAI_API_KEY, then OPENAI_MODEL=gpt-5.4-mini. Direct OpenAI billing is separate. With no configured key, the rule-based agent stays functional. The /api/chat response includes llm_provider, llm_model, llm_status and llm_tokens. provider_http_401 means a provider authentication problem; provider_http_429 means quota/rate limiting; provider_unavailable means a request or response error. llm_status=ok with nonzero tokens is a genuine model response, regardless of whether it decided to call the search tool. No raw API errors or keys are returned.

## Evaluator test access
No personal or shared credentials are required. Use signup to create a disposable account (use a unique email and synthetic address), or create a fresh user with POST /api/eval/token as documented above. Public shared logins are intentionally avoided because the cart and order history would be shared. Keep private API keys out of all source files. See AI_USAGE.md for the assistance and verification log.

## Hosting continuity
The live link must remain accessible until January 31 under the competition rules. Free hosting may sleep and reset the SQLite filesystem. Use a single service instance with a persistent disk when available, and ensure any configured provider key remains valid through that date. The public health endpoint and fresh-token test are the simplest ways to check availability. No guarantee of future uptime is claimed.
