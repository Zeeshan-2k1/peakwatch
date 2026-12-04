// The signature unit: maximum demand met, when it happened, and a rule ticked at warn and breach.
import type { Site } from "../api";
import { istDayTime, kva, pct } from "../format";
import { EstimatedTag, SuspectTag } from "./marks";

// One fixed scale for every site so rules compare honestly; beyond 150% the fill saturates.
const RULE_MAX_PCT = 150;

export function PeakBlock({ site }: { site: Site }) {
  const s = site.summary;
  const width = s.utilisation_pct == null ? 0 : Math.min(s.utilisation_pct, RULE_MAX_PCT) / RULE_MAX_PCT * 100;
  const at = (p: number) => `${(p / RULE_MAX_PCT) * 100}%`;
  return (
    <div>
      <div className="md">
        <span className="figure">{kva(s.max_demand_kva)}</span>
        <span className="unit">kVA maximum demand</span>
        {s.peak_suspect && <SuspectTag />}
        {s.peak_estimated && <EstimatedTag />}
        <span className="when">{s.peak_ts ? `at ${istDayTime(s.peak_ts)}` : "no readings this month"}</span>
      </div>
      <div className="rule" role="img"
        aria-label={`${pct(s.utilisation_pct)} of contract demand; warning at ${site.warn_pct}%, breach at ${site.breach_pct}%`}>
        <div className={`rule-fill ${s.status}`} style={{ width: `${width}%` }} />
        <div className="rule-tick" style={{ left: at(site.warn_pct) }} title={`Warning at ${site.warn_pct}%`} />
        <div className="rule-tick" style={{ left: at(site.breach_pct) }} title={`Breach at ${site.breach_pct}%`} />
      </div>
      <div className="rule-scale">
        <span>{pct(s.utilisation_pct)} of contract</span>
        <span className="tick-label" style={{ left: at(site.warn_pct) }}>{site.warn_pct}</span>
        <span className="tick-label" style={{ left: at(site.breach_pct) }}>{site.breach_pct}</span>
      </div>
    </div>
  );
}
