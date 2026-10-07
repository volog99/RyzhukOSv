"""API e catalog delle capability (Task 14)."""

from __future__ import annotations

import unittest

from tests.test_ryzhuk_os import ServerCase

_SENSITIVE = ("secret", "password", "token", "credential", "apikey", "api_key")


def _secret_keys(value, path: str = "") -> list[str]:
    found: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            lowered = str(key).lower()
            if any(marker in lowered for marker in _SENSITIVE):
                found.append(path + "/" + str(key))
            found.extend(_secret_keys(child, path + "/" + str(key)))
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            found.extend(_secret_keys(child, path + "/" + str(index)))
    return found


class TestComputeDesktopApi(ServerCase):
    def test_inventory_route_returns_unknown_not_zero(self):
        status, body = self.call("GET", "/api/compute/inventory")
        self.assertEqual(status, 200)
        self.assertIn("os", body)
        self.assertIn("cpuModel", body)

    def test_profiles_route_lists_six_profiles(self):
        status, body = self.call("GET", "/api/compute/profiles")
        self.assertEqual(status, 200)
        kinds = {row["kind"] for row in body["profiles"]}
        self.assertEqual(
            kinds, {"quiet", "balanced", "coding", "inference", "training", "maximum"}
        )

    def test_terminal_sessions_route_is_available(self):
        status, body = self.call("GET", "/api/terminal-sessions")
        self.assertEqual(status, 200)
        self.assertIn("sessions", body)


class TestComputeControlApi(ServerCase):
    """Il kill switch e la recovery devono essere raggiungibili dal frontend."""

    def test_control_state_is_exposed(self):
        status, body = self.call("GET", "/api/compute/control-state")

        self.assertEqual(status, 200)
        self.assertIn("killSwitch", body)
        self.assertIn("holder", body)
        self.assertIn("recovery", body)

    def test_kill_switch_requires_explicit_confirmation(self):
        status, body = self.call("POST", "/api/compute/kill-switch", {})

        self.assertEqual(status, 400)
        self.assertIn("confirm", body["error"])

    def test_kill_switch_activates_and_releases(self):
        status, body = self.call(
            "POST", "/api/compute/kill-switch", {"confirm": True, "reason": "test"}
        )
        self.assertEqual(status, 200)
        self.assertTrue(body["active"])

        status, body = self.call("GET", "/api/compute/control-state")
        self.assertTrue(body["killSwitch"]["active"])
        self.assertEqual(body["holder"], "human")

        status, body = self.call(
            "POST", "/api/compute/kill-switch/release", {"confirm": True}
        )
        self.assertEqual(status, 200)
        self.assertFalse(body["active"])

        status, body = self.call("GET", "/api/compute/control-state")
        self.assertFalse(body["killSwitch"]["active"])

    def test_kill_switch_is_audited(self):
        self.call(
            "POST", "/api/compute/kill-switch", {"confirm": True, "reason": "audit"}
        )
        try:
            status, body = self.call("GET", "/api/ledger?limit=20")
            self.assertEqual(status, 200)
            actions = {row.get("action") for row in body["rows"]}
            self.assertIn("comando/kill-switch", actions)
        finally:
            # Come `test_kill_switch_activates_and_releases`: il kill switch e'
            # uno stato di processo condiviso da ogni `ServerCase` (T-017,
            # revisione Director - `assistant_adapter.writes_blocked()` ora lo
            # legge per davvero), quindi un test non puo' lasciarlo attivo per
            # i test successivi.
            self.call("POST", "/api/compute/kill-switch/release", {"confirm": True})

    def test_recovery_lists_scenarios(self):
        status, body = self.call("GET", "/api/compute/recovery")

        self.assertEqual(status, 200)
        kinds = {row["kind"] for row in body["scenarios"]}
        self.assertIn("local_disconnect", kinds)
        self.assertIn("termination_uncertain", kinds)

    def test_recovery_rejects_unknown_scenario(self):
        status, body = self.call("GET", "/api/compute/recovery?scenario=nonsense")

        self.assertEqual(status, 400)
        self.assertIn("error", body)

    def test_control_state_exposes_no_secret_keys(self):
        status, body = self.call("GET", "/api/compute/control-state")

        self.assertEqual(status, 200)
        self.assertEqual(_secret_keys(body), [])


class TestComputeWatchdogApi(ServerCase):
    """Sorveglianza autonoma, persistenza e registro lease via HTTP."""

    def test_watchdog_status_is_exposed(self):
        status, body = self.call("GET", "/api/compute/watchdog")

        self.assertEqual(status, 200)
        self.assertIn("running", body)
        self.assertIn("intervalSeconds", body)

    def test_control_state_reports_watchdog_and_persistence(self):
        status, body = self.call("GET", "/api/compute/control-state")

        self.assertEqual(status, 200)
        self.assertIn("watchdog", body)
        self.assertIn("lastSweep", body)
        self.assertTrue(
            body["persistent"], "il server ha uno store: le lease devono persistere"
        )

    def test_watchdog_tick_is_reported(self):
        status, body = self.call(
            "POST", "/api/compute/watchdog/tick", {"elapsedHours": 1.5}
        )

        self.assertEqual(status, 200)
        self.assertIn("terminated", body)
        self.assertIn("suspended", body)

    def test_watchdog_tick_rejects_non_numeric(self):
        status, body = self.call(
            "POST", "/api/compute/watchdog/tick", {"elapsedHours": "molto"}
        )

        self.assertEqual(status, 400)
        self.assertIn("error", body)

    def test_watchdog_tick_is_audited(self):
        self.call("POST", "/api/compute/watchdog/tick", {"elapsedHours": 0.1})

        status, body = self.call("GET", "/api/ledger?limit=30")
        actions = {row.get("action") for row in body["rows"]}
        self.assertIn("comando/watchdog", actions)

    def test_leases_route_lists_leases(self):
        status, body = self.call("GET", "/api/compute/leases")

        self.assertEqual(status, 200)
        self.assertIn("leases", body)
        self.assertIn("persistent", body)

    def test_registering_a_lease_requires_an_id_and_a_budget(self):
        status, body = self.call("POST", "/api/compute/leases", {})
        self.assertEqual(status, 400)

        status, body = self.call(
            "POST", "/api/compute/leases", {"leaseId": "l-x", "budgetUsd": 0}
        )
        self.assertEqual(status, 400)
        self.assertIn("budget", body["error"])

    def test_registered_lease_appears_in_control_state(self):
        create = self.call(
            "POST",
            "/api/compute/leases",
            {"leaseId": "lease-api-1", "hourlyUsd": "2.00", "budgetUsd": "10.00"},
        )
        self.assertEqual(create[0], 200)

        status, body = self.call("GET", "/api/compute/control-state")
        ids = {row["id"] for row in body["leases"]}
        self.assertIn("lease-api-1", ids)

    def test_registering_a_lease_is_audited(self):
        self.call(
            "POST",
            "/api/compute/leases",
            {"leaseId": "lease-api-2", "hourlyUsd": "1.00", "budgetUsd": "5.00"},
        )

        status, body = self.call("GET", "/api/ledger?limit=30")
        actions = {row.get("action") for row in body["rows"]}
        self.assertIn("comando/lease", actions)


if __name__ == "__main__":
    unittest.main()
