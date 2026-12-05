import pytest

from triage.paths import DATA_DIR, rel_to_data, safe_path


def test_safe_path_rejects_escape():
    with pytest.raises(ValueError):
        safe_path("../.env")


def test_safe_path_rejects_absolute_outside_data():
    with pytest.raises(ValueError):
        safe_path("/etc/passwd")


def test_safe_path_accepts_bridge_file():
    assert safe_path("bridges/README.md").is_relative_to(DATA_DIR)


def test_rel_to_data_round_trip():
    p = safe_path("bridges/README.md")
    assert rel_to_data(p) == "bridges/README.md"
