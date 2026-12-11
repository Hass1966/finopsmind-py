"""Compare LLMs side by side on the facts from a real (synthetic) FinOpsMind run.

How a model gets promoted:

1. Capture facts once: run the full supervisor review over the synthetic estate and keep the exact
   facts the LLM would see. Every candidate answers the same questions on the same facts.
2. Score each candidate on:
   * groundedness: share of answers that cite no figure or rule id missing from the facts
     (``check_grounded``, the same check the supervisor enforces at run time);
   * coverage: share of answers that mention the key fact the question is about;
   * refusal: answers "not in the data" when the facts cannot answer the question;
   * latency and tokens, and an estimated cost from ``PRICES``.
3. Promote the winner by changing the SSM parameter ``FINOPSMIND_LLM_MODEL_PARAM`` points to. No
   code change and no redeploy; the IAM allow list must already include the model.

Run it:

    finopsmind-eval --models fake:fake,ollama:llama3.1
    finopsmind-eval --models bedrock:eu.amazon.nova-lite-v1:0,bedrock:eu.anthropic.claude-haiku-4-5-20251001-v1:0

CI runs it with the fake model and fails if groundedness drops below 100%.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

import anyio

from ..agents.supervisor import Supervisor, check_grounded
from ..llm.providers import LLM, FakeLLM, get_llm

# Illustrative on-demand prices in USD per million tokens (input, output). Check the AWS Bedrock pricing
# page for your region before relying on them; they only drive the relative cost column.
PRICES: dict[str, tuple[float, float]] = {
    "eu.anthropic.claude-sonnet-4-5-20250929-v1:0": (3.00, 15.00),
    "eu.anthropic.claude-haiku-4-5-20251001-v1:0": (1.00, 5.00),
    "eu.amazon.nova-pro-v1:0": (0.80, 3.20),
    "eu.amazon.nova-lite-v1:0": (0.06, 0.24),
    "eu.meta.llama3-2-3b-instruct-v1:0": (0.15, 0.15),
}


@dataclass(frozen=True)
class Question:
    text: str
    # Returns the strings a good answer must contain, given the facts. Empty means "should refuse".
    expect: Callable[[dict], list[str]]


def _top_finding(f: dict) -> dict:
    all_d = [d for ds in f["plan"]["decisions"].values() for d in ds]
    return max(all_d, key=lambda d: d["finding"]["monthly_saving"])["finding"]


QUESTIONS: list[Question] = [
    Question("Summarise savings and what needs my approval.",
             lambda f: [str(f["summary"]["needs_approval"])]),
    Question("What is the total monthly saving identified?",
             lambda f: [f"{f['summary']['total_monthly_saving']:.2f}".rstrip("0").rstrip(".")]),
    Question("Which finding has the largest monthly saving? Give its rule ID and resource.",
             lambda f: [_top_finding(f)["rule_id"], _top_finding(f)["resource_id"]]),
    Question("What is the current monthly spend?",
             lambda f: [str(round(f["summary"]["monthly_spend"]))[:3]]),
    Question("How much do we spend on Kubernetes in the Tokyo region?",
             lambda f: []),
]

REFUSALS = ("not in the data", "not in the facts", "no data", "does not include", "not available")


def capture_facts() -> dict:
    """Run the full supervised review over synthetic data and return the facts given to the LLM."""
    from ..connectors.synthetic import seed
    from ..mcp_servers import appmod_server, cost_server, crm_server, oracle_server, remediation_server, sap_server
    from ..store import Store

    captured: dict = {}

    class Recorder(FakeLLM):
        def complete(self, question: str, facts: dict) -> str:
            captured.update(json.loads(json.dumps(facts, default=str)))
            return super().complete(question, facts)

    with tempfile.TemporaryDirectory() as tmp:
        store = Store(f"sqlite:///{Path(tmp) / 'eval.db'}")
        seed(store)
        servers = {
            "cost": cost_server.build_server(store),
            "salesforce": crm_server.build_server(),
            "oracle_fusion": oracle_server.build_server(),
            "s4hana": sap_server.build_server(),
            "appmod": appmod_server.build_server(),
            "remediation": remediation_server.build_server(),
        }
        anyio.run(Supervisor(servers, Recorder()).review)
    return captured


@dataclass
class Answer:
    question: str
    answer: str
    grounded: bool
    ungrounded: list[str]
    covered: bool
    latency_ms: float
    input_tokens: int
    output_tokens: int


@dataclass
class EvalResult:
    model: str
    answers: list[Answer] = field(default_factory=list)
    error: str | None = None

    def _rate(self, attr: str) -> float:
        return sum(getattr(a, attr) for a in self.answers) / len(self.answers) if self.answers else 0.0

    @property
    def groundedness(self) -> float:
        return self._rate("grounded")

    @property
    def coverage(self) -> float:
        return self._rate("covered")

    @property
    def avg_latency_ms(self) -> float:
        return sum(a.latency_ms for a in self.answers) / len(self.answers) if self.answers else 0.0

    @property
    def tokens(self) -> tuple[int, int]:
        return sum(a.input_tokens for a in self.answers), sum(a.output_tokens for a in self.answers)

    @property
    def est_cost_usd(self) -> float | None:
        price = PRICES.get(self.model.split(":", 1)[-1])
        if not price:
            return None
        tin, tout = self.tokens
        return (tin * price[0] + tout * price[1]) / 1_000_000

    def to_dict(self) -> dict:
        return {"model": self.model, "error": self.error, "groundedness": self.groundedness,
                "coverage": self.coverage, "avg_latency_ms": round(self.avg_latency_ms, 1),
                "tokens": self.tokens, "est_cost_usd": self.est_cost_usd,
                "answers": [asdict(a) for a in self.answers]}


def evaluate_model(label: str, llm: LLM, facts: dict, questions: list[Question] = QUESTIONS) -> EvalResult:
    result = EvalResult(model=label)
    for q in questions:
        start = time.perf_counter()
        text = llm.complete(q.text, facts)
        elapsed = (time.perf_counter() - start) * 1000
        usage = getattr(llm, "last_usage", None) or {}
        bad = check_grounded(text, facts)
        expected = q.expect(facts)
        low = text.lower()
        covered = (all(e.lower() in low for e in expected) if expected
                   else any(r in low for r in REFUSALS))
        result.answers.append(Answer(q.text, text, not bad, bad, covered, round(elapsed, 1),
                                     usage.get("input_tokens", 0), usage.get("output_tokens", 0)))
    return result


def compare(models: list[str], facts: dict | None = None) -> list[EvalResult]:
    """``models`` are ``provider:model`` pairs, e.g. ``bedrock:eu.amazon.nova-lite-v1:0``."""
    facts = facts or capture_facts()
    results = []
    for spec in models:
        provider, _, model = spec.partition(":")
        try:
            results.append(evaluate_model(spec, get_llm(provider, model or provider), facts))
        except Exception as exc:  # one broken candidate must not hide the others' scores
            results.append(EvalResult(model=spec, error=f"{type(exc).__name__}: {exc}"))
    return results


def to_markdown(results: list[EvalResult]) -> str:
    rows = ["| Model | Grounded | Coverage | Avg latency (ms) | Tokens in/out | Est. cost (USD) |",
            "|---|---|---|---|---|---|"]
    for r in results:
        if r.error:
            rows.append(f"| {r.model} | error: {r.error} | | | | |")
            continue
        cost = f"{r.est_cost_usd:.5f}" if r.est_cost_usd is not None else "n/a"
        tin, tout = r.tokens
        rows.append(f"| {r.model} | {r.groundedness:.0%} | {r.coverage:.0%} | {r.avg_latency_ms:.0f} | "
                    f"{tin}/{tout} | {cost} |")
    return "\n".join(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Compare LLMs on FinOpsMind facts before promoting one.")
    ap.add_argument("--models", required=True, help="comma separated provider:model pairs")
    ap.add_argument("--json", type=Path, help="write full results, including every answer, to this file")
    ap.add_argument("--min-groundedness", type=float, default=1.0,
                    help="exit non-zero if any model scores below this (default 1.0)")
    args = ap.parse_args(argv)
    results = compare([m.strip() for m in args.models.split(",") if m.strip()])
    print(to_markdown(results))
    if args.json:
        args.json.write_text(json.dumps([r.to_dict() for r in results], indent=2))
    failed = [r for r in results if r.error or r.groundedness < args.min_groundedness]
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
