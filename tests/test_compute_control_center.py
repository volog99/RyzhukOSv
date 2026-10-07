"""Control Center: ogni capacità stabile deve avere un controllo frontend.

La spec 01B impone che le funzioni stabili siano utilizzabili dal frontend, non
solo dal terminale. Queste prove leggono `index.html` e verificano che il
pannello "Calcolo & Desktop" esponga davvero kill switch, sorveglianza delle
lease, costo, recovery e gli stati di caricamento/errore/offline/vuoto.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

PAGE = (
    Path(__file__).resolve().parents[1] / "ryzhuk_os" / "web" / "index.html"
).read_text(encoding="utf-8")


def _calcolo_panel() -> str:
    """Il corpo di `calcoloPanel`, dal `async function` alla chiusura."""
    return PAGE.split("async function calcoloPanel()", 1)[1].split(
        "\nasync function ", 1
    )[0]


class TestComputeControlCenter(unittest.TestCase):
    def test_panel_reads_the_control_state_endpoint(self):
        panel = _calcolo_panel()

        self.assertIn("/api/compute/control-state", panel)

    def test_panel_exposes_the_kill_switch(self):
        panel = _calcolo_panel()

        self.assertIn("killSwitch", panel)
        self.assertIn("calcoloKillSwitch", panel)
        self.assertIn("/api/compute/kill-switch", PAGE)

    def test_kill_switch_action_is_wired_to_both_directions(self):
        self.assertIn("/api/compute/kill-switch/release", PAGE)

    def test_kill_switch_confirms_before_acting(self):
        handler = PAGE.split("async function calcoloKillSwitch", 1)[1].split(
            "\nasync function ", 1
        )[0]

        # Niente azione irreversibile senza conferma esplicita e motivazione.
        self.assertIn("confirm: true", handler)
        self.assertIn("prompt", handler)

    def test_panel_shows_live_leases_and_cost(self):
        panel = _calcolo_panel()

        self.assertIn("leases", panel)
        self.assertIn("estimatedUsd", panel)
        self.assertIn("budgetUsd", panel)

    def test_panel_shows_billing_state_distinct_from_lease_state(self):
        panel = _calcolo_panel()

        self.assertIn("billingState", panel)
        self.assertIn("l.state", panel)

    def test_panel_shows_the_control_holder(self):
        panel = _calcolo_panel()

        self.assertIn("ctl.holder", panel)
        self.assertIn("uac", panel)

    def test_panel_shows_recovery_scenarios(self):
        panel = _calcolo_panel()

        self.assertIn("ctl.recovery", panel)

    def test_panel_shows_residue_leaks(self):
        panel = _calcolo_panel()

        self.assertIn("residueLeaks", panel)

    def test_panel_shows_automation_pause_state(self):
        panel = _calcolo_panel()

        self.assertIn("automationPaused", panel)

    def test_panel_shows_the_autonomous_watchdog(self):
        panel = _calcolo_panel()

        self.assertIn("ctl.watchdog", panel)
        self.assertIn("wd.ticks", panel)
        self.assertIn("wd.lastError", panel)

    def test_panel_declares_whether_leases_are_persistent(self):
        panel = _calcolo_panel()

        self.assertIn("ctl.persistent", panel)
        self.assertIn("persistenti", panel)

    def test_panel_can_force_a_watchdog_tick(self):
        panel = _calcolo_panel()

        self.assertIn("calcoloWatchdogTick", panel)
        self.assertIn("/api/compute/watchdog/tick", PAGE)

    def test_panel_can_put_a_lease_under_watch(self):
        panel = _calcolo_panel()

        self.assertIn("calcoloRegistraLease", panel)
        self.assertIn("/api/compute/leases", PAGE)

    def test_lease_registration_refuses_without_a_budget(self):
        handler = PAGE.split("async function calcoloRegistraLease", 1)[1].split(
            "\nasync function ", 1
        )[0]

        self.assertIn("budget", handler)
        self.assertIn("alert", handler)

    def test_panel_has_loading_state(self):
        body = PAGE.split("async function calcoloPanel()", 1)[1]

        self.assertIn("caricamento", body[:400])

    def test_panel_has_error_state(self):
        self.assertIn("errore:", _calcolo_panel())

    def test_panel_has_offline_state_without_faking_fresh_data(self):
        panel = _calcolo_panel()

        self.assertIn("offline", panel)

    def test_panel_has_empty_states(self):
        panel = _calcolo_panel()

        self.assertIn('class="void"', panel)

    def test_unknown_values_are_labelled_not_shown_as_zero(self):
        panel = _calcolo_panel()

        self.assertIn("'ignoto'", panel)

    def test_sez_helper_is_defined_at_module_scope(self):
        # Se `sez` tornasse dentro un altro pannello, calcoloPanel fallirebbe a
        # runtime.
        self.assertIn("\nconst sez = (t, testo) =>", PAGE)
        self.assertGreaterEqual(PAGE.count("const sez = "), 1)

    def test_the_registry_still_points_at_the_panel(self):
        self.assertRegex(PAGE, r"'org/calcolo':\s*\{[^}]*calcoloPanel\(\)")


if __name__ == "__main__":
    unittest.main()
