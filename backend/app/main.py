"""FastAPI application: wires routes, error handling, CORS and startup (tables, optional scheduler)."""
import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import clock, config
from app.db import init_db
from app.ies.client import IESRejected, IESUnavailable
from app.routes import alerts, demand, ies_callbacks, ledger, sites
from app.schemas import ClockOut
from app.services import ServiceError
from app.services.demand import billing_month_label, business_date
from app.services.scheduler import run_scheduler


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    stop = asyncio.Event()
    task = asyncio.create_task(run_scheduler(stop)) if config.SCHEDULER_ENABLED else None
    yield
    stop.set()
    if task:
        await task


app = FastAPI(title="PeakWatch backend (BAP, mock IES)", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[config.FRONTEND_ORIGIN],
    allow_methods=["*"],
    allow_headers=["*"],
)
for module in (sites, demand, alerts, ledger, ies_callbacks):
    app.include_router(module.router)


# Errors come back as {"detail": "..."} like FastAPI's own, so the UI shows one kind of message.
@app.exception_handler(ServiceError)
def service_error(_: Request, exc: ServiceError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})


@app.exception_handler(IESUnavailable)
def ies_unavailable(_: Request, exc: IESUnavailable) -> JSONResponse:
    return JSONResponse(status_code=502, content={"detail": "Mock IES unreachable"})


@app.exception_handler(IESRejected)
def ies_rejected(_: Request, exc: IESRejected) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": f"DISCOM refused: {exc}"})


@app.get("/api/clock", response_model=ClockOut)
def business_clock() -> ClockOut:
    """Business time for the UI: what "today" is (it differs from the browser's clock
    under DEMO_TIME_OF_DAY or the fast test clock)."""
    now = clock.now()
    today = business_date(config.DISPLAY_TZ, now)
    return ClockOut(now=now, today=today, billing_month=billing_month_label(today),
                    simulated=clock.seconds_per_block() is not None, seconds_per_block=clock.seconds_per_block())


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "backend"}
