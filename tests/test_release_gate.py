from types import SimpleNamespace

from ryzhuk_os.release_gate import ReleaseGate


def test_release_is_blocked_without_review_or_evidence():
    a = SimpleNamespace(id="a1", approval_state=SimpleNamespace(value="draft"))
    d = ReleaseGate().evaluate(a, review_approved=False)
    assert not d.allowed and d.reasons


def test_release_requires_all_conditions():
    a = SimpleNamespace(id="a1", approval_state=SimpleNamespace(value="approved"))
    d = ReleaseGate().evaluate(a, review_approved=True, evidence=("test://1",))
    assert d.allowed


def test_explicit_state_works_without_artifact_field():
    a = SimpleNamespace(id="a2")
    d = ReleaseGate().evaluate(
        a, review_approved=True, evidence=("test://2",), approval_state="approved"
    )
    assert d.allowed
