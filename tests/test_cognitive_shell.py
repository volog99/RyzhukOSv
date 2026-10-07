import unittest

from ryzhuk_os.cognitive_shell import (
    LayoutProfile,
    NavigationState,
    density_for,
    normalize_layout,
    resolve_route,
)
from ryzhuk_os.contracts.common import ContractValidationError


class TestLayoutProfile(unittest.TestCase):
    def test_an_unknown_mode_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            LayoutProfile(id="p1", mode="fantasma")

    def test_an_unknown_density_is_rejected(self):
        with self.assertRaises(ContractValidationError):
            LayoutProfile(id="p1", density="spaziale")

    def test_a_corrupted_layout_is_normalized(self):
        fixed = normalize_layout(
            {"mode": "fantasma", "density": "spaziale", "monitors": ["m1"]},
            available_monitors=("m1",),
        )
        self.assertEqual(fixed.mode, "focus")
        self.assertEqual(fixed.density, "comfortable")

    def test_a_missing_monitor_falls_back_to_the_first_available(self):
        fixed = normalize_layout(
            {"monitors": ["mancante"]}, available_monitors=("reale",)
        )
        self.assertEqual(fixed.monitors, ("reale",))

    def test_no_monitors_is_tolerated(self):
        fixed = normalize_layout({"monitors": ["m1"]}, available_monitors=())
        self.assertEqual(fixed.monitors, ())


class TestNavigationState(unittest.TestCase):
    def test_back_and_forward_walk_the_history(self):
        nav = NavigationState()
        nav.go("home")
        nav.go("squadra", "agenti")
        nav.go("qualita", "confronto")
        self.assertEqual(nav.back(), "squadra/agenti")
        self.assertEqual(nav.forward(), "qualita/confronto")

    def test_back_at_the_start_returns_none(self):
        nav = NavigationState()
        nav.go("home")
        self.assertIsNone(nav.back())

    def test_breadcrumbs_grow_with_navigation(self):
        nav = NavigationState()
        nav.go("home")
        nav.go("squadra", "agenti")
        self.assertEqual(nav.breadcrumbs(), ("home", "squadra/agenti"))

    def test_deep_link_is_resolved_with_fallback(self):
        self.assertEqual(resolve_route("#/squadra/agenti"), ("squadra", "agenti"))
        self.assertEqual(resolve_route("#/qualita"), ("qualita", ""))
        self.assertEqual(resolve_route(""), ("home", "oggi"))


class TestDensity(unittest.TestCase):
    def test_a_small_window_uses_compact_density(self):
        self.assertEqual(density_for(500), "compact")
        self.assertEqual(density_for(1000), "comfortable")
        self.assertEqual(density_for(1600), "technical")


if __name__ == "__main__":
    unittest.main()
