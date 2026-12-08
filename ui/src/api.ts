// Typed client for the FinOpsMind API. Shapes mirror finopsmind.models and agents.supervisor.ReviewResult.

export type Finding = {
  rule_id: string;
  resource_id: string;
  title: string;
  detail: string;
  action: string;
  monthly_saving: number;
  risk: number;
  evidence: Record<string, unknown>;
};

export type Decision = { finding: Finding; outcome: string; reason: string };

export type Action = {
  id: string;
  finding: Finding;
  outcome: string;
  status: string;
  approved_by?: string;
  change?: string;
  reason?: string;
  executed_at?: string;
};

export type Alert = { severity: "info" | "warning" | "critical"; agent: string; message: string };
export type TraceStep = { agent: string; server: string; tool: string; ms: number; ok: boolean };
export type Disposition = { application: string; disposition: string; monthly_cost: number; rationale: string };
export type Anomaly = { resource_id: string; kind: string; ratio?: number; recent_daily: number; baseline_daily?: number };

export type Review = {
  summary: {
    monthly_spend: number;
    findings: number;
    total_monthly_saving: number;
    auto_or_dry_run: number;
    needs_approval: number;
    anomalies: number;
    sources: Record<string, { mode: string; resources: number; cost_records: number }>;
  };
  plan: { decisions: Record<string, Decision[]>; total_monthly_saving: number; dry_run: boolean };
  dispositions: Disposition[];
  anomalies: Anomaly[];
  learned: { new_candidates?: string[]; confirmed?: string[]; total_known?: number };
  pending_approval: Action[];
  narrative: string;
  narrative_grounded: boolean;
  alerts: Alert[];
  trace: TraceStep[];
};

export type SpendRow = { [key: string]: string | number; monthly_cost: number };

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) throw new Error(`${res.status}: ${await res.text()}`);
  return res.json() as Promise<T>;
}

export const api = {
  seed: () => call<{ resources: number; cost_records: number }>("/demo/seed", { method: "POST" }),
  review: () => call<Review>("/review", { method: "POST", body: "{}" }),
  latest: () => call<Review | Record<string, never>>("/review/latest"),
  spend: (groupBy: string) => call<SpendRow[]>(`/costs/summary?group_by=${groupBy}`),
  approvals: () => call<Action[]>("/approvals"),
  actions: () => call<Action[]>("/actions"),
  approve: (id: string, approver: string) =>
    call<Action>(`/approvals/${id}/approve`, { method: "POST", body: JSON.stringify({ approver }) }),
  reject: (id: string, approver: string, reason: string) =>
    call<Action>(`/approvals/${id}/reject`, { method: "POST", body: JSON.stringify({ approver, reason }) }),
};

export const gbp = (n: number) =>
  new Intl.NumberFormat("en-GB", { style: "currency", currency: "GBP", maximumFractionDigits: 0 }).format(n);
