# Kestrel Bay Inventory

One screen for Dana's Monday morning: **what do I need to order**, and **what am I stuck with**. Click any item to see why.

- **Live app:** https://kestrel-bay-zeta.vercel.app
- **API:** https://kestrel-bay-api-d23b.onrender.com, with interactive docs at [/docs](https://kestrel-bay-api-d23b.onrender.com/docs) and a health check at [/health](https://kestrel-bay-api-d23b.onrender.com/health). It's on Render's free tier, so the first request after an idle spell can take ~30–60 s while the server wakes.
- "Today" is **Monday 2026-11-16** (`AS_OF_DATE` in [backend/app/config.py](backend/app/config.py)). The system clock is never used. The assignment brief is in [docs/ASSIGNMENT.md](docs/ASSIGNMENT.md), and the call is in [kickoff-call-transcript.md](kickoff-call-transcript.md).

## What it does

| Dana said | The app |
|---|---|
| "what I'm going to run out of" | **Order now / soon.** Projects sellable stock week by week (on hand + open POs + her own orders − bookings − forecast) and flags anything that runs out before an order placed today could land, plus safety stock. |
| "what I'm sitting on too much of" | **Stuck with.** Lots inside the 6-month line, lots that will cross it before they sell (FIFO), and excess cover. Sorted by $ at risk, with Harbor storage cost. |
| "I want to click in and see … why" | **Item page.** Lots by location, 52 weeks of sales (excluded lines and stockout weeks visible), the forecast, the projected stock line, POs, bookings, and every number in the formula. |
| "tell it 'I've handled this one'" | **I've handled this.** Log a phone order (qty + ETA) or snooze an item. Saved in Postgres; the projection updates immediately. |
| "the dates aren't [right]" | **PO ETAs.** Past-due open POs are re-estimated, and Dana can override any ETA. |
| real lead times "live in Dana's head" | **Settings.** Lead time and safety stock per vendor (BlueTide value vs used value), Harbor assumptions, trend multipliers, and a full **Data issues** list. |

## 2-minute demo walkthrough

1. **Open `/`.** The header reads "As of Sun Nov 15 snapshot · Mon Nov 16, 2026". The summary strip says **"4 to order now · $125k at risk in salmon."**
2. **Order now: White Shrimp 16/20 (SHR-1620).** "Out ~Dec 22. Next PO arrives ~Jan 25 (Vietnam 12 wks). 120 cs booked for Dec 14. Holiday demand peaks ~106 cs/wk… An order placed today lands ~Feb 8. 80 cs on hold not counted." This is last December's stockout again, flagged in time.
3. **Click it.** The sales chart shows last year's Dec 15 – Jan 4 zeros in orange as *estimated* demand: we were out, not unpopular. The forecast copies that holiday level. The projection line drops into the red "Short" band before the "order placed today" line.
4. **Click "+ Log an order or snooze".** Enter 400 cs arriving Dec 10 and save. The item turns OK and the Monday row gets a "Handled" badge. Remove the entry to undo.
5. **Order soon: Snow Crab 5-8oz.** "221 cs already booked vs 220 on hand." Marco has sold the whole building.
6. **Stuck with: Atlantic salmon 6oz.** $81k inside the 6-month line, 1,050 cs at Harbor (~21 pallets, ~$525/month). SAL-POR8 is next.
7. **Settings.** Bien Xanh: BlueTide says 56 days, we use 84. Change it and the affected items recalculate. Scroll to **Data issues**: 104 samples, 76 credits, 378 transfers and the cruise order excluded, and 2 duplicate PO lines (700 cs) dropped. Four questions for Dana are at the top.

## Run it locally

Prerequisites: Python 3.11+, Node 20+, and Docker (for Postgres) or any Postgres URL.

```bash
cp backend/.env.example backend/.env         # DATABASE_URL defaults to the docker-compose Postgres
cp frontend/.env.example frontend/.env.local # VITE_API_URL=http://localhost:8000
make install   # venv + pip install + npm install
make db        # docker compose up -d postgres
make migrate   # alembic upgrade head
make seed      # python -m scripts.seed: raw + cleaned tables, forecasts, projections (~2 s)
make test      # pytest (183 tests)
make dev       # FastAPI on :8000 (reload) + Vite on :5173
```

Without `make` (e.g. on Windows), run the equivalents from `backend/`: `alembic upgrade head`, `python -m scripts.seed`, `pytest`, `uvicorn app.main:app --reload`. From `frontend/`: `npm run dev`. With no Postgres at all, `DATABASE_URL=sqlite:///./local.db` also works for local tinkering; the schema is portable.

## Deploy (Neon + Render + Vercel, all free tiers)

1. **GitHub.** Push this repo.
2. **Neon.** Create a project and copy the connection string (`postgresql://…?sslmode=require`).
3. **Seed Neon once, from your machine:**
   ```bash
   cd backend
   DATABASE_URL='postgresql://…neon.tech/neondb?sslmode=require' alembic upgrade head
   DATABASE_URL='postgresql://…neon.tech/neondb?sslmode=require' python -m scripts.seed
   ```
   (PowerShell: `$env:DATABASE_URL='…'` first.) Reseeding later is safe: Dana's lead times, Harbor settings, manual orders and ETA overrides are kept.
4. **Render.** New → Blueprint → this repo. [render.yaml](render.yaml) sets root `backend/`, build `pip install -r requirements.txt`, start `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`, and health check `/health`. Set the env vars `DATABASE_URL` (Neon), `ALLOWED_ORIGINS` (your Vercel URL, e.g. `https://kestrel-bay.vercel.app`) and, optionally, `APP_PASSCODE`. To allow Vercel preview URLs too, set `ALLOWED_ORIGIN_REGEX=https://kestrel-bay-.*\.vercel\.app`.
5. **Vercel.** New Project → this repo → **Root Directory `frontend`** (Vite is auto-detected). Set the env var `VITE_API_URL=https://<your-api>.onrender.com` (no trailing slash). [frontend/vercel.json](frontend/vercel.json) rewrites every path to `index.html`, so `/item/SHR-1620` works on refresh.
6. **Keep Render awake (UptimeRobot).** The free Render service sleeps after 15 idle minutes and takes ~30–60 s to wake. At [uptimerobot.com](https://uptimerobot.com) (free), add a monitor: type **HTTP(s)**, URL `https://<your-api>.onrender.com/health`, interval **10 minutes**. Start it at least an hour before the demo. If the server is asleep anyway, the app shows "Waking up the server…" and retries on its own.

## Architecture

```mermaid
flowchart LR
  CSV["data/*.csv<br/>(BlueTide exports)"] -->|scripts/seed.py| RAW[(raw_* tables<br/>exactly as received)]
  CSV --> CLEAN["app/cleaning/*<br/>pure DataFrame → (clean, issues)"]
  CLEAN --> TABLES[(items · inventory_lots · sales_lines<br/>purchase_order_lines · data_issues)]
  CLEAN --> FC["app/forecast/demand.py<br/>stockout imputation + seasonal forecast"]
  FC --> FCT[(item_forecasts)]
  TABLES & FCT & EDITS[(vendor_settings · app_settings · item_settings<br/>manual_orders · po_eta_overrides)] --> SVC["app/services/analysis.py"]
  SVC --> PROJ["app/forecast/projection.py + explain.py<br/>run-out · suggested qty · stuck-with · reasons"]
  PROJ --> PT[(item_projections<br/>precomputed)]
  PT --> API["FastAPI routers<br/>/api/dashboard · /api/items · /api/settings …"]
  API <-->|JSON| UI["React + Vite (Vercel)<br/>thin client: no business logic"]
  UI -->|writes| API -->|recompute affected items| SVC
```

- **Backend** ([backend/](backend/)): FastAPI, SQLAlchemy 2.0 typed models, Alembic, Pydantic v2 and pandas. Cleaning and forecast code imports neither FastAPI nor the DB; everything is pure functions tested with plain DataFrames.
- **Precompute and partial recompute.** The seed builds forecasts and projections for all 33 in-scope items. A manual order or ETA override recomputes one item; a lead-time change recomputes that vendor's items and re-dates its POs; a Harbor change recomputes all items. The dashboard only reads `item_projections`, about 45 ms locally.
- **Frontend** ([frontend/](frontend/)): React 19, Vite, TypeScript, Tailwind 4, TanStack Query and Recharts. Light/dark themes, mobile layout, and a table view for every chart. The item and settings pages are lazy-loaded, so the Monday screen ships about 100 kB gzipped.

## Data cleaning rules

Every rule lives in [backend/app/cleaning/](backend/app/cleaning/), has a docstring quoting the call, and has a unit test. Every excluded row is counted on **Settings → Data issues**.

**Item codes** ([items.py](backend/app/cleaning/items.py))
- All codes in all files are trimmed and uppercased. `COD-LOIN `, `Sal-Por6` and `shr-1620 ` merge into their real items (82 rows across files). The merged item keeps the row that has shelf life, status and UPC, and fills gaps from the duplicate.
- Status: Active / A / active / blank → active; DISC / Discontinued → discontinued; any `ZZ-*` code → **dead**, even when marked Active (ZZ-SCL-0002).
- Category case normalized (groundfish, SALMON, SHRIMP, shrimp).
- Scope is frozen only. Fresh items (`FR-*`, storage FRESH, vendor BBD) are excluded everywhere.
- No invoiced sale in 90+ days → **likely inactive**: PAN-1012 (last sale Feb 13), SHR-6170 (Mar 7), TIL-FIL (Apr 17). Never suggested for reorder, but their stock still counts as "stuck with".

**Pack size → lb per case** (`parse_pack_size`). `N lb`, `N#`, `N lb cs/case` → N. `NxM lb`, `N x M lb`, `N/M#` → N×M. `5kg` → 11.023. `catch wt`, `per lb` and `… block` → tracked in LB (a block keeps its 16.5 lb for approximate case counts). All 27 distinct values are tested. Unreadable sizes (only the six blank ZZ items) go to the Settings review list and are never treated as zero.

**Units.** Each item's unit is its `sell_uom` (LB for POL-BLK, SAL-SIDE and SAL-SIDE-SK). Lots, sales and POs in the other unit are converted with the pack size, and **unit cost is rescaled too** (a LB lot's cost is per lb). Examples: CAL-RING lot L261005-02 132 lb → 10 cs; LOB-T56 lots 220 lb → 22 cs and 160 lb → 16 cs; LOB-T56 historical POs 900/800 lb → 90/80 cs.

**On hand** ([inventory.py](backend/app/cleaning/inventory.py))
- Only the latest snapshot (Nov 15) is used; 115 rows from Nov 14 are dropped. Lots with qty 0 are dropped (8).
- NB, PVD and HCS are sellable and pooled. **QA-HOLD** is not counted but is shown as "on hold – may come back" (SHR-1620 80, HAD-FIL 300, CRAB-SNW8 40). **DAMAGED** is excluded entirely.
- Negative `ADJ-xxxx` rows (COD-FIL −2, POL-BLK −40.5 lb, SHR-2630 −6) are cycle-count corrections. They are netted into the sellable total, taken off the oldest lot for FIFO, and shown in the drill-down.
- Lots with expiry before today are **expired – write off** (SAL-POR8 HCS L250303-01, SHR-4150 PVD L241202-01). ZZ lots at HCS are **dead stock still at Harbor**, shown with their storage cost.

**Sales / demand** ([sales.py](backend/app/cleaning/sales.py))
- Dates arrive as `YYYY-MM-DD` and `MM/DD/YYYY` (51 rows). Each format is parsed explicitly, never guessed.
- Demand is INVOICED lines with ext_price > 0, counted by ship week (Monday start).
- Excluded, and kept with a reason so the chart can show them: CANCELLED (294); OPEN (180, used as bookings, see below); credit memos `CM-` (76, returns are excluded rather than netted); $0 samples (104); INTERNAL "TRANSFER – PVD" (378); fresh items (2,835).
- **Outlier rule:** a single line more than 5× the item's median selling week, from a customer type other than RESTAURANT or GROCERY. It catches exactly the cruise order, SO-245503 (330 cs SHR-1620 + 240 cs SHR-2125, Apr 14), and nothing else.

**Purchase orders** ([purchase_orders.py](backend/app/cleaning/purchase_orders.py))
- Exact duplicate rows are dropped: PO-260439 line 1 (SHR-2630 500 cs) and PO-260445 line 1 (HAD-LOIN 200 cs), which would add 700 phantom cases.
- Incoming is Open lines only: remaining = ordered − received. PO-260376 (PAN-0709) has 600 of 1,000 received, so 400 are still coming. Received, Closed (including 16 short-shipped) and Cancelled lines contribute nothing.
- **Past due ≠ arrived.** For an open PO whose vendor date has passed, ETA = max(order date + real lead time, today + 14 days). That's PO-260376, PO-260394 and PO-260407, all now ~Nov 30.
- Bien Xanh vendor dates used the stale 8-week lead time and are kept for display only. ETA = order date + 84 days.
- Dana's ETA override always wins.

**Vendors** ([vendors.py](backend/app/cleaning/vendors.py)): "Austral FrÃ­o" is repaired to "Austral Frío", and "2-3 wks" parses to 21 days. Seeded lead times and safety stock:

| Vendor | BlueTide | Used | Safety | Source |
|---|---|---|---|---|
| BXE Bien Xanh (Vietnam) | 56 | **84** | 14 | Dana: 10–12 weeks |
| AFS Austral Frío (Chile) | blank | **42** | 14 | Dana: ~6 weeks |
| MNP Maritime Northern (Canada) | 14 | 14 | 7 | Dana: ~2 weeks, "Canada, less" |
| ASP Aleutian Shore (Alaska) | 28 | 28 | 7 | Not discussed (assumption) |
| DLC Downeast Lobster (Maine) | 2-3 wks | 21 | 7 | Upper end of the range |
| OCN (old), HCS (warehouse), BBD (fresh) | | not reorder sources | | |

## Forecast and projection

- **History:** 54 full weeks (Nov 3 2025 → Nov 9 2026) of real demand.
- **Stockout imputation** ([demand.py](backend/app/forecast/demand.py)). For an item that sells in ≥80% of weeks, a run of ≤8 weeks at ≤10% of its median week, with sales before and after, is censored demand. Each such week is imputed as the item's normal week (median of nearby non-holiday weeks) × that week's **category index** (how much the other items in the category sold vs their own normal). Only SHR-1620 qualifies: Dec 15 → 116 cs (shrimp ran 2.0× that week), Dec 22 → 43 and Dec 29 → 40 (the post-Christmas lull). The chart shows these weeks in orange.
- **Seasonal forecast:** the next 26 weeks copy the same calendar week last year, smoothed with a 3-week centered average. December's holiday spike (crab, shrimp, lobster) carries forward. **Lent:** Groundfish weeks are lined up Lent-to-Lent (2027 starts Feb 10 vs Feb 18 in 2026, so they shift one week earlier). Pangasius and tilapia show no Lent spike in the data, so they aren't shifted.
- **Trend** defaults to 1.0 per item and is editable. Only 2 weeks overlap year over year, which is too few to trust; that comparison is shown for information only.
- **Projection:** on hand + incoming (POs on ETA, Dana's orders on her date) − each week's demand. Booked customer orders land on their ship week, and each week uses **max(forecast, booked)**. Last year's invoiced sales already include orders booked ahead, so adding both would double count; a booking bigger than the forecast (SHR-1620's 120 cs on Dec 14) still counts in full. Set `OPEN_ORDERS_CONSUME_FORECAST = False` to subtract both.
- **Run-out:** the first day stock reaches zero (interpolated within the week).
  - **Order now** if run-out < today + lead + safety.
  - **Order soon** if within 2 weeks after that.
  - **Expedite** if it runs out but stock already on order covers the window, so suggested qty is 0. Ask the vendor to rush it (SHR-2125: out Nov 27, past-due PO lands ~Nov 30).
- **Suggested qty** = demand over (lead + safety + 4-week cycle) − (on hand + incoming in that window), rounded up. Pound items also show approximate cases.
- **Stuck with:**
  - Lots already inside the 6-month line (expiry − 182 days ≤ today).
  - Lots that will cross the line before forecast demand sells them, simulated oldest-expiry-first.
  - Weeks of cover > lead + safety + 12 weeks.
  - $ at risk = qty × the lot's unit cost (max of the expiry risk and the excess).
  - Harbor cost = ⌈cases at HCS ÷ cases per pallet⌉ × $ per pallet-month.

## Assumptions

- Today is 2026-11-16 and the trusted snapshot is 2026-11-15.
- **6 months = 182 days.**
- Inactive = no sale for 90 days. Inactive items forecast zero demand.
- Returns are excluded from demand, not netted.
- Arrivals count from the start of their ETA week; the projection is weekly.
- Harbor costs **$25 per pallet per month** at **50 cases per pallet**. Catch-weight salmon sides count as ~40 lb per case for pallet counts only. All of these are placeholders, editable in Settings.
- Safety stock: 14 days for imports (Vietnam, Chile), 7 days for domestic and Canada.
- ASP's 28-day lead time is BlueTide's number and wasn't discussed.
- Holiday window for "normal week" estimation is Nov 16 – Jan 17.
- The shared passcode (`APP_PASSCODE`) is not real auth.

## Demo sanity checks (verified by `tests/test_api.py` against the real exports)

| Check | Result |
|---|---|
| SHR-1620 appears with a December risk explanation | ✅ Order now, out ~Dec 22. The reason cites holiday demand (~106 cs/wk peak), "120 cs booked for Dec 14", "Vietnam 12 wks" and "80 cs on hold not counted". |
| CRAB-SNW5 flagged because open orders ≈ all stock | ✅ Order soon, out ~Dec 9: "221 cs already booked vs 220 on hand". |
| Chilean salmon tops "Stuck with", with Harbor cost | ✅ #1 SAL-POR6 $81,233 (Harbor ~$525/mo). #2 SAL-POR8 $43,548 (~$200/mo). Then TIL-FIL and SHR-6170. |
| SHR-2630 / HAD-LOIN incoming not double counted | ✅ 500 cs and 200 cs, not 1,000 / 400. |
| No ZZ, fresh, QA-HOLD or DAMAGED stock counted as sellable | ✅ Sellable stock is only NB/PVD/HCS lots plus count adjustments. SHR-1620 sellable is 480 with its 80 on hold shown separately. |
| SHR-1620 December 2026 forecast is holiday level, not zero | ✅ 88 → 106 → 82 → 66 cs/wk (Nov 30 – Dec 21). |

## Known limitations

- **One year of history.** There's no real trend, a single holiday season to learn from, and next December assumes this December's shape. Any growth must come from the trend multiplier.
- **Imputation estimates demand during the one detected stockout.** Shorter partial shortages (e.g. SHR-1620's low Jan 5–12 weeks) aren't detected. Substitution between sizes (16/20 → 21/25 during the stockout) isn't modelled.
- **Weekly granularity.** Arrivals and bookings land at week starts, so run-out dates are approximate (shown with "~").
- **Suggested qty ignores timing inside the window and order minimums.** It doesn't know container sizes or MOQs, and it counts stock that arrives after a gap as cover (SHR-1620's 57 cs).
- **Excess cover is judged on on-hand only,** not on-hand plus incoming.
- **Catch-weight items have no case weight,** so pallet counts are rough.
- **The 26-week horizon** means lots crossing the 6-month line after ~May 2027 aren't flagged yet.
- **Data is a static export** with no BlueTide sync. Reseed to refresh.
- **No real authentication or audit trail** for who changed what.

## Questions I'd email Dana

1. **Duplicate PO lines.** PO-260439 and PO-260445 line 1 each appear twice in the export with the same container. One order each (as assumed), or two shipments?
2. **Aleutian Shore lead time.** Is 28 days door to door right for the pollock?
3. **Harbor.** What's the real rate per pallet per month, and how many cases fit on a pallet for your typical items?
4. **Returns.** Should credits reduce demand, or stay excluded (current)?
5. **Past-due Bien Xanh containers** (PO-260376 PAN-0709, PO-260394 SHR-2125, PO-260407 CAL-RING). What are the real ETAs? Today we assume ~Nov 30.
6. **Bien Xanh's open POs.** With 84-day lead times, SHR-1620's PO-260443 lands ~Jan 25, not the Dec 28 on the PO. Does that match what the vendor tells you?
7. **Bookings.** Are Marco's open orders part of normal demand (as assumed), or extra, like holiday promos?

## Next steps

- **Dana:**
  - Email/CSV export of the order list.
  - Container-size and MOQ rounding.
  - Order-by reminders.
  - A simple audit log of who changed which setting.
- **Data:**
  - Nightly BlueTide sync instead of reseeding.
  - Keep on-hand history to detect stockouts directly (on-hand = 0) rather than inferring them from sales.
  - Learn trend once there are two years of data.
- **Out of scope for v1** (from the call, "Dana first"):
  - Fresh / day-boat buying.
  - Marco's pricing and availability lookups (`price_list.csv` is loaded raw only).
  - Driver route planning.
  - Email drafting.
  - Real authentication.

## Repo layout

```
backend/
  app/config.py           AS_OF_DATE, thresholds, seeded lead times
  app/cleaning/           items, inventory, sales, purchase_orders, vendors (+ pipeline, common)
  app/forecast/           demand.py, projection.py, explain.py
  app/services/           analysis.py: DB ↔ pure-function glue, recompute
  app/routers/            dashboard, items, manual_orders (+ PO ETA), settings, data_issues
  app/models.py, schemas.py, db.py, main.py
  alembic/                migrations 0001 (raw/clean/edit tables), 0002 (forecasts/projections)
  scripts/seed.py         python -m scripts.seed
  tests/                  one file per cleaning/forecast module + API/demo checks
frontend/                 React + Vite + TS (pages: Dashboard, ItemDetail, Settings)
data/                     the BlueTide exports, untouched
render.yaml               Render blueprint
docker-compose.yml, Makefile
```
