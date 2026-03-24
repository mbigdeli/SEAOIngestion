"""Duplicate layers: local file registry + OCID overlap against dbo.releases only."""

from __future__ import annotations

import pyodbc

from adapters.database import registry as dbq
from adapters.filesystem import ingestion_registry_store as local_reg
from core.models.queue_item import DuplicateAssessment, DuplicateState, ValidationResult


def assess_duplicates(
    cursor: pyodbc.Cursor,
    *,
    file_name: str,
    file_sha256: str,
    filename_start: str | None,
    filename_end: str | None,
    validation: ValidationResult,
) -> DuplicateAssessment:
    prior_hash = local_reg.find_completed_by_hash(file_sha256)
    if prior_hash:
        return DuplicateAssessment(
            DuplicateState.CONFIRMED_DUPLICATE,
            "This file hash was already imported (exact duplicate).",
            user_must_confirm=False,
        )

    by_name = local_reg.find_by_name(file_name)
    imported_same_name = [r for r in by_name if r.status == "imported"]
    if imported_same_name:
        same_hash = [r for r in imported_same_name if r.file_sha256 == file_sha256]
        if same_hash:
            return DuplicateAssessment(
                DuplicateState.CONFIRMED_DUPLICATE,
                "Same file name and hash already recorded as imported.",
                user_must_confirm=False,
            )
        return DuplicateAssessment(
            DuplicateState.LIKELY_DUPLICATE,
            "File name matches a prior import but content hash differs (possible re-export).",
            user_must_confirm=True,
        )

    overlap_note = ""
    if validation.sample_ocids:
        n = dbq.count_ocids_in_db(cursor, validation.sample_ocids)
        if n >= 3:
            return DuplicateAssessment(
                DuplicateState.LIKELY_DUPLICATE,
                f"High OCID overlap with database ({n} of {len(validation.sample_ocids)} sampled OCIDs exist).",
                user_must_confirm=True,
            )
        if n > 0:
            overlap_note = f"{n} sampled OCID(s) already in database."

    if filename_start and filename_end:
        cnt = local_reg.count_imported_with_filename_dates(filename_start, filename_end)
        if cnt > 0:
            return DuplicateAssessment(
                DuplicateState.LIKELY_DUPLICATE,
                "Filename date range matches a prior imported file.",
                user_must_confirm=True,
            )

    reason = "No duplicate signals."
    if overlap_note:
        reason = f"{reason} {overlap_note}"
    return DuplicateAssessment(DuplicateState.NEW, reason, user_must_confirm=False)
