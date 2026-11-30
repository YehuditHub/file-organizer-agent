# File Organizer Agent

Final project for an LLM-agents course. Full design: `PLAN.md` (also `PLAN.html` for submission). Read `PLAN.md` before any implementation work; it is the source of truth.

## Requirements source
- Course spec: LangGraph + OpenRouter + LangSmith, CLI track (mandatory), packaged as `agent.exe` (PyInstaller) in a GitHub Release, with `manifest.json`, 3 evals (model comparison with LLM-as-judge, cost incl. theoretical cost for free models, out-of-scope refusal rate) each writing its own CSV under `evals/results/`.
- Target store: https://github.com/SafeAI613/Safe-Agents (contract in `docs/AGENT_CONTRACT.md`, schema in `schemas/manifest.schema.json`) and https://github.com/SafeAI613/safe-agents-registry. Read-only reference.

## Decisions already made (do not re-open)
- Scope: MVP = the course checklist only, plus `undo` and nested levels. Everything in PLAN section 12 is bonus and is built only after the MVP is submitted.
- Sorting model is a `levels` list (`type | category | year | month`, max 3), not separate strategies. "Owner" = user-defined filename keywords, not Windows file owner.
- The agent never deletes files. Only `make_dir` and `move_file`. No overwrite (name collision gets a ` (1)` suffix).
- File content is not read in the MVP; classification uses name, extension and metadata only.
- Extension = one local Python FastMCP server (`agent/mcp_server.py`) with `list_files`, `make_dir`, `move_file`. In the exe it is launched as `agent.exe --mcp-server`. No external MCP / auth in the MVP.
- Every executed move is written to `.organizer/journal-<timestamp>.json`; `undo` reverts the last run from it.
- At most 3 LLM calls per normal run: `scope_intent`, batched `classify` for ambiguous files only, `evaluator` (one retry back to `classify` at most).

## Safe-Agents compatibility (must hold)
- `agent/graph.py` exposes `graph = builder.compile()` with no checkpointer; the CLI compiles its own copy with `MemorySaver`.
- State extends `MessagesState`.
- Create the `ChatOpenAI` client (OpenRouter base URL, `stream_usage=True`) inside nodes, never at import time.
- HITL via `langgraph.types.interrupt()` with payload `{"type": "approval", "action": ..., "details": ...}`; resume with `{"approved": bool}`.
- Cost is computed in the CLI layer from `usage_metadata`, not inside graph nodes.
- No `langgraph.json`, no real `.env` in the repo. Keys only from env (`OPENROUTER_API_KEY`, `LANGSMITH_*`).

## Privacy
- `manifest.json`: the author chose `creator_name` = GitHub handle `YehuditHub` and `contact_information` = the GitHub profile URL. Do not add an email, phone or other personal details.

## Working style
- Build in the milestone order of PLAN section 9; each milestone ends with its proof-of-done passing.
- Build the exe early (milestone 1) and re-check after each milestone.
- Keep code minimal and readable; the author must be able to explain every node.
- Communicate with the user in Hebrew.
