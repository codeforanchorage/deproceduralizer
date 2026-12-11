"""Pytest fixtures for backend tests."""
import os

import pytest

# lib/db.py reads the project's .env when DATABASE_URL is not in the environment.
# A developer's .env often holds a placeholder or a real hosted database: the
# first makes every test that reaches the database wait about a minute for a
# connection that cannot succeed (the run looks hung), the second would point
# tests at live data. An empty value stops the .env lookup, and lib/db.py then
# falls back cleanly, as in CI. To run the `db` tests, export DATABASE_URL.
os.environ.setdefault("DATABASE_URL", "")


def pytest_configure(config):
    """Register custom markers."""
    config.addinivalue_line("markers", "llm: marks tests as requiring LLM API calls (deselect with '-m \"not llm\"')")
    config.addinivalue_line("markers", "db: marks tests as requiring database connection (deselect with '-m \"not db\"')")
