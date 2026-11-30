"""GET/PATCH /api/settings: lead times, safety stock, Harbor assumptions, trend multipliers.

Walt: "Half of what we actually know lives in Dana's head, not the system."
This is where it gets written down. Changes recompute only the affected items:
a vendor change -> that vendor's items (and their PO ETAs); a Harbor/pallet
change -> all items; a trend change -> that item.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import AppSetting, Item, ItemForecastRecord, ItemSetting, Vendor, VendorSetting
from app.schemas import (
    AppSettingOut,
    ItemTrendOut,
    PackSizeReviewOut,
    SettingsOut,
    SettingsPatch,
    VendorSettingOut,
)
from app.services.analysis import item_codes_for_vendor, recompute_projections, reestimate_po_etas

router = APIRouter(prefix="/api/settings", tags=["settings"])


def build_settings(session: Session, recomputed: int = 0) -> SettingsOut:
    vendor_settings = {row.vendor_code: row for row in session.scalars(select(VendorSetting))}
    vendors: list[VendorSettingOut] = []
    for vendor in session.scalars(select(Vendor).order_by(Vendor.vendor_code)):
        setting = vendor_settings.get(vendor.vendor_code)
        vendors.append(
            VendorSettingOut(
                vendor_code=vendor.vendor_code,
                vendor_name=vendor.vendor_name,
                country=vendor.country,
                system_lead_time_raw=vendor.system_lead_time_raw,
                system_lead_time_days=vendor.system_lead_time_days,
                lead_time_days=setting.lead_time_days if setting else None,
                safety_days=setting.safety_days if setting else 0,
                is_reorder_vendor=setting.is_reorder_vendor if setting else False,
                note=setting.note if setting else None,
            )
        )
    vendors.sort(key=lambda row: (not row.is_reorder_vendor, row.vendor_code))

    trends = {row.item_code: row.trend_multiplier for row in session.scalars(select(ItemSetting))}
    forecasts = {row.item_code: row.trend or {} for row in session.scalars(select(ItemForecastRecord))}
    items = list(session.scalars(select(Item).order_by(Item.category, Item.item_code)))
    item_rows = [
        ItemTrendOut(
            item_code=item.item_code,
            description=item.description,
            category=item.category,
            trend_multiplier=trends.get(item.item_code, 1.0),
            recent_total=forecasts[item.item_code].get("recent_total"),
            last_year_total=forecasts[item.item_code].get("last_year_total"),
            overlap_weeks=forecasts[item.item_code].get("overlap_weeks"),
        )
        for item in items if item.item_code in forecasts
    ]
    review = [
        PackSizeReviewOut(
            item_code=item.item_code,
            description=item.description,
            pack_size=item.pack_size,
            status=item.status,
            note="Dead ZZ item; no action needed." if item.status == "dead" else "Can't convert cases <-> pounds until fixed.",
        )
        for item in items if not item.pack_size_parsed
    ]
    app = [AppSettingOut.model_validate(row) for row in session.scalars(select(AppSetting).order_by(AppSetting.key))]
    return SettingsOut(vendors=vendors, app=app, items=item_rows, pack_size_review=review, recomputed_items=recomputed)


@router.get("", response_model=SettingsOut)
def get_settings(session: Session = Depends(get_session)) -> SettingsOut:
    return build_settings(session)


@router.patch("", response_model=SettingsOut)
def update_settings(body: SettingsPatch, session: Session = Depends(get_session)) -> SettingsOut:
    affected: set[str] = set()
    recompute_all = False

    for change in body.vendors:
        setting = session.get(VendorSetting, change.vendor_code.upper())
        if setting is None:
            raise HTTPException(status_code=404, detail=f"Vendor {change.vendor_code} not found")
        fields = change.model_dump(exclude_unset=True, exclude={"vendor_code"})
        for field, value in fields.items():
            setattr(setting, field, value)
        session.flush()
        if "lead_time_days" in fields:
            reestimate_po_etas(session, setting.vendor_code)
        affected.update(item_codes_for_vendor(session, setting.vendor_code))

    for key, value in body.app.items():
        setting = session.get(AppSetting, key)
        if setting is None:
            raise HTTPException(status_code=404, detail=f"Setting {key} not found")
        if value <= 0:
            raise HTTPException(status_code=422, detail=f"{setting.label} must be greater than zero")
        setting.value = value
        recompute_all = True

    for change in body.items:
        code = change.item_code.strip().upper()
        if session.get(Item, code) is None:
            raise HTTPException(status_code=404, detail=f"Item {change.item_code} not found")
        setting = session.get(ItemSetting, code)
        if setting is None:
            session.add(ItemSetting(item_code=code, trend_multiplier=change.trend_multiplier))
        else:
            setting.trend_multiplier = change.trend_multiplier
        affected.add(code)

    session.flush()
    recomputed = 0
    if recompute_all:
        recomputed = recompute_projections(session)
    elif affected:
        recomputed = recompute_projections(session, sorted(affected))
    session.commit()
    return build_settings(session, recomputed)
