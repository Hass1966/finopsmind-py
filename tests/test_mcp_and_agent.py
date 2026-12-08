import anyio
from mcp.client.client import Client

from finopsmind.agents import Orchestrator
from finopsmind.llm.providers import FakeLLM
from finopsmind.mcp_servers import appmod_server, cost_server, crm_server
from finopsmind.store import Store


def test_cost_server_exposes_expected_tools(store):
    async def run():
        async with Client(cost_server.build_server(store)) as c:
            names = {t.name for t in (await c.list_tools()).tools}
            assert {"ingest", "cost_summary", "app_costs", "find_savings", "plan_actions"} <= names

    anyio.run(run)


def test_review_runs_across_three_mcp_modules(tmp_path):
    store = Store(f"sqlite:///{tmp_path / 'agent.db'}")
    from datetime import date, timedelta

    from finopsmind.connectors.synthetic import SyntheticConnector

    syn = SyntheticConnector()
    cloud = [r for r in syn.fetch_resources() if r.provider.value != "saas"]
    store.upsert_resources(cloud)
    ids = {r.id for r in cloud}
    end = date.today()
    store.add_costs([c for c in syn.fetch_costs(end - timedelta(days=29), end) if c.resource_id in ids])

    orch = Orchestrator(
        {
            "cost": cost_server.build_server(store),
            "crm": crm_server.build_server(),
            "appmod": appmod_server.build_server(),
        },
        FakeLLM(),
    )
    result = anyio.run(orch.review)

    # SaaS licences arrived via the CRM module and were ingested by the cost module.
    saas = [d for ds in result.plan["decisions"].values() for d in ds
            if d["finding"]["resource_id"] == "sfdc-sales-cloud"]
    assert saas, "licence finding should come through the CRM -> cost handoff"
    assert {d["disposition"] for d in result.dispositions} >= {"refactor", "retire"}
    assert [s.tool for s in result.trace] == [
        "licence_snapshot", "ingest", "plan_actions", "app_costs", "recommend"
    ]
    assert all(s.ok for s in result.trace)
    assert "total monthly saving" in result.narrative
