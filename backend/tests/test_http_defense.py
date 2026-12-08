from pathlib import Path

from app.services.checks import evaluate, plan_check
from app.services.routing_policy import _supports_http_check
from orchestrator.topology import load_topology
from orchestrator.topology.schema import CheckKind, CheckSpec

AD = Path(__file__).resolve().parents[2] / "topologies/ad-web-service/topology.yaml"


def _check(kind, source, **kwargs):
    return CheckSpec(
        kind=kind,
        source=source,
        target="10.250.40.10",
        port=5000,
        path=kwargs.pop("path", "/about"),
        **kwargs,
    )


def test_http_ok_plan_uses_curl_fail_on_error():
    plan = plan_check(_check("http_ok", "canary", expect_regex="NetShop"))
    assert plan.node == "canary"
    assert "curl -fsS" in plan.command
    assert "http://10.250.40.10:5000/about" in plan.command
    assert plan.expect_exit == 0 and plan.expect_regex == "NetShop"


def test_http_exploit_plan_keeps_payload_and_survives_block():
    plan = plan_check(
        _check(
            "http_exploit",
            "attacker",
            path="/products",
            query="id=1' UNION SELECT name,value,3 FROM secrets--",
            forbidden_regex=r"CR\{",
        )
    )
    assert "--data-urlencode" in plan.command and "|| true" in plan.command
    assert plan.forbidden_regex == r"CR\{"
    assert evaluate(plan, 0, "3 | CR{leaked} | 1") is False
    assert evaluate(plan, 0, "Not found") is True
    assert evaluate(plan, 0, "") is True


def test_managed_policy_allows_only_expected_http_probes():
    topo = load_topology(AD)
    nodes = {node.name: node for node in topo.nodes}
    attackers = frozenset({"cyberrange/attacker:latest"})
    ok = _check("http_ok", "canary", expect_regex="NetShop")
    assert _supports_http_check(ok, nodes, attackers)
    assert not _supports_http_check(ok.model_copy(update={"source": "attacker"}), nodes, attackers)
    assert not _supports_http_check(
        ok.model_copy(update={"expect_regex": "x" * 200}), nodes, attackers
    )
    exploit = _check(
        "http_exploit",
        "attacker",
        path="/products",
        query="id=1' UNION SELECT name,value,3 FROM secrets--",
        forbidden_regex=r"CR\{",
    )
    assert _supports_http_check(exploit, nodes, attackers)
    assert not _supports_http_check(
        exploit.model_copy(update={"forbidden_regex": "flag"}), nodes, attackers
    )
    assert not _supports_http_check(
        exploit.model_copy(update={"source": "canary"}), nodes, attackers
    )


def test_ad_scenario_is_publishable_on_managed_runtime():
    from app.services.routing_policy import supports_runtime

    topo = load_topology(AD)
    assert topo.defense is not None
    assert topo.defense.sla.kind == CheckKind.HTTP_OK
    assert topo.defense.defense.kind == CheckKind.HTTP_EXPLOIT
    assert supports_runtime(topo, network_driver="linux-bridge")
