"""Test configuration and shared fixtures."""

import os
from pathlib import Path
import pytest
from app.cache import CacheManager
from app.config import get_settings, reload_settings
from app.db import init_db


@pytest.fixture
def temp_db(tmp_path: Path):
    """Create a clean isolated SQLite database for testing."""
    db_file = tmp_path / "test_kindling.db"
    init_db(db_file)
    return db_file


@pytest.fixture
def temp_cache(temp_db: Path):
    """Cache manager instance tied to temporary database."""
    return CacheManager(db_path=temp_db)


@pytest.fixture(autouse=True)
def clean_env():
    """Ensure environment is controlled during tests."""
    original_env = os.environ.copy()
    yield
    os.environ.clear()
    os.environ.update(original_env)
    reload_settings()
