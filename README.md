# Kindling

**Kindling** links research papers (OpenAlex) to their code (GitHub), scores how alive and trustworthy that code is, computes a *Neglect Gap* (paper impact vs code health), and serves two lenses:

- **Researcher lens** – paper-first; find the code behind a paper and see its vitality verdict.
- **Contributor lens (Orphan Board)** – repo-first; discover high-impact papers whose code needs you.

---

## Table of Contents

1. [Quick Start](#quick-start)
2. [Environment Variables](#environment-variables)
3. [Ingest & Pre-compute Commands](#ingest--pre-compute-commands)
4. [Demo (Offline)](#demo-offline)
5. [Methodology](#methodology)
6. [Known Limitations](#known-limitations)
7. [Deployment](#deployment)

---

## Quick Start

### Prerequisites

- Python 3.11+
- Node.js 18+ (for the frontend)
- Git

### Installation

```bash
# 1. Clone the repo
git clone <repo-url> kindling
cd kindling

# 2. Install Python dependencies
pip install -r requirements.txt

# 3. Copy env template and fill in your keys
cp .env.example .env
# Edit .env with your OpenAlex email, GitHub token, and optionally an LLM key

# 4. Initialise the database
python scripts/init_db.py

# 5. Build the frontend (production bundle served by FastAPI)
cd frontend
npm install
npm run build
cd ..

# 6. Start the development server
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000** in your browser.

---

## Environment Variables

Copy `.env.example` to `.env` and set the following:

| Variable | Required | Default | Description |
|---|---|---|---|
| `OPENALEX_API_KEY` | Recommended | *(none)* | OpenAlex polite-pool email (e.g. `you@example.com`). Free tier: per-record lookups are free; batch/search calls cost API credits. |
| `GITHUB_TOKEN` | Yes | *(none)* | GitHub personal access token (PAT) with `repo:read` scope. Needed for GraphQL repo queries. |
| `LLM_PROVIDER` | No | `mock` | `gemini`, `openai`, or `mock`. Set `mock` for offline demo. |
| `LLM_MODEL` | No | `gemini-1.5-flash` | LLM model name. Ignored when `LLM_PROVIDER=mock`. |
| `LLM_API_KEY` | No | *(none)* | API key for the chosen LLM provider. |
| `DB_PATH` | No | `data/kindling.db` | Path to the SQLite database file. |
| `OFFLINE` | No | `false` | Set `true` to block all external HTTP calls. App serves from cached DB only. |
| `OPENALEX_CACHE_TTL_DAYS` | No | `7` | How long OpenAlex responses are cached. |
| `GITHUB_CACHE_TTL_HOURS` | No | `24` | How long GitHub responses are cached. |

> **Security:** Never commit `.env`. All secrets are read exclusively from environment variables; the app never logs key values.


---

## Ingest & Pre-compute Commands

### 1. Ingest a cohort of papers

```bash
# Ingest up to 50 bioinformatics papers and link each to GitHub
python scripts/ingest_cohort.py --field bioinformatics --limit 50

# Ingest climate science papers
python scripts/ingest_cohort.py --field climate_science --limit 50
```

The ingestor fetches works from OpenAlex, runs the paper-to-repo linker (exact DOI match → fuzzy title match), scores each repo via GitHub GraphQL, and persists results to SQLite.

### 2. Compute impact & neglect gap

Impact scores are computed lazily when a paper is first viewed. You can also pre-compute them for all linked works:

```bash
python scripts/ingest_cohort.py --field bioinformatics --limit 50 --score-all
```

### 3. Pre-compute LLM digests and briefs (optional)

Requires a working LLM provider key (`LLM_PROVIDER=gemini` and `LLM_API_KEY=<key>`):

```bash
python scripts/precompute_llm.py --limit 20
```

> For the offline demo, set `LLM_PROVIDER=mock` to use mock digests/briefs with no API calls.

### 4. Evaluate the linker (optional)

```bash
python scripts/eval_linker.py --ground-truth data/ground_truth.csv
```

---

## Demo (Offline)

The offline demo starts the app from a seeded database snapshot with **no external network calls**.

### Step 1 – Export the seed

```bash
python scripts/export_seed.py
```

This copies `data/kindling.db` to `data/seed.sqlite` and generates platform-specific launcher scripts.

### Step 2 – Start the offline server

**Windows:**
```cmd
scripts\run_offline_demo.bat
```

**Unix / macOS:**
```bash
bash scripts/run_offline_demo.sh
```

The server starts at **http://127.0.0.1:8000** with:
- `OFFLINE=true` – all external HTTP is blocked
- `LLM_PROVIDER=mock` – digests/briefs use deterministic mock responses
- `DB_PATH=data/seed.sqlite` – served from the snapshot

### Step 3 – Run the E2E smoke test (optional, requires server running)

```bash
# In a second terminal while the server is running:
python scripts/e2e_smoke.py --base-url http://127.0.0.1:8000
```

---

## Methodology

### Paper-to-Code Linking (Module A)

Links are established using a three-tier cascade:

| Tier | Method | Confidence |
|---|---|---|
| `exact` | `CITATION.cff` or README badge with DOI | ≥ 0.95 |
| `doi_match` | DOI found in GitHub repo content | ≥ 0.80 |
| `fuzzy` | Normalised title match (Levenshtein) | ≥ 0.65 |
| `unlinked` | No match found | < 0.65 |

Evidence is stored per-link in the `links` table.

### Vitality Scoring (Module B)

Vitality **V** is a 0–100 score computed from four deterministic sub-scores:

| Dimension | Symbol | Measures |
|---|---|---|
| Recency | R | Months since last commit; bonus for recent release |
| Responsiveness | S | Median days to first issue response; close rate |
| Contributor spread | B | Top-contributor share; bus factor |
| Hygiene | H | License, CI, README, CITATION.cff, pinned deps |

`V = 0.30·R + 0.30·S + 0.20·B + 0.20·H`

Badges: **Healthy** (V ≥ 70), **Fragile** (40 ≤ V < 70), **Dormant** (V < 40), **Unlinked**.

### Impact & Neglect Gap (Module C)

Impact **I** = `0.5·citation_pct + 0.3·momentum_pct + 0.2·link_confidence`

Neglect Gap **G** = `I − V/2` (higher = more urgent to contribute)

Board ranking key = `G + 0.1·ln(1 + depend_count)` (boosts repos with active dependents).

### LLM Components (Module D)

- **Issue Digest** – Summarises open GitHub issues into themes and recommended first issues.
- **Adoption Brief** – Plain-language guide for new contributors (setup, tech stack, contribution areas).

LLM calls are gated by `LLM_PROVIDER`. All external text is passed inside delimiters with a strict JSON schema; output is validated before storage. In offline mode (`LLM_PROVIDER=mock`) deterministic mock content is returned.

### Caching

All external HTTP calls go through `app/clients/`. Responses are cached in the `api_cache` SQLite table keyed by `method + URL + params` (tokens stripped). OpenAlex responses cached for 7 days; GitHub for 24 hours. On `OFFLINE=true`, the cached client raises an error instead of making network calls.

### Rate-Limit Handling

- **OpenAlex**: prefer `per_page=100`; batch DOI filters (≤ 100 DOIs per request).
- **GitHub**: prefer one GraphQL query per repo; ETag conditional requests for REST; back off on 403/429 using `X-RateLimit-Reset` header; never retry in a tight loop.

---

## Known Limitations

1. **LLM quota**: the free Gemini tier limits API calls; the offline demo forces `LLM_PROVIDER=mock` to avoid exhaustion. Pre-compute digests/briefs in advance with a paid key if needed.
2. **Budget exhausted UI**: when OpenAlex or GitHub budgets are exhausted (HTTP 429/403), the UI shows a banner and falls back to the latest cached snapshot. No live data will load until the budget resets.
3. **Linker coverage**: fuzzy matching may produce false positives for papers with very short or generic titles. All links store their evidence; set `min_conf=0.85` in the Orphan Board to see only high-confidence results.
4. **Single-file SQLite**: fine for demo and moderate traffic; not suitable for multi-server production. Migrate to PostgreSQL if needed.
5. **Seed freshness**: the `data/seed.sqlite` snapshot is static. Re-export with `python scripts/export_seed.py` after new ingestion runs.
6. **No user authentication**: identity is cookie-based (anonymous). "I depend on this" votes are best-effort.

## Deployment

Kindling runs as one web service: the Docker build compiles the Vite frontend,
and FastAPI serves it and the API on the same origin. Use one instance with
SQLite on a writable local disk. The container honors the host's `PORT`
and defaults to 7860. Use `/api/health` as the health check.

**Before exposing the app publicly:** the SPA fallback in [app/main.py](app/main.py)
can serve a file without checking that its resolved path stays inside the
frontend build directory. Restrict file serving to that directory before
publishing. This deployment setup does not change application routes.

### Test the image locally

```sh
docker build -t kindling .
docker run --rm -p 127.0.0.1:7860:7860 -e OFFLINE=true -e LLM_PROVIDER=mock kindling
```

Open http://127.0.0.1:7860 and http://127.0.0.1:7860/api/health.
This starts with an empty SQLite database. A passing health check confirms
startup, not that the Orphan Board is populated. To run the Python suite
without Docker, use `python -m pip install -r requirements.txt pytest` and
then `python -m pytest tests -q`.

### Supply data and configure the host

- For a populated offline demo, copy a **reviewed** seed snapshot into a
  dedicated writable directory on the host. Mount that directory and point
  `DB_PATH` at the copy (for example, `/srv/kindling/data/seed.sqlite`).
  The directory and file must be writable by container UID 1000. Mount the
  directory, not just the file, because SQLite writes journal sidecars.
  Keep the original snapshot separate. SQLite files are ignored by Git and
  excluded from the image. On an ephemeral host without a volume, provision
  the reviewed seed at build or boot from a trusted source; a fresh checkout
  alone does not have the demo data.
- On a persistent host, back up SQLite and verify that data survives a restart
  and redeploy. On an ephemeral host, assume votes, cache updates, and live
  ingestion are lost when the instance is replaced.
- Start the hosted demo with `OFFLINE=true`, `LLM_PROVIDER=mock`, and no
  API keys. For live use, set `OFFLINE=false` and set `OPENALEX_API_KEY` and
  `GITHUB_TOKEN` through the host's secret manager. Leave the LLM in mock mode
  unless you intentionally configure a provider and budget. Do not upload
  your local `.env`, working database, or project archives.
- Verify the home page, a deep link, and a populated Orphan Board. With a seeded
  server running, use
  `python scripts/e2e_smoke.py --base-url http://127.0.0.1:7860` for an API smoke test.

