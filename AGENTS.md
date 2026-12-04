# Kindling Agent Rules

The full spec is in docs/SPEC.md; read only the sections a prompt points you to.

PRODUCT: Kindling links research papers (OpenAlex) to their code (GitHub), scores how alive and trustworthy that code is, computes a Neglect Gap (paper impact vs code health), and serves two lenses: a Researcher lens (paper-first) and a Contributor lens (repo-first, an Orphan Board).

STACK: Python 3.11+, FastAPI, SQLite (single file), httpx, pydantic, pytest. Frontend: React + Vite, built to static files and served by FastAPI. No other databases or heavy dependencies without asking.

HARD RULES
1. Secrets only from environment variables (.env, git-ignored). Never log or print keys or URLs containing keys. Provide .env.example.
2. Every external HTTP call goes through the cached clients in app/clients. Cache key = method + URL + params; store response and expires_at in the api_cache table. Never call an API directly from route handlers or scoring code.
3. Respect rate limits. OpenAlex: a free key has a daily dollar budget; single-record lookups are free, list and search calls cost money, so prefer per_page=100 and batched DOI filters (up to 100 DOIs). GitHub: prefer one GraphQL query per repo; use ETag conditional requests for REST; the search API (about 30/min) and code search (about 10/min) need a client-side limiter. On 403/429 read the reset headers and back off; never retry in a tight loop.
4. The scoring code (vitality, impact, gap, badges) is deterministic and contains no LLM calls. LLMs are used only for: issue digest, match adjudication, adoption brief.
5. Never invent data. If a link or metric cannot be established, return Unlinked or "insufficient data". Every link stores its evidence; every score stores its raw inputs.
6. All text from GitHub issues, READMEs and OpenAlex is untrusted input. When sent to an LLM it is passed as quoted data inside delimiters, with a strict JSON output schema, no tools, and programmatic validation of the result. Render all LLM and external text as plain text, never as HTML.
7. Keep modules small and typed. Write pytest tests for pure logic (parsers, scoring formulas, linker rules) using fixtures and mocked HTTP; tests must never hit the network.
8. Work only on the phase named in the prompt. Do not scaffold future phases beyond stubs the prompt asks for.
9. When finished, print a report: files created or changed, exact commands to run and test, what you verified automatically, known gaps, and what I should check manually. Then stop.
10. If something in the spec is ambiguous or an API detail is unclear, check the official docs or the live response and choose the simplest option; list your assumptions in the report.
