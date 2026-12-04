// Display formatting. Everything is stored in UTC and shown in IST, as the spec requires.
const IST = "Asia/Kolkata";

const kvaFormat = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
const pctFormat = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const dayTime = new Intl.DateTimeFormat("en-IN", { timeZone: IST, day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const timeOnly = new Intl.DateTimeFormat("en-IN", { timeZone: IST, hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const dayOnly = new Intl.DateTimeFormat("en-IN", { timeZone: IST, day: "numeric", month: "short", year: "numeric" });
const isoDay = new Intl.DateTimeFormat("en-CA", { timeZone: IST, year: "numeric", month: "2-digit", day: "2-digit" });

export const kva = (v: number | null | undefined) => (v == null ? "-" : kvaFormat.format(v));
export const pct = (v: number | null | undefined) => (v == null ? "-" : `${pctFormat.format(v)}%`);
export const istDayTime = (iso: string | null) => (iso ? dayTime.format(new Date(iso)) : "-");
export const istTime = (iso: string) => timeOnly.format(new Date(iso));
const withSeconds = new Intl.DateTimeFormat("en-IN", { timeZone: IST, hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" });
/** "14:32:05" in IST, for "Updated …" stamps. */
export const istClock = (d: Date) => withSeconds.format(d);
/** "2026-11-28" -> "28 Nov 2026" without shifting the day through a timezone. */
export const prettyDay = (day: string) => dayOnly.format(new Date(`${day}T12:00:00+05:30`));
/** Today's date in IST as YYYY-MM-DD; `offset` in days. */
export const istDay = (offset = 0) => isoDay.format(new Date(Date.now() + offset * 86_400_000));
/** "2026-11-30" plus n days, as YYYY-MM-DD (noon IST avoids any timezone edge). */
export const addDays = (day: string, n: number) => isoDay.format(new Date(Date.parse(`${day}T12:00:00+05:30`) + n * 86_400_000));

export function billingMonthLabel(month: string): string {
  const [y, m] = month.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, 15)).toLocaleString("en-IN", { month: "long", year: "numeric", timeZone: "UTC" });
}

/** "Synced 20:01" today, "Synced 27 Nov, 20:01" otherwise. */
export function syncedLabel(iso: string | null): string {
  if (!iso) return "Never synced";
  const sameDay = isoDay.format(new Date(iso)) === istDay();
  return `Synced ${sameDay ? istTime(iso) : istDayTime(iso)}`;
}

export const shortTxn = (id: string) => id.slice(0, 8);
