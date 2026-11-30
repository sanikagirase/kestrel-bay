"""Clean purchase_orders.csv: dedupe, figure out what's still incoming, and when."""

from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

from app.cleaning.common import (
    DataIssue,
    blank_to_none,
    normalize_item_codes,
    parse_iso_date,
    quantities_in_base_uom,
    to_number,
)
from app.config import PAST_DUE_MIN_DAYS_OUT, STALE_EXPECTED_DATE_VENDORS

SOURCE = "purchase_orders.csv"
OPEN_STATUS = "Open"


@dataclass(frozen=True)
class EtaEstimate:
    eta: date | None
    basis: str


def drop_exact_duplicates(raw: pd.DataFrame) -> tuple[pd.DataFrame, list[DataIssue]]:
    """Remove PO rows that are identical in every column.

    PO-260439 line 1 (SHR-2630, 500 cs) and PO-260445 line 1 (HAD-LOIN, 200 cs)
    each appear twice with the same container and details. Counting both would
    add 700 cs of phantom incoming stock. Dana: "I have to check open POs or
    I'll double order" -- the opposite mistake is just as bad.
    """
    duplicated = raw.duplicated(keep="first")
    dropped = raw[duplicated]
    issues: list[DataIssue] = []
    if len(dropped):
        lines = "; ".join(
            f"{r.po_no} line {r.line_no} ({str(r.item_code).strip()}, {r.qty_ordered} {r.uom})"
            for r in dropped.itertuples()
        )
        issues.append(
            DataIssue(
                SOURCE, "po.exact_duplicates", "excluded", "Duplicate PO lines dropped",
                f"Identical rows (same PO, line, container, quantities). Kept one copy of each: {lines}.",
                row_count=len(dropped),
                quantity=float(to_number(dropped["qty_ordered"]).sum()),
                item_codes=sorted(normalize_item_codes(dropped["item_code"]).unique()),
                question_for_dana="PO-260439 and PO-260445 line 1 each appear twice in the export. "
                "Are these really one order each (as we assume), or two separate shipments?",
            )
        )
    return raw[~duplicated].copy(), issues


def remaining_quantity(status: str, ordered: float, received: float) -> float:
    """What is still coming on a PO line.

    Only Open lines have anything incoming: remaining = ordered - received.
    Dana: "Some arrive in part, say 600 of 1,000 cases, and the PO stays open
    for the other 400." Received / Closed (even if short-shipped) and Cancelled
    lines have nothing incoming.
    """
    if status != OPEN_STATUS:
        return 0.0
    received = 0.0 if pd.isna(received) else received
    return max(ordered - received, 0.0)


def is_past_due(status: str, expected_date: date | None, as_of: date) -> bool:
    """An open PO whose vendor date has passed.

    Dana: "I have open POs that say they arrived three weeks ago but are still on
    the water. If a PO had really arrived, it would have been received and closed."
    So past due means *late*, not *here*.
    """
    return status == OPEN_STATUS and expected_date is not None and pd.notna(expected_date) and expected_date < as_of


def estimate_eta(
    vendor_code: str,
    order_date: date,
    expected_date: date | None,
    lead_time_days: int | None,
    past_due: bool,
    as_of: date,
) -> EtaEstimate:
    """When an open PO will realistically land.

    1. Past due: re-estimate as max(order date + real lead time, today + 14 days).
       It hasn't arrived, so it can't be sooner than a couple of weeks out.
    2. Bien Xanh (Vietnam): the vendor's date used the stale 8-week lead time,
       so ETA = order date + real lead time (Dana: "ten to twelve weeks").
       The vendor's date is kept for display only.
    3. Otherwise trust the vendor's expected date.
    """
    lead = timedelta(days=lead_time_days) if lead_time_days else None
    if past_due:
        floor = as_of + timedelta(days=PAST_DUE_MIN_DAYS_OUT)
        by_lead_time = order_date + lead if lead else floor
        return EtaEstimate(max(by_lead_time, floor), "Past due - still on the water. Re-estimated.")
    if vendor_code in STALE_EXPECTED_DATE_VENDORS and lead:
        return EtaEstimate(order_date + lead, f"Order date + {lead_time_days} days (real lead time).")
    if expected_date is not None and pd.notna(expected_date):
        return EtaEstimate(expected_date, "Vendor's expected date.")
    if lead:
        return EtaEstimate(order_date + lead, f"Order date + {lead_time_days} days (no vendor date).")
    return EtaEstimate(None, "No date available.")


def apply_eta_estimates(po_lines: pd.DataFrame, lead_times: dict[str, int | None], as_of: date) -> pd.DataFrame:
    """(Re)compute ``estimated_eta`` / ``eta_basis`` for open lines with the current lead times.

    Called at seed time and again whenever Dana edits a vendor's lead time.
    """
    result = po_lines.copy()
    etas: list[date | None] = []
    bases: list[str | None] = []
    for row in result.itertuples():
        if not row.is_open:
            etas.append(None)
            bases.append(None)
            continue
        estimate = estimate_eta(
            row.vendor_code, row.order_date, row.expected_date, lead_times.get(row.vendor_code), row.is_past_due, as_of
        )
        etas.append(estimate.eta)
        bases.append(estimate.basis)
    result["estimated_eta"] = etas
    result["eta_basis"] = bases
    return result


def clean_purchase_orders(
    raw: pd.DataFrame,
    items: pd.DataFrame,
    lead_times: dict[str, int | None],
    as_of: date,
) -> tuple[pd.DataFrame, list[DataIssue]]:
    """Clean PO lines.

    ``items`` is the cleaned item master; ``lead_times`` maps vendor_code to the
    lead time in days we actually use. Output columns: po_no, line_no,
    vendor_code, item_code, order_date, expected_date, qty_ordered, qty_received,
    uom, base_uom, qty_ordered_base, qty_received_base, remaining_base, unit_cost,
    unit_cost_base, status, incoterms, container_no, is_open, is_past_due,
    estimated_eta, eta_basis, in_scope.
    """
    issues: list[DataIssue] = []
    deduped, dedupe_issues = drop_exact_duplicates(raw)
    issues.extend(dedupe_issues)

    lines = pd.DataFrame(
        {
            "po_no": deduped["po_no"].astype(str).str.strip(),
            "line_no": to_number(deduped["line_no"]).astype("Int64"),
            "vendor_code": deduped["vendor_code"].astype(str).str.strip().str.upper(),
            "item_code": normalize_item_codes(deduped["item_code"]),
            "order_date": parse_iso_date(deduped["order_date"]).dt.date,
            "expected_date": parse_iso_date(deduped["expected_date"]).dt.date,
            "qty_ordered": to_number(deduped["qty_ordered"]),
            "qty_received": to_number(deduped["qty_received"]).fillna(0.0),
            "uom": deduped["uom"].astype(str).str.strip().str.upper(),
            "unit_cost": to_number(deduped["unit_cost"]),
            "status": deduped["status"].astype(str).str.strip().str.title(),
            "incoterms": blank_to_none(deduped["incoterms"]),
            "container_no": blank_to_none(deduped["container_no"]),
        }
    )
    item_info = items.set_index("item_code")[["base_uom", "lbs_per_case", "is_frozen", "status"]]
    lines = lines.join(item_info.rename(columns={"status": "item_status"}), on="item_code")
    lines["in_scope"] = lines["is_frozen"].fillna(False).astype(bool) & (lines["item_status"] != "dead")

    lines["qty_ordered_base"] = quantities_in_base_uom(lines, "qty_ordered")
    lines["qty_received_base"] = quantities_in_base_uom(lines, "qty_received")
    lines["unit_cost_base"] = lines["unit_cost"] * lines["qty_ordered"] / lines["qty_ordered_base"]
    lines["remaining_base"] = [
        remaining_quantity(status, ordered, received)
        for status, ordered, received in zip(lines["status"], lines["qty_ordered_base"], lines["qty_received_base"])
    ]
    lines["is_open"] = (lines["status"] == OPEN_STATUS) & (lines["remaining_base"] > 0)
    lines["is_past_due"] = [is_past_due(s, d, as_of) for s, d in zip(lines["status"], lines["expected_date"])]
    lines = apply_eta_estimates(lines, lead_times, as_of)

    issues.extend(_po_issues(lines))
    columns = [
        "po_no", "line_no", "vendor_code", "item_code", "order_date", "expected_date", "qty_ordered",
        "qty_received", "uom", "base_uom", "qty_ordered_base", "qty_received_base", "remaining_base",
        "unit_cost", "unit_cost_base", "status", "incoterms", "container_no", "is_open", "is_past_due",
        "estimated_eta", "eta_basis", "in_scope",
    ]
    return lines[columns].sort_values(["po_no", "line_no"]).reset_index(drop=True), issues


def _po_issues(lines: pd.DataFrame) -> list[DataIssue]:
    issues: list[DataIssue] = []
    not_incoming = lines[lines["status"] != OPEN_STATUS]
    issues.append(
        DataIssue(
            SOURCE, "po.not_open", "excluded", "Received, closed and cancelled PO lines",
            "Nothing incoming. " + ", ".join(f"{k}: {v}" for k, v in not_incoming["status"].value_counts().items()),
            row_count=len(not_incoming),
        )
    )
    short = not_incoming[
        not_incoming["status"].isin(["Received", "Closed"])
        & (not_incoming["qty_received_base"] < not_incoming["qty_ordered_base"])
    ]
    if len(short):
        issues.append(
            DataIssue(
                SOURCE, "po.short_shipped", "info", "Short-shipped POs closed out",
                "Received less than ordered but closed; the balance is not expected. "
                + "; ".join(f"{r.po_no} {r.item_code} {r.qty_received:g}/{r.qty_ordered:g}" for r in short.itertuples()),
                row_count=len(short), item_codes=sorted(short["item_code"].unique()),
            )
        )
    partial = lines[lines["is_open"] & (lines["qty_received_base"] > 0)]
    if len(partial):
        issues.append(
            DataIssue(
                SOURCE, "po.partial", "info", "Partly received open POs",
                "Only the balance is counted as incoming. "
                + "; ".join(
                    f"{r.po_no} {r.item_code}: {r.qty_received:g} of {r.qty_ordered:g} received, "
                    f"{r.remaining_base:g} still coming" for r in partial.itertuples()
                ),
                row_count=len(partial), item_codes=sorted(partial["item_code"].unique()),
            )
        )
    past_due = lines[lines["is_past_due"]]
    if len(past_due):
        issues.append(
            DataIssue(
                SOURCE, "po.past_due", "flagged", "Past-due open POs (still on the water)",
                "Vendor date has passed but the PO is open, so it has not arrived. "
                + "; ".join(
                    f"{r.po_no} {r.item_code} {r.remaining_base:g} {r.base_uom}: vendor said {r.expected_date}, "
                    f"now ~{r.estimated_eta}" for r in past_due.itertuples()
                ),
                row_count=len(past_due), item_codes=sorted(past_due["item_code"].unique()),
                question_for_dana="What are the real ETAs on the past-due Bien Xanh containers?",
            )
        )
    stale = lines[lines["is_open"] & lines["vendor_code"].isin(STALE_EXPECTED_DATE_VENDORS) & ~lines["is_past_due"]]
    if len(stale):
        issues.append(
            DataIssue(
                SOURCE, "po.stale_vendor_dates", "converted", "Bien Xanh ETAs re-derived",
                "The vendor date assumes the old 8-week lead time; using order date + real lead time instead. "
                + "; ".join(f"{r.po_no} {r.item_code}: {r.expected_date} -> {r.estimated_eta}" for r in stale.itertuples()),
                row_count=len(stale), item_codes=sorted(stale["item_code"].unique()),
            )
        )
    converted = lines[lines["uom"] != lines["base_uom"]]
    if len(converted):
        issues.append(
            DataIssue(
                SOURCE, "po.uom_converted", "converted", "PO lines in a different unit than the item",
                "Converted to the item's unit using its pack size. "
                + "; ".join(
                    f"{r.po_no} {r.item_code}: {r.qty_ordered:g} {r.uom} -> {r.qty_ordered_base:.1f} {r.base_uom}"
                    for r in converted.itertuples()
                ),
                row_count=len(converted), item_codes=sorted(converted["item_code"].unique()),
            )
        )
    out_of_scope = lines[~lines["in_scope"]]
    if len(out_of_scope):
        issues.append(
            DataIssue(
                SOURCE, "po.out_of_scope", "excluded", "Fresh / dead-item PO lines",
                "Out of scope for frozen ordering.",
                row_count=len(out_of_scope), item_codes=sorted(out_of_scope["item_code"].unique()),
            )
        )
    return issues
