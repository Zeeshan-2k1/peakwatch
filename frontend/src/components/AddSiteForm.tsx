// Inline form (not a modal: nothing here needs to interrupt) for adding a site.
import { useState, type FormEvent } from "react";
import { get, post, useLoad, type Discom, type Site } from "../api";

export function AddSiteForm({ onAdded, onCancel }: { onAdded: () => void; onCancel: () => void }) {
  const discoms = useLoad(() => get<Discom[]>("/api/discoms"), []);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setSaving(true);
    setError(null);
    try {
      await post<Site>("/api/sites", {
        name: f.get("name"), discom_id: f.get("discom_id"), consumer_number: f.get("consumer_number"),
        contract_demand_kva: Number(f.get("contract_demand_kva")), warn_pct: Number(f.get("warn_pct")),
      });
      onAdded();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className="panel" onSubmit={submit} aria-label="Add site">
      <div className="form-grid">
        <label className="field">Site name<input className="input" name="name" required maxLength={200} /></label>
        <label className="field">DISCOM
          <select className="input" name="discom_id" required disabled={!discoms.data}>
            {discoms.data?.map((d) => <option key={d.id} value={d.id}>{d.name} ({d.state})</option>)}
          </select>
        </label>
        <label className="field">Consumer number<input className="input" name="consumer_number" required maxLength={100} placeholder="e.g. MOCK-GJ-HT-0003" /></label>
        <label className="field">Contract demand (kVA)<input className="input" name="contract_demand_kva" type="number" min={1} step="any" required /></label>
        <label className="field">Warn at (% of contract)<input className="input" name="warn_pct" type="number" min={1} max={99} step="any" defaultValue={90} required /></label>
      </div>
      {discoms.error && <p className="error">{discoms.error}</p>}
      {error && <p className="error" role="alert">{error}</p>}
      <div className="form-actions">
        <button className="btn primary" disabled={saving || !discoms.data}>{saving ? "Adding…" : "Add site"}</button>
        <button type="button" className="btn" onClick={onCancel}>Cancel</button>
        <span className="muted small">Linking replaces the contract demand with the DISCOM's record.</span>
      </div>
    </form>
  );
}
