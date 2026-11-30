"""API tests against a throwaway SQLite database seeded from the real exports.

These double as the demo sanity checks listed in the README.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import DEFAULT_DATA_DIR
from app.db import Base, get_session
from app.main import app
from scripts.seed import read_raw_files, seed_session


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    db_path: Path = tmp_path_factory.mktemp("db") / "test.db"
    engine = create_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session, session.begin():
        seed_session(session, read_raw_files(DEFAULT_DATA_DIR))

    def override_session() -> Iterator[Session]:
        with factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    engine.dispose()


@pytest.fixture(scope="module")
def dashboard(client: TestClient) -> dict:
    response = client.get("/api/dashboard")
    assert response.status_code == 200
    return response.json()


def order_row(dashboard: dict, code: str) -> dict:
    rows = [row for row in dashboard["order_list"] if row["item_code"] == code]
    assert rows, f"{code} not on the order list"
    return rows[0]


# --- Demo sanity checks ------------------------------------------------------------


def test_shr_1620_has_december_risk_explanation(dashboard: dict) -> None:
    row = order_row(dashboard, "SHR-1620")
    assert row["status"] == "order_now"
    assert row["stockout_date"].startswith("2026-12")
    assert row["description"].startswith("WHITE SHRIMP 16/20")
    for phrase in ("Holiday demand", "120 cs booked for Dec 14", "Vietnam 12 wks", "80 cs on hold not counted"):
        assert phrase in row["reason"]


def test_crab_snw5_flagged_because_booked_equals_stock(dashboard: dict) -> None:
    row = order_row(dashboard, "CRAB-SNW5")
    assert row["status"] in ("order_now", "order_soon")
    assert "221 cs already booked vs 220 on hand" in row["reason"]


def test_chilean_salmon_tops_stuck_with_harbor_cost(dashboard: dict) -> None:
    top_two = [row["item_code"] for row in dashboard["stuck_list"][:2]]
    assert top_two == ["SAL-POR6", "SAL-POR8"]
    for row in dashboard["stuck_list"][:2]:
        assert row["harbor_monthly_cost"] > 0
        assert row["vendor"]["country"] == "Chile"
    codes = {row["item_code"] for row in dashboard["stuck_list"]}
    assert "TIL-FIL" in codes


def test_duplicate_po_lines_not_double_counted(client: TestClient) -> None:
    shr = client.get("/api/items/SHR-2630").json()
    had = client.get("/api/items/HAD-LOIN").json()
    assert sum(po["remaining_qty"] for po in shr["incoming_pos"]) == 500
    assert sum(po["remaining_qty"] for po in had["incoming_pos"]) == 200


def test_nothing_unsellable_counted(client: TestClient, dashboard: dict) -> None:
    codes = {row["item_code"] for row in dashboard["order_list"] + dashboard["stuck_list"]}
    assert not any(code.startswith(("ZZ", "FR-")) for code in codes)
    shr = client.get("/api/items/SHR-1620").json()
    assert shr["stock"]["sellable_total"] == 480
    assert sum(lot["qty"] for lot in shr["stock"]["on_hold"]) == 80
    assert {lot["location"] for lot in shr["stock"]["sellable"]} <= {"NB", "PVD", "HCS"}


def test_write_off_groups(dashboard: dict) -> None:
    assert {(r["item_code"], r["lot_no"]) for r in dashboard["expired_lots"]} == {
        ("SAL-POR8", "L250303-01"),
        ("SHR-4150", "L241202-01"),
    }
    assert {r["location"] for r in dashboard["dead_stock"]} == {"HCS"}
    assert all(r["item_code"].startswith("ZZ") for r in dashboard["dead_stock"])


def test_inactive_items_not_suggested_for_reorder(dashboard: dict) -> None:
    codes = {row["item_code"] for row in dashboard["order_list"]}
    assert not codes & {"PAN-1012", "SHR-6170", "TIL-FIL"}


# --- Endpoints ---------------------------------------------------------------------


def test_item_detail_shows_why(client: TestClient) -> None:
    detail = client.get("/api/items/shr-1620").json()
    assert detail["item"]["item_code"] == "SHR-1620"
    assert len(detail["weekly_sales"]) == 52
    assert [w["week"] for w in detail["weekly_sales"] if w["is_stockout"]] == ["2025-12-15", "2025-12-22", "2025-12-29"]
    april = [w for w in detail["weekly_sales"] if w["week"] == "2026-04-13"][0]
    assert april["excluded"]["outlier"] == 330
    assert len(detail["forecast"]) == len(detail["projection"]) == 26
    assert detail["order"]["order_arrives_if_placed_today"] == "2027-02-08"
    assert detail["breakdown"]


def test_manual_order_flows_into_projection(client: TestClient) -> None:
    before = client.get("/api/items/SHR-1620").json()["order"]
    created = client.post(
        "/api/items/SHR-1620/manual-orders",
        json={"kind": "order", "qty": 400, "eta": "2026-12-10", "note": "phoned Tuesday"},
    )
    assert created.status_code == 201
    after = client.get("/api/items/SHR-1620").json()["order"]
    assert after["handled_label"].startswith("Ordered 400")
    assert after["stockout_date"] != before["stockout_date"]

    entry_id = created.json()["id"]
    assert client.patch(f"/api/items/SHR-1620/manual-orders/{entry_id}", json={"qty": 50}).status_code == 200
    assert client.delete(f"/api/items/SHR-1620/manual-orders/{entry_id}").status_code == 204
    restored = client.get("/api/items/SHR-1620").json()["order"]
    assert restored["stockout_date"] == before["stockout_date"]
    assert restored["handled_label"] is None


def test_snooze_shows_badge(client: TestClient) -> None:
    created = client.post("/api/items/LOB-T56/manual-orders", json={"kind": "snooze", "snooze_until": "2026-11-30", "note": "talking to DLC"})
    assert created.status_code == 201
    dashboard = client.get("/api/dashboard").json()
    assert order_row(dashboard, "LOB-T56")["handled_label"] == "Snoozed until Nov 30"
    client.delete(f"/api/items/LOB-T56/manual-orders/{created.json()['id']}")


def test_manual_order_validation(client: TestClient) -> None:
    assert client.post("/api/items/SHR-1620/manual-orders", json={"kind": "order"}).status_code == 422
    assert client.post("/api/items/NOPE/manual-orders", json={"kind": "snooze", "snooze_until": "2026-12-01"}).status_code == 404


def test_po_eta_override(client: TestClient) -> None:
    response = client.patch("/api/purchase-orders/PO-260394/eta", json={"eta": "2026-12-20", "note": "per vendor"})
    assert response.status_code == 200
    assert response.json()["effective_eta"] == "2026-12-20"
    assert client.get("/api/items/SHR-2125").json()["incoming_pos"][0]["eta_override"] == "2026-12-20"
    cleared = client.patch("/api/purchase-orders/PO-260394/eta", json={"eta": None}).json()
    assert cleared["effective_eta"] == "2026-11-30"
    assert client.patch("/api/purchase-orders/PO-260101/eta", json={"eta": "2026-12-01"}).status_code == 409


def test_lead_time_change_reestimates_and_recomputes(client: TestClient) -> None:
    changed = client.patch("/api/settings", json={"vendors": [{"vendor_code": "BXE", "lead_time_days": 70}]}).json()
    assert changed["recomputed_items"] > 0
    shr_po = client.get("/api/items/SHR-1620").json()["incoming_pos"][0]
    assert shr_po["estimated_eta"] == "2027-01-11"
    client.patch("/api/settings", json={"vendors": [{"vendor_code": "BXE", "lead_time_days": 84}]})
    assert client.get("/api/items/SHR-1620").json()["incoming_pos"][0]["estimated_eta"] == "2027-01-25"


def test_settings_show_system_vs_used(client: TestClient) -> None:
    settings = client.get("/api/settings").json()
    vendors = {v["vendor_code"]: v for v in settings["vendors"]}
    assert (vendors["BXE"]["system_lead_time_days"], vendors["BXE"]["lead_time_days"]) == (56, 84)
    assert vendors["AFS"]["system_lead_time_days"] is None and vendors["AFS"]["lead_time_days"] == 42
    assert {s["key"] for s in settings["app"]} == {"harbor_cost_per_pallet_month", "cases_per_pallet"}


def test_harbor_rate_change_recomputes_all(client: TestClient) -> None:
    result = client.patch("/api/settings", json={"app": {"harbor_cost_per_pallet_month": 50}}).json()
    assert result["recomputed_items"] == 33
    salmon = [r for r in client.get("/api/dashboard").json()["stuck_list"] if r["item_code"] == "SAL-POR6"][0]
    assert salmon["harbor_monthly_cost"] == 21 * 50
    client.patch("/api/settings", json={"app": {"harbor_cost_per_pallet_month": 25}})


def test_data_issues_endpoint(client: TestClient) -> None:
    issues = client.get("/api/data-issues").json()
    by_code = {issue["code"]: issue for issue in issues["issues"]}
    assert by_code["sales.samples"]["row_count"] == 104
    assert by_code["po.exact_duplicates"]["quantity"] == 700
    assert len(issues["questions_for_dana"]) == 4


def test_dashboard_filters(client: TestClient) -> None:
    salmon = client.get("/api/dashboard", params={"category": "Salmon"}).json()
    assert all(row["category"] == "Salmon" for row in salmon["order_list"] + salmon["stuck_list"])
    search = client.get("/api/dashboard", params={"q": "16/20"}).json()
    assert [row["item_code"] for row in search["order_list"]] == ["SHR-1620"]


def test_health(client: TestClient) -> None:
    assert client.get("/health").json()["status"] == "ok"
