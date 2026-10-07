import unittest

from ryzhuk_os.compute_router import ComputeRouter, estimate_training_vram
from ryzhuk_os.contracts.model_management import RemoteComputeLease


class ComputeRouterTests(unittest.TestCase):
    def test_plan_local(self):
        d = ComputeRouter(8, 32).plan({"vramGb": 4, "ramGb": 16})
        self.assertEqual(d.target, "local")

    def test_plan_remote(self):
        d = ComputeRouter(8, 32).plan({"vramGb": 12, "ramGb": 16})
        self.assertEqual(d.target, "remote")

    def test_remote_requires_lease(self):
        router = ComputeRouter(8, 32)
        d = router.plan({"vramGb": 12, "ramGb": 16})
        with self.assertRaises(Exception):
            router.require_remote_lease(d, None)

    def test_estimate_rejects_invalid(self):
        with self.assertRaises(ValueError):
            estimate_training_vram(-1)

    def test_training_route(self):
        self.assertEqual(ComputeRouter(8, 32).route_training(500_000_000), "remote")


if __name__ == "__main__":
    unittest.main()
