import unittest

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.owner_inbox import InboxItem, OwnerInbox, inspect_resource


def _item(item_id="i1", resource_hash="h1", expires_at=""):
    return InboxItem(
        id=item_id,
        kind="approval",
        resource_ref="model:candidate",
        resource_hash=resource_hash,
        expires_at=expires_at,
    )


class TestOwnerInbox(unittest.TestCase):
    def setUp(self):
        self.inbox = OwnerInbox(now="2026-01-01T00:00:00Z")

    def test_approve_with_matching_hash(self):
        self.inbox.enqueue(_item())
        result = self.inbox.act("i1", "approve", current_hash="h1")
        self.assertEqual(result.state, "approved")

    def test_approve_with_a_changed_hash_is_rejected(self):
        self.inbox.enqueue(_item())
        with self.assertRaises(ContractValidationError):
            self.inbox.act("i1", "approve", current_hash="h2")

    def test_a_stale_approval_is_rejected(self):
        self.inbox.enqueue(_item(expires_at="2000-01-01T00:00:00Z"))
        with self.assertRaises(ContractValidationError):
            self.inbox.act("i1", "approve", current_hash="h1")

    def test_deny_and_postpone(self):
        self.inbox.enqueue(_item())
        self.assertEqual(self.inbox.act("i1", "deny").state, "denied")
        self.inbox.enqueue(_item(item_id="i2"))
        self.assertEqual(self.inbox.act("i2", "postpone").state, "postponed")

    def test_a_resolved_item_cannot_be_acted_on_again(self):
        self.inbox.enqueue(_item())
        self.inbox.act("i1", "deny")
        with self.assertRaises(ContractValidationError):
            self.inbox.act("i1", "approve", current_hash="h1")

    def test_pending_returns_only_unresolved_items(self):
        self.inbox.enqueue(_item("i1"))
        self.inbox.enqueue(_item("i2"))
        self.inbox.act("i1", "deny")
        self.assertEqual([i.id for i in self.inbox.pending()], ["i2"])


class TestInspector(unittest.TestCase):
    def test_inspector_gives_a_uniform_view(self):
        view = inspect_resource(
            {"kind": "agent", "id": "a1", "name": "Dora", "state": "pronto"}
        )
        self.assertEqual(view["kind"], "agent")
        self.assertEqual(view["id"], "a1")

    def test_inspector_never_exposes_secrets(self):
        view = inspect_resource(
            {"kind": "agent", "id": "a1", "api_key": "sk-123", "token": "t"}
        )
        self.assertNotIn("api_key", view)
        self.assertNotIn("token", view)


if __name__ == "__main__":
    unittest.main()
