// The status vocabulary, one mark per state, used identically on every screen.
import type { Grade, Status } from "../api";

const STATUS_TEXT: Record<Status, string> = {
  OK: "OK",
  WARNING: "WARNING",
  BREACH: "BREACH",
  WARNING_UNVERIFIED: "WARNING · UNVERIFIED",
  BREACH_UNVERIFIED: "BREACH · UNVERIFIED",
  NO_DATA: "NO DATA",
};

export function StatusChip({ status }: { status: Status }) {
  return <span className={`chip ${status}`}>{STATUS_TEXT[status]}</span>;
}

export function UnlinkedChip() {
  return <span className="chip UNLINKED">NOT LINKED</span>;
}

/** `scope` says which delivery the grade belongs to, so two badges on one page never seem to disagree. */
export function GradeBadge({ grade, scope = "DATA" }: { grade: Grade | null; scope?: string }) {
  if (!grade) return <span className="muted">No data yet</span>;
  return <span className={`grade ${grade}`} title="Data quality grade">{scope} {grade}</span>;
}

export function SuspectTag() {
  return <span className="tag-suspect" title="Isolated reading far above its neighbours; treated as unverified">SUSPECT</span>;
}

export function EstimatedTag() {
  return <span className="tag-estimated" title="Value filled in by the provider (VEE), not read from the meter">ESTIMATED</span>;
}
