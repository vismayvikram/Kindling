import time
import sqlite3

conn = sqlite3.connect("data/kindling.db")
conn.row_factory = sqlite3.Row

# Board query timing
start = time.perf_counter()
rows = conn.execute(
    """
    SELECT w.id, w.title, r.full_name, s.badge, s.V, i.I, i.gap, l.confidence
    FROM works w
    JOIN links l ON l.work_id = w.id
    JOIN repos r ON r.id = l.repo_id
    JOIN repo_scores s ON s.repo_id = r.id
    JOIN impact i ON i.work_id = w.id
    WHERE s.badge = 'Dormant' AND l.confidence >= 0.65
    """
).fetchall()
board_ms = (time.perf_counter() - start) * 1000
ok_board = "OK" if board_ms < 500 else "SLOW"
print(f"Board query: {len(rows)} rows in {board_ms:.1f} ms  [{ok_board}]")

# Search query timing
start2 = time.perf_counter()
rows2 = conn.execute(
    """
    SELECT w.id, w.doi, w.title, l.tier, l.confidence, r.full_name, s.V, s.badge, i.I, i.gap
    FROM works w
    LEFT JOIN links l ON w.id = l.work_id AND l.confidence >= 0.65
    LEFT JOIN repos r ON l.repo_id = r.id
    LEFT JOIN repo_scores s ON r.id = s.repo_id
    LEFT JOIN impact i ON w.id = i.work_id
    LIMIT 50
    """
).fetchall()
search_ms = (time.perf_counter() - start2) * 1000
ok_search = "OK" if search_ms < 500 else "SLOW"
print(f"Search query: {len(rows2)} rows in {search_ms:.1f} ms  [{ok_search}]")
conn.close()
