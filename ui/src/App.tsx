import { useCallback, useEffect, useState } from "react";
import { api, type Action, type Review, type SpendRow } from "./api";
import Overview from "./views/Overview";
import Findings from "./views/Findings";
import AgentRun from "./views/AgentRun";
import Modernisation from "./views/Modernisation";

const TABS = ["Overview", "Findings & approvals", "Agent run", "Modernisation"] as const;
type Tab = (typeof TABS)[number];

export default function App() {
  const [tab, setTab] = useState<Tab>("Overview");
  const [review, setReview] = useState<Review | null>(null);
  const [spend, setSpend] = useState<SpendRow[]>([]);
  const [actions, setActions] = useState<Action[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    const [latest, s, a] = await Promise.all([api.latest(), api.spend("provider"), api.actions()]);
    setReview("summary" in latest ? (latest as Review) : null);
    setSpend(s);
    setActions(a);
  }, []);

  useEffect(() => {
    refresh().catch((e) => setError(String(e)));
  }, [refresh]);

  const run = async (label: string, fn: () => Promise<unknown>) => {
    setBusy(label);
    setError(null);
    try {
      await fn();
      await refresh();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(null);
    }
  };

  const pending = actions.filter((a) => a.status === "pending_approval").length;

  return (
    <div className="shell">
      <header className="top">
        <div className="brand">
          <span className="logo">◆</span> FinOpsMind
          <span className="sub">agentic technology cost platform</span>
        </div>
        <div className="actions">
          <button className="ghost" disabled={!!busy} onClick={() => run("seed", api.seed)}>
            {busy === "seed" ? "Seeding…" : "Load demo estate"}
          </button>
          <button className="primary" disabled={!!busy} onClick={() => run("review", api.review)}>
            {busy === "review" ? "Agents running…" : "Run agents"}
          </button>
        </div>
      </header>

      <nav className="tabs">
        {TABS.map((t) => (
          <button key={t} className={t === tab ? "tab active" : "tab"} onClick={() => setTab(t)}>
            {t}
            {t === "Findings & approvals" && pending > 0 && <span className="badge">{pending}</span>}
          </button>
        ))}
      </nav>

      {error && <div className="error">{error}</div>}

      <main>
        {!review && (
          <div className="empty">
            <h2>No agent run yet</h2>
            <p>Load the demo estate (a fictional insurer on AWS, Azure, Salesforce, Oracle Fusion and S/4HANA), then run the agents.</p>
          </div>
        )}
        {review && tab === "Overview" && <Overview review={review} spend={spend} />}
        {review && tab === "Findings & approvals" && (
          <Findings
            review={review}
            actions={actions}
            onApprove={(id, who) => run("approve", () => api.approve(id, who))}
            onReject={(id, who, why) => run("reject", () => api.reject(id, who, why))}
          />
        )}
        {review && tab === "Agent run" && <AgentRun review={review} />}
        {review && tab === "Modernisation" && <Modernisation review={review} />}
      </main>

      <footer>All data is synthetic. Rules decide, the LLM explains, humans approve.</footer>
    </div>
  );
}
