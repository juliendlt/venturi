from pathlib import Path

import pytest

from venturi.adapters.sqlite_run_store import SqliteRunStore


@pytest.fixture
def store(tmp_path: Path) -> SqliteRunStore:
    return SqliteRunStore(tmp_path / "monitoring" / "test.db")
