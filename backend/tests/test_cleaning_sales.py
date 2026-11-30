from datetime import date

import pandas as pd

from app.cleaning.sales import flag_outliers, week_start
from tests.conftest import issue_by_code


def reason_count(cleaned, reason: str) -> int:
    return int((cleaned.sales["exclusion_reason"] == reason).sum())


def test_sample_lines_excluded(cleaned) -> None:
    assert reason_count(cleaned, "sample") == 104
    samples = cleaned.sales[cleaned.sales["exclusion_reason"] == "sample"]
    assert (samples["ext_price"] == 0).all()
    assert samples["order_no"].str.startswith("SO-").all()


def test_credit_memos_excluded_not_netted(cleaned) -> None:
    assert reason_count(cleaned, "credit") == 76
    credits = cleaned.sales[cleaned.sales["exclusion_reason"] == "credit"]
    assert credits["order_no"].str.startswith("CM-").all()
    assert (credits["qty"] < 0).all()
    assert (cleaned.sales.loc[cleaned.sales["is_demand"], "qty"] > 0).all()
    assert issue_by_code(cleaned, "sales.credit_memos").question_for_dana


def test_internal_transfers_excluded(cleaned) -> None:
    assert reason_count(cleaned, "transfer") == 378
    transfers = cleaned.sales[cleaned.sales["exclusion_reason"] == "transfer"]
    assert set(transfers["customer_code"]) == {"INT01"}


def test_cruise_order_caught_by_general_outlier_rule(cleaned) -> None:
    outliers = cleaned.sales[cleaned.sales["exclusion_reason"] == "outlier"]
    assert set(outliers["order_no"]) == {"SO-245503"}
    assert dict(zip(outliers["item_code"], outliers["qty"])) == {"SHR-1620": 330, "SHR-2125": 240}
    assert set(outliers["customer_code"]) == {"CRU01"}


def test_cancelled_and_open_are_not_demand(cleaned) -> None:
    assert reason_count(cleaned, "cancelled") == 294
    assert reason_count(cleaned, "open_order") == 180
    open_orders = cleaned.sales[cleaned.sales["exclusion_reason"] == "open_order"]
    assert open_orders["ship_date"].min() == date(2026, 11, 16)
    assert open_orders["ship_date"].max() == date(2026, 12, 15)


def test_open_orders_examples(cleaned) -> None:
    open_orders = cleaned.sales[cleaned.sales["exclusion_reason"] == "open_order"]
    by_item = open_orders.groupby("item_code")["qty_base"].sum()
    assert by_item["CRAB-SNW5"] == 221
    assert by_item["SHR-1620"] == 201
    shr = open_orders[(open_orders["item_code"] == "SHR-1620") & (open_orders["ship_date"] == date(2026, 12, 14))]
    assert shr["qty_base"].sum() == 120


def test_demand_is_invoiced_positive_frozen_only(cleaned) -> None:
    demand = cleaned.sales[cleaned.sales["is_demand"]]
    assert (demand["status"] == "INVOICED").all()
    assert (demand["ext_price"] > 0).all()
    assert not demand["item_code"].str.startswith(("FR-", "ZZ")).any()
    assert set(demand["customer_type"]) <= {"RESTAURANT", "GROCERY"}


def test_us_format_dates_parsed(cleaned) -> None:
    assert issue_by_code(cleaned, "sales.us_dates").row_count == 51
    assert cleaned.sales["ship_date"].notna().all()
    assert cleaned.sales["ship_date"].min() >= date(2025, 11, 1)


def test_every_line_is_accounted_for(cleaned, raw_frames) -> None:
    assert len(cleaned.sales) == len(raw_frames["sales"])


def test_week_start_is_monday() -> None:
    weeks = week_start(pd.Series([date(2026, 11, 16), date(2026, 11, 22), date(2026, 11, 23)]))
    assert weeks.dt.date.tolist() == [date(2026, 11, 16), date(2026, 11, 16), date(2026, 11, 23)]


def _lines(rows: list[tuple[str, str, float, str]]) -> pd.DataFrame:
    frame = pd.DataFrame(rows, columns=["item_code", "week", "qty_base", "customer_type"])
    frame["week_start"] = pd.to_datetime(frame["week"]).dt.date
    frame["exclusion_reason"] = None
    return frame


def test_outlier_rule_keeps_big_restaurant_orders() -> None:
    weekly = [("X", f"2026-01-{day:02d}", 10.0, "RESTAURANT") for day in (5, 12, 19, 26)]
    lines = _lines(weekly + [("X", "2026-02-02", 200.0, "RESTAURANT"), ("X", "2026-02-09", 200.0, "CRUISE")])
    flags = flag_outliers(lines)
    assert flags.tolist() == [False, False, False, False, False, True]


def test_outlier_rule_ignores_moderate_non_core_orders() -> None:
    weekly = [("X", f"2026-01-{day:02d}", 10.0, "RESTAURANT") for day in (5, 12, 19, 26)]
    lines = _lines(weekly + [("X", "2026-02-09", 40.0, "CRUISE")])
    assert not flag_outliers(lines).any()
