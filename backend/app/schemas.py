"""Request and response models for the REST API (Pydantic). They are the API contract the UI codes against."""
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app import config


class ClockOut(BaseModel):
    now: datetime
    today: date
    billing_month: str
    simulated: bool
    seconds_per_block: float | None


class DiscomOut(BaseModel):
    id: str
    name: str
    state: str


class SiteCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=200)
    discom_id: str = Field(min_length=1)
    consumer_number: str = Field(min_length=1, max_length=100)
    contract_demand_kva: float = Field(gt=0)
    warn_pct: float = Field(default=config.DEFAULT_WARN_PCT, gt=0, le=200)
    breach_pct: float = Field(default=config.DEFAULT_BREACH_PCT, gt=0, le=200)

    @model_validator(mode="after")
    def warn_below_breach(self):
        if self.warn_pct >= self.breach_pct:
            raise ValueError("warn_pct must be below breach_pct")
        return self


class SummaryOut(BaseModel):
    billing_month: str
    max_demand_kva: float | None
    utilisation_pct: float | None
    status: str
    peak_ts: datetime | None
    peak_suspect: bool
    peak_estimated: bool
    latest_quality_grade: str | None
    last_synced_at: datetime | None
    open_alerts: int


class SiteOut(BaseModel):
    id: int
    name: str
    state: str
    discom_id: str
    discom_name: str
    consumer_number: str
    meter_serial: str | None
    meter_did: str | None
    contract_demand_kva: float
    entered_contract_kva: float
    warn_pct: float
    breach_pct: float
    linked: bool
    consent_active: bool
    summary: SummaryOut


class ConsentOut(BaseModel):
    id: int
    credential_ref: str
    valid_from: datetime
    valid_until: datetime
    status: str
    issued_by: str


class LinkOut(BaseModel):
    site: SiteOut
    consent: ConsentOut
    contract_changed: bool
    entered_contract_kva: float


class ExchangeOut(BaseModel):
    id: int
    ies_transaction_id: str
    window_date: date
    status: str
    error: str | None
    requested_at: datetime
    updated_at: datetime


class ReadingOut(BaseModel):
    ts_start: datetime
    kva_demand: float | None
    kw: float | None
    kwh: float | None
    validation_status: str
    suspect: bool


class DemandOut(BaseModel):
    site_id: int
    contract_kva: float
    warn_kva: float
    breach_kva: float
    readings: list[ReadingOut]


class QualityOut(BaseModel):
    window_date: date
    exchange_id: int
    expected_intervals: int
    valid_intervals: int
    estimated_intervals: int
    missing_intervals: int
    longest_gap_intervals: int
    suspect_intervals: int
    grade: str
    created_at: datetime


class AlertOut(BaseModel):
    id: int
    site_id: int
    site_name: str
    level: str
    billing_month: str
    peak_kva: float
    contract_kva: float
    verified: bool
    low_confidence: bool
    triggered_at: datetime
    acknowledged_at: datetime | None
    closed_at: datetime | None
    close_reason: str | None


AlertState = Literal["open", "acknowledged", "closed", "all"]


class TransactionOut(BaseModel):
    id: int
    site_id: int
    site_name: str
    profile: str
    window_date: date
    ies_transaction_id: str
    rows_ingested: int
    recorded_at: datetime


class TransactionPage(BaseModel):
    items: list[TransactionOut]
    total: int
    page: int
    page_size: int


class DayCount(BaseModel):
    date: date
    count: int


class WeekCount(BaseModel):
    week: str
    count: int


class SiteCount(BaseModel):
    site_id: int
    site_name: str
    count: int


class DiscomCount(BaseModel):
    discom_name: str
    count: int


class MetricsOut(BaseModel):
    total: int
    per_day: list[DayCount]
    per_week: list[WeekCount]
    per_site: list[SiteCount]
    per_discom: list[DiscomCount]
    active_sites: int
    per_active_site: float


class AttemptOut(BaseModel):
    id: int
    site_id: int
    site_name: str
    window_date: date
    outcome: str
    detail: str | None
    at: datetime


class AttemptPage(BaseModel):
    items: list[AttemptOut]
    total: int
    page: int
    page_size: int
