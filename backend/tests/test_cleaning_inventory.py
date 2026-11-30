from datetime import date

import pytest

from tests.conftest import issue_by_code


def lot(cleaned, item_code: str, lot_no: str):
    rows = cleaned.lots[(cleaned.lots["item_code"] == item_code) & (cleaned.lots["lot_no"] == lot_no)]
    assert len(rows) == 1, f"{item_code} {lot_no}"
    return rows.iloc[0]


def sellable_total(cleaned, item_code: str) -> float:
    lots = cleaned.lots
    return float(lots[(lots["item_code"] == item_code) & lots["is_sellable"]]["qty_base"].sum())


def test_only_latest_snapshot_is_used(cleaned) -> None:
    assert set(cleaned.lots["snapshot_date"]) == {date(2026, 11, 15)}
    assert issue_by_code(cleaned, "inventory.older_snapshot").row_count == 115


def test_zero_quantity_lots_dropped(cleaned) -> None:
    assert (cleaned.lots["qty"] != 0).all()
    assert issue_by_code(cleaned, "inventory.zero_qty").row_count == 8


def test_lb_lots_on_case_items_converted(cleaned) -> None:
    cal = lot(cleaned, "CAL-RING", "L261005-02")
    assert cal["qty"] == 132 and cal["uom"] == "LB"
    assert cal["qty_base"] == pytest.approx(10.0)
    assert cal["unit_cost_base"] == pytest.approx(2.71 * 13.2)
    assert lot(cleaned, "LOB-T56", "L261027-01")["qty_base"] == pytest.approx(22.0)
    assert lot(cleaned, "LOB-T56", "L261103-01")["qty_base"] == pytest.approx(16.0)


def test_hold_is_separate_and_not_sellable(cleaned) -> None:
    hold = cleaned.lots[cleaned.lots["stock_class"] == "hold"]
    by_item = hold.groupby("item_code")["qty_base"].sum().to_dict()
    assert by_item == {"SHR-1620": 80, "HAD-FIL": 300, "CRAB-SNW8": 40}
    assert not hold["is_sellable"].any()


def test_damaged_never_sellable(cleaned) -> None:
    damaged = cleaned.lots[cleaned.lots["location"] == "DAMAGED"]
    assert len(damaged) == 5
    assert (damaged["stock_class"] == "damaged").all()
    assert not damaged["is_sellable"].any()


def test_expired_lots_are_write_offs(cleaned) -> None:
    expired = cleaned.lots[cleaned.lots["stock_class"] == "expired"]
    assert set(zip(expired["item_code"], expired["lot_no"])) == {
        ("SHR-4150", "L241202-01"),
        ("SAL-POR8", "L250303-01"),
    }
    assert not expired["is_sellable"].any()


def test_zz_stock_is_dead_stock_at_harbor(cleaned) -> None:
    dead = cleaned.lots[cleaned.lots["item_code"].str.startswith("ZZ")]
    assert len(dead) == 4
    assert (dead["stock_class"] == "dead").all()
    assert set(dead["location"]) == {"HCS"}


def test_adjustments_are_netted_into_sellable(cleaned) -> None:
    adjustments = cleaned.lots[cleaned.lots["is_adjustment"]]
    assert dict(zip(adjustments["item_code"], adjustments["qty_base"])) == {
        "COD-FIL": -2,
        "POL-BLK": -40.5,
        "SHR-2630": -6,
    }
    assert adjustments["is_sellable"].all()
    cod = cleaned.lots[(cleaned.lots["item_code"] == "COD-FIL") & ~cleaned.lots["is_adjustment"] & cleaned.lots["is_sellable"]]
    assert sellable_total(cleaned, "COD-FIL") == pytest.approx(cod["qty_base"].sum() - 2)


def test_no_excluded_stock_counted_as_sellable(cleaned) -> None:
    sellable = cleaned.lots[cleaned.lots["is_sellable"]]
    assert not sellable["item_code"].str.startswith("ZZ").any()
    assert not sellable["item_code"].str.startswith("FR-").any()
    assert set(sellable["location"]) <= {"NB", "PVD", "HCS"}
    assert set(sellable["stock_class"]) == {"sellable", "adjustment"}


def test_shr_1620_sellable_excludes_hold(cleaned) -> None:
    lots = cleaned.lots[cleaned.lots["item_code"] == "SHR-1620"]
    sellable = lots[lots["is_sellable"]]["qty_base"].sum()
    everything = lots["qty_base"].sum()
    assert everything - sellable == pytest.approx(80)
