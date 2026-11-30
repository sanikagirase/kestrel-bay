"""Clean vendors.csv: fix text encoding, parse the free-text lead time, tag vendor roles."""

import re

import pandas as pd

from app.cleaning.common import DataIssue, blank_to_none
from app.config import VENDOR_LEAD_TIME_SEEDS

SOURCE = "vendors.csv"

_DAYS_PATTERN = re.compile(r"^\d+$")
_WEEKS_RANGE_PATTERN = re.compile(r"^(?P<low>\d+)\s*-\s*(?P<high>\d+)\s*(?:wk|wks|week|weeks)$")
_WEEKS_PATTERN = re.compile(r"^(?P<weeks>\d+)\s*(?:wk|wks|week|weeks)$")


def fix_mojibake(text: object) -> object:
    """Repair UTF-8 text that was decoded as Latin-1 once ('Austral FrÃ­o' -> 'Austral Frío')."""
    if not isinstance(text, str) or "Ã" not in text:
        return text
    try:
        return text.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text


def parse_lead_time_days(raw: object) -> int | None:
    """Turn BlueTide's lead time text into days.

    - "56" -> 56.
    - "2-3 wks" -> 21: we take the upper end of a range (conservative for run-out).
    - "3 wks" -> 21.
    - blank -> None (AFS Chile is "not even in the system", per Dana).
    """
    if raw is None or pd.isna(raw):
        return None
    text = str(raw).strip().lower()
    if text == "":
        return None
    if _DAYS_PATTERN.match(text):
        return int(text)
    weeks_range = _WEEKS_RANGE_PATTERN.match(text)
    if weeks_range:
        return int(weeks_range["high"]) * 7
    weeks = _WEEKS_PATTERN.match(text)
    if weeks:
        return int(weeks["weeks"]) * 7
    return None


def _display(value: object) -> str:
    return "blank" if value is None or pd.isna(value) else str(value)


def _lead_time_changed(system_days: object, used_days: object) -> bool:
    """True when the lead time we use differs from BlueTide's (including blank in BlueTide)."""
    if pd.isna(system_days):
        return True
    return int(system_days) != int(used_days)


def clean_vendors(raw: pd.DataFrame) -> tuple[pd.DataFrame, list[DataIssue]]:
    """Clean the vendor list and attach the lead times Dana actually uses.

    Output columns: vendor_code, vendor_name, country, system_lead_time_raw,
    system_lead_time_days, lead_time_days, safety_days, is_reorder_vendor,
    lead_time_note, payment_terms, currency.
    ``lead_time_days``/``safety_days`` are the seed values for the editable
    settings table; ``system_*`` is what BlueTide says, shown alongside.
    """
    issues: list[DataIssue] = []
    vendors = pd.DataFrame(
        {
            "vendor_code": raw["vendor_code"].astype(str).str.strip().str.upper(),
            "vendor_name": raw["vendor_name"].map(fix_mojibake).astype(str).str.strip(),
            "country": blank_to_none(raw["country"]),
            "system_lead_time_raw": blank_to_none(raw["lead_time_days"]),
            "payment_terms": blank_to_none(raw["payment_terms"]),
            "currency": blank_to_none(raw["currency"]),
        }
    )
    repaired = vendors[vendors["vendor_name"] != raw["vendor_name"].astype(str).str.strip()]
    if len(repaired):
        issues.append(
            DataIssue(
                SOURCE, "vendors.encoding", "converted", "Garbled vendor name repaired",
                "; ".join(f"'{r}' -> '{c}'" for r, c in zip(raw.loc[repaired.index, "vendor_name"], repaired["vendor_name"])),
                row_count=len(repaired),
            )
        )

    vendors["system_lead_time_days"] = vendors["system_lead_time_raw"].map(parse_lead_time_days).astype("Int64")
    seeds = vendors["vendor_code"].map(VENDOR_LEAD_TIME_SEEDS.get)
    vendors["lead_time_days"] = [s.lead_time_days if s else None for s in seeds]
    vendors["lead_time_days"] = vendors["lead_time_days"].astype("Int64")
    vendors["safety_days"] = [s.safety_days if s else 0 for s in seeds]
    vendors["is_reorder_vendor"] = [bool(s and s.is_reorder_vendor) for s in seeds]
    vendors["lead_time_note"] = [s.source_note if s else "No guidance from Dana." for s in seeds]

    changed = [
        is_reorder and _lead_time_changed(system, used)
        for is_reorder, system, used in zip(
            vendors["is_reorder_vendor"], vendors["system_lead_time_days"], vendors["lead_time_days"]
        )
    ]
    differs = vendors[changed]
    issues.append(
        DataIssue(
            SOURCE, "vendors.lead_time_override", "converted", "Lead times replaced with Dana's real numbers",
            "; ".join(
                f"{row.vendor_code}: system '{_display(row.system_lead_time_raw)}' -> using {row.lead_time_days} days"
                for row in differs.itertuples()
            ),
            row_count=len(differs),
        )
    )
    issues.append(
        DataIssue(
            SOURCE, "vendors.asp_lead_time", "question", "Aleutian Shore lead time not confirmed",
            "ASP (Alaska) wasn't discussed on the call; keeping BlueTide's 28 days.",
            question_for_dana="Is 28 days door-to-door right for Aleutian Shore pollock?",
        )
    )
    odd_terms = vendors[vendors["payment_terms"].isin(["USD", "CAD", "EUR"])]
    if len(odd_terms):
        issues.append(
            DataIssue(
                SOURCE, "vendors.payment_terms_shifted", "info", "Payment terms field holds a currency",
                f"{', '.join(odd_terms['vendor_code'])}: payment_terms looks like a currency code. "
                "Not used by this app; left as-is.",
                row_count=len(odd_terms),
            )
        )
    not_suppliers = vendors[~vendors["is_reorder_vendor"]]
    issues.append(
        DataIssue(
            SOURCE, "vendors.not_reorder", "info", "Vendors we never suggest ordering from",
            "; ".join(f"{row.vendor_code}: {row.lead_time_note}" for row in not_suppliers.itertuples()),
            row_count=len(not_suppliers),
        )
    )
    return vendors, issues
