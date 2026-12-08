import anyio
from mcp.client.client import Client

from finopsmind.agents import Supervisor, check_grounded
from finopsmind.llm.providers import FakeLLM
from finopsmind.mcp_servers import (
    appmod_server,
    cost_server,
    crm_server,
    oracle_server,
    remediation_server,
    sap_server,
)


def servers(store):
    return {
        "cost": cost_server.build_server(store),
        "salesforce": crm_server.build_server(),
        "oracle_fusion": oracle_server.build_server(),
        "s4hana": sap_server.build_server(),
        "appmod": appmod_server.build_server(),
        "remediation": remediation_server.build_server(),
    }


def test_cost_server_exposes_expected_tools(store):
    async def run():
        async with Client(cost_server.build_server(store)) as c:
            names = {t.name for t in (await c.list_tools()).tools}
            assert {"ingest", "cost_summary", "app_costs", "find_savings", "plan_actions",
                    "spend_anomalies", "learn", "patterns"} <= names

    anyio.run(run)


def test_every_source_module_shares_one_contract():
    async def run():
        for build in (crm_server.build_server, oracle_server.build_server, sap_server.build_server):
            async with Client(build()) as c:
                assert [t.name for t in (await c.list_tools()).tools] == ["spend_snapshot"]

    anyio.run(run)


class LyingLLM:
    name = "liar"

    def complete(self, question, facts):
        return "You can save GBP 987654.32 a month by applying FM-999."


def test_full_review_across_all_modules(store):
    result = anyio.run(Supervisor(servers(store), FakeLLM()).review)

    assert set(result.summary["sources"]) == {"salesforce", "oracle_fusion", "s4hana"}
    rules = {d["finding"]["rule_id"] for ds in result.plan["decisions"].values() for d in ds}
    assert {"FM-007", "FM-008", "FM-009"} <= rules  # SaaS licences, ERP renewal, duplicate ERP supplier
    assert any(a["resource_id"] == "aws-vm-004" and a["kind"] == "spike" for a in result.anomalies)
    assert result.learned["new_candidates"]
    assert result.pending_approval, "deletes and high risk items must wait for a human"
    assert {d["disposition"] for d in result.dispositions} >= {"refactor", "retire"}
    assert result.narrative_grounded
    agents = [s.agent for s in result.trace]
    assert agents.index("ingestion") < agents.index("detection") < agents.index("remediation")
    assert all(s.ok for s in result.trace)


def test_learning_loop_confirms_recurring_patterns(store):
    sup = Supervisor(servers(store), FakeLLM())
    anyio.run(sup.review)
    second = anyio.run(sup.review)
    assert any("spike:aws-vm-004" == k for k in second.learned["confirmed"])
    assert any(a.agent == "learning" for a in second.alerts)


def test_supervisor_discards_ungrounded_narrative(store):
    result = anyio.run(Supervisor(servers(store), LyingLLM()).review)
    assert not result.narrative_grounded
    assert "987654" not in result.narrative
    assert any("not in the data" in a.message for a in result.alerts)


def test_circuit_breaker_limits_auto_actions(store):
    result = anyio.run(Supervisor(servers(store), FakeLLM(), max_auto_actions=3).review)
    assert len(result.plan["decisions"]["dry_run"]) == 3
    assert any("circuit" in a.message or "over the limit" in a.message for a in result.alerts)


def test_failing_source_is_isolated(store):
    s = servers(store)
    s["s4hana"] = "http://127.0.0.1:9/mcp"  # unreachable module
    result = anyio.run(Supervisor(s, FakeLLM()).review)
    assert "s4hana" not in result.summary["sources"]
    assert {"salesforce", "oracle_fusion"} <= set(result.summary["sources"])
    assert any("s4hana unreachable" in a.message for a in result.alerts)


def test_grounding_check():
    facts = {"plan": {"total_monthly_saving": 1234.5}, "rule": "FM-003"}
    assert check_grounded("Save GBP 1,234.50 via FM-003", facts) == []
    assert check_grounded("Save GBP 5000 via FM-001", facts) == ["5000", "FM-001"]
