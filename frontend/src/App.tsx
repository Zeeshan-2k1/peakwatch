// App shell: report-blue header band, a tiny hash router for the three screens, and the mock footer.
import { useEffect, useState } from "react";
import { get, TodayContext, useLoad, type Clock, type Site } from "./api";
import { Dashboard } from "./pages/Dashboard";
import { Ledger } from "./pages/Ledger";
import { SiteDetail } from "./pages/SiteDetail";
import { billingMonthLabel, istDay, istDayTime } from "./format";

type Route = { page: "dashboard" } | { page: "site"; id: number } | { page: "ledger" };

function parse(hash: string): Route {
  const site = hash.match(/^#\/sites\/(\d+)/);
  if (site) return { page: "site", id: Number(site[1]) };
  return hash.startsWith("#/ledger") ? { page: "ledger" } : { page: "dashboard" };
}

export default function App() {
  const [route, setRoute] = useState(() => parse(location.hash));
  // "Data as of" = the newest delivery across all sites, refreshed whenever a page reloads its data.
  const sites = useLoad(() => get<Site[]>("/api/sites"), []);
  useEffect(() => {
    const onData = () => void sites.reload();
    window.addEventListener("peakwatch:data", onData);
    return () => window.removeEventListener("peakwatch:data", onData);
  }, [sites.reload]);
  // Business clock from the backend; ticks every 2 s under the fast test clock.
  const clock = useLoad(() => get<Clock>("/api/clock"), []);
  const simulated = clock.data?.simulated ?? false;
  useEffect(() => {
    const id = window.setInterval(() => void clock.reload(), simulated ? 2000 : 60_000);
    return () => window.clearInterval(id);
  }, [clock.reload, simulated]);
  const today = clock.data?.today ?? istDay();
  const latest = (sites.data ?? []).map((s) => s.summary.last_synced_at).filter((t): t is string => !!t).sort().pop();
  useEffect(() => {
    const onHash = () => { setRoute(parse(location.hash)); window.scrollTo(0, 0); };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  return (
    <>
      <header className="band">
        <div className="band-inner">
          <a className="wordmark" href="#/">PeakWatch</a>
          <nav className="nav" aria-label="Main">
            <a href="#/" aria-current={route.page !== "ledger" ? "page" : undefined}>Dashboard</a>
            <a href="#/ledger" aria-current={route.page === "ledger" ? "page" : undefined}>Ledger</a>
          </nav>
          <span className="band-meta">
            <span className="nowrap">Billing month {billingMonthLabel(clock.data?.billing_month ?? today.slice(0, 7))}</span> ·{" "}
            {simulated && clock.data ? (
              <span className="nowrap sim-clock" title="Fast test clock (SIM_SECONDS_PER_BLOCK)">
                Simulated {istDayTime(clock.data.now)} IST · 1 block = {clock.data.seconds_per_block} s
              </span>
            ) : (
              <span className="nowrap">{latest ? `data as of ${istDayTime(latest)} IST` : "no data synced yet"}</span>
            )}
          </span>
        </div>
      </header>
      <TodayContext.Provider value={today}>
        <main>
          {route.page === "dashboard" && <Dashboard />}
          {route.page === "site" && <SiteDetail key={route.id} siteId={route.id} />}
          {route.page === "ledger" && <Ledger />}
        </main>
      </TodayContext.Provider>
      <footer className="footer"><p>IES layer is a mock for prototype purposes.</p></footer>
    </>
  );
}
