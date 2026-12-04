// This site's IES exchanges (one per Beckn transaction) and where each one ended up. Newest five first.
import { useState } from "react";
import type { Exchange } from "../api";
import { istDayTime, prettyDay, shortTxn } from "../format";

const TONE: Record<string, string> = { DELIVERED: "counted", FAILED: "failed" };
const SHOWN = 5;

export function ExchangeList({ exchanges }: { exchanges: Exchange[] }) {
  const [all, setAll] = useState(false);
  const rows = all ? exchanges : exchanges.slice(0, SHOWN);
  return (
    <>
      <div className="table-wrap">
        <table className="report stack">
          <thead><tr><th>Transaction</th><th>Data day</th><th>Status</th><th>Updated</th><th>Error</th></tr></thead>
          <tbody>
            {exchanges.length === 0 && <tr><td className="empty" colSpan={5}>No exchanges yet.</td></tr>}
            {rows.map((e) => (
              <tr key={e.id}>
                <td className="mono" data-label="Transaction" title={e.ies_transaction_id}>{shortTxn(e.ies_transaction_id)}</td>
                <td data-label="Data day">{prettyDay(e.window_date)}</td>
                <td data-label="Status"><span className={`outcome ${TONE[e.status] ?? "not-counted"}`}>{e.status}</span></td>
                <td data-label="Updated">{istDayTime(e.updated_at)}</td>
                <td className={`small${e.error ? "" : " blank"}`} data-label="Error">{e.error ?? "-"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {exchanges.length > SHOWN && (
        <div className="pager">
          <button className="btn compact" onClick={() => setAll((v) => !v)}>
            {all ? `Show newest ${SHOWN}` : `Show all ${exchanges.length}`}
          </button>
        </div>
      )}
    </>
  );
}
