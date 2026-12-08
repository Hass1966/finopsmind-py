import { gbp, type Alert } from "../api";

export function Stat({ label, value, note, tone }: { label: string; value: string; note?: string; tone?: "good" | "warn" }) {
  return (
    <div className={`stat ${tone ?? ""}`}>
      <div className="stat-label">{label}</div>
      <div className="stat-value">{value}</div>
      {note && <div className="stat-note">{note}</div>}
    </div>
  );
}

export function Bars({ rows }: { rows: { label: string; value: number }[] }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  return (
    <div className="bars">
      {rows.map((r) => (
        <div className="bar-row" key={r.label}>
          <span className="bar-label">{r.label}</span>
          <span className="bar-track"><span className="bar-fill" style={{ width: `${(r.value / max) * 100}%` }} /></span>
          <span className="bar-value">{gbp(r.value)}</span>
        </div>
      ))}
    </div>
  );
}

export function Alerts({ alerts }: { alerts: Alert[] }) {
  if (!alerts.length) return <p className="muted">No alerts. All agents behaved within policy.</p>;
  return (
    <ul className="alerts">
      {alerts.map((a, i) => (
        <li key={i} className={`alert ${a.severity}`}>
          <span className="alert-sev">{a.severity}</span>
          <span><b>{a.agent}</b>: {a.message}</span>
        </li>
      ))}
    </ul>
  );
}

export function Risk({ value }: { value: number }) {
  return <span className={`risk r${value}`} title={`Risk ${value} of 5`}>{"●".repeat(value)}{"○".repeat(5 - value)}</span>;
}
