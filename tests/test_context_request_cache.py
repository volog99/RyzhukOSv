"""Equivalent context requests may reuse a result; different scopes may not."""

from dataclasses import replace
from unittest import TestCase

from ryzhuk_os.agent_message_bus import AgentMessageBus
from ryzhuk_os.context_broker import ContextBroker, ContextItem, ContextRequest
from ryzhuk_os.work_orders import WorkOrderEngine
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
        self.bus = AgentMessageBus(repository)
        self.engine = WorkOrderEngine(repository, self.bus)
        self.broker = ContextBroker(repository, self.bus)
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
        self.assertEqual(second.confidence, first.confidence)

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


    def test_assignment_in_live_context_updates_before_cache_expiry(self):
        order = self.engine.create(project_id="project", title="Prepare a guide", objective="Write steps")
        self.engine.assign(order.id, "agent-first")
        request = replace(
            self.request, task_id=order.id, allowed_sources=("work_orders",),
            context_refs=(), max_answer_tokens=200,
        )

        first = self.broker.request(request)
        repeat = self.broker.request(request)
        self.assertIn("Agent: agent-first", first.answer)
        self.assertEqual(repeat.answer, first.answer)
        self.assertEqual(len([m for m in self.bus.pending("agent-a") if m.type == "context_answer"]), 1)

        self.engine.assign(order.id, "agent-new")
        updated = self.broker.request(request)
        self.assertIn("Agent: agent-new", updated.answer)
        self.assertNotIn("Agent: agent-first", updated.answer)

    def test_unavailable_source_can_answer_the_next_identical_request(self):
        registered_source = self.source

        class InitiallyUnavailable:
            name = "fixture"
            calls = 0

            def search(self, request):
                self.calls += 1
                if self.calls == 1:
                    raise RuntimeError("local source unavailable")
                return registered_source.search(request)

        self.broker.register_source(InitiallyUnavailable())
        first = self.broker.request(self.request)
        self.assertEqual(first.confidence, 0)
        self.assertTrue(first.missing_info)
        second = self.broker.request(self.request)
        self.assertEqual(second.refs, self.request.context_refs)
        self.assertFalse(second.missing_info)

    def test_work_order_references_stay_in_exact_project_scope(self):
        order = self.engine.create(project_id="project", title="Guide", objective="Write steps")
        sibling = self.engine.create(project_id="project", title="Index", objective="List guide")
        another = self.engine.create(project_id="project-old", title="Archive", objective="Sort notes")
        sibling_ref = "work-order://" + sibling.id
        another_ref = "work-order://" + another.id
        request = replace(
            self.request, task_id=order.id, allowed_sources=("work_orders",),
            context_refs=(sibling_ref, another_ref), max_answer_tokens=200,
        )

        explicit_scope = self.broker.request(request)
        implicit_scope = self.broker.request(replace(request, project_id=""))
        self.assertIn(sibling_ref, explicit_scope.refs)
        self.assertNotIn(another_ref, explicit_scope.refs)
        self.assertEqual(explicit_scope.refs, implicit_scope.refs)

    def test_conflicting_task_and_project_do_not_provide_order_context(self):
        order = self.engine.create(project_id="project-old", title="Archive", objective="Sort notes")
        request = replace(
            self.request, task_id=order.id, allowed_sources=("work_orders",),
            context_refs=(), max_answer_tokens=200,
        )
        self.assertEqual(self.broker.request(request).refs, ())

    def test_unknown_task_cannot_supply_a_project_scope(self):
        order = self.engine.create(project_id="project", title="Guide", objective="Write steps")
        request = replace(
            self.request, task_id="unknown", project_id="", allowed_sources=("work_orders",),
            context_refs=("work-order://" + order.id,), max_answer_tokens=200,
        )
        self.assertEqual(self.broker.request(request).refs, ())
