// How far the numbers can be trusted: the latest delivery's quality report in the selected range.
import type { QualityReport } from "../api";
import { prettyDay } from "../format";
import { GradeBadge } from "./marks";

export function QualityPanel({ reports }: { reports: QualityReport[] }) {
  const latest = [...reports].sort((a, b) => b.created_at.localeCompare(a.created_at))[0];
  return (
    <section className="section" aria-labelledby="quality-h">
      <div className="section-head"><h2 id="quality-h">C. Data quality</h2></div>
      <div className="panel">
        {!latest ? <p className="muted small">No delivery in this range yet.</p> : (
          <>
            <p className="small" style={{ marginBottom: 6 }}>Delivery for {prettyDay(latest.window_date)} <GradeBadge grade={latest.grade} scope="THIS DAY" /></p>
            <dl className="facts">
              <dt>Completeness</dt><dd>{Math.round((latest.valid_intervals / Math.max(latest.expected_intervals, 1)) * 100)}% ({latest.valid_intervals}/{latest.expected_intervals})</dd>
              <dt>Missing blocks</dt><dd>{latest.missing_intervals}</dd>
              <dt>Longest gap</dt><dd>{latest.longest_gap_intervals} blocks</dd>
              <dt>Estimated</dt><dd>{latest.estimated_intervals}</dd>
              <dt>Suspect readings</dt><dd>{latest.suspect_intervals}</dd>
              <dt>Deliveries in range</dt><dd>{reports.length}</dd>
            </dl>
          </>
        )}
      </div>
    </section>
  );
}
