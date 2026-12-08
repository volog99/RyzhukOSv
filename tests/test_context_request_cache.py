"""Equivalent context requests may reuse a result; different scopes may not."""

from dataclasses import replace
from unittest import TestCase

from ryzhuk_os.agent_message_bus import AgentMessageBus
from ryzhuk_os.context_broker import ContextBroker, ContextItem, ContextRequest
from tests.test_context_broker import repo


class _FixtureSource:
    name = "fixture"

    def __init__(self):
        self.requests = []

    def search(self, request):
        self.requests.append(request)
        return [ContextItem(
            request.context_refs[0],
            "A long sample for measuring the requested cap. " * 4,
            self.name,
        )]


class ContextRequestCacheTests(TestCase):
    def setUp(self):
        repository = repo()
        self.source = _FixtureSource()
        self.broker = ContextBroker(repository, AgentMessageBus(repository))
        self.broker.register_source(self.source)
        self.request = ContextRequest(
            requester="agent-a", project_id="project", task_id="task",
            need="Read the sample", allowed_sources=("fixture",),
            context_refs=("sample://first",), max_answer_tokens=50,
        )

    def test_exact_repeat_reuses_answer_and_keeps_current_request_id(self):
        first = self.broker.request(self.request)
        second = self.broker.request(replace(self.request, request_id="second-request"))
        self.assertEqual(len(self.source.requests), 1)
        self.assertEqual(second.request_id, "second-request")
        self.assertEqual(second.answer, first.answer)
        self.assertEqual(second.refs, first.refs)

    def test_context_is_calculated_separately_for_each_requester(self):
        self.broker.request(self.request)
        other = self.broker.request(replace(self.request, requester="agent-b"))
        self.assertEqual([r.requester for r in self.source.requests], ["agent-a", "agent-b"])
        self.assertEqual(other.requester, "agent-b")

    def test_explicit_references_follow_the_current_request(self):
        first = self.broker.request(self.request)
        second = self.broker.request(replace(self.request, context_refs=("sample://second",)))
        self.assertEqual(first.refs, ("sample://first",))
        self.assertEqual(second.refs, ("sample://second",))
        self.assertEqual(len(self.source.requests), 2)

    def test_smaller_budget_stays_small_after_a_larger_answer(self):
        first = self.broker.request(self.request)
        second = self.broker.request(replace(self.request, max_answer_tokens=4))
        self.assertGreater(first.estimated_tokens, 4)
        self.assertLessEqual(second.estimated_tokens, 4)
        self.assertEqual(len(self.source.requests), 2)
