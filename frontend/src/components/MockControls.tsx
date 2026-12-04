// Mock-only: switch the mock provider's fault injection from the browser, for the demo.
// Talks straight to mock_ies (not the backend), so the backend carries no mock-only code.
import { useState } from "react";
import { getFaults, setFaults, useLoad, type Faults } from "../api";

type Flag = "DUPLICATE_ON_STATUS" | "FAIL_NEXT" | "BAD_PAYLOAD" | "EXPIRED_CONSENT";
const FLAGS: { key: Flag; label: string; note: string }[] = [
  { key: "DUPLICATE_ON_STATUS", label: "Send on_status twice", note: "Stays on until switched off" },
  { key: "FAIL_NEXT", label: "Fail the delivery", note: "Next delivery only" },
  { key: "BAD_PAYLOAD", label: "Send a malformed payload", note: "Next delivery only" },
  { key: "EXPIRED_CONSENT", label: "Reject as expired consent", note: "Next request only" },
];

export function MockControls() {
  const faults = useLoad(getFaults, []);
  const [error, setError] = useState<string | null>(null);

  async function change(patch: Partial<Faults>) {
    try {
      await setFaults(patch);
      setError(null);
      await faults.reload();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <section className="section" aria-labelledby="mock-h">
      <div className="section-head"><h2 id="mock-h">Mock IES controls</h2><span className="note">Mock only</span></div>
      <div className="panel">
        <p className="muted small" style={{ marginBottom: 6 }}>Faults the mock provider injects, to show that duplicates and bad data never count.</p>
        {faults.error && <p className="error">{faults.error}</p>}
        {faults.data && (
          <>
            {FLAGS.map((f) => (
              <label key={f.key} className="toggle">
                <input type="checkbox" checked={faults.data![f.key]} onChange={(e) => change({ [f.key]: e.target.checked })} />
                <span>{f.label}<small>{f.note}</small></span>
              </label>
            ))}
            <label className="field" style={{ marginTop: 10 }}>Callback delay (ms)
              <input className="input" type="number" min={0} max={60000} step={250} defaultValue={faults.data.DELAY_MS}
                onBlur={(e) => change({ DELAY_MS: Number(e.target.value) || 0 })} />
            </label>
          </>
        )}
        {error && <p className="error" role="alert">{error}</p>}
      </div>
    </section>
  );
}
