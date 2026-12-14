from pathlib import Path

import pytest

from venturi.monitoring.sqlite import SqliteRunStore


@pytest.fixture
def store(tmp_path: Path) -> SqliteRunStore:
    return SqliteRunStore(tmp_path / "monitoring" / "test.db")
