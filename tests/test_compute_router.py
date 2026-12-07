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
        # La regola e' "entra nella VRAM locale -> locale, altrimenti remoto", e
        # il numero viene da `estimate_training_vram` (2 byte/parametro, overhead
        # 4x). Le due soglie qui sono esplicite: un modello piccolo entra, uno
        # grande no. Il valore di 500M parametri usato prima non era coerente
        # con questa stima (3.7 GB su 8 GB), quindi non decide il confine.
        router = ComputeRouter(8, 32)
        self.assertLess(estimate_training_vram(100_000_000), 8)
        self.assertEqual(router.route_training(100_000_000), "local")
        self.assertGreater(estimate_training_vram(20_000_000_000), 8)
        self.assertEqual(router.route_training(20_000_000_000), "remote")


if __name__ == "__main__":
    unittest.main()
