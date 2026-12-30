"""Cross-source duplicate detection (Phase 6, Part D).

Per-source dedup - the unique indexes on (source_id, external_id) and
(source_id, url_hash) - already stops the *same* source re-inserting
the *same* posting. This module instead flags when two *different*
sources appear to describe the same job (e.g. a company's own
Greenhouse board and their Ashby board both listing the same opening).

Intentionally a narrow, exact heuristic - equal (case-insensitive,
whitespace-trimmed) title AND company from a different source - not
fuzzy matching, so genuinely different jobs that happen to share some
wording are never incorrectly merged or hidden. Both rows are always
kept; this only sets a flag for the user to see.
"""

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import Job


def find_cross_source_duplicate(db: Session, *, source_id: int, title: str, company: str | None) -> Job | None:
    if not title or not title.strip() or not company or not company.strip():
        return None

    return (
        db.query(Job)
        .filter(
            Job.source_id != source_id,
            func.lower(func.trim(Job.title)) == title.strip().lower(),
            func.lower(func.trim(Job.company)) == company.strip().lower(),
        )
        .first()
    )
