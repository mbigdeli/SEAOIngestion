from pathlib import Path

from adapters.filesystem.files import sha256_file


def test_sha256_file_stable(tmp_path: Path):
    p = tmp_path / "f.json"
    p.write_bytes(b"hello")
    assert len(sha256_file(p)) == 64
