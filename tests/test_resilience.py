import unittest

from ryzhuk_os.resilience import (
    CircuitBreaker,
    CircuitOpenError,
    CircuitRegistry,
    CircuitState,
)


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def tick(self, seconds: float) -> None:
        self.now += seconds

    def __call__(self) -> float:
        return self.now


class TestCircuitBreaker(unittest.TestCase):
    def test_a_closed_breaker_lets_requests_pass(self):
        breaker = CircuitBreaker(key="provider-a")
        self.assertTrue(breaker.allow())
        self.assertEqual(breaker.call(lambda: "ok"), "ok")
        self.assertEqual(breaker.state, CircuitState.CLOSED)

    def test_opens_after_consecutive_failures(self):
        clock = _Clock()
        breaker = CircuitBreaker(key="tool-x", failure_threshold=3, clock=clock)

        def boom() -> str:
            raise RuntimeError("down")

        for _ in range(3):
            with self.assertRaises(RuntimeError):
                breaker.call(boom)
        self.assertEqual(breaker.state, CircuitState.OPEN)
        self.assertFalse(breaker.allow())
        with self.assertRaises(CircuitOpenError):
            breaker.call(lambda: "never")

    def test_half_open_allows_one_trial_after_cooldown(self):
        clock = _Clock()
        breaker = CircuitBreaker(
            key="tool-x", failure_threshold=1, recovery_timeout=10.0, clock=clock
        )

        def boom() -> str:
            raise RuntimeError("down")

        with self.assertRaises(RuntimeError):
            breaker.call(boom)
        self.assertEqual(breaker.state, CircuitState.OPEN)

        clock.tick(10.0)
        self.assertTrue(breaker.allow())
        self.assertEqual(breaker.state, CircuitState.HALF_OPEN)
        self.assertEqual(breaker.call(lambda: "recovered"), "recovered")
        self.assertEqual(breaker.state, CircuitState.CLOSED)

    def test_a_failed_half_open_trial_reopens(self):
        clock = _Clock()
        breaker = CircuitBreaker(
            key="tool-x", failure_threshold=2, recovery_timeout=5.0, clock=clock
        )
        for _ in range(2):
            with self.assertRaises(RuntimeError):
                breaker.call(lambda: (_ for _ in ()).throw(RuntimeError("down")))
        self.assertEqual(breaker.state, CircuitState.OPEN)
        clock.tick(5.0)
        with self.assertRaises(RuntimeError):
            breaker.call(lambda: (_ for _ in ()).throw(RuntimeError("still down")))
        self.assertEqual(breaker.state, CircuitState.OPEN)

    def test_success_resets_the_failure_counter(self):
        clock = _Clock()
        breaker = CircuitBreaker(key="p", failure_threshold=3, clock=clock)
        with self.assertRaises(RuntimeError):
            breaker.call(lambda: (_ for _ in ()).throw(RuntimeError("x")))
        with self.assertRaises(RuntimeError):
            breaker.call(lambda: (_ for _ in ()).throw(RuntimeError("x")))
        self.assertEqual(breaker.failures, 2)
        breaker.call(lambda: "ok")
        self.assertEqual(breaker.failures, 0)
        self.assertEqual(breaker.state, CircuitState.CLOSED)


class TestCircuitRegistry(unittest.TestCase):
    def test_isolated_breakers_per_key(self):
        registry = CircuitRegistry(clock=_Clock(), failure_threshold=1)
        with self.assertRaises(RuntimeError):
            registry.call(
                "provider-a", lambda: (_ for _ in ()).throw(RuntimeError("x"))
            )
        registry.call("provider-b", lambda: "fine")
        self.assertTrue(registry.is_open("provider-a"))
        self.assertFalse(registry.is_open("provider-b"))

    def test_reset_clears_a_key(self):
        registry = CircuitRegistry(clock=_Clock(), failure_threshold=1)
        with self.assertRaises(RuntimeError):
            registry.call(
                "provider-a", lambda: (_ for _ in ()).throw(RuntimeError("x"))
            )
        self.assertTrue(registry.is_open("provider-a"))
        registry.reset("provider-a")
        self.assertFalse(registry.is_open("provider-a"))


if __name__ == "__main__":
    unittest.main()
