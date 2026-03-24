"""UI queue row state."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class DuplicateState(str, Enum):
    NEW = "new"
    CONFIRMED_DUPLICATE = "confirmed_duplicate"
    LIKELY_DUPLICATE = "likely_duplicate"


@dataclass
class ValidationResult:
    ok: bool
    message: str
    release_count: int = 0
    eligible_count: int = 0
    sample_ocids: list[str] = field(default_factory=list)


@dataclass
class DuplicateAssessment:
    state: DuplicateState
    reason: str
    user_must_confirm: bool = False


@dataclass
class FileQueueItem:
    path: Path
    sha256: str | None = None
    filename_start: str | None = None
    filename_end: str | None = None
    validation: ValidationResult | None = None
    duplicate: DuplicateAssessment | None = None
    registry_row_id: int | None = None
    import_status: str = ""
    import_error: str = ""
    user_override_duplicate: bool = False

    @property
    def name(self) -> str:
        return self.path.name
