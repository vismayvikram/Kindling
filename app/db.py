"""Database connection and SQLite schema management."""

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Generator, Optional
from app.config import get_settings

SCHEMA_SQL = """
-- Core Works (Research papers from OpenAlex)
CREATE TABLE IF NOT EXISTS works (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    openalex_id TEXT UNIQUE,
    doi TEXT,
    title TEXT,
    year INTEGER,
    abstract TEXT,
    cited_by INTEGER DEFAULT 0,
    counts_by_year TEXT,      -- JSON
    percentile REAL,
    field TEXT,
    oa_url TEXT,
    fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_works_doi ON works(doi);
CREATE INDEX IF NOT EXISTS idx_works_openalex_id ON works(openalex_id);

-- Repositories (GitHub codebases)
CREATE TABLE IF NOT EXISTS repos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT UNIQUE,
    default_branch TEXT,
    license TEXT,
    archived INTEGER DEFAULT 0,
    language_bytes INTEGER DEFAULT 0,
    last_commit_at TIMESTAMP,
    fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_repos_full_name ON repos(full_name);

-- Paper-to-Repo Links
CREATE TABLE IF NOT EXISTS links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    work_id INTEGER NOT NULL REFERENCES works(id) ON DELETE CASCADE,
    repo_id INTEGER NOT NULL REFERENCES repos(id) ON DELETE CASCADE,
    tier TEXT NOT NULL,         -- exact, doi_match, fuzzy, unlinked
    confidence REAL NOT NULL,   -- 0.0 to 1.0
    evidence TEXT,              -- JSON details of rule & snippet
    adjudicated INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(work_id, repo_id)
);

CREATE INDEX IF NOT EXISTS idx_links_work_id ON links(work_id);
CREATE INDEX IF NOT EXISTS idx_links_repo_id ON links(repo_id);

-- Repo Vitality Scores (deterministic Module B)
CREATE TABLE IF NOT EXISTS repo_scores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    repo_id INTEGER NOT NULL REFERENCES repos(id) ON DELETE CASCADE,
    computed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    R REAL NOT NULL,
    S REAL NOT NULL,
    B REAL NOT NULL,
    H REAL NOT NULL,
    V REAL NOT NULL,
    bus_factor INTEGER DEFAULT 1,
    badge TEXT NOT NULL,        -- Healthy, Dormant, Fragile, Unlinked
    raw_inputs TEXT             -- JSON
);

CREATE INDEX IF NOT EXISTS idx_repo_scores_repo_id ON repo_scores(repo_id);

-- Impact and Neglect Gap (Module C)
CREATE TABLE IF NOT EXISTS impact (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    work_id INTEGER NOT NULL REFERENCES works(id) ON DELETE CASCADE,
    I REAL NOT NULL,
    momentum REAL NOT NULL,
    gap REAL NOT NULL,
    difficulty TEXT,            -- easy, medium, hard
    computed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_impact_work_id ON impact(work_id);

-- Known Problems Digests (Module D)
CREATE TABLE IF NOT EXISTS digests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    repo_id INTEGER NOT NULL REFERENCES repos(id) ON DELETE CASCADE,
    generated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    model TEXT NOT NULL,
    content TEXT NOT NULL,      -- JSON
    validated INTEGER DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_digests_repo_id ON digests(repo_id);

-- Adoption Briefs (Module D)
CREATE TABLE IF NOT EXISTS briefs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    repo_id INTEGER NOT NULL REFERENCES repos(id) ON DELETE CASCADE,
    generated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    model TEXT NOT NULL,
    content TEXT NOT NULL,      -- JSON
    validated INTEGER DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_briefs_repo_id ON briefs(repo_id);

-- User identities (lightweight / cookie-based)
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    identity TEXT UNIQUE NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_users_identity ON users(identity);

-- Dependency signals ("I depend on this")
CREATE TABLE IF NOT EXISTS depends (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    identity TEXT NOT NULL,
    work_id INTEGER NOT NULL REFERENCES works(id) ON DELETE CASCADE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(identity, work_id)
);

CREATE INDEX IF NOT EXISTS idx_depends_work_id ON depends(work_id);
CREATE INDEX IF NOT EXISTS idx_depends_identity ON depends(identity);

-- Watches
CREATE TABLE IF NOT EXISTS watches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    identity TEXT NOT NULL,
    repo_id INTEGER NOT NULL REFERENCES repos(id) ON DELETE CASCADE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(identity, repo_id)
);

CREATE INDEX IF NOT EXISTS idx_watches_repo_id ON watches(repo_id);

-- Claims ("I'm on it")
CREATE TABLE IF NOT EXISTS claims (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    identity TEXT NOT NULL,
    repo_id INTEGER NOT NULL REFERENCES repos(id) ON DELETE CASCADE,
    status TEXT NOT NULL,       -- seeking_maintainer, adopted, revived
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_claims_repo_id ON claims(repo_id);

-- API Cache (key, response, expires_at)
CREATE TABLE IF NOT EXISTS api_cache (
    key TEXT PRIMARY KEY,
    response TEXT NOT NULL,     -- JSON payload
    status_code INTEGER DEFAULT 200,
    headers TEXT,               -- JSON headers (e.g. ETag)
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMP NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_api_cache_key ON api_cache(key);
CREATE INDEX IF NOT EXISTS idx_api_cache_expires_at ON api_cache(expires_at);

-- Phase 7: composite indexes for Orphan Board and search queries
CREATE INDEX IF NOT EXISTS idx_repo_scores_badge ON repo_scores(badge);
CREATE INDEX IF NOT EXISTS idx_links_confidence ON links(confidence);
CREATE INDEX IF NOT EXISTS idx_links_work_repo_conf ON links(work_id, repo_id, confidence);
CREATE INDEX IF NOT EXISTS idx_impact_gap ON impact(gap);
"""


def get_db_path(custom_path: Optional[Path] = None) -> Path:
    if custom_path is not None:
        path = Path(custom_path)
    else:
        path = get_settings().DB_PATH
    if not path.parent.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
    return path


def get_connection(custom_path: Optional[Path] = None) -> sqlite3.Connection:
    """Create a configured SQLite database connection."""
    db_path = get_db_path(custom_path)
    conn = sqlite3.connect(str(db_path), timeout=10.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


@contextmanager
def get_db(custom_path: Optional[Path] = None) -> Generator[sqlite3.Connection, None, None]:
    """Context manager for SQLite transactions."""
    conn = get_connection(custom_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(custom_path: Optional[Path] = None) -> None:
    """Initialize SQLite schema and create required indexes."""
    with get_db(custom_path) as conn:
        conn.executescript(SCHEMA_SQL)
