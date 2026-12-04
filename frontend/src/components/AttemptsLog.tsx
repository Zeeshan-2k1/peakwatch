// The sync-attempt log. Operational history, NOT the ledger: only COUNTED rows became transactions.
import type { Attempt } from "../api";
import { istDayTime, prettyDay } from "../format";

const LABEL: Record<string, [string, string]> = {
  COUNTED: ["counted", "counted"],
  RESYNC: ["not counted · re-sync, rows refreshed", "not-counted"],
  DUPLICATE_CALLBACK: ["not counted · duplicate callback", "not-counted"],
  PARTIAL_DAY_NOT_COUNTED: ["not counted · day not over", "not-counted"],
  LOW_QUALITY_NOT_COUNTED: ["not counted · low completeness", "not-counted"],
  VALIDATION_ERROR: ["not counted · invalid payload", "failed"],
  FAILED: ["not counted · failed", "failed"],
};

export function AttemptsLog({ attempts }: { attempts: Attempt[] }) {
  return (
    <div className="table-wrap">
      <table className="report stack">
        <thead><tr><th>At</th><th>Site</th><th>Data day</th><th>Outcome</th><th>Detail</th></tr></thead>
        <tbody>
          {attempts.length === 0 && <tr><td className="empty" colSpan={5}>No sync attempts yet.</td></tr>}
          {attempts.map((a) => {
            const [text, tone] = LABEL[a.outcome] ?? [a.outcome, "not-counted"];
            return (
              <tr key={a.id}>
                <td data-label="At">{istDayTime(a.at)}</td>
                <td data-label="Site">{a.site_name}</td>
                <td data-label="Data day">{prettyDay(a.window_date)}</td>
                <td data-label="Outcome"><span className={`outcome ${tone}`}>{text}</span></td>
                <td className="small" data-label="Detail">{a.detail}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
