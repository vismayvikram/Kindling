"""Tests for FastAPI backend."""

import pytest
from fastapi.testclient import TestClient
from app.main import app


@pytest.fixture
def api_client():
    return TestClient(app)


def test_api_health(api_client: TestClient):
    response = api_client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["app"] == "Kindling"
    assert "offline" in data


def test_api_status(api_client: TestClient):
    response = api_client.get("/api/status")
    assert response.status_code == 200
    data = response.json()
    assert "has_openalex_key" in data
    assert "has_github_token" in data
    assert "offline" in data
    assert data["openalex_cache_ttl_days"] == 7
    assert data["github_cache_ttl_hours"] == 24


def test_frontend_served(api_client: TestClient):
    response = api_client.get("/")
    assert response.status_code == 200
    assert "Kindling" in response.text


def test_api_search_mocked(api_client: TestClient, monkeypatch):
    """Test /api/search returns enriched results using mocked OpenAlex responses."""
    from app.clients.openalex import OpenAlexClient

    fake_results = {
        "results": [
            {
                "id": "https://openalex.org/W999999",
                "doi": "https://doi.org/10.1234/mock.search",
                "title": "Mock Genomic Algorithm",
                "publication_year": 2021,
                "cited_by_count": 150,
                "authorships": [{"author": {"display_name": "Dr. Scientist"}}],
                "open_access": {"is_oa": True, "oa_url": "https://example.com/paper.pdf"},
            }
        ]
    }

    monkeypatch.setattr(OpenAlexClient, "search_works", lambda *args, **kwargs: fake_results)
    monkeypatch.setattr(OpenAlexClient, "list_works", lambda *args, **kwargs: fake_results)

    response = api_client.get("/api/search?q=genomic")
    assert response.status_code == 200
    data = response.json()
    assert data["count"] == 1
    assert data["results"][0]["title"] == "Mock Genomic Algorithm"
    assert data["results"][0]["doi"] == "10.1234/mock.search"
    assert data["results"][0]["in_cohort"] is False


def test_api_paper_and_status(api_client: TestClient, temp_db, monkeypatch):
    """Test /api/paper/{doi} and /api/paper/{doi}/status."""
    from app.clients.openalex import OpenAlexClient
    from app.db import get_connection

    # Seed test database with a scored paper
    conn = get_connection(temp_db)
    cur = conn.execute(
        """
        INSERT INTO works (openalex_id, doi, title, year, abstract, cited_by)
        VALUES ('W1000', '10.5555/test.paper', 'Test Scored Paper', 2020, 'Abstract text here', 42)
        RETURNING id;
        """
    )
    work_id = cur.fetchone()["id"]

    cur_repo = conn.execute(
        """
        INSERT INTO repos (full_name, default_branch, license)
        VALUES ('owner/test-repo', 'main', 'MIT')
        RETURNING id;
        """
    )
    repo_id = cur_repo.fetchone()["id"]

    import json
    conn.execute(
        """
        INSERT INTO repo_scores (repo_id, R, S, B, H, V, bus_factor, badge, raw_inputs)
        VALUES (?, 80.0, 70.0, 60.0, 100.0, 78.5, 2, 'Healthy', ?);
        """,
        (repo_id, json.dumps({"R": {"months_since_last_commit": 4.0}, "H": {"has_license": True}})),
    )
    conn.execute(
        """
        INSERT INTO links (work_id, repo_id, tier, confidence, evidence)
        VALUES (?, ?, 'exact', 0.95, ?);
        """,
        (work_id, repo_id, json.dumps({"rule": "exact_url_in_work"})),
    )
    conn.execute(
        """
        INSERT INTO impact (work_id, I, momentum, gap, difficulty)
        VALUES (?, 85.0, 75.0, 18.27, 'easy');
        """,
        (work_id,),
    )
    conn.commit()

    # Route DB calls in API to temp_db
    monkeypatch.setattr("app.routes.api.get_connection", lambda: get_connection(temp_db))

    # Test status endpoint
    res_status = api_client.get("/api/paper/10.5555/test.paper/status")
    assert res_status.status_code == 200
    assert res_status.json()["status"] == "completed"

    # Test details endpoint
    res_paper = api_client.get("/api/paper/10.5555/test.paper")
    assert res_paper.status_code == 200
    data = res_paper.json()
    assert data["status"] == "ready"
    assert data["work"]["title"] == "Test Scored Paper"
    assert data["scores"]["badge"] == "Healthy"
    assert data["link"]["repo"] == "owner/test-repo"
    assert data["impact"]["difficulty"] == "easy"
    assert "Last commit: 4 months ago." in data["scores"]["explanations"]["recency"]

    conn.close()


def test_api_repo(api_client: TestClient, temp_db, monkeypatch):
    """Test /api/repo/{owner}/{name}."""
    from app.db import get_connection
    import json

    conn = get_connection(temp_db)
    cur = conn.execute(
        """
        INSERT INTO repos (full_name, default_branch, license, language_bytes)
        VALUES ('psf/requests-test', 'main', 'Apache-2.0', 500000)
        RETURNING id;
        """
    )
    repo_id = cur.fetchone()["id"]

    conn.execute(
        """
        INSERT INTO repo_scores (repo_id, R, S, B, H, V, bus_factor, badge, raw_inputs)
        VALUES (?, 90.0, 85.0, 70.0, 100.0, 88.0, 3, 'Healthy', ?);
        """,
        (repo_id, json.dumps({"R": {"months_since_last_commit": 2.0}, "H": {"has_license": True}})),
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr("app.routes.api.get_connection", lambda: get_connection(temp_db))

    res = api_client.get("/api/repo/psf/requests-test")
    assert res.status_code == 200
    data = res.json()
    assert data["full_name"] == "psf/requests-test"
    assert data["scores"]["badge"] == "Healthy"
    assert data["scores"]["V"] == 88.0


def test_api_methodology_example(api_client: TestClient):
    """Test /api/methodology/example returns a real worked example record."""
    res = api_client.get("/api/methodology/example")
    assert res.status_code == 200
    data = res.json()
    assert "paper_title" in data
    assert "doi" in data
    assert "sub_scores" in data
    assert "R" in data["sub_scores"]
    assert "vitality" in data
    assert "impact" in data
    assert "neglect_gap" in data


