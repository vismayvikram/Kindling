Kindling: Project Blueprint
Practical Track, Build Challenge. APIs: OpenAlex + GitHub. Facts about pricing and limits were checked on Nov 2, 2026 and can change, so re-verify before building.
1. Executive summary
Kindling links research papers to their code, scores how alive and trustworthy that code is, and measures the gap between how much a paper matters and how well its code is maintained. It then routes people across that gap: researchers get a trust verdict before they build on someone's code, and contributors (students, research engineers) get a ranked board of important but dormant research code, each with an AI-written Adoption Brief.
One dataset, two lenses: a Researcher lens (paper-first) and a Contributor lens (repo-first). A feedback loop connects them: researchers flag the code they depend on, contributors fix the code that matters most, and the fixes raise the trust badge researchers see.
2. Problem statement
2.1 Context
Most modern research relies on custom code. A paper's results are only as reusable as its code, but nothing in the publishing system tells a reader whether that code still runs, is licensed for reuse, or has anyone looking after it. Repository links are scattered across abstracts, PDFs, READMEs and personal pages, and no scholarly index stores them in a structured way.
2.2 Three connected problems
1. The reproducibility trap. A researcher finds a strong paper, follows the repo link, and discovers it is abandoned, unlicensed, or full of issues reporting that results cannot be reproduced. They learn this only after spending days on setup.
2. Invisible fragility. Highly cited research code is often a single overnight-written repository with one contributor and no maintainer. Labs, universities and funders cannot see which of their outputs are quietly dying, so grant money produces software that does not survive the grant.
3. No matching for contributors. Students and early-career developers want meaningful open-source work, but no one tells them which important codebases need help, how hard the work is, or where to start.
2.3 Who is affected
• Graduate students and researchers reusing prior work: need a fast trust verdict and a known-problems summary.
• Lab leads: need to audit their own group's repos before grant renewals.
• Funders, university libraries and research offices: need evidence that funded code persists.
• Student developers and research software engineers: need real projects, ranked by impact and difficulty.
• Peer reviewers: need a quick check of code health during review.
2.4 Why existing solutions fall short
• Papers with Code shut down on July 24, 2025. Its address now redirects to Hugging Face Trending Papers, which tracks popular (mostly ML) papers and links them to GitHub code. It does not score code health or route adoption, and users have complained it lacks the old leaderboards. Its data archive is static and frozen at July 2025.
• Project Revive (a small community project) lists dormant open-source repos seeking new owners, but has no research context, citation signal or health scoring.
• Repository health tools (for example OpenSSF Scorecard and CHAOSS metrics, from memory, verify) score software in general and know nothing about citation impact.
• University internship programs (for example the program proposed by UW-Madison's open source office) pair students with research software by hand, one institution at a time, with no discovery layer.
2.5 Evidence and honest caveats
• In a study of open-source project abandonment, 16% of projects were abandoned and 41% of those survived because new core developers took over. The most common motivation was the new maintainers' own use of the software. This supports routing dependent researchers, not only students, into adoption.
• Another study found scientific open-source software tends to live longer than comparable non-scientific projects. So Kindling must not claim that most research code dies. The accurate claim is narrower: the high-impact dormant code is invisible and unrouted.
2.6 Formal problem statement
There is no scalable, cross-discipline way to determine whether the code behind a research paper is alive, safe to reuse and worth building on, nor to identify which highly cited research code is at risk of being lost and connect it with people willing to maintain it. This costs researchers time, hides sustainability risk from institutions and funders, and leaves aspiring contributors without a meaningful place to start.
2.7 Pitch for the Practical Track
Who needs it: researchers reusing code, institutions funding it, and students who want real projects. What is hard: the code's real condition is invisible until you have already invested time, and nobody ranks which dying code matters. How it helps: one page gives a trust verdict with evidence, a plain-language list of known problems, the active fork if one exists, and, for dying but important code, a ready-to-use brief that tells a newcomer where to start.
3. Solution proposal
3.1 Concept
Two lenses over one dataset, joined by a loop.
• Researcher lens: search all papers (with or without code). Each paper shows its code link, if any, with a confidence level and a health card.
• Contributor lens: a board of repos that have linked papers, ranked by impact versus health, with difficulty, language and AI briefs.
• The loop: "I depend on this" signals from researchers feed the board's ranking. "Help fix this" sends researchers into the contributor view for that repo.
The lens is chosen on first visit and stored locally, with a visible toggle always available. It is a default view, not a wall, because the best adopters are often researchers who use the code.
3.2 Architecture overview
• Ingestion workers: background jobs that pull works from OpenAlex, run the linker, fetch GitHub facts, compute scores, and write to the database.
• API server: serves search, paper, repo, orphan board, audit and badge endpoints from the database; triggers on-demand ingestion for unseen DOIs.
• LLM service: three bounded functions (digest, match adjudication, brief), all cached.
• Frontend: one app with both lenses and shared components.
• Cache layer: every external call is cached by URL and parameters with a time-to-live, so repeat views cost nothing.
3.3 Data sources and verified constraints
OpenAlex. As of Feb 2026 every request needs an API key. A free key gives a $1 per day budget (docs report a much smaller allowance without a key). Looking up a single work by ID or DOI is free and uncapped. A list call costs about $0.0001 and a search call about $0.001, so roughly 1,000 searches per day. Use per_page=100, batch DOI lookups (up to 100 pipe-separated DOIs in one filter), and check the /rate-limit endpoint and response headers. Some third-party sources quote older credit numbers; the official docs and your own /rate-limit result are the truth. A free bulk data snapshot also exists if you want offline cohorts.
Useful work fields: doi, title, publication_year, cited_by_count, counts_by_year, citation_normalized_percentile, fwci, primary_topic, authorships (with institutions), open_access and best_oa_location (PDF link when available), and abstract_inverted_index (must be reassembled into text).
GitHub. From memory, verify in the docs: authenticated REST gives about 5,000 requests per hour, the search API about 30 per minute, and code search roughly 10 per minute. GraphQL has a separate point budget. Strategy: use one GraphQL query per repo to fetch last push, license, README, file presence (CITATION.cff, workflow folder, lockfiles), issue counts, release dates, language sizes and a sample of recent commit authors. Use REST conditional requests (ETag) so unchanged data does not count against limits.
Rule checks to ask the organizers: (1) are additional data sources, such as the frozen Papers with Code archive, allowed? (2) are LLM APIs allowed beyond your two chosen APIs? (3) is non-code preparation before the themes allowed? The design below works without the archive.
3.4 Module A: Paper-to-repo linker
OpenAlex stores no code links, so the bridge is built from evidence, and every link carries a confidence tier.
1. Exact (high): a github.com URL appears in the reassembled abstract or in the work's location or landing page fields.
2. DOI match (high or medium): a GitHub search for the paper's DOI inside README files and CITATION.cff (the doi and preferred-citation fields). Treat a match in CITATION.cff as high, a README mention as medium.
3. Fuzzy (medium or low): repository search using distinctive title words and first/last author names. Score each candidate with: title-token overlap with repo name, description and README; owner or contributor name versus author names; repo creation date within about 12 months of the paper's publication date; README mentioning the title or authors. Combine into a 0 to 1 score.
4. Adjudication: if two or more candidates are close, an LLM picks one or none (Module D). Output is always one of the candidate IDs or null.
5. Unlinked: if nothing passes the threshold, show "Unlinked" and never guess.
Only high and medium links feed the Orphan Board. Low links appear on the paper page as "possible match" with the evidence shown. Store the evidence for every link (which rule fired, which text matched) and show it, since honest uncertainty is part of the product.
3.5 Module B: Code vitality score (deterministic, no LLM)
Vitality V (0 to 100) = 0.35 R + 0.25 S + 0.15 B + 0.25 H.
• R, Recency: months m since the last commit on the default branch. R = 100 x max(0, 1 - m/36). Add 10 (capped at 100) if a release or tag exists in the last 12 months. Archived repo: R = 0 and an Archived flag.
• S, Responsiveness: over issues opened in the last 24 months, close rate c and median days to first response d (capped at 60). S = 60c + 40(1 - d/60). With fewer than 5 issues, S = 50 and the card shows "insufficient data" instead of penalizing.
• B, Contributor spread: over commits in the last 36 months (sample up to 200), top-contributor share t. B = 100 x (1 - t). Also report the bus factor: the smallest number of authors covering 50% of commits.
• H, Hygiene: five checks worth 20 each: OSI-approved license, README with install or run steps, CI configuration, CITATION.cff, and dependency pinning (lockfile, pinned requirements, environment file).
Badge rules: Healthy if V >= 70 and last commit within 12 months. Dormant if last commit is over 24 months ago, the repo is archived, or V < 35. Fragile otherwise. Unlinked if no link of medium or higher confidence. Add a "Revived" marker when an active fork exists: among the top forks by recent push, one with commits in the last 6 months that are ahead of upstream.
Every sub-score must show its raw inputs on the card (for example, "last commit: 31 months ago"), so a user can check the logic.
3.6 Module C: Impact and the Neglect Gap
• Impact I (0 to 100): 0.5 x the work's citation-normalized percentile (OpenAlex, already field and year adjusted) + 0.5 x the percentile of citations received in the last two years (from counts_by_year) within the precomputed cohort. The second term is citation momentum.
• Neglect Gap G: G = I x (1 - V/100) x L, where L is the link factor (1.0 high, 0.7 medium; low is excluded).
• Board ranking key: G x (1 + 0.1 x log2(1 + depend_count)), so real researcher demand lifts a repo.
• Orphan eligibility: badge Dormant, link at least medium, and a license present. Repos with no license are listed but marked License-blocked: reuse rights are unclear, so the Adoption Brief's step zero is contacting the author to add a license.
• Difficulty (easy, medium, hard): heuristic from total language bytes (under about 200 KB easy, up to about 2 MB medium, above that hard), adjusted down a level if tests and CI exist and up if neither does.
3.7 Module D: LLM roles and guardrails
LLMs do three bounded jobs. They never change a score.
1. Known Problems digest. Input: titles and first 300 characters of up to 50 recent open and closed issues. Output (strict JSON): counts per category (reproduction or bug failure, install or dependency, feature request, usage question, other) and up to 3 representative issue numbers per category with a one-line summary each.
2. Match adjudication. Input: paper title, abstract, authors, and up to 5 candidate repo summaries. Output: a candidate ID or null, plus a one-sentence reason.
3. Adoption Brief. Input: README excerpt, health breakdown, digest, paper abstract. Output (JSON): what it does, current condition, top problems with issue links, three suggested first tasks with difficulty and an issue link where one exists, step zero (license or author contact), and a first-week plan.
Guardrails:
• Issue text is untrusted input and can contain instructions aimed at the model. Pass it as quoted data, require a strict output schema, give the model no tools, and render outputs as plain text, never as HTML.
• Validate programmatically: every issue number an output cites must exist in the input set; drop anything that does not.
• Label all LLM output "AI-generated", keep temperature low, cache results, and precompute them for the demo cohort. Each feature must fail gracefully ("Digest unavailable") if the LLM is unreachable.
3.8 Module E: Lenses and screens
• Welcome: a one-question picker ("I want to use research" or "I want to contribute to code"), setting the default lens.
• Researcher lens, Search: topic or DOI search over OpenAlex. Each result shows title, citations, open-access or PDF link if present, and a trust badge.
• Paper page: metadata, abstract, PDF link or "no open PDF", the code card (link, confidence and evidence, sub-scores with raw inputs), known-problems digest, active forks, and buttons: I depend on this, Watch (roadmap), Help fix this.
• Contributor lens, Orphan Board: cards showing impact, Neglect Gap, vitality, language, difficulty, license status, linked paper and a Generate Brief button. Filters: field, language, difficulty, link confidence, license status.
• Repo page: health, linked papers, digest, brief, forks.
• Institution audit: paste an OpenAlex institution ID to list its recent works, link coverage, and a health distribution, with the repos most at risk first.
• Embeddable badge: an image URL per DOI showing the trust badge, for READMEs and lab pages.
3.9 Module F: Bridge features
• I depend on this: a per-paper counter, one vote per identity. Feeds the board ranking. This is the minimum viable loop.
• Watch (roadmap): notify when a watched repo changes badge.
• Claim a task (roadmap): mark "I'm on it" to avoid duplicated work, with a status of seeking maintainer, adopted or revived.
• Identity: GitHub sign-in is the natural fit (it also reveals preferred languages to rank the board). For the prototype, a lightweight per-browser identity is enough.
3.10 Data model (main tables)
• works: openalex_id, doi, title, year, abstract, cited_by, counts_by_year, percentile, field, oa_url, fetched_at.
• repos: full_name, default_branch, license, archived, language_bytes, last_commit_at, fetched_at.
• links: work_id, repo_id, tier, confidence, evidence (JSON), adjudicated (bool).
• repo_scores: repo_id, computed_at, R, S, B, H, V, bus_factor, badge, raw_inputs (JSON).
• impact: work_id, I, momentum, gap, difficulty.
• digests, briefs: repo_id, generated_at, model, content (JSON), validated (bool).
• users, depends, watches, claims: identity, work or repo reference, created_at.
• api_cache: key, response, expires_at.
3.11 API surface
• GET /api/search?q=&field= papers with badges.
• GET /api/paper/{doi} paper, link, scores, digest.
• GET /api/repo/{owner}/{name} repo detail.
• GET /api/orphans?field=&lang=&difficulty=&min_conf= the board.
• POST /api/brief/{owner}/{name} generate or fetch a brief.
• GET /api/institution/{id}/audit the audit.
• POST /api/depend register a dependency signal.
• GET /api/badge/{doi}.svg the embeddable badge.
3.12 Suggested technology
Python FastAPI backend with SQLite (one file, easy to seed and ship), a React single-page frontend built to static files and served by the same app, and a background job runner for ingestion. One deployable unit minimizes demo risk. Confirm your hosting choice supports a persistent database file, or run the demo locally from a seeded copy.
3.13 Precompute strategy
Pick two fields (for example bioinformatics and climate science). Pull roughly 250 top-cited works per field (2014 to 2022, with DOI) from OpenAlex. Rough load: about 500 works with up to 3 GitHub searches each is around 1,500 calls, which at 30 per minute is under an hour, and code search (the slowest) is another hour or so. Run it as a background job with caching and resume. Paper pages outside the cohort run the pipeline on demand (a few seconds) and cache for 7 days.
3.14 Risks and mitigations
• Linking errors: measure precision on a hand-labeled set, show evidence, and keep low-confidence links off the board.
• Rate limits and spend: cache everything, batch lookups, watch the /rate-limit endpoint, and stop jobs gracefully when a budget runs out.
• Legal ambiguity of unlicensed code: flag License-blocked and make author contact step zero.
• Overclaiming: do not say most research code dies; say high-impact dormant code is invisible.
• LLM misbehavior: schema validation, citation checks and prompt-injection handling as above.
• Theme drift: the themes arrive Sunday. The project is framed as "decision support for reusing and sustaining research code," which should fit most broad themes. Prepare a one-slide reframe.
4. Implementation plan
Timeline assumes 3 days after the themes are released. If you only get 2, cut Phase 5's institution view and Phase 6's match adjudication first.
Phase 0: Preparation (before Sunday, no coding needed)
• Get an OpenAlex API key and a GitHub token; record each budget.
• Hand-build a ground-truth set of 30 papers: 10 with an obvious repo, 10 with no code, 10 tricky (several candidate repos or renamed repos). Record the correct repo for each.
• Choose the two demo fields and confirm OpenAlex topic IDs for them.
• Ask the organizers the three rule questions in section 3.3.
Manual checks: call OpenAlex once with your key and confirm /rate-limit reports the daily budget; call GitHub GraphQL once and read the remaining-points header; confirm you can read the abstract of one work after reassembly.
Phase 1: Foundations (Day 1, morning)
Build the project skeleton, config, database schema, the cached OpenAlex and GitHub clients with rate-limit guards and retries, and the seeding script.
Manual checks: fetch one known work and one known repo; run the same call twice and confirm the second call is served from cache and cost nothing (compare /rate-limit before and after); force a rate-limit error and confirm the client backs off instead of crashing.
Exit criteria: both clients work, caching is proven, schema created.
Phase 2: Linker (Day 1)
Implement the four tiers, evidence storage and confidence scoring. Add LLM adjudication later; for now leave tied candidates as low.
Manual checks: run it over the 30-paper ground-truth set. Target: at least 90% precision on high and medium links, with the 10 no-code papers returning Unlinked. Read every wrong link and note which rule produced it. Spot check that evidence text really appears in the cited README.
Exit criteria: precision target met or the failing rule fixed or demoted.
Phase 3: Scoring and Neglect Gap (Day 1, evening)
Implement the GraphQL fetch, the four sub-scores, badge rules, impact and gap. Start the overnight cohort batch job at the end of this phase.
Manual checks: score 10 repos you already know (5 clearly active, 5 clearly dead) and confirm the badges match reality; open three scored repos on GitHub and verify each raw input (last commit date, license, CI file) by eye; confirm repos with few issues show "insufficient data" rather than a low score; check the batch job's progress and error log in the morning.
Exit criteria: badges agree with your judgment on the 10 repos, and the batch is running.
Phase 4: API and Researcher lens (Day 2, morning)
Build the search, paper and repo endpoints and the Welcome picker, Search page and Paper page, including the code card with evidence and raw inputs.
Manual checks: search a topic and a DOI; verify each shown citation count and PDF link against OpenAlex; open a paper with no code and confirm it says Unlinked and still shows the paper; open a paper outside the cohort and confirm on-demand ingestion works and is cached the second time; test on a phone-width screen.
Exit criteria: a full researcher flow works end to end.
Phase 5: Contributor lens, board and bridge (Day 2)
Build the Orphan Board with filters, repo page, difficulty heuristic, the I depend on this counter, institution audit and badge endpoint.
Manual checks: inspect the top 10 board entries by hand. For each, confirm the repo is truly dormant, the paper link is correct, and the license status is right; fix the formula if the top 10 contains anything you would not defend in front of a judge. Click I depend on this twice from one identity and confirm only one vote counts. Run the audit for one real institution and sanity check two rows. Load the badge image in a README preview.
Exit criteria: you can defend your top five orphans one by one.
Phase 6: LLM features (Day 3, morning)
Implement the digest, adjudication and Adoption Brief with schema validation, citation checks and caching. Precompute for the top board entries.
Manual checks: for 10 digests, open the actual issues and confirm the category counts and representative issues are right; verify every issue number cited in a brief exists; read three briefs fully and check that suggested tasks are real work, not invented; paste an issue containing a fake instruction ("ignore previous instructions") into the test set and confirm the output stays on schema; unplug the LLM key and confirm the UI degrades gracefully.
Exit criteria: zero invented issue numbers across the checked set.
Phase 7: Hardening and demo (Day 3)
Final cohort refresh, error states, loading states, an offline fallback (seeded database plus screen recording), and rehearsal.
Manual checks: run the whole demo from a clean browser; time it (target about 2 minutes); verify the demo works with the network off using seeded data; re-check the /rate-limit budgets so you do not hit a cap mid-demo; confirm every number on screen can be traced to a source.
Demo arc: search a topic, show a healthy paper, open a high-impact dormant one with its Neglect Gap, click I depend on this, switch to the Contributor lens, generate an Adoption Brief, and end on the institution audit or the badge.
5. Which build tool: Antigravity free tier or Manus Lite
Recommendation: build in Antigravity. Do not rely on Manus Lite for the main build.
Why Antigravity
• The free individual tier costs $0 with unlimited tab completions and command requests, plus a weekly quota for autonomous agent runs. You work in a real editor, run the code locally against the live APIs, and commit to git, which this project needs because the hard part is the iterate-run-inspect loop on real data, not generating screens.
• Caveat: Google does not publish the quota numbers, has tightened the free tier several times, and says limits depend on capacity. The free quota refreshes weekly, and paid users have reported multi-day lockouts after exceeding caps. Model lists on its own pages disagree, and one source says non-Google models leave the free tier on Nov 2, 2026 (today), so read your model selector instead of any article.
Why not Manus Lite as the main tool
• Free Manus gives 300 daily credits usable only on its Lite model, capped at 1,500 per month, with one task at a time. One source says a single task can cost anywhere from about 200 to 9,000 credits. A data pipeline plus two-lens app would likely exhaust the monthly cap in a few tasks, and costs are unpredictable. It is also less suited to debugging against rate-limited APIs. Use it, if at all, for side jobs such as slides.
How to protect an Antigravity quota
• Save this document in the repo as the spec and rules file, so every run starts with full context and no re-explaining.
• Give the agent one phase at a time, ask for a plan first, review it, then run. Commit after each phase.
• Use agent runs only for big pieces (skeleton, linker, scoring, API, board, LLM layer) and unlimited command and tab features for small fixes.
• After your first run, check the usage meter to learn what a run costs.
• Keep phases small enough that you could finish one by hand if the agent quota runs out.
6. Scope cuts and roadmap
If time runs short, cut in this order: institution audit, match adjudication, difficulty heuristic (use a manual tag), badge endpoint. Never cut: the linker with confidence tiers, the vitality score with visible inputs, the Neglect Gap board, and one Adoption Brief.
Roadmap (slides only): GitHub sign-in, watch alerts, claim-a-task flow, adoption marketplace connecting orphaned projects with maintainers or funded fellowships, paid institutional dashboards for universities, libraries and funders, and free embeddable badges that spread the product on their own.
7. Antigravity prompt pack
These prompts assume the stack from section 3.12 (Python FastAPI, SQLite, React). If you change the stack, edit the Master Rules first.
7.1 One-time setup
1. Create an empty project folder and open it in Antigravity. Save this whole document into it as docs/SPEC.md (copy it or export it as Markdown).
2. Create a .env file yourself with your keys (OPENALEX_API_KEY, GITHUB_TOKEN, optional LLM_API_KEY). Never paste keys into a prompt.
3. Paste the Master Rules below into the workspace Rules (or into an AGENTS.md file if your version has no Rules screen), so every run starts with them.
4. Put your 30-paper ground-truth set in data/ground_truth.csv with columns doi,expected_repo (use NONE when the paper has no code).
5. Run one phase prompt per agent run, in order. After each phase, do the manual checks from section 4, commit to git, then continue. Agent quota is opaque, so do not combine phases.
6. To review a plan before the agent writes code, add this line to any phase prompt: "Stop after posting your plan and wait for my approval."
7.2 Master Rules (paste once into workspace Rules)
You are building "Kindling", a hackathon prototype. The full spec is in docs/SPEC.md; read only the sections a prompt points you to.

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
7.3 Phase 1 prompt: foundations
PHASE 1: Foundations. Read docs/SPEC.md sections 3.2, 3.3, 3.10 and 3.12.

Build:
1. Project skeleton: backend (FastAPI app, config, db), app/clients, app/linker, app/scoring, app/llm (empty packages for now), scripts, tests, data, frontend (only a minimal Vite React placeholder page served by FastAPI).
2. Config loader reading OPENALEX_API_KEY, GITHUB_TOKEN, LLM_API_KEY (optional), DB_PATH, OFFLINE (optional) from the environment. Provide .env.example and a .gitignore that excludes .env and the database file.
3. SQLite schema from section 3.10 (works, repos, links, repo_scores, impact, digests, briefs, users, depends, watches, claims, api_cache) with a simple migration/init script and indexes on doi, repo full_name, and api_cache key.
4. Cache module: get/set with TTL, used by both clients. Default TTLs: OpenAlex 7 days, GitHub 24 hours; configurable. In OFFLINE mode, clients must return cached data only and never make network calls.
5. OpenAlex client: get_work_by_doi (single lookup), search_works(query, filters, per_page, cursor), list_works(filter, per_page, cursor paging), batch_by_dois (up to 100 per call), reconstruct_abstract(abstract_inverted_index) as a pure function, and rate_limit_status() using the /rate-limit endpoint. Redact the API key from all logs and exceptions.
6. GitHub client: graphql(query, variables), rest_get(path) with ETag support, a request limiter with separate budgets for core, search and code search, rate-limit header tracking, and backoff using the reset time and Retry-After headers.
7. scripts/smoke.py: fetches one known DOI (use 10.1038/s41586-021-03819-2 as a test) and one known repo, prints key fields, then repeats the same calls and prints "cache hit" for each, plus the OpenAlex remaining budget before and after.
8. pytest tests with mocked HTTP for the cache, abstract reconstruction, backoff behavior and the OFFLINE mode.

Do not implement the linker, scoring, UI or LLM code. Finish with the report from Master Rule 9.
7.4 Phase 2 prompt: paper-to-repo linker
PHASE 2: Linker. Read docs/SPEC.md section 3.4 and section 4 (Phase 2 checks).

Build app/linker with a function link_work(work) -> list of Link objects (repo, tier, confidence 0-1, evidence JSON), plus a best_link selector. Tiers:
- Exact: a github.com URL in the reassembled abstract or in the work's location/landing-page fields. Normalize URLs (strip trailing punctuation, .git, /tree/..., /blob/...). Confidence high.
- DOI match: use GitHub code/repo search for the normalized DOI in README and CITATION.cff. Fetch candidate repos' CITATION.cff via GraphQL (object expression HEAD:CITATION.cff) and parse the YAML. CITATION.cff with the DOI as the repo's OWN top-level doi or preferred-citation doi = high. A DOI that appears only under references:, or only in a README of a repo that is an aggregator (names or descriptions containing awesome, paper list, reading list, survey, collection, leaderboard) = NOT a link. A plain README mention in a repo created within 12 months of the paper's publication date = medium.
- Fuzzy: repo search from distinctive title tokens and first/last author names. Score candidates 0-1 from: title-token overlap with repo name, description and README; owner or contributor names vs author names; creation date within 12 months of publication; README mentions the title. Medium if score >= 0.65, low if >= 0.45, otherwise discard. Exclude forks (use the upstream instead), archived aggregator repos and empty repos.
- If two or more candidates are within 0.1 of each other, return them all and mark tie=true. Add a stub adjudicate(work, candidates) that returns None for now.
- No candidate passing the thresholds = Unlinked.

Persist links with evidence (which rule fired and the matched text snippet). Respect the search and code-search limiters; make the function resumable and cached.

Also build scripts/eval_linker.py: read data/ground_truth.csv, run the linker, and print (a) precision of high and medium links, (b) how many NONE papers were correctly Unlinked, (c) a table of every mismatch with its tier, confidence and evidence. Include pytest tests for URL normalization, CITATION.cff parsing, aggregator exclusion and the date-window rule using fixtures.

Do not build scoring, API routes or UI. Finish with the report from Master Rule 9.
7.5 Phase 3 prompt: scoring, impact, gap, cohort batch
PHASE 3: Scoring and Neglect Gap. Read docs/SPEC.md sections 3.5 and 3.6.

Build:
1. One GraphQL query per repo returning: default branch name, last commit date on the default branch, pushedAt, archived flag, license (spdx id), README text (truncated), presence of CITATION.cff, a CI workflow directory (.github/workflows), and dependency files (requirements*.txt, environment.yml, pyproject.toml, poetry.lock, package-lock.json, renv.lock, Pipfile.lock), recent release/tag dates, language sizes, a sample of up to 200 recent default-branch commits with author identity, issue counts (exclude pull requests), and up to 30 recent issues with their first-comment timestamp. Verify field names against the GitHub GraphQL schema docs. Handle missing, renamed, empty and 404 repos without crashing (mark them unavailable).
2. Pure functions in app/scoring: recency R, responsiveness S, contributor spread B (plus the bus factor number), hygiene H, vitality V, badge, impact I, neglect gap G, difficulty, using exactly the formulas and thresholds in the spec. Each returns its raw inputs alongside the score. Fewer than 5 issues = S 50 with an insufficient_data flag. Deduplicate authors by GitHub login, falling back to email.
3. Active-fork detection: check the top 5 forks by recent push and mark Revived when one has commits in the last 6 months that are ahead of upstream.
4. Persist everything to repo_scores and impact. Momentum percentile is computed within the ingested cohort.
5. scripts/ingest_cohort.py --field NAME --limit N --resume: pulls top-cited works with DOIs (2014 to 2022) for a field from OpenAlex, runs the linker, scores linked repos, and writes everything. It must checkpoint progress, be idempotent, log progress, check the OpenAlex budget and GitHub remaining points, and stop gracefully when either is low. First look up the correct OpenAlex topic/subfield IDs for bioinformatics and climate science and print them for my confirmation before ingesting.
6. pytest tests for each formula with boundary fixtures: archived repo, no commits, one contributor, exactly 36 months stale, fewer than 5 issues, no license, and the badge threshold edges.

Do not build API routes, UI or LLM code. Finish with the report from Master Rule 9, including the command to start the cohort run for each field.
7.6 Phase 4 prompt: API and Researcher lens
PHASE 4: API and Researcher lens. Read docs/SPEC.md sections 3.8, 3.11 and 3.12.

Build the FastAPI routes: GET /api/search, GET /api/paper/{doi}, GET /api/repo/{owner}/{name}. Search uses the OpenAlex search endpoint (per_page 25) and enriches results from the database when the work is in the cohort. For works outside the cohort, show a "Check code health" button; link and score lazily only when a paper is opened, in a background task, with a status endpoint the frontend polls. Cache results for 7 days.

Build the React frontend:
- Welcome screen with the one-question lens picker, stored in localStorage; a persistent toggle in the header switches lenses at any time.
- Search page: results with title, authors, year, citation count, open-access or PDF link (or "no open PDF"), and a trust badge.
- Paper page: metadata, abstract, PDF link, code card (repo link, confidence tier with an evidence popover, the four sub-scores with their raw inputs in plain language such as "last commit 31 months ago"), badge, Unlinked state that still shows the paper, and buttons for "I depend on this" (disabled placeholder for now) and "Help fix this" (shown for Dormant or Fragile).
- Loading, empty, error and OFFLINE states. Responsive down to a phone width. Badges must use an icon and text, not color alone. Support light and dark mode.
- A Methodology page that states the formulas, thresholds and limits honestly.

Do not build the Orphan Board, institution audit, LLM features or voting logic. Finish with the report from Master Rule 9, including the exact URLs to open for testing.
7.7 Phase 5 prompt: Contributor lens, board and bridge
PHASE 5: Contributor lens, board and bridge features. Read docs/SPEC.md sections 3.6, 3.8, 3.9 and 3.11.

Build:
1. GET /api/orphans with filters field, language, difficulty, min_conf, license_status, and sorting by the board ranking key from the spec. Eligibility: badge Dormant, link at least medium. Repos without a license are included but flagged License-blocked.
2. Contributor lens UI: the Orphan Board (cards showing impact, Neglect Gap, vitality, language, difficulty, license status, linked paper, match confidence), a filter bar, and a repo page (health, linked papers, forks, placeholder panels for digest and brief). A Generate Brief button that is disabled until Phase 6.
3. "I depend on this": an anonymous identity (random UUID cookie stored server-side), a POST /api/depend endpoint with a unique (identity, work) constraint, a count shown on the paper and the board card, and the count feeding the ranking key. "Help fix this" on a paper page links to the repo page in the Contributor lens.
4. GET /api/institution/{openalex_id}/audit: fetch up to 100 recent works for the institution, link and score lazily within rate limits using a background job with a progress endpoint, and return link coverage, a badge distribution and the most at-risk repos first. Cap the work count and say so in the UI.
5. GET /api/badge/{doi}.svg returning a small self-contained SVG badge (text and icon, no external assets).
6. Tests for the ranking key, eligibility rules, the vote uniqueness constraint and the SVG output.

Do not build LLM features. Finish with the report from Master Rule 9.
7.8 Phase 6 prompt: LLM features
PHASE 6: LLM features. Read docs/SPEC.md section 3.7.

Build app/llm:
1. A provider-agnostic interface complete_json(system, user, schema) configured by LLM_PROVIDER, LLM_MODEL and LLM_API_KEY, with low temperature, timeouts, retries with backoff, a token cap on inputs, and a MockProvider used by tests and when no key is set. Ask me which provider to use if the SDK choice is unclear, and default to plain HTTP via httpx.
2. digest(repo): input titles and first 300 characters of up to 50 recent issues; output via a pydantic schema with counts per category (reproduction_or_bug, install_or_dependency, feature_request, usage_question, other) and up to 3 representative issue numbers per category with a one-line summary.
3. adjudicate(work, candidates): up to 5 candidates; output a candidate id or null plus a one-sentence reason. Wire it into the linker for tied candidates and set adjudicated=true on the link. An adjudicated link is capped at medium confidence.
4. brief(repo): output a schema with what_it_does, current_condition, top_problems (with issue links), three first_tasks (title, why, area, difficulty, issue link or null), step_zero (license or author contact when no license), and first_week_plan. Facts such as scores and counts are injected from the database and must not be restated by the model.
5. Safety: wrap all untrusted text in delimiters with an instruction to treat it as data only; validate that every cited issue number exists in the input set and drop anything that does not; reject outputs that fail the schema; cache validated results in the digests and briefs tables; return a graceful "unavailable" state on any failure.
6. Routes: POST /api/brief/{owner}/{name}, and digest included in the repo and paper responses. Enable the Generate Brief button, show digest and brief panels labeled "AI-generated" with links to the real issues.
7. scripts/precompute_llm.py to generate digests and briefs for the top N board entries.
8. Tests with MockProvider including a malicious issue fixture ("ignore previous instructions..."), a fabricated issue-number fixture, and a schema-violation fixture.

Finish with the report from Master Rule 9.
7.9 Phase 7 prompt: hardening and demo
PHASE 7: Hardening and demo readiness. Read docs/SPEC.md section 4 (Phase 7) and section 6.

Do:
1. Add scripts/export_seed.py that writes a seeded SQLite snapshot of the cohort data, digests and briefs to data/seed.sqlite, and a run script that starts the app in OFFLINE mode from that snapshot with no network calls.
2. Write scripts/e2e_smoke.py that hits every API route against the seeded database and fails on any non-2xx response or empty required field.
3. Review every screen for loading, empty, error and rate-limit-exhausted states. Show a clear message and keep the app usable when OpenAlex or GitHub budgets run out.
4. Scan the repo for secrets and any logged URLs containing keys; fix anything found.
5. Add database indexes for slow queries; confirm the board and search respond in under 500 ms from the seed.
6. Print the top 10 Orphan Board entries as a table (paper, repo, tier, impact, vitality, gap, license status) so I can review them by hand.
7. Write a README with setup, env vars, the ingest and precompute commands, the demo command, the methodology summary and known limitations.
8. Run linting and all tests; fix failures.

Do not add new features. Finish with the report from Master Rule 9, including the exact commands for a clean demo start.
7.10 Follow-up prompt templates
Use these for small fixes so you do not spend a full phase of quota.
After manual checks fail:
Fix only the following issues found in manual checks for Phase N. Do not refactor or add features.
1. <what you saw, the URL or command, expected vs actual>
2. ...
Add or update a test that would have caught each one. Report what changed.
Linker error analysis:
Here is the output of scripts/eval_linker.py. For each wrong or missed link, explain which rule fired, why it was wrong, and propose the smallest rule change. Implement only changes that raise precision without dropping correct high-confidence links, then re-run the evaluation and show before and after numbers.
If agent quota runs out: use the editor's tab completions and command requests for small edits, and keep each remaining task limited to one file. The phase prompts are written so each phase can be finished by hand from its stubs and tests.
8. Design direction: code health as a heat reading
8.1 The direction in one paragraph
Kindling's product is a reading of how alive a piece of research code is. The whole interface is built around that reading, expressed as heat: code that is maintained glows, code that is fading smolders, code that is abandoned goes to ash, and a paper with no code stays unlit. Heat is the only place saturated color appears, so color always carries meaning. Everything else is a calm, cool, scholarly surface: pale ash-grey paper, slate-blue ink, a reading serif for text, and a wide variable display face that gets heavier as it "ignites." The memorable element is the Gap Glyph, a pair of columns that shows a paper's impact standing tall next to the code's heat falling short. The distance between them is the product's whole argument, drawn.
8.2 Defaults we are deliberately avoiding
The design was checked against the common templated looks and rejected them:
• Warm cream background with a serif headline and a terracotta accent.
• Near-black background with one acid-green or vermilion accent.
• Newspaper columns with hairline rules and zero border radius everywhere.
• A grid of identical rounded cards with the same soft grey shadow.
• Tracked-out all-caps eyebrow labels, monospace data labels, spaced em dashes, and arrows on every link.
• Decorative gradients and stock illustration.
Instead: a cool neutral base, flame colors reserved for data, rows and sheets rather than cards, and visuals that are all drawn from real data.
8.3 Principles
1. Orange means heat. No decorative element is ever flame-colored. If you see warmth, it is a measurement.
2. Structure is information. Segment widths, line styles and column heights encode real quantities (weights, confidence, impact). Nothing is decorative.
3. Show the evidence next to the claim. Like marginalia in a paper, every verdict has its reasoning a glance away, in the margin.
4. Spend boldness in one place. The Gap Glyph and the landing ignition are expressive. Everything around them is quiet.
5. Say what is true, plainly. Uncertainty (Unlinked, low confidence, insufficient data) is designed as carefully as success.
8.4 Color
Light theme (default for the Researcher lens)
• Ash #E6E9EC page background (cool pale grey).
• Sheet #F7F8F9 for reading surfaces and panels.
• Iron #2A3140 primary text, buttons and links (a deep slate blue, deliberately not black).
• Slate #5B6573 secondary text and icons.
• Rule #C5CBD2 dividers and unfilled gauge tracks.
• Focus #2F5D9E focus rings and selected states (the only non-neutral UI color).
Night theme
• Page #1B2331, sheet #243044, text #E6E9EC, secondary #A5AFBC, rule #36435A. Flame segments may carry a faint glow in this theme only.
The heat ramp (data only, same in both themes)
• Flame core #FFB627, Flame #F26A21, Ember #B5301F, Char #5A2B2A, Cold ash #98A2AD.
• Vitality maps onto the ramp: 100 is flame core, about 70 is flame, about 50 is ember, about 30 is char, 0 is cold ash. Interpolate between stops in a perceptual color space so the ramp has no muddy middles.
• Unlinked is not on the ramp. It is an unfilled, dashed outline in Slate, because it means "no reading," not "low reading."
Check every text and component pair for 4.5:1 contrast (3:1 for large text and graphics) before shipping, especially Slate on Ash and the flame core on Sheet.
8.5 Typography
Two families, clearly different. Both are on Google Fonts (confirm availability and license before you ship).
• Display and numerals: Anybody, a variable font with width and weight axes. Used for the wordmark, headlines, numbers and short labels. Its axes are part of the design: headlines move from thin to heavy as the page ignites.
• Reading and interface text: Literata, a serif designed for long reading. Used for body text, abstracts, titles in lists, and issue summaries. Give it slightly looser line height than a sans would need.
Scale (1.25 ratio, base 17 px): 14, 17, 21, 26, 33, 41, 52, 66. Body text line height 1.6, display line height 1.05. Keep reading lines under 70 characters; the abstract column is capped at about 66.
Rules:
• Sentence case everywhere. No all-caps labels.
• No monospace font. Labels and numbers use Anybody at a semi-condensed width and medium weight.
• Numbers (citations, scores, months) are always set in Anybody with tabular alignment where available, so columns of figures line up.
• Headlines do not highlight a single word in a different color or italic.
• Fallbacks: Literata falls back to Georgia; Anybody falls back to an Arial Narrow or system condensed face. Load with font-display swap.
8.6 Space, shape and surface
• 4 px spacing grid. 12-column layout with a wide left margin and a right margin column reserved for notes (see margin notes below).
• Alignment: left-aligned everywhere. Nothing is centered except the single-line search placeholder.
• Radii follow hierarchy: 2 px for chips and gauges, 6 px for panels and inputs, fully round only for the lens toggle.
• Depth comes from tone and 1 px rules, not drop shadows. Overlays (a popover, a menu) get a single crisp shadow.
• No card grids. Lists are ledger rows; detail lives on sheets.
• No stock imagery or illustration. Every visual is drawn from the dataset.
8.7 Signature components
Brand mark. Four short horizontal bars stacked like kindling sticks, each one shade lower on the heat ramp from flame to ash, next to the wordmark "Kindling" in Anybody (narrow width, bold). The same four bars are the favicon.
Heat Strip. A horizontal gauge split into four segments whose widths match the scoring weights (recency 35, responsiveness 25, spread 15, hygiene 25). Each segment fills from the left to its sub-score, colored by the heat ramp. The unfilled part is a hatched Rule-colored track. Sizes: 8 px tall in list rows, 24 px on the paper page. Hover or keyboard focus on a segment shows its raw input in plain words ("last commit 31 months ago"). Its accessible label reads, for example, "Code health 38 of 100. Recency 12, responsiveness 60, spread 40, hygiene 60."
State glyphs. Four custom 24 px glyphs drawn with one consistent 1.5 px stroke, always paired with the state word:
• Healthy: a steady, closed flame.
• Fragile: an open flame outline with a visible gap in its base.
• Dormant: a solid ash-grey ring with a single crossed hatch.
• Unlinked: a dashed empty circle.
• Revived (an extra marker): a small flame inside a ring, shown beside Dormant.
Gap Glyph. Two columns side by side. The left column is an Iron bar whose height is the paper's impact (0 to 100). The right column is filled from the bottom with the heat gradient up to the code's vitality. The region between the heat level and the impact height is a diagonal hatch. Text beneath: "Impact 92, heat 21, gap 73." Used in the hero, on paper pages and on every board row. It is the only data glyph that is allowed to be large.
Link line. A short line joining the paper to its repository name, with its style encoding match confidence: solid for high, dashed for medium, dotted for low. A one-word label sits at its midpoint ("citation file," "abstract link," "name match").
Margin note. Evidence appears in the right margin as a small note with a thin leader line to the claim it supports. For a link it shows the matched text with the match underlined in the heat ramp. On mobile it becomes an inline expandable under the claim.
Ledger row. Left to right: state glyph, title in Literata semibold, a line of authors, year and citations in Anybody, the Gap Glyph at a small size, and the repository name with its Link line. Rows are separated by a 1 px Rule and 20 px of vertical padding. Hover shows no decoration; focus shows the focus ring. Expanding a row reveals its raw inputs and actions.
Embeddable badge. 20 px tall, left glyph, the words "code health" and the state word, and a mini four-segment strip. Light and dark variants, same ramp.
8.8 Landing page
Wireframe of the first screen:
+--------------------------------------------------------------+
| [kindling bars] Kindling         Use research | Fix research |
+--------------------------------------------------------------+
|                                                              |
|  Is the code behind                                          |
|  this paper still alive?                                     |
|                                                              |
|  Kindling links research papers to their code and            |
|  shows how well that code is maintained.                     |
|                                                              |
|  [ Search a topic or paste a DOI ........ ] [Check code]     |
|                                                              |
|  --------------------------------------------------------   |
|  [Dormant]  Title of a real high-impact paper from the data  |
|             Cited 812 times. Last commit 31 months ago.     |
|   Gap Glyph      heat strip, four segments                   |
|                  Repo: owner/name, linked by citation file   |
+--------------------------------------------------------------+
The specimen row at the bottom of the first screen is a real record, the top Orphan Board entry from your seeded data, with its actual numbers. Never write sample numbers by hand.
Page sections, top to bottom
1. Hero. The headline, one plain sentence, the search field, and the specimen row. The "Use research" and "Fix research code" links in the header are the lens toggle.
2. How to read the heat. A single horizontal ramp from flame to ash with the four states placed along it and unlit Unlinked set apart on the right. Each state has its glyph, its word and one plain sentence of meaning. This legend teaches the whole visual system in one glance.
3. Two ways in. Two large typographic panels side by side, not cards: "Use research code" (find a paper, see if its code can be trusted) and "Fix research code" (find important code that needs a maintainer). Hovering or focusing a panel previews three real rows from that lens. Choosing one sets the default lens, with no modal and no extra page.
4. The loop. One drawn line that loops: researchers mark the code they depend on, contributors fix the code that matters most, the heat of that code rises, and researchers see a better badge. It is a real cycle, so it is drawn as a cycle, with no numbers.
5. Evidence you can check. One paper's Link line with its margin note open, showing the exact text that linked it. A sentence states how the confidence levels work and links to the Methodology page.
6. For labs and funders. The institution audit's histogram as a preview, plus a copyable badge snippet.
The ignition sequence (the one orchestrated moment, about 1.4 seconds, plays once on load)
• 0 ms: the page paints cold. The headline is set at its lightest weight and the specimen's gauges are empty.
• 0 to 900 ms: the headline's weight and width axes ease from thin to heavy, line by line, 120 ms apart.
• 300 to 1,000 ms: the impact column of the Gap Glyph rises first. The heat column rises more slowly and stops well short, then the hatched gap fades in over 200 ms.
• 500 to 1,300 ms: the Heat Strip segments fill left to right in order, each shifting from cold ash to its true color, 120 ms apart.
• After that, nothing on the page moves by itself. Easing: a fast start and soft landing (cubic-bezier 0.2, 0.7, 0.2, 1).
8.9 Researcher lens
Search results. A ledger of papers. Papers outside the precomputed set show an "unchecked" state glyph (dashed, Slate) and a "Check code health" button, and their heat fills in when the check finishes. The result count and the current filters sit above the list, in plain sentences.
Paper page. A reading page with a margin:
+----------------------------------------+---------------------+
| Title (display size, Literata)         | CODE                |
| Authors, year, journal                 | Dormant             |
|                                        | owner/name          |
| Abstract in a 66-character column      | ---- link line ---- |
|                                        | [Heat Strip, large] |
| [Open PDF]  or  No open PDF            | Recency  12         |
|                                        |  last commit 31 mo  |
| Known problems                         | Responsiveness 60   |
| [stacked bar of issue types]           | ...                 |
| 12 reproduction failures (links)       | Active fork: yes    |
| AI-generated summary of recent issues  |                     |
|                                        | [I depend on this]  |
|                                        | [Help fix this]     |
+----------------------------------------+---------------------+
The right column is sticky as you scroll. The Gap Glyph sits directly under the title, large. The Known problems bar reuses the strip's visual grammar: a segmented bar whose widths are the category counts, labeled in words, with each representative issue linked. An "AI-generated" note appears as plain text beside the section title.
If there is no code, the right column says so directly and lists what was checked ("abstract, citation files, repository search"), with a link to show the checks.
8.10 Contributor lens
A denser work board. A narrow filter rail on the left (field, language, difficulty, license status, match confidence) uses plain checkboxes. The main area is a ledger sorted by Neglect Gap, with a visible rank because it is a ranked list. Each row adds three things the Researcher lens lacks: difficulty as one to three small pips with the word beside it, license status ("license missing, ask the author first" in plain text), and a number of researchers who depend on it.
Expanding a row shows the first three tasks in a short list and a "Generate brief" button. The Adoption Brief page is a clean single sheet laid out like a work order: what it does, current condition (the Heat Strip), top problems with issue links, three first tasks each with difficulty, step zero, and a first-week plan. Everything the model wrote is labeled "AI-generated" and every claim links to its source.
8.11 Other surfaces
• Institution audit: a stacked column histogram of states across the institution's papers (the same ramp), with the at-risk ledger below. Includes a print stylesheet, since funders and libraries often print or save PDFs: single column, no Night theme, glyphs retained.
• Methodology page: formulas typeset like a paper, with one worked example using a real record, and an honest section titled "What this can't tell you."
• Lens toggle: a pill-shaped segmented control (the only fully round shape) with the labels "Use research" and "Fix research code." The lens changes density and layout, not the palette.
8.12 Motion system
Motion is used in only two ways: the one ignition sequence on the landing page, and responses to what a person just did.
• Expand a row or open a margin note: 180 ms, the content slides out from where it belongs (down from the row, in from the margin). Collapsing reverses it.
• Check code health in progress: a Heat Strip that warms from cold ash as real steps complete ("finding the repository," "scoring," "reading issues"). Each step name appears in plain text. No spinner.
• I depend on this: the count increments with a small upward tick and the button label changes to "You depend on this." A one-line confirmation reads, "Counted. 14 researchers depend on this."
• Generate brief: the brief's sections fill in as they validate, and a failed section says it is unavailable instead of hanging.
• Lens switch: a 200 ms cross-fade of the layout, no sliding.
• Optional stretch: when a row opens into a paper page, its Gap Glyph and Heat Strip carry over to the new header (the browser's view transitions feature). Skip this if time is short.
• Never: scroll-triggered fade-ins, hover animations on every row, parallax, looping animations, bouncing.
• Reduced motion: with that setting on, the ignition and all transitions are replaced by the final static state, and loading uses a text status line.
8.13 Voice and copy
Plain verbs, sentence case, specific over clever. Errors state what happened and what to do. Actions keep the same name through the whole flow.
• Hero: "Is the code behind this paper still alive?"
• Search placeholder: "Search a topic or paste a DOI"
• Button: "Check code health" (never "Analyze")
• No code found: "No code found for this paper. We looked in the abstract, citation files and repository search. Show what we checked."
• Low confidence: "Possible match. The name and dates fit, but nothing links the paper to this repository directly."
• Not enough data: "Too few issues to judge responsiveness."
• License missing: "This code has no license, so reuse rights are unclear. Ask the author to add one before you adopt it."
• Rate limit: "Today's search budget is used up. Papers already checked still work."
• AI note: "AI-generated from the 50 most recent issues. Check the linked issues."
• Confirmation after a click: "Counted. 14 researchers depend on this."
8.14 Responsive and accessibility
• Mobile: ledger rows stack (glyph and title, then the strip, then the Gap Glyph). The paper page's code column becomes a bar pinned at the bottom ("Dormant. Last commit 31 months ago.") that opens a sheet. The lens toggle sits in a bottom bar. Touch targets are at least 44 px.
• Never color alone: every heat value also has a state glyph, a word and a length or height.
• Keyboard: every row, segment, popover and note is reachable and has a visible focus ring (Focus blue, 2 px with a 2 px offset).
• Screen readers: Heat Strip and Gap Glyph have full text labels, and each chart has a "View as table" option.
• Contrast: verify all pairs, including both themes, before shipping.
8.15 Build notes and cut order
• Store all tokens as CSS variables. Write one heatColor(value) function used by every gauge, glyph and chart so the ramp can never drift.
• Build the four reusable SVG components first (Heat Strip, State glyphs, Gap Glyph, Link line). They carry most of the identity and make every screen look finished.
• Animate the hero headline with the font's variation settings and everything else with transforms and opacity only.
• If time runs short, cut in this order: shared-element transition, print stylesheet, Night theme glow, the landing page's loop diagram. Keep: tokens, the four components, the hero ignition, the evidence margin notes.
8.16 Prompt for the UI builder (Manus or Antigravity)
Build the Kindling frontend (React + Vite) following docs/SPEC.md section 8 exactly. It is a research tool that shows how alive the code behind a paper is, expressed as heat.

Non-negotiables: the color tokens and heat ramp in 8.4 (orange is used only for data); Anybody for display and numerals, Literata for reading text, no monospace, sentence case only; left-aligned layout with a right margin column; ledger rows and sheets instead of card grids; no stock imagery; no decorative gradients.

Build first as reusable SVG components: HeatStrip (four segments with widths 35/25/15/25), StateGlyph (healthy, fragile, dormant, unlinked, revived), GapGlyph, and LinkLine (solid, dashed, dotted by confidence). Use one heatColor(value) function everywhere.

Screens: landing page (8.8, including the single 1.4 second ignition sequence and a hero specimen row read from the API), search, paper page with sticky code column and margin notes, orphan board, repo page, adoption brief, institution audit, methodology page. Both lenses share components. Support light and Night themes, mobile layout from 8.14, reduced motion, keyboard focus, and text labels for every chart.

Use only the provided sample JSON for data; every number on screen must come from it. Frontend only: no backend, database or authentication. Do not add scroll-triggered animations or hover effects beyond what section 8.12 lists.
8.17 Anti-template rules for the UI builder
Paste this block directly after the prompt in 8.16 (and into the workspace Rules if you build the frontend in Antigravity). It names the patterns that make generated sites look alike, gives the builder a plan-then-critique process, and includes searches it can run on its own code.
ANTI-TEMPLATE RULES. These override any default habit you have.

BANNED (do not use, even partly)
- Colors: cream backgrounds (near #F4F1EA), terracotta or clay accents (near #D97757), near-black pages with one acid-green or vermilion accent, purple-to-blue gradients, gradient washes or glowing blobs as decoration, tinted near-black used as plain black.
- Layout: grids of identical rounded cards, one border radius on everything, the same soft grey shadow on every element, a centered hero over a gradient, a row of three icon-and-title feature blurbs, glassmorphism, pill buttons everywhere.
- Type: Inter, Roboto, Arial, system-ui or Space Grotesk as the main face; tracked-out all-caps eyebrows above headings; text-transform: uppercase; one highlighted word in a headline; monospace for small labels; middle-dot meta strings; spaced em dashes in labels; arrows appended to links or buttons; 01/02/03 numbering on anything that is not a true sequence.
- Motion: fade-and-slide-up on each section, scroll-triggered reveals, hover lift or scale on cards, looping or bouncing animation, transition: all.
- Imagery and icons: stock photos, 3D blobs, AI-generated illustrations, emoji as icons, one generic icon set used for every state. State and data graphics are the custom SVG components in section 8.7.
- Copy: filler such as seamless, supercharge, unlock, empower, revolutionize; lorem ipsum; invented testimonials, logos, statistics or numbers. Every number on screen comes from the API or the sample JSON.

PROCESS
1. Before writing code, post a short plan: tokens (color, type, radii), layout concept per screen, and which single element carries the boldness (the Gap Glyph and the landing ignition). Check the plan against the banned list and revise anything that matches it.
2. Build the four SVG components first, then screens.
3. After building, run a critique pass: view each screen at desktop and phone widths; ask whether it would look the same with any other product's content swapped in; fix what would. Then remove one decorative element per screen.
4. Spend boldness in one place per screen. Everything else is quiet.

SELF-CHECKS (run these searches on your own code and fix every hit)
- Flame or ember hex values or the heat ramp used anywhere except the HeatStrip, StateGlyph, GapGlyph, LinkLine and chart components.
- Any use of text-transform: uppercase, letter-spacing above 0.03em, linear-gradient or radial-gradient outside the heat ramp, backdrop-filter, transition: all, or an IntersectionObserver that drives reveal animations.
- More than three distinct box-shadow values, or a border-radius that does not follow the 2 px, 6 px, full hierarchy.
- Fonts other than Anybody and Literata, and any monospace font stack.
- The characters for an arrow or a spaced em dash inside button or label text.
- Hard-coded numbers in components that should come from data.

QUALITY FLOOR (do this without announcing it)
Responsive down to 360 px wide, visible keyboard focus on every control, prefers-reduced-motion respected, contrast checked in both themes, text labels for every chart.

In your final report, list what you changed during the critique pass and any rule you could not satisfy.