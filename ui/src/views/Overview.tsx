import { gbp, type Review, type SpendRow } from "../api";
import { Alerts, Bars, Stat } from "./parts";

const LABELS: Record<string, string> = { aws: "AWS", azure: "Azure", gcp: "GCP", saas: "SaaS (Salesforce)", erp: "ERP IT spend (Oracle, SAP)" };

export default function Overview({ review, spend }: { review: Review; spend: SpendRow[] }) {
  const s = review.summary;
  const pct = s.monthly_spend ? Math.round((s.total_monthly_saving / s.monthly_spend) * 100) : 0;
  return (
    <div className="grid">
      <div className="stats span-all">
        <Stat label="Monthly spend" value={gbp(s.monthly_spend)} />
        <Stat label="Monthly saving found" value={gbp(s.total_monthly_saving)} note={`${pct}% of spend`} tone="good" />
        <Stat label="Findings" value={String(s.findings)} note={`${s.auto_or_dry_run} auto, ${s.needs_approval} need approval`} />
        <Stat label="Spend anomalies" value={String(s.anomalies)} tone={s.anomalies ? "warn" : undefined} />
      </div>

      <section className="card span-2">
        <h3>
          Agent summary
          <span className={review.narrative_grounded ? "pill good" : "pill warn"}>
            {review.narrative_grounded ? "grounded in data" : "LLM text replaced"}
          </span>
        </h3>
        <p className="narrative">{review.narrative}</p>
      </section>

      <section className="card">
        <h3>Sources ingested</h3>
        <table>
          <tbody>
            {Object.entries(s.sources).map(([name, v]) => (
              <tr key={name}>
                <td>{name}</td>
                <td><span className={v.mode === "live" ? "pill good" : "pill"}>{v.mode}</span></td>
                <td className="num">{v.resources} items</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="card span-2">
        <h3>Monthly spend by source</h3>
        <Bars rows={spend.map((r) => ({ label: LABELS[String(r.provider)] ?? String(r.provider), value: r.monthly_cost }))} />
      </section>

      <section className="card">
        <h3>Supervisor alerts</h3>
        <Alerts alerts={review.alerts} />
      </section>

      <section className="card span-all">
        <h3>Learning loop: spend anomalies</h3>
        {review.anomalies.length === 0 ? (
          <p className="muted">No new spend patterns this run.</p>
        ) : (
          <table>
            <thead><tr><th>Resource</th><th>Pattern</th><th className="num">Baseline / day</th><th className="num">Recent / day</th><th className="num">Change</th></tr></thead>
            <tbody>
              {review.anomalies.map((a) => (
                <tr key={a.resource_id + a.kind}>
                  <td className="mono">{a.resource_id}</td>
                  <td>{a.kind === "spike" ? "Cost spike" : "New spend"}</td>
                  <td className="num">{a.baseline_daily != null ? gbp(a.baseline_daily) : "n/a"}</td>
                  <td className="num">{gbp(a.recent_daily)}</td>
                  <td className="num">{a.ratio ? `${a.ratio}x` : "new"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <p className="muted small">
          Patterns known: {review.learned.total_known ?? 0}. Confirmed after repeat sightings: {(review.learned.confirmed ?? []).join(", ") || "none yet"}.
        </p>
      </section>
    </div>
  );
}
