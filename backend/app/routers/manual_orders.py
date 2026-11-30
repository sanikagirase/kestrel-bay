"""Dana's inputs: "I've handled this" entries and PO ETA overrides.

Dana: "when I order from a vendor by phone, the PO doesn't go into BlueTide
until we get their confirmation, which can take a week ... I want to be able to
tell it 'I've handled this one.'" and "The quantities are right, the dates aren't."

Every write recomputes that item's projection before returning.
"""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import ManualOrder, PoEtaOverride, PurchaseOrderLine
from app.routers.items import get_item_or_404, purchase_orders
from app.schemas import EtaOverrideIn, ManualOrderIn, ManualOrderOut, ManualOrderPatch, PurchaseOrderOut
from app.services.analysis import recompute_projections

router = APIRouter(tags=["dana's inputs"])


def get_manual_order_or_404(session: Session, item_code: str, order_id: int) -> ManualOrder:
    entry = session.get(ManualOrder, order_id)
    if entry is None or entry.item_code != item_code:
        raise HTTPException(status_code=404, detail="Entry not found")
    return entry


@router.get("/api/items/{code}/manual-orders", response_model=list[ManualOrderOut])
def list_manual_orders(code: str, session: Session = Depends(get_session)) -> list[ManualOrder]:
    item = get_item_or_404(session, code)
    return list(session.scalars(select(ManualOrder).where(ManualOrder.item_code == item.item_code).order_by(ManualOrder.id)))


@router.post("/api/items/{code}/manual-orders", response_model=ManualOrderOut, status_code=status.HTTP_201_CREATED)
def create_manual_order(code: str, body: ManualOrderIn, session: Session = Depends(get_session)) -> ManualOrder:
    """Log an order not yet in BlueTide (adds stock on its ETA) or snooze the item until a date."""
    item = get_item_or_404(session, code)
    entry = ManualOrder(item_code=item.item_code, **body.model_dump())
    if entry.kind == "order" and not entry.vendor_code:
        entry.vendor_code = item.vendor_code
    session.add(entry)
    session.flush()
    recompute_projections(session, [item.item_code])
    session.commit()
    return entry


@router.patch("/api/items/{code}/manual-orders/{order_id}", response_model=ManualOrderOut)
def update_manual_order(code: str, order_id: int, body: ManualOrderPatch, session: Session = Depends(get_session)) -> ManualOrder:
    item = get_item_or_404(session, code)
    entry = get_manual_order_or_404(session, item.item_code, order_id)
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(entry, field, value)
    if entry.kind == "order" and (not entry.qty or not entry.eta):
        raise HTTPException(status_code=422, detail="An order needs a quantity and an ETA.")
    if entry.kind == "snooze" and not entry.snooze_until:
        raise HTTPException(status_code=422, detail="A snooze needs a 'snooze until' date.")
    session.flush()
    recompute_projections(session, [item.item_code])
    session.commit()
    return entry


@router.delete("/api/items/{code}/manual-orders/{order_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_manual_order(code: str, order_id: int, session: Session = Depends(get_session)) -> Response:
    item = get_item_or_404(session, code)
    entry = get_manual_order_or_404(session, item.item_code, order_id)
    session.delete(entry)
    session.flush()
    recompute_projections(session, [item.item_code])
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/api/purchase-orders/{po_no}/eta", response_model=PurchaseOrderOut)
def override_po_eta(po_no: str, body: EtaOverrideIn, session: Session = Depends(get_session)) -> PurchaseOrderOut:
    """Set Dana's own ETA for an open PO line; ``eta: null`` goes back to our estimate."""
    line = session.scalars(
        select(PurchaseOrderLine).where(PurchaseOrderLine.po_no == po_no.upper(), PurchaseOrderLine.line_no == body.line_no)
    ).first()
    if line is None:
        raise HTTPException(status_code=404, detail=f"{po_no} line {body.line_no} not found")
    if not line.is_open:
        raise HTTPException(status_code=409, detail=f"{po_no} is {line.status}; nothing incoming to re-date")

    override = session.get(PoEtaOverride, (line.po_no, line.line_no))
    if body.eta is None:
        if override is not None:
            session.delete(override)
    elif override is None:
        session.add(PoEtaOverride(po_no=line.po_no, line_no=line.line_no, eta=body.eta, note=body.note))
    else:
        override.eta = body.eta
        override.note = body.note
    session.flush()
    recompute_projections(session, [line.item_code])
    session.commit()

    item = get_item_or_404(session, line.item_code)
    return next(row for row in purchase_orders(session, item) if row.po_no == line.po_no and row.line_no == line.line_no)
