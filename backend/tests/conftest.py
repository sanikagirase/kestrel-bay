"""Shared fixtures: the real exports (read once) and their cleaned form."""

import os

# Tests never touch a real database; point the app at in-memory SQLite before it is imported.
os.environ.setdefault("DATABASE_URL", "sqlite://")

import pandas as pd  # noqa: E402
import pytest  # noqa: E402

from app.cleaning.pipeline import RAW_FILES, CleanedData, run_cleaning  # noqa: E402
from app.config import AS_OF_DATE, DEFAULT_DATA_DIR  # noqa: E402


@pytest.fixture(scope="session")
def raw_frames() -> dict[str, pd.DataFrame]:
    return {
        key: pd.read_csv(DEFAULT_DATA_DIR / filename, dtype=str, keep_default_na=False, encoding="utf-8")
        for key, filename in RAW_FILES.items()
    }


@pytest.fixture(scope="session")
def cleaned(raw_frames: dict[str, pd.DataFrame]) -> CleanedData:
    return run_cleaning(raw_frames, AS_OF_DATE)


def issue_by_code(cleaned: CleanedData, code: str):
    matches = [issue for issue in cleaned.issues if issue.code == code]
    assert matches, f"expected a data issue with code {code}"
    return matches[0]
