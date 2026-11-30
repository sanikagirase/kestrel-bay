"""Application configuration and business constants.

Every date calculation in the app is anchored to ``AS_OF_DATE``. Never call
``date.today()`` or ``datetime.now()`` anywhere else: the demo data is a frozen
export, and the README says to treat Monday 2026-11-16 as today.
"""

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# --- The one and only "today" -------------------------------------------------
AS_OF_DATE: date = date(2026, 11, 16)
"""Monday of the demo. All run-out, expiry and lead-time math uses this."""

SNAPSHOT_DATE: date = date(2026, 11, 15)
"""The on-hand snapshot we trust (the export sometimes has two nights; we keep the latest)."""

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = BACKEND_DIR.parent / "data"


class Settings(BaseSettings):
    """Environment-driven settings (DATABASE_URL etc.). See backend/.env.example."""

    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    database_url: str = "postgresql+psycopg://kestrel:kestrel@localhost:5432/kestrel"
    allowed_origins: str = "http://localhost:5173"
    allowed_origin_regex: str = ""
    """Optional, e.g. ``https://kestrel-bay-.*\\.vercel\\.app`` to allow Vercel preview deploys."""
    app_passcode: str = ""
    data_dir: Path = DEFAULT_DATA_DIR

    @property
    def allowed_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]

    @property
    def sqlalchemy_url(self) -> str:
        """Neon/Render hand out ``postgres://`` or ``postgresql://`` URLs; we use the psycopg 3 driver."""
        url = self.database_url
        if url.startswith("postgres://"):
            url = "postgresql://" + url[len("postgres://"):]
        if url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://"):]
        return url


settings = Settings()


# --- Locations (Walt: "If I can't sell it, it isn't inventory.") -------------
SELLABLE_LOCATIONS: frozenset[str] = frozenset({"NB", "PVD", "HCS"})
HOLD_LOCATION = "QA-HOLD"
DAMAGED_LOCATION = "DAMAGED"
HARBOR_LOCATION = "HCS"

# --- Business thresholds -------------------------------------------------------
SHELF_LIFE_LINE_DAYS = 182
"""Dana: "nobody will take it with less than six months left." 6 months ~ 182 days."""

INACTIVE_AFTER_DAYS = 90
"""No invoiced sales for this long -> likely inactive; don't suggest reordering."""

FORECAST_WEEKS = 26
ORDER_CYCLE_WEEKS = 4
ORDER_SOON_WINDOW_DAYS = 14
EXCESS_COVER_EXTRA_WEEKS = 12
PAST_DUE_MIN_DAYS_OUT = 14
"""A past-due open PO is still on the water; assume it is at least two weeks away."""

OUTLIER_MULTIPLIER = 5.0
"""A single line > 5x the item's median weekly demand from a non-core customer is a one-off."""

CORE_CUSTOMER_TYPES: frozenset[str] = frozenset({"RESTAURANT", "GROCERY"})

DEFAULT_HARBOR_COST_PER_PALLET_MONTH = 25.0
DEFAULT_CASES_PER_PALLET = 50
CATCH_WEIGHT_LBS_PER_CASE = 40.0
"""Assumed case weight for catch-weight salmon sides (no pack weight in BlueTide); only used for pallet counts."""


@dataclass(frozen=True)
class VendorLeadTimeSeed:
    """Lead time Dana actually uses, seeded into the editable vendor settings table."""

    lead_time_days: int | None
    safety_days: int
    is_reorder_vendor: bool
    source_note: str


VENDOR_LEAD_TIME_SEEDS: dict[str, VendorLeadTimeSeed] = {
    "BXE": VendorLeadTimeSeed(
        84, 14, True,
        "Dana: Vietnam is 10-12 weeks now (system still says 8). Using 12 weeks + 2 weeks safety for imports.",
    ),
    "AFS": VendorLeadTimeSeed(
        42, 14, True,
        "Dana: Chile is about six weeks, not in the system. 2 weeks safety for imports.",
    ),
    "MNP": VendorLeadTimeSeed(
        14, 7, True,
        "Dana: Canada is about two weeks; 'Canada, less' safety stock.",
    ),
    "ASP": VendorLeadTimeSeed(
        28, 7, True,
        "Not discussed. Keeping the system's 28 days as an assumption.",
    ),
    "DLC": VendorLeadTimeSeed(
        21, 7, True,
        "System says '2-3 wks'; using the upper end (21 days).",
    ),
    "OCN": VendorLeadTimeSeed(
        None, 0, False,
        "Old vendor (\"Oceanic Trading Corp (old)\"). Not a reorder source.",
    ),
    "HCS": VendorLeadTimeSeed(
        None, 0, False,
        "Harbor Cold Storage is the overflow warehouse, not a supplier.",
    ),
    "BBD": VendorLeadTimeSeed(
        None, 0, False,
        "Fresh day boats. Out of scope (Dana: 'I don't need help with it').",
    ),
}

STALE_EXPECTED_DATE_VENDORS: frozenset[str] = frozenset({"BXE"})
"""Vendors whose PO expected_date was computed from a stale lead time; we re-derive ETA."""

# --- Forecast ------------------------------------------------------------------
LENT_SEASONS: dict[int, tuple[date, date]] = {
    2026: (date(2026, 2, 18), date(2026, 4, 5)),
    2027: (date(2027, 2, 10), date(2027, 3, 28)),
}
"""(Ash Wednesday, Easter Sunday). Dana: "Lent is huge, from late February to Easter."
Lent 2027 starts 8 days earlier than 2026, so last year's Lent weeks are shifted ~1 week earlier."""

LENT_CATEGORIES: frozenset[str] = frozenset({"Groundfish"})
"""Dana: "Cod, haddock, pollock, anything white." In the data only Groundfish spikes in Lent
(about 2x); pangasius and tilapia don't, so the shift is applied to Groundfish only."""

HOLIDAY_CATEGORIES: frozenset[str] = frozenset({"Shrimp", "Crab", "Lobster"})
"""Dana: "Then the holidays are crab, shrimp and lobster tails." Used for wording only;
the forecast itself just repeats last year's calendar weeks."""

HOLIDAY_WINDOW: tuple[tuple[int, int], tuple[int, int]] = ((11, 16), (1, 17))
"""(month, day) range treated as the holiday season. These weeks are left out when
estimating an item's 'normal' week for stockout imputation."""

STOCKOUT_MIN_SELLING_SHARE = 0.8
"""Only items that sell in at least 80% of weeks can have a stockout detected."""
STOCKOUT_LOW_FRACTION = 0.1
"""A week at or below 10% of the item's median week counts as (near) zero."""
STOCKOUT_MAX_RUN_WEEKS = 8
"""Longer gaps are something else (e.g. a discontinued item), not a stockout."""
IMPUTATION_WINDOW_WEEKS = 8
"""Weeks either side of a stockout used to estimate the item's normal week."""
SMOOTHING_WINDOW_WEEKS = 3
TREND_COMPARISON_WEEKS = 8

OPEN_ORDERS_CONSUME_FORECAST = True
"""How open customer orders combine with forecast demand in the projection.

True (default): each week consumes max(forecast, booked orders). Booked orders are part
of the demand the forecast already predicts (last year's invoiced sales include
orders that were booked ahead), so adding both would double count; but a booking
larger than the forecast (SHR-1620's 120 cs on Dec 14) still counts in full.
False: subtract both, literally "on hand + incoming - open orders - forecast".
"""
