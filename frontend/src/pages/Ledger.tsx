// Ledger (admin): the counted energy transactions, their counts, and separately the attempts that did not count.
import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { get, notifyDataChanged, useLoad, type AttemptPage, type Metrics, type TransactionPage } from "../api";
import { AttemptsLog } from "../components/AttemptsLog";
import { MockControls } from "../components/MockControls";
import { Pager } from "../components/Pager";
import { istClock, istDayTime, prettyDay, shortTxn } from "../format";

const PAGE_SIZE = 20;

export function Ledger() {
  const [page, setPage] = useState(1);
  const [attemptPage, setAttemptPage] = useState(1);
  const [showAttempts, setShowAttempts] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [updatedAt, setUpdatedAt] = useState(() => new Date());
  const metrics = useLoad(() => get<Metrics>("/api/ledger/metrics"), []);
  const txns = useLoad(() => get<TransactionPage>(`/api/ledger/transactions?page=${page}&page_size=${PAGE_SIZE}`), [page]);
  const attempts = useLoad(() => get<AttemptPage>(`/api/ledger/attempts?page=${attemptPage}&page_size=${PAGE_SIZE}`), [attemptPage]);
  // Re-reads all three tables; the button shows it is working and when the data was last read.
  async function refresh() {
    setRefreshing(true);
    notifyDataChanged();
    await Promise.all([metrics.reload(), txns.reload(), attempts.reload()]);
    setUpdatedAt(new Date());
    setRefreshing(false);
  }
  const m = metrics.data;

  return (
    <>
      <div className="detail-head">
        <h1>Energy transaction ledger</h1>
        <button className="btn compact" onClick={refresh} disabled={refreshing} aria-busy={refreshing}>
          {refreshing ? "Refreshing…" : "Refresh"}
        </button>
        <span className="muted small" aria-live="polite">{refreshing ? "Reading the latest ledger…" : `Updated ${istClock(updatedAt)} IST`}</span>
      </div>
      <p className="meta">One transaction = one complete, consented, validated site-day of INTERVAL data, counted once.</p>

      <div className="ledger-grid" style={{ marginTop: 18 }}>
        <div>
          <section className="section" aria-labelledby="totals-h">
            <div className="section-head"><h2 id="totals-h">A. Totals</h2></div>
            {metrics.error && <p className="error">{metrics.error}</p>}
            {m && (
              <div className="table-wrap">
                <table className="report totals-table">
                  <thead><tr><th className="num">Transactions counted</th><th className="num">Active sites</th><th className="num">Per active site</th></tr></thead>
                  <tbody>
                    <tr className="grand"><td className="num">{m.total}</td><td className="num">{m.active_sites}</td><td className="num">{m.per_active_site.toFixed(1)}</td></tr>
                    <tr><td colSpan={3} className="small">By DISCOM: {m.per_discom.length === 0 ? "none yet"
                      : m.per_discom.map((d) => `${d.discom_name} ${d.count}`).join(" · ")}</td></tr>
                  </tbody>
                </table>
              </div>
            )}
            {m && m.per_day.length > 0 && (
              <div className="chart-box">
                <ResponsiveContainer width="100%" height={180}>
                  <BarChart data={m.per_day} margin={{ top: 12, right: 16, bottom: 0, left: 0 }}>
                    <CartesianGrid stroke="#e3e7ea" vertical={false} />
                    <XAxis dataKey="date" tickFormatter={prettyDay} tick={{ fontSize: 12, fill: "#1b232b" }} stroke="#e3e7ea" />
                    <YAxis allowDecimals={false} width={32} tick={{ fontSize: 12, fill: "#1b232b" }} stroke="#e3e7ea" />
                    <Tooltip labelFormatter={(d) => prettyDay(String(d))} formatter={(v) => [v, "transactions"]} />
                    <Bar dataKey="count" fill="#1f4e79" maxBarSize={56} isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
                <p className="muted small" style={{ padding: "0 16px" }}>Transactions per data day</p>
              </div>
            )}
          </section>

          <section className="section" aria-labelledby="txn-h">
            <div className="section-head"><h2 id="txn-h">B. Counted transactions</h2><span className="note">{txns.data?.total ?? 0} in total</span></div>
            {txns.error && <p className="error">{txns.error}</p>}
            <div className="table-wrap">
              <table className="report stack">
                <thead><tr><th>Site</th><th>Data day</th><th>IES transaction</th><th className="num">Rows</th><th>Recorded</th></tr></thead>
                <tbody>
                  {txns.data?.items.length === 0 && <tr><td className="empty" colSpan={5}>Nothing counted yet. Link a site and sync a complete day.</td></tr>}
                  {txns.data?.items.map((t) => (
                    <tr key={t.id}>
                      <td data-label="Site">{t.site_name}</td><td data-label="Data day">{prettyDay(t.window_date)}</td>
                      <td className="mono" data-label="IES transaction" title={t.ies_transaction_id}>{shortTxn(t.ies_transaction_id)}</td>
                      <td className="num" data-label="Rows">{t.rows_ingested}</td><td data-label="Recorded">{istDayTime(t.recorded_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {txns.data && <Pager page={page} total={txns.data.total} pageSize={PAGE_SIZE} onPage={setPage} />}
          </section>

          <section className="section" aria-labelledby="att-h">
            <div className="section-head">
              <h2 id="att-h">C. Sync attempts</h2>
              <span className="note">Every delivery outcome; only "counted" rows are in the ledger</span>
              <span className="tools"><button className="btn compact" aria-expanded={showAttempts} onClick={() => setShowAttempts((v) => !v)}>
                {showAttempts ? "Hide sync attempts" : "Show sync attempts"}</button></span>
            </div>
            {showAttempts && (attempts.error ? <p className="error">{attempts.error}</p> : (
              <>
                <AttemptsLog attempts={attempts.data?.items ?? []} />
                {attempts.data && <Pager page={attemptPage} total={attempts.data.total} pageSize={PAGE_SIZE} onPage={setAttemptPage} />}
              </>
            ))}
          </section>
        </div>
        <aside><MockControls /></aside>
      </div>
    </>
  );
}
