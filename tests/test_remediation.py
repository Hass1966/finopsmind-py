import json

import anyio
from mcp.client.client import Client

from finopsmind.mcp_servers import remediation_server


def _decision(action, outcome, saving=10.0):
    return {"finding": {"rule_id": "FM-X", "resource_id": f"r-{action}", "title": "t", "detail": "d", "action": action,
                        "monthly_saving": saving, "risk": 1, "evidence": {}}, "outcome": outcome, "reason": ""}


def _json(res):
    return json.loads(res.content[0].text)


def test_queue_approve_and_audit():
    async def run():
        async with Client(remediation_server.build_server()) as c:
            out = _json(await c.call_tool("submit", {"decisions": [
                _decision("stop_schedule", "dry_run"), _decision("delete", "needs_approval", 50)]}))
            assert out == {"executed_or_ticketed": 1, "pending_approval": 1, "already_handled": 0, "dry_run": True}
            pending = _json(await c.call_tool("pending", {}))
            item = _json(await c.call_tool("approve", {"action_id": pending["id"], "approver": "hassan"}))
            assert item["status"] == "ticket_raised" and item["approved_by"] == "hassan"  # deletes are tickets
            again = await c.call_tool("approve", {"action_id": pending["id"], "approver": "hassan"})
            assert again.is_error
    anyio.run(run)
