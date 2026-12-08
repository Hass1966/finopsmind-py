import { useMemo, useState } from "react";
import { gbp, type Action, type Review } from "../api";
import { Risk } from "./parts";

const STATUS_LABEL: Record<string, string> = {
  pending_approval: "Waiting for approval",
  dry_run: "Auto (dry run)",
  executed: "Auto applied",
  ticket_raised: "Ticket raised",
  rejected: "Rejected",
};

type Props = {
  review: Review;
  actions: Action[];
  onApprove: (id: string, approver: string) => void;
  onReject: (id: string, approver: string, reason: string) => void;
};

export default function Findings({ actions, onApprove, onReject }: Props) {
  const [approver, setApprover] = useState("Hassan");
  const [filter, setFilter] = useState("pending_approval");

  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    actions.forEach((a) => (c[a.status] = (c[a.status] ?? 0) + 1));
    return c;
  }, [actions]);

  const rows = actions
    .filter((a) => filter === "all" || a.status === filter)
    .sort((a, b) => b.finding.monthly_saving - a.finding.monthly_saving);

  return (
    <section className="card">
      <div className="toolbar">
        <div className="chips">
          {["pending_approval", "dry_run", "executed", "ticket_raised", "rejected", "all"].map((s) =>
            s === "all" || counts[s] ? (
              <button key={s} className={filter === s ? "chip active" : "chip"} onClick={() => setFilter(s)}>
                {s === "all" ? "All" : STATUS_LABEL[s]} {s !== "all" && <span>{counts[s]}</span>}
              </button>
            ) : null,
          )}
        </div>
        <label className="approver">
          Approving as <input value={approver} onChange={(e) => setApprover(e.target.value)} />
        </label>
      </div>

      <table>
        <thead>
          <tr>
            <th>Rule</th><th>Finding</th><th>Action</th><th>Risk</th><th className="num">Saving / month</th><th>Status</th><th />
          </tr>
        </thead>
        <tbody>
          {rows.map((a) => (
            <tr key={a.id}>
              <td className="mono">{a.finding.rule_id}</td>
              <td>
                <div>{a.finding.title}</div>
                <div className="muted small">{a.finding.detail}</div>
                {a.change && <div className="small change">{a.change}</div>}
              </td>
              <td>{a.finding.action.replace("_", " ")}</td>
              <td><Risk value={a.finding.risk} /></td>
              <td className="num">{gbp(a.finding.monthly_saving)}</td>
              <td>
                <span className={`pill s-${a.status}`}>{STATUS_LABEL[a.status] ?? a.status}</span>
                {a.approved_by && <div className="muted small">by {a.approved_by}</div>}
              </td>
              <td className="row-actions">
                {a.status === "pending_approval" && (
                  <>
                    <button className="primary sm" disabled={!approver} onClick={() => onApprove(a.id, approver)}>Approve</button>
                    <button className="ghost sm" disabled={!approver} onClick={() => onReject(a.id, approver, "Not now")}>Reject</button>
                  </>
                )}
              </td>
            </tr>
          ))}
          {rows.length === 0 && (
            <tr><td colSpan={7} className="muted">Nothing here.</td></tr>
          )}
        </tbody>
      </table>
    </section>
  );
}
