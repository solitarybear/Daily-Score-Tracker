from __future__ import annotations

import pytest

from daily_score.data.repository import Repository


@pytest.fixture
def repo(tmp_path):
    repository = Repository(tmp_path / "test.db")
    yield repository
    repository.close()
