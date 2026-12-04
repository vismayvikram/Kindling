"""Quick script to print top-10 orphan board entries."""
import sqlite3

conn = sqlite3.connect("data/kindling.db")
conn.row_factory = sqlite3.Row
rows = conn.execute(
    """
    SELECT w.title, r.full_name, l.tier, i.I, s.V, i.gap, r.license, s.badge
    FROM works w
    JOIN links l ON l.work_id = w.id
    JOIN repos r ON r.id = l.repo_id
    JOIN repo_scores s ON s.repo_id = r.id
    JOIN impact i ON i.work_id = w.id
    WHERE s.badge = 'Dormant'
      AND l.confidence >= 0.65
    ORDER BY i.gap DESC
    LIMIT 10
    """
).fetchall()

print(f"{'#':<3} {'Paper':<55} {'Repo':<35} {'Tier':<12} {'Impact':>7} {'Vitality':>8} {'Gap':>6} {'License':<20}")
print("-" * 160)
for i, r in enumerate(rows, 1):
    title = (r["title"] or "")[:52]
    lic = r["license"] or "None"
    print(f"{i:<3} {title:<55} {r['full_name']:<35} {r['tier']:<12} {r['I']:>7.1f} {r['V']:>8.1f} {r['gap']:>6.1f} {lic:<20}")

print(f"\nTotal Dormant entries found: {len(rows)}")
conn.close()

