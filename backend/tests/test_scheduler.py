from datetime import date
from zoneinfo import ZoneInfo

from app.services.linking import link_site
from app.services.scheduler import scheduler_tick
from tests.conftest import make_site


def test_tick_syncs_yesterday_and_today_for_linked_sites(session, at_now, fake_client):
    linked = make_site(session, consumer="L1")
    make_site(session, consumer="U1")  # never linked: skipped
    link_site(session, fake_client, linked.id)
    assert scheduler_tick(session, fake_client) == 2
    starts = {c["window_start"].astimezone(ZoneInfo("Asia/Kolkata")).date() for c in fake_client.confirms}
    assert starts == {date(2026, 11, 19), date(2026, 11, 20)}


def test_interval_follows_the_simulated_block(monkeypatch):
    from app.services.scheduler import interval_seconds
    monkeypatch.delenv("SIM_SECONDS_PER_BLOCK", raising=False)
    assert interval_seconds() == 15 * 60
    monkeypatch.setenv("SIM_SECONDS_PER_BLOCK", "15")
    assert interval_seconds() == 15
