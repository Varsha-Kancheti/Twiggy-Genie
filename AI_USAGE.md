# AI assistance and verification log

This document records the AI assistance used in the Twiggy Genie build. The competition permits AI tools and asks candidates to explain how they used and checked them. The candidate should review and correct this log before submission.

## 21 December 2026 — initial build and troubleshooting
- ChatGPT assisted with architecture selection, writing the initial React frontend, FastAPI service, official Python MCP server, SQLite schema, agent, safety rules, tests, evaluation script and documentation.
- ChatGPT provided the source archive and local/deployment instructions.
- Varsha ran the app on Windows, installed dependencies, exercised ordering and tracking in the browser, resolved environment issues with assistance, connected an external MCP Inspector client, and observed a successful view_cart invocation.
- Varsha created the public repository and deployed the Docker service on Render. Public health, fresh test token, profile, MCP discovery and cart tool calls were then checked independently.
- Original offline evaluation: 36/40 passed, zero detected constraint violations. Four no-match cases were retained as failures rather than invented successes.
- Direct OpenAI API setup was attempted, but the API returned an insufficient-credit error; a live OpenAI success is not claimed.

## 21 December 2026 — provider adapter update
- ChatGPT updated the configurable model adapter to use Groq-hosted GPT-OSS 20B by default (and direct OpenAI by explicit choice) without exposing exact delivery coordinates or address to the model.
- Added safe provider diagnostics and four mocked model-contract tests.
- Local regression testing: 8 external-MCP integration tests, 6 commerce unit tests, 4 mocked adapter tests, 40 original dataset intents. Measured outputs are included. The 90% offline success rate is not a live LLM benchmark.

## Candidate review / next steps
- Read backend/commerce.py, backend/mcp_server.py, backend/agent.py, backend/main.py, evaluate.py and explain the confirmation, profile and model boundaries in your own words.
- Verify the live model after loading a fresh private provider key. Record actual usage, status and any failure. Never commit secrets.
- Add genuine later work and dated commit entries. The initial update was made on December 21; do not invent or backdate commit history.
- Review the organizer's declaration and only accept it when it accurately describes your own work and understanding.
