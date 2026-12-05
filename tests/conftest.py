"""Shared test setup.

- `needs_data` skips a test when the gitignored dataset is not on this machine.
- Every test gets its own LocalStore in a temp folder, so tests never write to
  data/cache/ and never reach Supabase.
"""

from pathlib import Path

import pytest

_BRIDGES_CSV = Path(__file__).resolve().parent.parent / "data" / "bridges" / "DERIVED_bridges.csv"

needs_data = pytest.mark.skipif(
    not _BRIDGES_CSV.exists(), reason="data/bridges/ not present (gitignored dataset)"
)


@pytest.fixture(autouse=True)
def _isolated_store(tmp_path):
    from triage.store import LocalStore, set_store

    set_store(LocalStore(tmp_path / "store"))
    yield
    set_store(None)
