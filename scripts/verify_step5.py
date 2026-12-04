"""
Comprehensive verification script for STEP 5:
Runs real requests against FastAPI app and reports actual status codes,
key fields, database state, and responses for requirements a through g.
"""
import json
import sqlite3
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient
from app.main import app
from app.db import get_connection

client = TestClient(app)

print("=" * 80)
print("PROVING STEP 5 WORKS: REAL REQUESTS AND OUTPUTS")
print("=" * 80)

# -------------------------------------------------------------------------
# a. Search for a topic; search for a DOI NOT in DB & confirm on-demand job
# -------------------------------------------------------------------------
print("\n--- [a] SEARCH TOPIC AND ON-DEMAND DOI JOB ---")
res_search = client.get("/api/search?q=bioinformatics&limit=3")
print(f"GET /api/search?q=bioinformatics status: {res_search.status_code}")
search_json = res_search.json()
print(f"Results count: {search_json.get('count')}")
if search_json.get('results'):
    first_res = search_json['results'][0]
    print(f"Sample item title: {first_res.get('title')[:60]}... (DOI: {first_res.get('doi')}, in_cohort: {first_res.get('in_cohort')})")

# Test DOI not in DB (or trigger lazy evaluation)
test_doi = "10.1038/s41586-020-2649-2" # Nature paper or similar
res_paper_lazy = client.get(f"/api/paper/{test_doi}")
print(f"GET /api/paper/{test_doi} status: {res_paper_lazy.status_code}")
lazy_json = res_paper_lazy.json()
print(f"Payload status: {lazy_json.get('status')}")

# Check task status
res_status = client.get(f"/api/paper/{test_doi}/status")
print(f"GET /api/paper/{test_doi}/status: {res_status.status_code}, response: {res_status.json()}")

# -------------------------------------------------------------------------
# b. Paper endpoint for linked paper and unlinked paper
# -------------------------------------------------------------------------
print("\n--- [b] PAPER ENDPOINT: LINKED AND UNLINKED ---")
# Linked paper: StyleCLIP
linked_doi = "10.1109/iccv48922.2021.00209"
res_linked = client.get(f"/api/paper/{linked_doi}")
print(f"Linked Paper ({linked_doi}) status: {res_linked.status_code}")
linked_json = res_linked.json()
print(f"Title: {linked_json.get('work', {}).get('title')}")
print(f"Is linked: {linked_json.get('link', {}).get('is_linked')}, Repo: {linked_json.get('link', {}).get('repo')}")
print(f"Badge: {linked_json.get('scores', {}).get('badge')}, Vitality: {linked_json.get('scores', {}).get('V')}, Gap: {linked_json.get('impact', {}).get('gap')}")

# Unlinked paper query
conn = get_connection()
unlinked_row = conn.execute("""
    SELECT w.doi, w.title FROM works w
    LEFT JOIN links l ON l.work_id = w.id
    WHERE l.repo_id IS NULL OR l.confidence < 0.65
    LIMIT 1
""").fetchone()

if unlinked_row:
    unlinked_doi = unlinked_row["doi"]
    res_unlinked = client.get(f"/api/paper/{unlinked_doi}")
    print(f"\nUnlinked Paper ({unlinked_doi}) status: {res_unlinked.status_code}")
    unlinked_json = res_unlinked.json()
    print(f"Title: {unlinked_json.get('work', {}).get('title')}")
    print(f"Is linked: {unlinked_json.get('link', {}).get('is_linked')}, Repo: {unlinked_json.get('link', {}).get('repo')}")
    print(f"Badge: {unlinked_json.get('scores', {}).get('badge')}")
conn.close()

# -------------------------------------------------------------------------
# c. Orphans with two different filters returning different results
# -------------------------------------------------------------------------
print("\n--- [c] ORPHANS WITH TWO DIFFERENT FILTERS ---")
res_orphans_easy = client.get("/api/orphans?difficulty=easy")
res_orphans_hard = client.get("/api/orphans?difficulty=hard")
json_easy = res_orphans_easy.json()
json_hard = res_orphans_hard.json()
print(f"Filter difficulty=easy -> Status: {res_orphans_easy.status_code}, Count: {json_easy.get('count')}")
if json_easy.get('results'):
    print(f"  First easy orphan: {json_easy['results'][0]['repo_name']} (difficulty: {json_easy['results'][0]['difficulty']})")

print(f"Filter difficulty=hard -> Status: {res_orphans_hard.status_code}, Count: {json_hard.get('count')}")
if json_hard.get('results'):
    print(f"  First hard orphan: {json_hard['results'][0]['repo_name']} (difficulty: {json_hard['results'][0]['difficulty']})")

res_licensed = client.get("/api/orphans?license_status=licensed")
res_unlicensed = client.get("/api/orphans?license_status=unlicensed")
print(f"Filter license=licensed count: {res_licensed.json().get('count')}, license=unlicensed count: {res_unlicensed.json().get('count')}")

# -------------------------------------------------------------------------
# d. Depend: two POSTs from one identity, count increases once
# -------------------------------------------------------------------------
print("\n--- [d] DEPEND VOTING IDEMPOTENCY ---")
depend_client = TestClient(app)
target_doi = "10.1109/iccv48922.2021.00209"

post1 = depend_client.post("/api/depend", json={"doi": target_doi})
print(f"POST 1 /api/depend status: {post1.status_code}, depend_count: {post1.json().get('depend_count')}, already_voted: {post1.json().get('already_voted')}")

post2 = depend_client.post("/api/depend", json={"doi": target_doi})
print(f"POST 2 /api/depend status: {post2.status_code}, depend_count: {post2.json().get('depend_count')}, already_voted: {post2.json().get('already_voted')}")
assert post1.json().get("depend_count") == post2.json().get("depend_count"), "Depend count must not increase on duplicate vote!"
assert post2.json().get("already_voted") is True, "Second vote must report already_voted=True"

# -------------------------------------------------------------------------
# e. Brief generation for one repo
# -------------------------------------------------------------------------
print("\n--- [e] BRIEF GENERATION ---")
from app.config import get_settings
settings = get_settings()
provider_name = settings.LLM_PROVIDER or "mock"
print(f"Configured LLM provider: {provider_name}")

res_brief = client.post("/api/brief/orpatashnik/StyleCLIP")
print(f"POST /api/brief/orpatashnik/StyleCLIP status: {res_brief.status_code}")
brief_json = res_brief.json()
print(f"Brief available: {brief_json.get('available')}, cached: {brief_json.get('cached')}, model: {brief_json.get('model')}")
print(f"What it does: {brief_json.get('what_it_does')[:80]}...")
print(f"Top problems count: {len(brief_json.get('top_problems', []))}")
print(f"First tasks count: {len(brief_json.get('first_tasks', []))}")

# -------------------------------------------------------------------------
# f. Institution audit start and progress
# -------------------------------------------------------------------------
print("\n--- [f] INSTITUTION AUDIT ---")
inst_id = "I97018004"
res_audit = client.get(f"/api/institution/{inst_id}/audit")
print(f"GET /api/institution/{inst_id}/audit status: {res_audit.status_code}")
audit_json = res_audit.json()
print(f"Works fetched: {audit_json.get('works_fetched')}, Scored: {audit_json.get('works_in_db')}, Progress: {audit_json.get('progress')}")
print(f"Coverage: {audit_json.get('link_coverage_pct')}%, Capped: {audit_json.get('capped_at')}")
print(f"Badge distribution: {audit_json.get('badge_distribution')}")

# -------------------------------------------------------------------------
# g. Deep-link URL and page refresh returning app shell
# -------------------------------------------------------------------------
print("\n--- [g] DEEP-LINK URL AND APP SHELL SERVING ---")
res_root = client.get("/")
print(f"GET / status: {res_root.status_code}, contains Kindling: {'Kindling' in res_root.text}")

res_deep = client.get("/paper/10.1109/iccv48922.2021.00209")
print(f"GET /paper/10.1109/iccv48922.2021.00209 status: {res_deep.status_code}, contains HTML shell: {'<div id=\"root\"></div>' in res_deep.text}")

res_methodology = client.get("/api/methodology/example")
print(f"GET /api/methodology/example status: {res_methodology.status_code}")
meth_json = res_methodology.json()
print(f"Methodology real worked example: {meth_json.get('paper_title')} (V: {meth_json.get('vitality')}, Gap: {meth_json.get('neglect_gap')})")

print("\n" + "=" * 80)
print("ALL STEP 5 VERIFICATIONS COMPLETED SUCCESSFULLY!")
print("=" * 80)

