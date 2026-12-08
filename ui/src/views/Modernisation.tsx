import { gbp, type Review } from "../api";

const COLOURS: Record<string, string> = {
  retire: "bad", repurchase: "warn", refactor: "accent", replatform: "accent", rehost: "", retain: "good",
};

export default function Modernisation({ review }: { review: Review }) {
  const total = review.dispositions.reduce((s, d) => s + d.monthly_cost, 0);
  return (
    <section className="card">
      <h3>Application portfolio: 6R recommendations</h3>
      <p className="muted small">
        Run cost per application combines cloud, Salesforce and ERP IT spend ({gbp(total)} a month across {review.dispositions.length} applications).
      </p>
      <table>
        <thead><tr><th>Application</th><th>Disposition</th><th className="num">Run cost / month</th><th>Share</th><th>Rationale</th></tr></thead>
        <tbody>
          {review.dispositions.map((d) => (
            <tr key={d.application}>
              <td className="mono">{d.application}</td>
              <td><span className={`pill ${COLOURS[d.disposition] ?? ""}`}>{d.disposition}</span></td>
              <td className="num">{gbp(d.monthly_cost)}</td>
              <td><span className="bar-track mini"><span className="bar-fill" style={{ width: `${total ? (d.monthly_cost / total) * 100 : 0}%` }} /></span></td>
              <td className="muted">{d.rationale}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
