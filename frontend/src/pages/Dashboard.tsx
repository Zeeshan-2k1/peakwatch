// Dashboard: every site on one screen, the sites needing attention, and the open alerts.
import { useContext, useState } from "react";
import { get, notifyDataChanged, syncDay, TodayContext, useLoad, type Alert, type Site } from "../api";
import { AddSiteForm } from "../components/AddSiteForm";
import { AlertList } from "../components/AlertList";
import { SiteCard } from "../components/SiteCard";
import { addDays, pct } from "../format";

const QUIET = new Set(["OK", "NO_DATA"]);

export function Dashboard() {
  const sites = useLoad(() => get<Site[]>("/api/sites"), []);
  const alerts = useLoad(() => get<Alert[]>("/api/alerts"), []);
  const today = useContext(TodayContext);
  const [adding, setAdding] = useState(false);
  const [syncingAll, setSyncingAll] = useState(false);
  const [syncErrors, setSyncErrors] = useState<string[]>([]);

  const refresh = () => { void sites.reload(); void alerts.reload(); notifyDataChanged(); };

  // Yesterday is a complete, countable site-day; today is partial but drives the live status.
  // One failure never stops the rest; every failure is listed.
  async function syncAll() {
    const linked = (sites.data ?? []).filter((s) => s.linked);
    setSyncingAll(true);
    setSyncErrors([]);
    const jobs = linked.flatMap((s) => [addDays(today, -1), today].map((day) =>
      syncDay(s.id, day).then(() => null, (e: Error) => `${s.name}, ${day}: ${e.message}`)));
    const errors = (await Promise.all(jobs)).filter((m): m is string => m !== null);
    setSyncErrors(errors);
    setSyncingAll(false);
    refresh();
  }

  if (sites.error && !sites.data) return <p className="error">{sites.error} <button className="btn compact" onClick={refresh}>Retry</button></p>;
  if (!sites.data) return <p className="muted">Loading sites…</p>;

  const attention = sites.data.filter((s) => s.linked && !QUIET.has(s.summary.status));
  // The banner takes the colour of the worst status it lists.
  const worst = attention.some((s) => s.summary.status.startsWith("BREACH")) ? "breach" : "warn";
  const linkedCount = sites.data.filter((s) => s.linked).length;
  const discoms = new Set(sites.data.map((s) => s.discom_name)).size;

  return (
    <>
      {attention.length > 0 && (
        <div className={`banner ${worst}`} role="status">
          <span className="banner-label">{attention.length} {attention.length === 1 ? "site needs" : "sites need"} attention</span>
          <span className="banner-text">
            {attention.map((s) => (
              <span key={s.id}><a href={`#/sites/${s.id}`}>{s.name}</a> {pct(s.summary.utilisation_pct)}
                {s.summary.status.endsWith("UNVERIFIED") ? " (unverified reading)" : ""}</span>
            ))}
          </span>
        </div>
      )}

      <section className="section" aria-labelledby="sites-h">
        <div className="section-head">
          <h2 id="sites-h">A. Sites at a glance</h2>
          <span className="note">{sites.data.length} sites · {linkedCount} linked · {discoms} DISCOMs</span>
          <span className="tools">
            <button className="btn" onClick={() => setAdding((v) => !v)} aria-expanded={adding}>{adding ? "Close form" : "Add site"}</button>
            <button className="btn primary" onClick={syncAll} disabled={syncingAll || linkedCount === 0}
              title="Syncs yesterday and today for every linked site">{syncingAll ? "Syncing all…" : "Sync all"}</button>
          </span>
        </div>
        {adding && <AddSiteForm onCancel={() => setAdding(false)} onAdded={() => { setAdding(false); refresh(); }} />}
        {syncErrors.length > 0 && (
          <div className="error" role="alert">
            {syncErrors.length} sync{syncErrors.length === 1 ? "" : "s"} did not complete:
            <ul style={{ margin: "4px 0 8px", paddingLeft: 18 }}>{syncErrors.map((m) => <li key={m}>{m}</li>)}</ul>
          </div>
        )}
        {sites.data.length === 0 ? (
          <p className="panel muted">No sites yet. Add a site to start monitoring its demand.</p>
        ) : (
          <div className="site-grid">
            {sites.data.map((s) => <SiteCard key={s.id} site={s} onChange={refresh} />)}
            <div className="site-card add-cell">
              <button className="btn" onClick={() => { setAdding(true); window.scrollTo({ top: 0, behavior: "smooth" }); }}>Add site</button>
            </div>
          </div>
        )}
      </section>

      <section className="section" aria-labelledby="alerts-h">
        <div className="section-head">
          <h2 id="alerts-h">B. Open alerts</h2>
          <span className="note">Raised once per site, billing month and level</span>
        </div>
        {alerts.error ? <p className="error">{alerts.error}</p> : <AlertList alerts={alerts.data ?? []} onChange={refresh} />}
      </section>
    </>
  );
}
