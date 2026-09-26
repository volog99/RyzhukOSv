import unittest

from ryzhuk_os.compute_router import ComputeRouter, decide, estimate_training_vram


class TestComputeRouter(unittest.TestCase):
    def test_a_small_model_runs_locally(self):
        router = ComputeRouter(local_vram_gb=8, local_ram_gb=32)
        # ~1 miliardo di parametri: 1e9 * 2 * 4 / 1e9 ≈ 8 GB (al limite, sta in locale)
        self.assertEqual(router.route_training(500_000_000), "local")

    def test_a_large_model_goes_remote(self):
        router = ComputeRouter(local_vram_gb=8, local_ram_gb=32)
        # 7 miliardi di parametri: 7e9 * 2 * 4 / 1e9 ≈ 56 GB (non sta in locale)
        self.assertEqual(router.route_training(7_000_000_000), "remote")

    def test_a_job_that_needs_too_much_ram_goes_remote(self):
        router = ComputeRouter(local_vram_gb=8, local_ram_gb=32)
        self.assertEqual(router.route({"vramGb": 4, "ramGb": 64}), "remote")

    def test_a_job_that_fits_is_local(self):
        router = ComputeRouter(local_vram_gb=8, local_ram_gb=32)
        self.assertEqual(router.route({"vramGb": 6, "ramGb": 16}), "local")

    def test_estimate_is_deterministic_and_declared(self):
        self.assertEqual(
            estimate_training_vram(1_000_000_000), estimate_training_vram(1_000_000_000)
        )
        self.assertGreater(estimate_training_vram(1_000_000_000), 7.0)

    def test_decide_uses_local_when_both_fit(self):
        self.assertEqual(decide(8, 32, 6, 16), "local")


if __name__ == "__main__":
    unittest.main()
