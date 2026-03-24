from pathlib import Path

from core.services.json_validation import validate_seao_json_file


def test_validate_eligible_fixture():
    p = Path(__file__).resolve().parent.parent / "fixtures" / "minimal_eligible_release.json"
    r = validate_seao_json_file(p)
    assert r.ok
    assert r.eligible_count >= 1


def test_validate_no_eligible():
    p = Path(__file__).resolve().parent.parent / "fixtures" / "no_eligible_release.json"
    r = validate_seao_json_file(p)
    assert not r.ok


def test_validate_not_json_file(tmp_path: Path):
    p = tmp_path / "x.txt"
    p.write_text("{}", encoding="utf-8")
    r = validate_seao_json_file(p)
    assert not r.ok
