# PeakWatch

> **The IES layer is a mock for prototype purposes.** PeakWatch does not connect to the India Energy Stack. A separate mock service (`mock_ies/`) plays the DISCOM (BPP) and sends messages shaped like the real IES specifications. All DISCOM consumer numbers, meters and readings are fictional.

PeakWatch is a dashboard that pulls interval meter data for each of a company's sites through IES. It warns the energy manager **before** a site breaches its contract demand, instead of on the monthly bill.

**Why IES matters.** Without IES, each DISCOM needs its own integration or manual download. With IES, one BAP integration plus per-site consent reaches any DISCOM that speaks the standard. PeakWatch is that BAP.

## Features

- **Sites:** add a site (name, DISCOM, consumer number, contract demand in kVA, warning %). Link it through a mocked discover + consent; the DISCOM's record of contract demand wins.
- **Sync:** request one site-day of `MeterData/v0.6` INTERVAL data. It arrives asynchronously (`confirm` → `on_confirm` → `on_status`), is validated, and is stored.
- **Demand:** this billing month's maximum demand (kVA), its time, % of contract, and status: OK / WARNING / BREACH, or *unverified* when the peak is a suspect reading.
- **Alerts:** raised once per site, month and level, and closed when a clean re-sync clears an unverified one.
- **Data-quality gate:** every delivered site-day is graded GOOD / FAIR / POOR from completeness, estimated share, longest gap and isolated spikes.
- **Energy-transaction ledger:** each complete, consented, validated site-day counts **once**, enforced by database constraints. A sync-attempt log shows separately what did not count and why.
- **Three screens:** Dashboard, Site detail (kVA chart against the contract line) and Ledger (with mock fault controls). They work from phone width to desktop.

## Run it

**Docker** (one command):

```bash
docker compose up --build
```

Open <http://localhost:5400>. The backend API is on <http://localhost:8400/docs> and the mock IES on <http://localhost:8401/docs>.

**Without Docker** (Python 3.11+, Node 20):

```bash
make install   # .venv + npm ci
make dev       # backend :8400, mock IES :8401, UI :5400 (Ctrl-C stops all three)
make test      # backend + mock test suites (pytest)
```

**Settings.** The app runs on the real clock by default. Optional settings live in `.env.example`: copy it to `.env` (`cp .env.example .env`) and uncomment the ones you want. Ports are 8400 / 8401 / 5400 to avoid clashing with other local projects.

**Demo clock.** Set `DEMO_TIME_OF_DAY=20:00` in `.env` to make "now" today at 20:00 IST in both services, so a demo at any hour shows a full day shift.

**Fast test clock.** To watch a day unfold quickly, set `SIM_SECONDS_PER_BLOCK=N` in `.env` (or run `SIM_SECONDS_PER_BLOCK=15 make dev`):
- One 15-minute meter block passes every N real seconds, starting at today 00:00 IST when the app starts. `N=15` runs a whole day in 24 minutes; `N=1` runs it in 96 seconds.
- Days roll over, so finished days become countable.
- The header shows the simulated time. With `SCHEDULER_ENABLED=true`, auto-sync runs once per simulated block.
- It overrides `DEMO_TIME_OF_DAY`. Start with `make dev` or `make up`: they record the launch moment (`SIM_START`) that the backend and mock share.

## Demo script (about 5 minutes)

The database starts with 5 seeded, unlinked sites, one per mock scenario. No step touches the database by hand.

1. **Dashboard.** Open it: 5 sites, none linked.
2. **Link.** Press **Link** on each card: mock discover plus a consent credential issued by the mock DISCOM.
3. **Sync all.** Press **Sync all**, which syncs yesterday and today for every linked site.
   - Surat Assembly stays **OK**.
   - Visakhapatnam Foundry shows **WARNING**.
   - Vadodara Press Shop shows **BREACH** with an alert.
   - Meerut Machining shows **BREACH · UNVERIFIED** (one glitch reading).
   - Kakinada Packaging shows a **POOR** quality badge (missing blocks).
4. **Breach site.** Open Vadodara Press Shop: the trace crosses the red contract line, and the blocks over contract are marked.
5. **Glitch site.** Open Meerut Machining: the suspect reading has its own marker. Sync yesterday and today again. The provider has now corrected the data, so the unverified alert closes and the status returns to OK.
6. **Ledger.** Yesterday's complete site-days are counted. In the attempt log (**Show sync attempts**), today's syncs read *not counted · day not over*, and Kakinada's first delivery reads *not counted · low completeness*.
7. **Re-sync Kakinada.** On its page, sync yesterday again (pick the date, press **Sync**). The clean delivery is counted, exactly once.
8. **Duplicate callbacks.** On the Ledger page, under **Mock IES controls**, tick *Send on_status twice*. Sync a new past day for any site. The ledger goes up by one, and the attempt log shows a `DUPLICATE_CALLBACK` that did **not** count. Untick it afterwards.
9. **Re-sync a counted day.** Sync a day that is already counted: the ledger stays the same and the attempt log shows *re-sync, rows refreshed*.

## The energy transaction

**One energy transaction = one completed, consented, validated delivery of `MeterData` INTERVAL data for one site covering one calendar day (a "site-day"), delivered through IES and stored.**

It counts only if:
- the day is over;
- completeness is at least `MIN_COMPLETENESS_TO_COUNT` (80%);
- an active consent covers the day.

It counts at most once, enforced by `UNIQUE (site_id, profile, window_date)` and `UNIQUE (ies_transaction_id)`.

The definition and its reasons live in [`backend/app/services/transactions.py`](backend/app/services/transactions.py), the only code that inserts a transaction. Every OWNER DECISION value is a named constant in [`backend/app/config.py`](backend/app/config.py).

## kVA from IES data

`MeterData/v0.6` INTERVAL data carries **block energy** (`kVAh imp block`, OBIS `1.0.9.29.0.255`), not demand. So PeakWatch computes `kVA = kVAh × 60 / 15` per 15-minute block. That is the block-average demand Indian meters use for maximum demand. There is no kW / power-factor step, because v0.6 INTERVAL has no such fields.

## Replacing the mock with a real ONIX adapter

All IES-specific code sits in `backend/app/ies/`.

1. Register PeakWatch as a BAP: a DeDi subscriber record, a signing key and a `did:web` identity.
2. Run an ONIX adapter (the `beckn/DEG` devkit is the local sandbox).
3. Add an ONIX-backed client implementing the `IESClient` Protocol (`backend/app/ies/client.py`), and return it from `app.ies.default_client()`.
4. Point ONIX's receiver at the existing `/ies/on_confirm` and `/ies/on_status` routes. They already accept Beckn bodies.

Services, routes, the database and the UI do not change.

## Layout

```
backend/app/        FastAPI backend (BAP): config, models, routes/, services/, ies/
backend/tests/      pytest suite (idempotency, concurrency, quality gate, alerts, API)
mock_ies/           mock DISCOM (BPP): Beckn-style endpoints, generator, scenarios, faults
frontend/src/       React UI: pages/ (Dashboard, SiteDetail, Ledger), components/
seed/seed.py        demo organisation and 5 sites
```

## Known limitations

- **No real IES connectivity.** The IES layer is a mock: no DeDi lookup, no DID or verifiable-credential cryptography, no Beckn signing. The consent credential is a labelled stub.
- **Data freshness is untested.** "Before the bill" depends on how fresh interval data is at the DISCOM or AMISP. Real delivery latency is unknown and untested here.
- **Billing is the calendar month.** Real DISCOM billing cycles and tariff rules vary by state (excess-demand thresholds and penalty rates differ). Change `services/demand.billing_window` to adapt.
- **One demo organisation, no login.**
- **INTERVAL profile and `INLINE` delivery only.** One site-day per exchange, no pagination.
- **Transaction counts follow the sync design.** Manual "Sync now" and the optional scheduler (`SCHEDULER_ENABLED`, off by default) change how often site-days are requested, which affects any frequency assumption.
- **The mock forgets on restart.** Its "late backfill" counter is in memory, so after a restart the glitch and missing-blocks scenarios start dirty again.
- **Tested on SQLite only.** The schema and the idempotency logic are written to be PostgreSQL-compatible.

## Deliberately left out

- ₹ penalty and tariff modelling;
- bill reconciliation;
- forecasting / ML;
- load-shedding or control actions;
- email / SMS / WhatsApp notifications (in-app alerts only);
- login and multi-tenancy;
- a mobile app;
- `SIGNED_URL` / SFTP / Kafka delivery and non-INTERVAL profiles;
- IES `status` polling;
- Alembic migrations.

The data-quality gate is deliberately minimal. A full data auditor is out of scope:
- billing-dispute reports;
- comparing readings against the DISCOM bill;
- ML anomaly detection;
- root-cause diagnosis (CT fault, tamper, comms loss);
- automated data correction;
- quality scoring on non-INTERVAL profiles;
- IS 15959 EVENT / ALARM analysis.
