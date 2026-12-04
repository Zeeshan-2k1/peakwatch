"""Database tables (SQLAlchemy).

Status values are plain strings backed by StrEnums: readable in the DB and portable to PostgreSQL.
The UNIQUE constraints are the real idempotency guarantees; application checks only give nicer errors.
"""
from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import Boolean, Date, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app import clock, config
from app.db import Base, UTCDateTime


class ConsentStatus(StrEnum):
    ACTIVE = "ACTIVE"
    REVOKED = "REVOKED"
    EXPIRED = "EXPIRED"


class ExchangeStatus(StrEnum):
    REQUESTED = "REQUESTED"
    CONFIRMED = "CONFIRMED"
    DELIVERED = "DELIVERED"
    FAILED = "FAILED"


class ValidationStatus(StrEnum):
    OK = "OK"
    ESTIMATED = "ESTIMATED"
    MISSING = "MISSING"


class Outcome(StrEnum):
    COUNTED = "COUNTED"
    RESYNC = "RESYNC"
    DUPLICATE_CALLBACK = "DUPLICATE_CALLBACK"
    FAILED = "FAILED"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    LOW_QUALITY_NOT_COUNTED = "LOW_QUALITY_NOT_COUNTED"
    PARTIAL_DAY_NOT_COUNTED = "PARTIAL_DAY_NOT_COUNTED"
    UNKNOWN_TRANSACTION = "UNKNOWN_TRANSACTION"


class AlertLevel(StrEnum):
    WARNING = "WARNING"
    BREACH = "BREACH"


class Grade(StrEnum):
    GOOD = "GOOD"
    FAIR = "FAIR"
    POOR = "POOR"


def _audit_now() -> datetime:
    return clock.utc_now()


class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))


class Site(Base):
    __tablename__ = "sites"
    # One site per DISCOM consumer connection.
    __table_args__ = (UniqueConstraint("discom_id", "consumer_number", name="uq_site_consumer"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"))
    name: Mapped[str] = mapped_column(String(200))
    state: Mapped[str] = mapped_column(String(100))
    discom_name: Mapped[str] = mapped_column(String(100))
    discom_id: Mapped[str] = mapped_column(String(200))  # mock DISCOM DID
    consumer_number: Mapped[str] = mapped_column(String(100))
    # Filled at link time from the DISCOM's discover response.
    meter_serial: Mapped[str | None] = mapped_column(String(100))
    meter_did: Mapped[str | None] = mapped_column(String(300))
    # The DISCOM record wins at link time; entered_contract_kva keeps what the user typed.
    contract_demand_kva: Mapped[float] = mapped_column(Float)
    entered_contract_kva: Mapped[float] = mapped_column(Float)
    warn_pct: Mapped[float] = mapped_column(Float, default=config.DEFAULT_WARN_PCT)
    breach_pct: Mapped[float] = mapped_column(Float, default=config.DEFAULT_BREACH_PCT)
    timezone: Mapped[str] = mapped_column(String(50), default="Asia/Kolkata")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=_audit_now)


class Consent(Base):
    __tablename__ = "consents"
    id: Mapped[int] = mapped_column(primary_key=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"))
    credential_ref: Mapped[str] = mapped_column(String(200))  # the VC's id
    credential_json: Mapped[str] = mapped_column(Text)  # full stub VC, re-sent at every confirm
    scope_profile: Mapped[str] = mapped_column(String(32), default="INTERVAL")
    valid_from: Mapped[datetime] = mapped_column(UTCDateTime)
    valid_until: Mapped[datetime] = mapped_column(UTCDateTime)
    status: Mapped[str] = mapped_column(String(32), default=ConsentStatus.ACTIVE)
    issued_by: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=_audit_now)


class IesExchange(Base):
    """One Beckn transaction: confirm -> on_confirm -> on_status."""

    __tablename__ = "ies_exchanges"
    id: Mapped[int] = mapped_column(primary_key=True)
    ies_transaction_id: Mapped[str] = mapped_column(String(64), unique=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"))
    profile: Mapped[str] = mapped_column(String(32), default=config.TRANSACTION_PROFILE)
    window_start: Mapped[datetime] = mapped_column(UTCDateTime)
    window_end: Mapped[datetime] = mapped_column(UTCDateTime)
    status: Mapped[str] = mapped_column(String(32), default=ExchangeStatus.REQUESTED)
    access_method: Mapped[str] = mapped_column(String(32), default="INLINE")
    error: Mapped[str | None] = mapped_column(Text)
    requested_at: Mapped[datetime] = mapped_column(UTCDateTime, default=_audit_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=_audit_now)


class IntervalReading(Base):
    __tablename__ = "interval_readings"
    # One reading per site per block; re-syncs replace rows instead of duplicating them.
    __table_args__ = (UniqueConstraint("site_id", "ts_start", name="uq_reading_site_ts"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"))
    ts_start: Mapped[datetime] = mapped_column(UTCDateTime)
    interval_minutes: Mapped[int] = mapped_column(Integer, default=config.INTERVAL_MINUTES)
    # Null when the block is MISSING, so charts show a gap rather than a zero.
    kva_demand: Mapped[float | None] = mapped_column(Float)
    kw: Mapped[float | None] = mapped_column(Float)
    kwh: Mapped[float | None] = mapped_column(Float)
    validation_status: Mapped[str] = mapped_column(String(32))
    suspect: Mapped[bool] = mapped_column(Boolean, default=False)
    exchange_id: Mapped[int] = mapped_column(ForeignKey("ies_exchanges.id"))


class EnergyTransaction(Base):
    """The ledger. Append-only; rows are inserted only by services/transactions.record_transaction."""

    __tablename__ = "energy_transactions"
    __table_args__ = (
        # A site-day counts at most once, however many times it is synced.
        UniqueConstraint("site_id", "profile", "window_date", name="uq_txn_site_day"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"))
    profile: Mapped[str] = mapped_column(String(32))
    window_date: Mapped[date] = mapped_column(Date)
    # One IES exchange counts at most once, even if on_status arrives twice.
    ies_transaction_id: Mapped[str] = mapped_column(String(64), unique=True)
    exchange_id: Mapped[int] = mapped_column(ForeignKey("ies_exchanges.id"))
    rows_ingested: Mapped[int] = mapped_column(Integer)
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=_audit_now)


class SyncAttempt(Base):
    """Operational log of every delivery outcome. Not the ledger: nothing here is counted."""

    __tablename__ = "sync_attempts"
    id: Mapped[int] = mapped_column(primary_key=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"))
    window_date: Mapped[date] = mapped_column(Date)
    outcome: Mapped[str] = mapped_column(String(32))
    detail: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(UTCDateTime, default=_audit_now)


class Alert(Base):
    __tablename__ = "alerts"
    # Each level alerts once per site per billing month; WARNING then BREACH is two alerts.
    __table_args__ = (UniqueConstraint("site_id", "billing_month", "level", name="uq_alert_site_month_level"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"))
    level: Mapped[str] = mapped_column(String(32))
    billing_month: Mapped[str] = mapped_column(String(7))  # YYYY-MM
    peak_kva: Mapped[float] = mapped_column(Float)
    contract_kva: Mapped[float] = mapped_column(Float)
    verified: Mapped[bool] = mapped_column(Boolean, default=True)  # false when the peak is a suspect reading
    low_confidence: Mapped[bool] = mapped_column(Boolean, default=False)  # peak day graded POOR
    triggered_at: Mapped[datetime] = mapped_column(UTCDateTime, default=_audit_now)
    acknowledged_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    close_reason: Mapped[str | None] = mapped_column(String(200))


class DataQualityReport(Base):
    __tablename__ = "data_quality_reports"
    # One report per delivery; history is kept so improvement after a re-sync is visible.
    __table_args__ = (
        UniqueConstraint("site_id", "window_date", "exchange_id", name="uq_quality_site_day_exchange"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"))
    window_date: Mapped[date] = mapped_column(Date)
    exchange_id: Mapped[int] = mapped_column(ForeignKey("ies_exchanges.id"))
    expected_intervals: Mapped[int] = mapped_column(Integer)
    valid_intervals: Mapped[int] = mapped_column(Integer)
    estimated_intervals: Mapped[int] = mapped_column(Integer)
    missing_intervals: Mapped[int] = mapped_column(Integer)
    longest_gap_intervals: Mapped[int] = mapped_column(Integer)
    suspect_intervals: Mapped[int] = mapped_column(Integer)
    grade: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=_audit_now)
