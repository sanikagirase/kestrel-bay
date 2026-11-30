from datetime import date, timedelta

from app.forecast.explain import ExplainFacts, calculation_breakdown, order_reason
from app.forecast.projection import Booking, ItemContext, Lot, Supply, analyze_item

AS_OF = date(2026, 11, 16)


def shrimp_context() -> ItemContext:
    forecast = [(AS_OF + timedelta(weeks=i), 100.0 if i in (3, 4) else 55.0) for i in range(26)]
    return ItemContext(
        item_code="SHR-X", base_uom="CS", lbs_per_case=20.0, reorderable=True, not_reorderable_reason=None,
        lead_time_days=84, safety_days=14,
        sellable_lots=[Lot("NB", "L1", 300.0, date(2028, 5, 1), 90.0)],
        supplies=[Supply("po", "PO-260443", 600.0, date(2027, 1, 25))],
        bookings=[Booking(date(2026, 12, 14), 120.0, "G01")],
        forecast=forecast,
    )


def facts(**overrides) -> ExplainFacts:
    values = dict(
        vendor_name="Bien Xanh Export Co.", country="Vietnam", system_lead_time_days=56, category="Shrimp",
        hold_qty=80.0, recent_weekly_avg=57.0, past_due_references=frozenset(), supply_etas_original={},
    )
    values.update(overrides)
    return ExplainFacts(**values)


def test_order_reason_reads_like_dana_would_say_it() -> None:
    context = shrimp_context()
    reason = order_reason(context, analyze_item(context, AS_OF), facts())
    assert reason.startswith("Out ~Dec ")
    assert "Next PO arrives ~Jan 25 (Vietnam 12 wks)." in reason
    assert "120 cs booked for Dec 14." in reason
    assert "Holiday demand" in reason
    assert "80 cs on hold not counted." in reason
    assert "An order placed today lands ~Feb 8, after the run-out." in reason


def test_past_due_po_is_called_out() -> None:
    context = shrimp_context()
    result = analyze_item(context, AS_OF)
    reason = order_reason(
        context, result,
        facts(past_due_references=frozenset({"PO-260443"}), supply_etas_original={"PO-260443": date(2026, 10, 5)}),
    )
    assert "PO-260443 is past due (vendor said Oct 5), still on the water" in reason


def test_breakdown_lists_every_input() -> None:
    context = shrimp_context()
    labels = [line["label"] for line in calculation_breakdown(context, analyze_item(context, AS_OF), facts())]
    for expected in ("Sellable on hand", "On QA hold (not counted)", "Incoming POs", "Open customer orders",
                     "Lead time", "Safety stock", "Run-out date", "Order status", "Suggested order"):
        assert expected in labels


def test_breakdown_shows_system_vs_used_lead_time() -> None:
    context = shrimp_context()
    lines = {line["label"]: line for line in calculation_breakdown(context, analyze_item(context, AS_OF), facts())}
    assert lines["Lead time"]["value"] == "84 days"
    assert "BlueTide says 56" in lines["Lead time"]["detail"]
