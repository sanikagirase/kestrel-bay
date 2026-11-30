from datetime import date

import pandas as pd
import pytest

from app.cleaning.purchase_orders import drop_exact_duplicates, estimate_eta, is_past_due, remaining_quantity
from app.config import AS_OF_DATE
from tests.conftest import issue_by_code


def po_line(cleaned, po_no: str, line_no: int = 1):
    rows = cleaned.purchase_orders[(cleaned.purchase_orders["po_no"] == po_no) & (cleaned.purchase_orders["line_no"] == line_no)]
    assert len(rows) == 1
    return rows.iloc[0]


def test_exact_duplicates_dropped(cleaned, raw_frames) -> None:
    assert len(cleaned.purchase_orders) == len(raw_frames["purchase_orders"]) - 2
    issue = issue_by_code(cleaned, "po.exact_duplicates")
    assert issue.row_count == 2
    assert issue.quantity == 700
    assert issue.question_for_dana


def test_duplicates_not_double_counted(cleaned) -> None:
    incoming = cleaned.purchase_orders.groupby("item_code")["remaining_base"].sum()
    assert incoming["SHR-2630"] == 500
    assert incoming["HAD-LOIN"] == 200


def test_drop_exact_duplicates_keeps_near_duplicates() -> None:
    raw = pd.DataFrame(
        {"po_no": ["P1", "P1", "P1"], "line_no": ["1", "1", "1"], "item_code": ["A", "A", "A"],
         "qty_ordered": ["10", "10", "11"], "uom": ["CS", "CS", "CS"]}
    )
    kept, issues = drop_exact_duplicates(raw)
    assert len(kept) == 2
    assert issues[0].row_count == 1


@pytest.mark.parametrize(
    ("status", "ordered", "received", "expected"),
    [("Open", 1000, 600, 400), ("Open", 500, 0, 500), ("Open", 100, 120, 0),
     ("Closed", 450, 428, 0), ("Received", 100, 100, 0), ("Cancelled", 300, 0, 0)],
)
def test_remaining_quantity(status: str, ordered: float, received: float, expected: float) -> None:
    assert remaining_quantity(status, ordered, received) == expected


def test_partial_po_counts_only_balance(cleaned) -> None:
    line = po_line(cleaned, "PO-260376")
    assert line["item_code"] == "PAN-0709"
    assert line["remaining_base"] == 400
    assert line["is_open"]


def test_only_open_lines_are_incoming(cleaned) -> None:
    pos = cleaned.purchase_orders
    assert (pos.loc[pos["status"] != "Open", "remaining_base"] == 0).all()
    assert set(pos.loc[pos["is_open"], "status"]) == {"Open"}


def test_past_due_pos_are_still_on_the_water(cleaned) -> None:
    past_due = cleaned.purchase_orders[cleaned.purchase_orders["is_past_due"]]
    assert set(past_due["po_no"]) == {"PO-260376", "PO-260394", "PO-260407"}
    for line in past_due.itertuples():
        assert line.remaining_base > 0
        assert line.estimated_eta >= date(2026, 11, 30)
    assert po_line(cleaned, "PO-260394")["remaining_base"] == 800
    assert po_line(cleaned, "PO-260407")["remaining_base"] == 300


def test_is_past_due() -> None:
    assert is_past_due("Open", date(2026, 10, 5), AS_OF_DATE)
    assert not is_past_due("Open", date(2026, 11, 23), AS_OF_DATE)
    assert not is_past_due("Received", date(2026, 10, 5), AS_OF_DATE)


def test_estimate_eta_past_due_uses_floor_of_two_weeks() -> None:
    estimate = estimate_eta("BXE", date(2026, 8, 10), date(2026, 10, 5), 84, True, AS_OF_DATE)
    assert estimate.eta == date(2026, 11, 30)


def test_estimate_eta_past_due_uses_lead_time_if_later() -> None:
    # Sep 1 + 84 days = Nov 24, which is before today + 14 (Nov 30) -> Nov 30.
    floor = estimate_eta("BXE", date(2026, 9, 1), date(2026, 10, 27), 84, True, AS_OF_DATE)
    assert floor.eta == date(2026, 11, 30)
    # Sep 20 + 84 days = Dec 13, later than the floor -> Dec 13.
    later = estimate_eta("BXE", date(2026, 9, 20), date(2026, 11, 15), 84, True, AS_OF_DATE)
    assert later.eta == date(2026, 12, 13)


def test_estimate_eta_bien_xanh_ignores_vendor_date() -> None:
    estimate = estimate_eta("BXE", date(2026, 11, 2), date(2026, 12, 28), 84, False, AS_OF_DATE)
    assert estimate.eta == date(2027, 1, 25)


def test_estimate_eta_trusts_other_vendors() -> None:
    estimate = estimate_eta("MNP", date(2026, 11, 9), date(2026, 11, 23), 14, False, AS_OF_DATE)
    assert estimate.eta == date(2026, 11, 23)


def test_lb_po_lines_converted_to_cases(cleaned) -> None:
    lob = cleaned.purchase_orders[(cleaned.purchase_orders["item_code"] == "LOB-T56") & (cleaned.purchase_orders["uom"] == "LB")]
    assert len(lob) == 2
    assert sorted(lob["qty_ordered_base"].tolist()) == [80.0, 90.0]
    pol = po_line(cleaned, "PO-260442")
    assert pol["base_uom"] == "LB" and pol["remaining_base"] == 18000
