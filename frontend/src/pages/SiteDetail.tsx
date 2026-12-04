// Site detail: this month's peak and data quality, the demand trace against contract for a
// date range, and the exchange log. The range is kept in the URL (#/sites/1?from=..&to=..).
import { useContext, useState } from "react";
import { get, notifyDataChanged, post, syncDay, TodayContext, useLoad, type Demand, type Exchange, type QualityReport, type Site } from "../api";
import { DemandChart } from "../components/DemandChart";
import { ExchangeList } from "../components/ExchangeList";
import { GradeBadge, StatusChip, UnlinkedChip } from "../components/marks";
import { PeakBlock } from "../components/PeakBlock";
import { QualityPanel } from "../components/QualityPanel";
import { kva, prettyDay, syncedLabel } from "../format";

function rangeFromHash(today: string) {
  const params = new URLSearchParams(location.hash.split("?")[1] ?? "");
  const valid = (d: string | null) => (d && /^\d{4}-\d{2}-\d{2}$/.test(d) ? d : null);
  const from = valid(params.get("from")) ?? today;
  return { from, to: valid(params.get("to")) ?? from };
}

export function SiteDetail({ siteId }: { siteId: number }) {
  const today = useContext(TodayContext);
  const [range, setRange] = useState(() => rangeFromHash(today));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const q = `from=${range.from}&to=${range.to}`;

  const sites = useLoad(() => get<Site[]>("/api/sites"), []);
  const demand = useLoad(() => get<Demand>(`/api/sites/${siteId}/demand?${q}`), [siteId, q]);
  const quality = useLoad(() => get<QualityReport[]>(`/api/sites/${siteId}/quality?${q}`), [siteId, q]);
  const exchanges = useLoad(() => get<Exchange[]>(`/api/sites/${siteId}/exchanges`), [siteId]);

  const refresh = () => {
    void sites.reload(); void demand.reload(); void quality.reload(); void exchanges.reload(); notifyDataChanged();
  };

  function show(from: string, to: string) {
    const next = from <= to ? { from, to } : { from: to, to: from };
    history.replaceState(null, "", `#/sites/${siteId}?from=${next.from}&to=${next.to}`);
    setRange(next);
  }

  async function renewConsent() {
    setBusy(true);
    setError(null);
    try {
      await post(`/api/sites/${siteId}/link`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      refresh();
    }
  }

  async function syncDate() {
    setBusy(true);
    setError(null);
    try {
      await syncDay(siteId, range.from);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      refresh();
    }
  }

  if (sites.error && !sites.data) return <p className="error">{sites.error}</p>;
  if (!sites.data) return <p className="muted">Loading site…</p>;
  const s = sites.data.find((x) => x.id === siteId);
  if (!s) return <p>Site not found. <a href="#/">Back to all sites</a></p>;

  return (
    <>
      <a className="back" href="#/">All sites</a>
      <div className="detail-head">
        <h1>{s.name}</h1>
        {s.linked ? <StatusChip status={s.summary.status} /> : <UnlinkedChip />}
        <GradeBadge grade={s.summary.latest_quality_grade} scope="LATEST SYNC" />
      </div>
      <p className="meta">
        {s.discom_name} · {s.state} · Consumer {s.consumer_number}{s.meter_serial ? ` · Meter ${s.meter_serial}` : ""} ·
        Contract {kva(s.contract_demand_kva)} kVA · Warn {s.warn_pct}% · {syncedLabel(s.summary.last_synced_at)}
      </p>

      <div className="detail-grid">
      <section className="section area-chart" aria-labelledby="demand-h">
        <div className="section-head"><h2 id="demand-h">A. Demand against contract</h2><span className="note">15-minute blocks, IST</span></div>
        <form className="range" onSubmit={(e) => { e.preventDefault(); const f = new FormData(e.currentTarget);
          show(String(f.get("from")), String(f.get("to"))); }}>
          <label className="field">From<input className="input" type="date" name="from" defaultValue={range.from} max={today} required /></label>
          <label className="field">To<input className="input" type="date" name="to" defaultValue={range.to} max={today} required /></label>
          <button className="btn">Show</button>
          {s.linked && !s.consent_active && (
            <button type="button" className="btn primary" disabled={busy} onClick={renewConsent}>{busy ? "Renewing…" : "Renew consent"}</button>
          )}
          <button type="button" className="btn primary" disabled={busy || !s.linked || !s.consent_active} onClick={syncDate}
            title={s.linked ? `Fetch ${range.from} from the provider` : "Link the site first"}>{busy ? "Syncing…" : `Sync ${prettyDay(range.from)}`}</button>
        </form>
        {error && <p className="error" role="alert">{error}</p>}
        {demand.error && <p className="error">{demand.error}</p>}
        <div className="chart-box">
          {demand.data ? <DemandChart demand={demand.data} multiDay={range.from !== range.to} /> : <p className="muted" style={{ padding: 16 }}>Loading readings…</p>}
        </div>
      </section>

      <aside className="area-side">
        <section className="section" aria-labelledby="month-h">
          <div className="section-head"><h2 id="month-h">B. This billing month</h2></div>
          <div className="panel">{s.linked ? <PeakBlock site={s} /> : <p className="muted small">Not linked yet.</p>}</div>
        </section>
        <QualityPanel reports={quality.data ?? []} />
      </aside>

      <section className="section area-ex" aria-labelledby="ex-h">
        <div className="section-head"><h2 id="ex-h">D. IES exchanges</h2><span className="note">Mock provider; newest first</span></div>
        <ExchangeList exchanges={exchanges.data ?? []} />
      </section>
      </div>
    </>
  );
}
