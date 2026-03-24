from pathlib import Path

from core.services.file_ordering import extract_date_from_filename, sorted_json_paths


def test_extract_date_from_filename():
    assert extract_date_from_filename("foo_20240101_20240131.json") == ("20240101", "20240131")
    assert extract_date_from_filename("nope.json") == (None, None)


def test_sorted_json_paths_order():
    base = Path("x")
    a = base / "b_20240201_20240228.json"
    c = base / "a_20240101_20240131.json"
    ordered = sorted_json_paths([a, c])
    assert ordered[0].name.startswith("a_")
