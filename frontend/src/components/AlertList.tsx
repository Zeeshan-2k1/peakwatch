// Open alerts, newest first. An alert is raised once per site, month and level.
import { useState } from "react";
import { post, type Alert } from "../api";
import { istDayTime, kva } from "../format";

export function AlertList({ alerts, onChange }: { alerts: Alert[]; onChange: () => void }) {
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function ack(id: number) {
    setBusy(id);
    try {
      await post(`/api/alerts/${id}/ack`);
      setError(null);
      onChange();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="table-wrap">
      <table className="report stack">
        <thead><tr><th>Site</th><th>Level</th><th className="num">Peak kVA</th><th className="num">Contract kVA</th><th>Reading</th><th>Raised</th><th /></tr></thead>
        <tbody>
          {alerts.length === 0 && <tr><td className="empty" colSpan={7}>No open alerts.</td></tr>}
          {alerts.map((a) => (
            <tr key={a.id}>
              <td data-label="Site"><a href={`#/sites/${a.site_id}`}>{a.site_name}</a></td>
              <td data-label="Level"><span className={`chip ${a.level}`}>{a.level}{a.verified ? "" : " · UNVERIFIED"}</span></td>
              <td className="num" data-label="Peak kVA">{kva(a.peak_kva)}</td>
              <td className="num" data-label="Contract kVA">{kva(a.contract_kva)}</td>
              <td data-label="Reading">{a.verified ? "Verified" : "Unverified: peak is a suspect reading"}{a.low_confidence ? " · low data confidence" : ""}</td>
              <td data-label="Raised">{istDayTime(a.triggered_at)}</td>
              <td className="row-action"><button className="btn compact" disabled={busy === a.id} onClick={() => ack(a.id)}>{busy === a.id ? "Saving…" : "Acknowledge"}</button></td>
            </tr>
          ))}
        </tbody>
      </table>
      {error && <p className="error" style={{ padding: "8px 10px" }}>{error}</p>}
    </div>
  );
}
