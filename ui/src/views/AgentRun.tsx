import type { Review } from "../api";
import { Alerts } from "./parts";

const AGENTS = [
  { name: "supervisor", role: "Master orchestration: runs the workers, enforces guardrails, raises alerts" },
  { name: "ingestion", role: "Pulls spend from every source module over MCP" },
  { name: "detection", role: "Runs the rules engine and risk policy" },
  { name: "learning", role: "Finds new spend patterns and remembers them across runs" },
  { name: "modernisation", role: "Links total cost to applications for 6R decisions" },
  { name: "remediation", role: "Auto fixes within policy, queues the rest for approval" },
];

export default function AgentRun({ review }: { review: Review }) {
  const byAgent = (n: string) => review.trace.filter((t) => t.agent === n);
  const total = review.trace.reduce((s, t) => s + t.ms, 0);
  return (
    <div className="grid">
      <section className="card span-2">
        <h3>Agents this run</h3>
        <div className="agents">
          {AGENTS.map((a) => {
            const steps = byAgent(a.name);
            const failed = steps.some((s) => !s.ok) || review.alerts.some((x) => x.agent === a.name && x.severity !== "info");
            return (
              <div key={a.name} className={`agent ${failed ? "warn" : steps.length || a.name === "supervisor" ? "ok" : "idle"}`}>
                <div className="agent-name">{a.name}</div>
                <div className="muted small">{a.role}</div>
                <div className="small">{a.name === "supervisor" ? `${review.alerts.length} alerts` : `${steps.length} MCP calls`}</div>
              </div>
            );
          })}
        </div>
      </section>

      <section className="card">
        <h3>Supervisor alerts</h3>
        <Alerts alerts={review.alerts} />
      </section>

      <section className="card span-all">
        <h3>MCP trace <span className="muted small">{review.trace.length} calls, {total} ms</span></h3>
        <table>
          <thead><tr><th>#</th><th>Agent</th><th>Module</th><th>Tool</th><th className="num">ms</th><th>Result</th></tr></thead>
          <tbody>
            {review.trace.map((t, i) => (
              <tr key={i}>
                <td className="muted">{i + 1}</td>
                <td>{t.agent}</td>
                <td className="mono">{t.server}</td>
                <td className="mono">{t.tool}</td>
                <td className="num">{t.ms}</td>
                <td><span className={t.ok ? "pill good" : "pill bad"}>{t.ok ? "ok" : "failed"}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
