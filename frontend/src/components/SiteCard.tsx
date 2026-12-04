// One site on the dashboard: status, the peak block, data quality, freshness and its next action.
import { useContext, useState } from "react";
import { post, syncDay, TodayContext, type LinkResult, type Site } from "../api";
import { kva, syncedLabel } from "../format";
import { GradeBadge, StatusChip, UnlinkedChip } from "./marks";
import { PeakBlock } from "./PeakBlock";

export function SiteCard({ site, onChange }: { site: Site; onChange: () => void }) {
  const today = useContext(TodayContext);
  const [busy, setBusy] = useState<"link" | "sync" | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function act(kind: "link" | "sync") {
    setBusy(kind);
    setError(null);
    try {
      if (kind === "link") await post<LinkResult>(`/api/sites/${site.id}/link`);
      else await syncDay(site.id, today);
      onChange();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  const contractNote = site.linked && site.entered_contract_kva !== site.contract_demand_kva
    ? ` (from DISCOM record; you entered ${kva(site.entered_contract_kva)})` : "";

  return (
    <article className="site-card">
      <div className="top">
        <a className="name" href={`#/sites/${site.id}`}>{site.name}</a>
        {site.linked ? <StatusChip status={site.summary.status} /> : <UnlinkedChip />}
      </div>
      <div className="meta">
        {site.discom_name} · {site.state} · Contract {kva(site.contract_demand_kva)} kVA{contractNote}
      </div>
      {site.linked ? <PeakBlock site={site} /> : (
        <p className="muted small">Link the site to fetch its meter data through IES (mock discover and consent).</p>
      )}
      {site.linked && !site.consent_active && (
        <p className="notice small">Consent to read this meter has expired. Renew it to sync again.</p>
      )}
      {error && <p className="error" role="alert">{error}</p>}
      <div className="card-foot">
        <GradeBadge grade={site.summary.latest_quality_grade} />
        <span>{site.linked ? syncedLabel(site.summary.last_synced_at) : `Consumer ${site.consumer_number}`}</span>
        <span className="actions">
          {site.linked && !site.consent_active ? (
            <button className="btn compact primary" disabled={busy !== null} onClick={() => act("link")}>
              {busy === "link" ? "Renewing…" : "Renew consent"}
            </button>
          ) : site.linked ? (
            <button className="btn compact" disabled={busy !== null} onClick={() => act("sync")}>
              {busy === "sync" ? "Syncing…" : "Sync now"}
            </button>
          ) : (
            <button className="btn compact primary" disabled={busy !== null} onClick={() => act("link")}>
              {busy === "link" ? "Linking…" : "Link"}
            </button>
          )}
        </span>
      </div>
    </article>
  );
}
