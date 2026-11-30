import pytest

from app.cleaning.vendors import fix_mojibake, parse_lead_time_days


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("56", 56), ("14", 14), ("2-3 wks", 21), ("3 wks", 21), ("", None), (None, None), ("soon", None)],
)
def test_parse_lead_time_days(raw: str | None, expected: int | None) -> None:
    assert parse_lead_time_days(raw) == expected


def test_fix_mojibake() -> None:
    assert fix_mojibake("Austral FrÃ­o SA") == "Austral Frío SA"
    assert fix_mojibake("Bien Xanh Export Co.") == "Bien Xanh Export Co."


def test_lead_times_use_danas_numbers(cleaned) -> None:
    vendors = cleaned.vendors.set_index("vendor_code")
    expected = {"BXE": (56, 84, 14), "MNP": (14, 14, 7), "ASP": (28, 28, 7), "DLC": (21, 21, 7)}
    for code, (system, used, safety) in expected.items():
        assert vendors.loc[code, "system_lead_time_days"] == system
        assert vendors.loc[code, "lead_time_days"] == used
        assert vendors.loc[code, "safety_days"] == safety
    assert vendors.loc["AFS", "lead_time_days"] == 42
    assert vendors.loc["AFS", "vendor_name"] == "Austral Frío SA"


def test_non_suppliers_are_not_reorder_vendors(cleaned) -> None:
    vendors = cleaned.vendors.set_index("vendor_code")
    for code in ("OCN", "HCS", "BBD"):
        assert not vendors.loc[code, "is_reorder_vendor"]
