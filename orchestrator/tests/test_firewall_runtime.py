"""Unit test firewall (giả lập iptables) và DockerRuntime.exec (giả lập container)."""

from __future__ import annotations

import subprocess
from types import SimpleNamespace

import pytest

from orchestrator.network import firewall
from orchestrator.runtime.docker_runtime import DockerRuntime


class FakeIptables:
    """Mô phỏng tối thiểu iptables: chain -> list rule (tuple)."""

    def __init__(self, chains=None):
        self.chains: dict[str, list[tuple]] = chains if chains is not None else {}
        self.calls: list[list[str]] = []

    def __call__(self, argv, capture_output, text, check):
        assert argv[:2] == ["iptables", "-w"]
        args = argv[2:]
        self.calls.append(args)
        op, chain, rest = args[0], args[1] if len(args) > 1 else None, tuple(args[2:])
        rc, out = 0, ""
        if op == "-L" or (op == "-n" and args[1] == "-L"):
            chain = args[2] if op == "-n" else chain
            rc = 0 if chain in self.chains else 1
        elif op == "-N":
            self.chains[chain] = []
        elif op == "-C":
            rc = 0 if rest in self.chains.get(chain, []) else 1
        elif op == "-A":
            self.chains[chain].append(rest)
        elif op == "-I":
            pos, rule = int(rest[0]), rest[1:]
            self.chains[chain].insert(pos - 1, rule)
        elif op == "-D":
            if rest in self.chains.get(chain, []):
                self.chains[chain].remove(rest)
            else:
                rc = 1
        elif op == "-S":
            if chain in self.chains:
                out = "\n".join(
                    [f"-N {chain}"] + [f"-A {chain} " + " ".join(r) for r in self.chains[chain]]
                )
            else:
                rc = 1
        if check and rc != 0:
            raise subprocess.CalledProcessError(rc, argv)
        return subprocess.CompletedProcess(argv, rc, stdout=out, stderr="")


@pytest.fixture
def ipt(monkeypatch):
    fake = FakeIptables()
    monkeypatch.setattr(firewall.subprocess, "run", fake)
    return fake


def test_ensure_base_chain_is_idempotent(ipt):
    firewall.ensure_base_chain()
    firewall.ensure_base_chain()
    assert ipt.chains["DOCKER-USER"] == [("-j", "CR-FORWARD")]
    assert ipt.chains["CR-FORWARD"] == [
        ("-i", "cb+", "-j", "DROP"),
        ("-o", "cb+", "-j", "DROP"),
        ("-j", "RETURN"),
    ]


def test_allow_bridge_goes_before_drop_and_revoke(ipt):
    firewall.ensure_base_chain()
    firewall.allow_bridge("cbabcdef00")
    firewall.allow_bridge("cbabcdef00")  # không chèn trùng
    chain = ipt.chains["CR-FORWARD"]
    assert chain[0] == ("-i", "cbabcdef00", "-o", "cbabcdef00", "-j", "ACCEPT")
    assert chain.count(chain[0]) == 1
    assert firewall.list_allowed_bridges() == ["cbabcdef00"]

    firewall.revoke_bridge("cbabcdef00")
    firewall.revoke_bridge("cbabcdef00")  # idempotent
    assert firewall.list_allowed_bridges() == []
    assert chain[-1] == ("-j", "RETURN")


def test_list_allowed_bridges_without_chain(ipt):
    assert firewall.list_allowed_bridges() == []


def test_cleanup_preserves_unrelated_accept_rules(ipt):
    firewall.ensure_base_chain()
    firewall.allow_bridge("cb-campus")
    firewall.allow_bridge("cbabcdef01")
    assert firewall.list_allowed_bridges() == ["cbabcdef01"]


# --------------------------------------------------------------------------- #
class FakeContainer:
    name = "cr-abcdef-h1"

    def __init__(self):
        self.exec_calls = []

    def exec_run(self, argv, user="", demux=False):
        self.exec_calls.append((argv, user))
        return SimpleNamespace(exit_code=0, output=b"pong\n")


@pytest.fixture
def rt():
    r = DockerRuntime.__new__(DockerRuntime)  # bỏ qua docker.from_env()
    r.seccomp_profile = None
    return r


def test_exec_string_goes_through_shell(rt):
    c = FakeContainer()
    res = rt.exec(c, "ping -c1 10.0.0.1 | tail -1")
    assert c.exec_calls[0] == (["sh", "-c", "ping -c1 10.0.0.1 | tail -1"], "")
    assert res.exit_code == 0 and res.output == "pong\n"


def test_exec_list_with_timeout_and_user(rt):
    c = FakeContainer()
    rt.exec(c, ["vtysh", "-c", "show ip route"], user="frr", timeout=10)
    assert c.exec_calls[0] == (["timeout", "10", "vtysh", "-c", "show ip route"], "frr")
