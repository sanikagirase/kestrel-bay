"""GET /api/data-issues: every exclusion, merge and conversion, with counts."""

from collections import Counter

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import AS_OF_DATE, SNAPSHOT_DATE
from app.db import get_session
from app.models import DataIssueRecord
from app.schemas import DataIssueOut, DataIssueSummary

router = APIRouter(prefix="/api/data-issues", tags=["data issues"])

KIND_ORDER = ["question", "excluded", "merged", "converted", "flagged", "info"]


@router.get("", response_model=DataIssueSummary)
def list_data_issues(session: Session = Depends(get_session)) -> DataIssueSummary:
    """All data issues found while cleaning, grouped by kind, plus open questions for Dana."""
    records = list(session.scalars(select(DataIssueRecord).order_by(DataIssueRecord.id)))
    records.sort(key=lambda record: KIND_ORDER.index(record.kind) if record.kind in KIND_ORDER else len(KIND_ORDER))
    counts = Counter(record.kind for record in records)
    rows: Counter[str] = Counter()
    for record in records:
        rows[record.kind] += record.row_count
    return DataIssueSummary(
        as_of_date=AS_OF_DATE,
        snapshot_date=SNAPSHOT_DATE,
        counts_by_kind=dict(counts),
        rows_by_kind=dict(rows),
        questions_for_dana=[r.question_for_dana for r in records if r.question_for_dana],
        issues=[DataIssueOut.model_validate(record) for record in records],
    )
