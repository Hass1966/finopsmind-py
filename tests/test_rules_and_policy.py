from finopsmind.models import ActionType, Finding, Provider, Resource
from finopsmind.policy import RiskPolicy
from finopsmind.rules import RuleEngine
from finopsmind.rules.catalogue import nonprod_always_on, unattached_volume, unused_saas_licences


def vm(**kw):
    base = dict(id="vm1", provider=Provider.AWS, service="ec2", name="vm1",
                tags={"owner": "a", "cost_centre": "b", "application": "c"})
    return Resource(**{**base, **kw})


def test_nonprod_always_on_saves_64_percent():
    f = nonprod_always_on(vm(environment="nonprod", always_on=True), 1000)
    assert f and f.monthly_saving == 640 and f.risk == 1


def test_prod_is_never_scheduled():
    assert nonprod_always_on(vm(environment="prod", always_on=True), 1000) is None


def test_unattached_disk_is_delete_action():
    disk = Resource(id="d", provider=Provider.AWS, service="ebs", name="d", attached=False)
    assert unattached_volume(disk, 50).action is ActionType.DELETE


def test_saas_licence_saving_is_per_unused_seat():
    lic = Resource(id="s", provider=Provider.SAAS, service="salesforce_licence", name="s",
                   seats_assigned=100, seats_active=80)
    assert unused_saas_licences(lic, 10000).monthly_saving == 2000


def test_engine_on_synthetic_estate_finds_every_rule(store):
    from datetime import date, timedelta

    from finopsmind.connectors.synthetic import SyntheticConnector, erp_snapshot

    end = date.today()
    start = end - timedelta(days=29)
    syn = SyntheticConnector()
    saas = [r for r in syn.fetch_resources() if r.provider.value == "saas"]
    store.upsert_resources(saas)
    store.add_costs([c for c in syn.fetch_costs(start, end) if c.resource_id == "sfdc-sales-cloud"])
    for system in ("oracle_fusion", "s4hana"):
        res, costs = erp_snapshot(system, start, end)
        store.upsert_resources(res)
        store.add_costs(costs)
    findings = RuleEngine().evaluate(store.list_resources(), store.monthly_cost_by_resource())
    expected = {f"FM-00{i}" for i in range(1, 10)}
    assert {f.rule_id for f in findings} >= expected
    assert findings == sorted(findings, key=lambda f: -f.monthly_saving)


def _finding(action, risk):
    return Finding(rule_id="x", resource_id="r", title="t", detail="d", action=action,
                   monthly_saving=1, risk=risk)


def test_policy_never_auto_deletes():
    d = RiskPolicy(auto_apply_max_risk=5, dry_run=False).decide(_finding(ActionType.DELETE, 1))
    assert d.outcome == "needs_approval"


def test_policy_threshold_and_dry_run():
    p = RiskPolicy(auto_apply_max_risk=2, dry_run=True)
    assert p.decide(_finding(ActionType.RIGHTSIZE, 3)).outcome == "needs_approval"
    assert p.decide(_finding(ActionType.RIGHTSIZE, 2)).outcome == "dry_run"
    assert RiskPolicy(2, dry_run=False).decide(_finding(ActionType.TAG, 1)).outcome == "auto_applied"
