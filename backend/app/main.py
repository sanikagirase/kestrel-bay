"""FastAPI application: routers, CORS, health check and the optional shared passcode."""

from fastapi import Depends, FastAPI, Header, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.config import AS_OF_DATE, settings
from app.db import engine
from app.routers import dashboard, data_issues, items, manual_orders
from app.routers import settings as settings_router
from app.schemas import HealthOut


def require_passcode(x_passcode: str | None = Header(default=None)) -> None:
    """Simple shared passcode (not real auth). Disabled when APP_PASSCODE is empty."""
    if settings.app_passcode and x_passcode != settings.app_passcode:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Passcode required")


app = FastAPI(
    title="Kestrel Bay Inventory API",
    description="What to order and what we're stuck with, for Dana's Monday review.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origin_list,
    allow_origin_regex=settings.allowed_origin_regex or None,
    allow_methods=["*"],
    allow_headers=["*"],
)

protected = [Depends(require_passcode)]
app.include_router(dashboard.router, dependencies=protected)
app.include_router(items.router, dependencies=protected)
app.include_router(manual_orders.router, dependencies=protected)
app.include_router(settings_router.router, dependencies=protected)
app.include_router(data_issues.router, dependencies=protected)


@app.get("/health", response_model=HealthOut, tags=["health"])
def health() -> HealthOut:
    """Used by Render's health check and the UptimeRobot keep-alive ping."""
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return HealthOut(status="ok", as_of_date=AS_OF_DATE, database="ok")
