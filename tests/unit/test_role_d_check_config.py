"""Pure defensive-grading regression tests; no database or Docker required."""
import re

import pytest

from app.services.checks import evaluate, plan_challenge_checks

GOOD = {"kind": "command", "node": "pc", "command": "true", "expect_exit_code": 0}


@pytest.mark.parametrize("spec", [None, {}, {"check": None}, {"check": GOOD, "hidden_checks": None},
    {"check": GOOD, "hidden_checks": {}}, {"check": GOOD, "hidden_checks": [None]},
    {"check": {**GOOD, "expect_regex": "["}},
    {"check": {**GOOD, "expect_exit_code": None}},
    {"check": GOOD, "hidden_checks": [{**GOOD, "forbidden_regex": "["}]}])
def test_invalid_configuration_fails_closed(spec):
    with pytest.raises((ValueError, re.error)):
        plan_challenge_checks(spec)


def test_all_checks_are_planned_in_order():
    plans = plan_challenge_checks({"check": GOOD, "hidden_checks": [{**GOOD, "node": "other"}]})
    assert [plan.node for plan in plans] == ["pc", "other"]
    assert all(evaluate(plan, 0, "") for plan in plans)


@pytest.mark.parametrize("code", [-15, -9, -2, -1, 124, 127, 128, 143])
def test_execution_errors_cannot_pass_regex_only_check(code):
    plan, = plan_challenge_checks({"check": {**GOOD, "expect_exit_code": None, "expect_regex": "ready"}})
    assert not evaluate(plan, code, "ready")
    assert evaluate(plan, 0, "ready")
