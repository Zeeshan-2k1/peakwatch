// Interval kVA against the contract and warning lines. Over-contract blocks are red,
// suspect readings get their own mark, estimated ones a hollow point, missing ones a gap.
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Demand } from "../api";
import { istDayTime, istTime, kva } from "../format";

const INK = "#1b232b", BLUE = "#1f4e79", BREACH = "#b42318", WARN = "#a15c07", GRID = "#e3e7ea";

interface Point { t: number; kva: number | null; status: string; suspect: boolean; over: boolean }

function Mark({ cx, cy, payload }: { cx?: number; cy?: number; payload?: Point }) {
  if (cx == null || cy == null || !payload || payload.kva == null) return <g />;
  if (payload.suspect) return <rect x={cx - 5} y={cy - 5} width={10} height={10} fill="#fff" stroke={BREACH} strokeWidth={2} strokeDasharray="2 2" />;
  if (payload.status === "ESTIMATED") return <circle cx={cx} cy={cy} r={3.5} fill="#fff" stroke={INK} strokeWidth={1.5} />;
  if (payload.over) return <circle cx={cx} cy={cy} r={3.5} fill={BREACH} />;
  return <g />;
}

function Tip({ active, payload }: { active?: boolean; payload?: { payload: Point }[] }) {
  if (!active || !payload?.length) return null;
  const p = payload[0].payload;
  const flags = [p.status === "MISSING" ? "missing" : null, p.status === "ESTIMATED" ? "estimated" : null,
    p.suspect ? "suspect reading" : null, p.over ? "over contract" : null].filter(Boolean).join(" · ");
  return (
    <div className="panel small" style={{ padding: "6px 10px" }}>
      <div><strong>{p.kva == null ? "No reading" : `${kva(p.kva)} kVA`}</strong></div>
      <div className="muted">{istDayTime(new Date(p.t).toISOString())}{flags ? ` · ${flags}` : ""}</div>
    </div>
  );
}

function Swatch({ children }: { children: React.ReactNode }) {
  return <svg width="18" height="12" viewBox="0 0 18 12" aria-hidden="true">{children}</svg>;
}

export function DemandChart({ demand, multiDay }: { demand: Demand; multiDay: boolean }) {
  const points: Point[] = demand.readings.map((r) => ({
    t: Date.parse(r.ts_start), kva: r.kva_demand, status: r.validation_status, suspect: r.suspect,
    over: r.kva_demand != null && r.kva_demand > demand.contract_kva,
  }));
  if (points.length === 0) return <p className="empty muted" style={{ padding: 16 }}>No readings for this range. Sync a date to fetch them.</p>;
  const top = Math.max(demand.contract_kva, ...points.map((p) => p.kva ?? 0)) * 1.08;

  return (
    <>
      <ResponsiveContainer width="100%" height={340}>
        <LineChart data={points} margin={{ top: 16, right: 104, bottom: 4, left: 8 }}>
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey="t" type="number" scale="time" domain={["dataMin", "dataMax"]} tick={{ fontSize: 12, fill: INK }}
            tickFormatter={(t: number) => (multiDay ? istDayTime(new Date(t).toISOString()) : istTime(new Date(t).toISOString()))}
            minTickGap={36} stroke={GRID} />
          <YAxis domain={[0, Math.ceil(top / 100) * 100]} tick={{ fontSize: 12, fill: INK }} width={56} stroke={GRID}
            tickFormatter={(v: number) => kva(v)} label={{ value: "kVA", angle: -90, position: "insideLeft", fontSize: 12, fill: INK }} />
          <ReferenceLine y={demand.contract_kva} stroke={BREACH} strokeWidth={1.5}
            label={{ value: `Contract ${kva(demand.contract_kva)}`, position: "right", fontSize: 12, fill: BREACH }} />
          <ReferenceLine y={demand.warn_kva} stroke={WARN} strokeDasharray="5 4"
            label={{ value: `Warn ${kva(demand.warn_kva)}`, position: "right", fontSize: 12, fill: WARN, dy: 8 }} />
          <Tooltip content={<Tip />} />
          <Line type="linear" dataKey="kva" stroke={BLUE} strokeWidth={1.6} connectNulls={false}
            dot={(props) => <Mark key={props.index} {...props} />} activeDot={{ r: 4, fill: BLUE }} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
      <div className="legend">
        <span><Swatch><line x1="0" y1="6" x2="18" y2="6" stroke={BLUE} strokeWidth="2" /></Swatch>kVA per 15-min block</span>
        <span><Swatch><line x1="0" y1="6" x2="18" y2="6" stroke={BREACH} strokeWidth="2" /></Swatch>Contract demand</span>
        <span><Swatch><line x1="0" y1="6" x2="18" y2="6" stroke={WARN} strokeWidth="2" strokeDasharray="4 3" /></Swatch>Warning threshold</span>
        <span><Swatch><circle cx="9" cy="6" r="4" fill={BREACH} /></Swatch>Over contract</span>
        <span><Swatch><rect x="4" y="1" width="10" height="10" fill="#fff" stroke={BREACH} strokeWidth="2" strokeDasharray="2 2" /></Swatch>Suspect reading</span>
        <span><Swatch><circle cx="9" cy="6" r="4" fill="#fff" stroke={INK} strokeWidth="1.5" /></Swatch>Estimated</span>
        <span>Gap in the line = missing block</span>
      </div>
    </>
  );
}
