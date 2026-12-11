"""The summarizer must give every pooled connection back."""

import psycopg
import pytest

from scripts.summarization import db_queries


class FakeConnection:
    """Stands in for a pooled psycopg connection.

    Like the real one, leaving its ``with`` block commits or rolls back but
    does not close it.
    """

    def __init__(self):
        self.events = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.events.append("rollback" if exc_type else "commit")

    def close(self):
        self.events.append("close")


def test_connection_is_returned_after_success(monkeypatch):
    conn = FakeConnection()
    monkeypatch.setattr(db_queries, "get_db_connection", lambda: conn)

    with db_queries.get_connection() as got:
        assert got is conn

    assert conn.events == ["commit", "close"]


def test_connection_is_returned_after_an_error(monkeypatch):
    conn = FakeConnection()
    monkeypatch.setattr(db_queries, "get_db_connection", lambda: conn)

    with pytest.raises(ValueError):
        with db_queries.get_connection():
            raise ValueError("query failed")

    assert conn.events == ["rollback", "close"]


def test_no_connection_raises(monkeypatch):
    monkeypatch.setattr(db_queries, "get_db_connection", lambda: None)

    with pytest.raises(psycopg.OperationalError):
        with db_queries.get_connection():
            pass
