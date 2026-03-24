"""Parse and validate SEAO JSON files before import."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from core.models.queue_item import ValidationResult
from core.rules.construction_filter import release_has_eligible_item

log = logging.getLogger(__name__)

_MAX_OCID_SAMPLES = 12


def validate_seao_json_file(path: Path) -> ValidationResult:
    if not path.is_file():
        return ValidationResult(False, "File does not exist.")
    if path.suffix.lower() != ".json":
        return ValidationResult(False, "Not a .json file.")

    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return ValidationResult(False, "File is not valid UTF-8.")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        return ValidationResult(False, f"Invalid JSON: {e}")

    if not isinstance(data, dict):
        return ValidationResult(False, "JSON root must be an object.")
    if "releases" not in data:
        return ValidationResult(False, "Missing 'releases' key.")

    releases = data["releases"]
    if not isinstance(releases, list):
        return ValidationResult(False, "'releases' must be an array.")

    sample_ocids: list[str] = []
    eligible = 0
    for rel in releases:
        if not isinstance(rel, dict):
            continue
        ocid = rel.get("ocid") or ""
        if ocid and len(sample_ocids) < _MAX_OCID_SAMPLES:
            sample_ocids.append(str(ocid))
        if release_has_eligible_item(rel):
            eligible += 1

    if eligible < 1:
        return ValidationResult(
            False,
            "No release contains a construction-category tender item (same filter as legacy import).",
            release_count=len(releases),
            eligible_count=0,
            sample_ocids=sample_ocids,
        )

    return ValidationResult(
        True,
        f"OK: {len(releases)} release(s), {eligible} eligible under construction filter.",
        release_count=len(releases),
        eligible_count=eligible,
        sample_ocids=sample_ocids,
    )
