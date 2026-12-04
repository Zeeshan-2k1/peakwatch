import threading
import time
from datetime import date

import pytest
from sqlalchemy.orm import Session

from app.models import Alert, Site
from app.services import alerts
from app.services.linking import link_site
from tests.conftest import NOW, make_site
from tests.test_ingest import deliver

D1, D2, D3 = date(2026, 11, 17), date(2026, 11, 18), date(2026, 11, 19)


@pytest.fixture
def site(session, at_now, fake_client):
    s = make_site(session, contract=1000)
    link_site(session, fake_client, s.id)
    return s


def day(base=700.0, burst=None, spike=None):
    kvas = [base] * 96
    for i, v in (burst or {}).items():
        kvas[i] = v
    if spike is not None:
        kvas[57] = spike
    return kvas


BREACH = {40: 1020.0, 41: 1080.0, 42: 1100.0, 43: 1050.0}    # sustained, verified
WARNING = {40: 900.0, 41: 950.0, 42: 940.0}


def all_alerts(session):
    return {a.level: a for a in session.query(Alert)}


def test_repeated_ingest_one_alert(session, site, fake_client):
    for _ in range(3):
        deliver(session, site, D3, day(800, BREACH), fake_client)
    assert session.query(Alert).count() == 1


def test_warning_then_breach_two_alerts(session, site, fake_client):
    deliver(session, site, D2, day(800, WARNING), fake_client)
    assert set(all_alerts(session)) == {"WARNING"}
    deliver(session, site, D3, day(800, BREACH), fake_client)
    found = all_alerts(session)
    assert set(found) == {"WARNING", "BREACH"}
    assert found["WARNING"].closed_at is None and found["BREACH"].closed_at is None


def test_first_ingest_breach_creates_only_breach(session, site, fake_client):
    deliver(session, site, D3, day(800, BREACH), fake_client)
    assert set(all_alerts(session)) == {"BREACH"}


def test_spike_glitch_unverified(session, site, fake_client):
    deliver(session, site, D3, day(spike=1400.0), fake_client)
    st = alerts.current_status(session, site, NOW)
    assert st.status == "BREACH_UNVERIFIED" and st.peak_suspect is True
    alert = all_alerts(session)["BREACH"]
    assert alert.verified is False and alert.low_confidence is True


def test_sustained_breach_verified(session, site, fake_client):
    deliver(session, site, D3, day(800, BREACH), fake_client)
    st = alerts.current_status(session, site, NOW)
    assert st.status == "BREACH" and st.max_demand_kva == pytest.approx(1100.0)
    assert st.utilisation_pct == pytest.approx(110.0) and st.billing_month == "2026-11"
    alert = all_alerts(session)["BREACH"]
    assert alert.verified is True and alert.low_confidence is False
    assert alert.peak_kva == pytest.approx(1100.0) and alert.contract_kva == 1000


def test_clean_resync_closes_unverified(session, site, fake_client):
    deliver(session, site, D3, day(spike=1400.0), fake_client)
    deliver(session, site, D3, day(), fake_client)
    alert = all_alerts(session)["BREACH"]
    assert alert.closed_at is not None and alert.close_reason == "cleared by re-sync"
    assert alerts.current_status(session, site, NOW).status == "OK"


def test_reopen_when_real_breach_returns(session, site, fake_client):
    deliver(session, site, D3, day(spike=1400.0), fake_client)
    deliver(session, site, D3, day(), fake_client)
    deliver(session, site, D1, day(800, BREACH), fake_client)
    assert session.query(Alert).count() == 1
    alert = all_alerts(session)["BREACH"]
    assert alert.closed_at is None and alert.close_reason is None and alert.verified is True


def test_no_data_status(session, site):
    st = alerts.current_status(session, site, NOW)
    assert (st.status, st.max_demand_kva, st.utilisation_pct) == ("NO_DATA", None, None)


def test_concurrent_refresh_creates_one_alert(engine, session, site, fake_client, monkeypatch):
    # "Sync all" can finish two ingests for one site at the same moment.
    deliver(session, site, D3, day(800, BREACH), fake_client)
    session.query(Alert).delete()
    session.commit()
    gate = threading.Barrier(2, timeout=2)
    original = alerts.current_status
    seen = threading.local()

    def status_then_wait(*args):
        result = original(*args)
        if not getattr(seen, "waited", False):  # only the first read per thread races
            seen.waited = True
            try:
                gate.wait()
            except threading.BrokenBarrierError:
                pass  # the site lock serialised the refreshes, so the second never got here in time
        return result

    monkeypatch.setattr(alerts, "current_status", status_then_wait)
    errors = []
    site_id = site.id  # read here: worker threads must not touch the main thread's session

    def worker():
        with Session(engine) as s:
            try:
                alerts.refresh_alerts(s, s.get(Site, site_id), NOW)
            except Exception as exc:  # noqa: BLE001 - the assertion below reports it
                errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert errors == []
    assert session.query(Alert).count() == 1


def test_glitch_does_not_hide_real_breach(session, site, fake_client):
    # Final review I1: a lone glitch above a genuine sustained breach must not make it "unverified".
    deliver(session, site, D1, day(800, BREACH), fake_client)
    deliver(session, site, D2, day(spike=1400.0), fake_client)
    st = alerts.current_status(session, site, NOW)
    assert st.status == "BREACH" and st.peak_suspect is False
    assert st.max_demand_kva == pytest.approx(1100.0)
    alert = all_alerts(session)["BREACH"]
    assert alert.verified is True and alert.peak_kva == pytest.approx(1100.0)


def test_reopened_alert_returns_to_open_list(session, site, fake_client):
    # Final review M1: an acknowledged false alarm must not hide the real breach that reopens it.
    from app import clock
    deliver(session, site, D3, day(spike=1400.0), fake_client)
    alert = all_alerts(session)["BREACH"]
    alert.acknowledged_at = clock.utc_now()
    session.commit()
    deliver(session, site, D3, day(), fake_client)          # clean re-sync closes it
    deliver(session, site, D1, day(800, BREACH), fake_client)  # a real breach reopens it
    session.refresh(alert)
    assert alert.closed_at is None and alert.verified is True
    assert alert.acknowledged_at is None


def test_stale_refresh_does_not_close_newer_alert(engine, session, site, fake_client, monkeypatch):
    # Final review M2: a refresh that read the month before another ingest landed must not
    # close the alert that ingest raised.
    deliver(session, site, D3, day(), fake_client)  # OK so far
    site_id = site.id
    original = alerts.current_status
    other_done = threading.Event()
    stale = threading.local()

    def read_then_pause(*args):
        result = original(*args)
        if not getattr(stale, "paused", False) and threading.current_thread().name == "stale":
            stale.paused = True
            other_done.wait(timeout=2)  # with the lock held, the other ingest cannot finish meanwhile
        return result

    monkeypatch.setattr(alerts, "current_status", read_then_pause)

    def stale_refresh():
        with Session(engine) as s:
            alerts.refresh_alerts(s, s.get(Site, site_id), NOW)

    def breach_ingest():
        with Session(engine) as s:
            deliver(s, s.get(Site, site_id), D1, day(800, BREACH), fake_client)
        other_done.set()

    a = threading.Thread(target=stale_refresh, name="stale")
    b = threading.Thread(target=breach_ingest, name="ingest")
    a.start()
    time.sleep(0.2)  # let the stale refresh take its read first
    b.start()
    a.join(timeout=30)
    b.join(timeout=30)
    session.expire_all()
    breach = all_alerts(session)["BREACH"]
    assert breach.closed_at is None
