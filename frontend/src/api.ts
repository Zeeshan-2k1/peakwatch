// REST client for the PeakWatch backend and the mock IES admin endpoint.
// Types mirror backend/app/schemas.py; keep them in step when the API changes.
import { createContext, useCallback, useEffect, useState } from "react";
import { istDay } from "./format";

export const API_URL = import.meta.env.VITE_API_URL ?? "http://localhost:8400";
export const MOCK_IES_URL = import.meta.env.VITE_MOCK_IES_URL ?? "http://localhost:8401";

export type Status = "OK" | "WARNING" | "BREACH" | "WARNING_UNVERIFIED" | "BREACH_UNVERIFIED" | "NO_DATA";
export type Grade = "GOOD" | "FAIR" | "POOR";

export interface Clock { now: string; today: string; billing_month: string; simulated: boolean; seconds_per_block: number | null }
export interface Discom { id: string; name: string; state: string }
export interface Summary {
  billing_month: string; max_demand_kva: number | null; utilisation_pct: number | null; status: Status;
  peak_ts: string | null; peak_suspect: boolean; peak_estimated: boolean;
  latest_quality_grade: Grade | null; last_synced_at: string | null; open_alerts: number;
}
export interface Site {
  id: number; name: string; state: string; discom_id: string; discom_name: string; consumer_number: string;
  meter_serial: string | null; meter_did: string | null; contract_demand_kva: number; entered_contract_kva: number;
  warn_pct: number; breach_pct: number; linked: boolean; consent_active: boolean; summary: Summary;
}
export interface SiteCreate {
  name: string; discom_id: string; consumer_number: string; contract_demand_kva: number; warn_pct: number;
}
export interface LinkResult { site: Site; contract_changed: boolean; entered_contract_kva: number }
export interface Exchange {
  id: number; ies_transaction_id: string; window_date: string; status: string; error: string | null;
  requested_at: string; updated_at: string;
}
export interface Reading {
  ts_start: string; kva_demand: number | null; kw: number | null; kwh: number | null;
  validation_status: "OK" | "ESTIMATED" | "MISSING"; suspect: boolean;
}
export interface Demand { site_id: number; contract_kva: number; warn_kva: number; breach_kva: number; readings: Reading[] }
export interface QualityReport {
  window_date: string; exchange_id: number; expected_intervals: number; valid_intervals: number;
  estimated_intervals: number; missing_intervals: number; longest_gap_intervals: number;
  suspect_intervals: number; grade: Grade; created_at: string;
}
export interface Alert {
  id: number; site_id: number; site_name: string; level: "WARNING" | "BREACH"; billing_month: string;
  peak_kva: number; contract_kva: number; verified: boolean; low_confidence: boolean; triggered_at: string;
  acknowledged_at: string | null; closed_at: string | null; close_reason: string | null;
}
export interface Transaction {
  id: number; site_id: number; site_name: string; profile: string; window_date: string;
  ies_transaction_id: string; rows_ingested: number; recorded_at: string;
}
export interface TransactionPage { items: Transaction[]; total: number; page: number; page_size: number }
export interface Metrics {
  total: number; per_day: { date: string; count: number }[]; per_week: { week: string; count: number }[];
  per_site: { site_id: number; site_name: string; count: number }[];
  per_discom: { discom_name: string; count: number }[]; active_sites: number; per_active_site: number;
}
export interface Attempt {
  id: number; site_id: number; site_name: string; window_date: string; outcome: string; detail: string | null; at: string;
}
export interface AttemptPage { items: Attempt[]; total: number; page: number; page_size: number }
export interface Faults {
  DUPLICATE_ON_STATUS: boolean; DELAY_MS: number; FAIL_NEXT: boolean; BAD_PAYLOAD: boolean; EXPIRED_CONSENT: boolean;
}

// FastAPI sends {"detail": "..."} for our errors and {"detail": [{msg, loc}]} for validation errors.
function errorMessage(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => String(d.msg).replace(/^Value error, /, "")).join("; ");
  return `Request failed (${status})`;
}

async function request<T>(base: string, path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(base + path, { headers: { "Content-Type": "application/json" }, ...init });
  } catch {
    throw new Error(base === MOCK_IES_URL ? "Mock IES is not reachable" : "Backend is not reachable");
  }
  const body = res.headers.get("content-type")?.includes("json") ? await res.json() : null;
  if (!res.ok) throw new Error(errorMessage(body, res.status));
  return body as T;
}

export const get = <T>(path: string) => request<T>(API_URL, path);
export const post = <T>(path: string, body?: unknown) =>
  request<T>(API_URL, path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });

export const getFaults = () => request<Faults>(MOCK_IES_URL, "/_admin/faults");
export const setFaults = (change: Partial<Faults>) =>
  request<Faults>(MOCK_IES_URL, "/_admin/faults", { method: "POST", body: JSON.stringify(change) });


/** Business "today" (YYYY-MM-DD) from the backend clock; the browser's date until it loads. */
export const TodayContext = createContext<string>(istDay());

// Pages call this after they reload, so the header can refresh its "data as of" time.
export const notifyDataChanged = () => window.dispatchEvent(new Event("peakwatch:data"));

/** Start a site-day sync and wait for THAT exchange to finish: the data arrives by callback
 *  after the 202. Throws with the provider's reason when it fails, or after 30 s of waiting. */
export async function syncDay(siteId: number, day: string): Promise<Exchange> {
  let ex = await post<Exchange>(`/api/sites/${siteId}/sync?date=${day}`);
  for (let i = 0; i < 30 && (ex.status === "REQUESTED" || ex.status === "CONFIRMED"); i++) {
    await new Promise((r) => setTimeout(r, 1000));
    ex = (await get<Exchange[]>(`/api/sites/${siteId}/exchanges`)).find((e) => e.id === ex.id) ?? ex;
  }
  if (ex.status === "FAILED") throw new Error(ex.error ?? "Sync failed");
  if (ex.status !== "DELIVERED") throw new Error("Still waiting for the provider; refresh in a moment.");
  return ex;
}

/** Load data for a screen; `reload` refetches without blanking what is already shown. */
export function useLoad<T>(load: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const run = useCallback(load, deps);
  const reload = useCallback(async () => {
    try {
      setData(await run());
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [run]);
  useEffect(() => { void reload(); }, [reload]);
  return { data, error, reload };
}
