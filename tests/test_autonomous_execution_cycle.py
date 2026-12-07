from ryzhuk_os.execution_engine import AgentExecutionResult, ExecutionEngine, ExecutionPolicy
from ryzhuk_os.long_running_runtime import LongRunningRuntime
from ryzhuk_os.model_gateway import Gateway
from tests.test_scheduler_execution_engine import make_engine


class RetryExecutor:
    def __init__(self):
        self.calls = 0

    def execute(self, *, prompt, routing):
        self.calls += 1
        if self.calls == 1:
            raise RuntimeError("temporary provider timeout")
        return AgentExecutionResult(
            summary="recovered",
            artifact_refs=("artifact://retry-result",),
            token_spent=12,
            provider=routing.provider,
            model_id=routing.chosen_id,
        )


def test_execution_retries_transient_failure():
    orders, lead = make_engine()
    order = orders.create(
        project_id="p",
        title="retry task",
        objective="implement resilient code",
        assigned_agent="code-specialist",
    )
    executor = RetryExecutor()
    engine = ExecutionEngine(
        lead=lead,
        work_orders=orders,
        runtime=LongRunningRuntime(),
        executor=executor,
        gateway=Gateway(environ={"OPENAI_API_KEY": "test-only", "GOOGLE_API_KEY": "test-only"}),
        policy=ExecutionPolicy(max_parallel=1, max_retries=1),
    )
    records = engine.run_once(mission_id="retry", project_id="p")
    assert records[0].state == "completed"
    assert records[0].attempts == 2
    assert executor.calls == 2
    assert orders.get(order.id).state == "completed"


def test_execution_drains_until_idle():
    orders, lead = make_engine()
    orders.create(
        project_id="p",
        title="single task",
        objective="implement one thing",
        assigned_agent="code-specialist",
    )
    engine = ExecutionEngine(
        lead=lead,
        work_orders=orders,
        runtime=LongRunningRuntime(),
        executor=RetryExecutor(),
        gateway=Gateway(environ={"OPENAI_API_KEY": "test-only", "GOOGLE_API_KEY": "test-only"}),
        policy=ExecutionPolicy(max_parallel=1, max_retries=1),
    )
    records = engine.run_until_idle(mission_id="idle", project_id="p", max_cycles=3)
    assert len(records) == 1
