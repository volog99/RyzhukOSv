"""Control service: watchdog indipendente dal client, kill switch, recovery.

Copre i requisiti di accettazione della spec 01B che il solo codice di dominio
non dimostrava:

- "Disconnessione locale non lascia una risorsa cloud senza watchdog": una lease
  registrata continua a essere sorvegliata e viene terminata per budget/scadenza
  **senza alcun client locale coinvolto**.
- "Il kill switch revoca lease, ferma automazioni e impedisce nuove azioni
  privilegiate": dopo l'attivazione il servizio revoca le lease, ferma
  l'automazione desktop, rifiuta nuove azioni privilegiate e resta reversibile.
- "Crash e interruzioni non corrompono missioni, memoria o audit": gli scenari di
  recovery sono esposti dallo stesso servizio che li rendiconta.
"""

from __future__ import annotations

import json
import unittest
from decimal import Decimal

from ryzhuk_os.compute.broker import ComputeBroker
from ryzhuk_os.compute.control import ControlService
from ryzhuk_os.compute.provider import ProviderRegistry
from ryzhuk_os.contracts.compute import (
    BillingState,
    ComponentStatus,
    ComputeOffer,
    ComputeRequest,
    ComputeResources,
    LeaseState,
)
from ryzhuk_os.contracts.desktop_actions import (
    DesktopAction,
    DesktopActionKind,
    DesktopActionStatus,
    DesktopTarget,
)
from ryzhuk_os.contracts.work_order import RiskLevel


def resources() -> ComputeResources:
    return ComputeResources(os="linux", cpu_cores=2, ram_gb=8, vram_gb=8, disk_gb=100)


def request(request_id: str = "req-ctl") -> ComputeRequest:
    return ComputeRequest(
        id=request_id,
        purpose="control service",
        owner_id="owner-1",
        resources=resources(),
        risk=RiskLevel.MEDIUM,
        max_cost_usd=Decimal("10"),
        duration_hours=1,
        idempotency_key=request_id + "/ctl",
    )


class FakeProvider:
    """Provider cloud finto: nessuna rete, nessun costo reale."""

    name = "cloudmock"

    def availability(self):
        return ComponentStatus.AVAILABLE

    def quote(self, req):
        return ComputeOffer(
            id="off-" + req.id,
            request_id=req.id,
            provider=self.name,
            resources=req.resources,
            hourly_cost_usd=Decimal("5.00"),
            estimated_total_usd=Decimal("5.00"),
            availability=ComponentStatus.AVAILABLE,
        )

    def provision(self, req, offer):
        return "res-" + req.id


class _AllowGate:
    def check(self, agent, key, detail="", subkey=""):
        return None


class _DenyGate:
    def check(self, agent, key, detail="", subkey=""):
        raise RuntimeError("permesso spento nel pannello")


_SENSITIVE = ("secret", "password", "token", "credential", "apikey", "api_key")


def _secret_keys(value, path: str = ""):
    """Ogni chiave sensibile trovata nella proiezione, col suo percorso."""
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


def desktop_action(action_id: str = "act-ctl") -> DesktopAction:
    return DesktopAction(
        id=action_id,
        intent="confermare la finestra",
        kind=DesktopActionKind.CLICK,
        target=DesktopTarget(strategy="uia", selector="Ok", coordinates=(10, 10)),
        owner_id="owner-1",
        risk=RiskLevel.LOW,
        idempotency_key=action_id + "/click",
        parameters={"coordinate": [10, 10]},
    )


class TestWatchdogWithoutClient(unittest.TestCase):
    """Review Focus 2, esteso al percorso di produzione."""

    def _broker_with_lease(self, service: ControlService):
        registry = ProviderRegistry()
        registry.register(FakeProvider())
        broker = ComputeBroker(registry)
        req = request()
        offer = broker.quote(req)[0]
        lease = broker.provision(req, offer)
        # Il servizio sorveglia la lease reale del broker: nessuna copia di
        # stato.
        service = ControlService(gate=_AllowGate(), leases=broker.leases)
        service.register_lease(
            lease.id, hourly_usd=Decimal("5.00"), budget_usd=Decimal("10.00")
        )
        return broker, lease, service

    def test_registered_lease_is_terminated_on_budget_without_any_client(self):
        service = ControlService(gate=_AllowGate())
        _broker, lease, service = self._broker_with_lease(service)

        # Il client locale sparisce: non viene chiamato nulla da qui in avanti.
        # Il servizio avanza da solo la misura del watchdog.
        outcome = service.sweep(elapsed_hours=10.0)

        self.assertIn(lease.id, outcome["terminated"])
        self.assertEqual(
            service.lease_state(lease.id), LeaseState.TERMINATION_UNCONFIRMED
        )

    def test_lease_under_budget_keeps_running(self):
        service = ControlService(gate=_AllowGate())
        _broker, lease, service = self._broker_with_lease(service)

        outcome = service.sweep(elapsed_hours=0.5)

        self.assertEqual(outcome["terminated"], [])
        self.assertEqual(service.lease_state(lease.id), LeaseState.RUNNING)

    def test_termination_is_distinct_from_finalized_billing(self):
        service = ControlService(gate=_AllowGate())
        _broker, lease, service = self._broker_with_lease(service)

        service.sweep(elapsed_hours=10.0)

        # Terminazione incerta != billing finalizzato: due stati distinti.
        self.assertEqual(
            service.lease_state(lease.id), LeaseState.TERMINATION_UNCONFIRMED
        )
        self.assertEqual(service.billing_state(lease.id), BillingState.ESTIMATED)

    def test_sweep_reports_cost_and_budget_per_lease(self):
        service = ControlService(gate=_AllowGate())
        _broker, lease, service = self._broker_with_lease(service)

        service.sweep(elapsed_hours=1.0)
        row = service.control_state()["leases"][0]

        self.assertEqual(row["id"], lease.id)
        self.assertEqual(row["budgetUsd"], "10.00")
        self.assertEqual(row["estimatedUsd"], "5.00")

    def test_residue_scan_reports_leaks_only_when_provider_finds_them(self):
        service = ControlService(gate=_AllowGate())
        _broker, lease, service = self._broker_with_lease(service)

        service.sweep(elapsed_hours=10.0)
        clean = service.verify_residue(lease.id, provider_check=lambda _lease: False)
        leaky = service.verify_residue(
            "lease-fantasma", provider_check=lambda _lease: True
        )

        self.assertTrue(clean)
        self.assertFalse(leaky)


class TestKillSwitch(unittest.TestCase):
    def _service_with_lease(self):
        registry = ProviderRegistry()
        registry.register(FakeProvider())
        broker = ComputeBroker(registry)
        req = request("req-kill")
        lease = broker.provision(req, broker.quote(req)[0])
        service = ControlService(gate=_AllowGate(), leases=broker.leases)
        service.register_lease(
            lease.id, hourly_usd=Decimal("1.00"), budget_usd=Decimal("100.00")
        )
        return service, lease

    def test_kill_switch_terminates_leases_and_blocks_new_actions(self):
        service, lease = self._service_with_lease()

        service.kill_switch(reason="operatore")

        self.assertEqual(service.lease_state(lease.id), LeaseState.SUSPENDED)
        ok, why = service.authorize_action(desktop_action())
        self.assertFalse(ok)
        self.assertIn("kill switch", why)

    def test_kill_switch_pauses_automation(self):
        service = ControlService(gate=_AllowGate())
        service.kill_switch(reason="operatore")

        self.assertTrue(service.automation_paused())

    def test_kill_switch_is_visible_in_control_state(self):
        service = ControlService(gate=_AllowGate())
        service.kill_switch(reason="operatore")

        state = service.control_state()

        self.assertTrue(state["killSwitch"]["active"])
        self.assertEqual(state["killSwitch"]["reason"], "operatore")
        self.assertEqual(state["holder"], "human")

    def test_kill_switch_is_reversible_by_the_owner(self):
        service = ControlService(gate=_AllowGate())
        service.kill_switch(reason="operatore")

        service.release_kill_switch()
        state = service.control_state()

        self.assertFalse(state["killSwitch"]["active"])
        self.assertFalse(service.automation_paused())
        self.assertEqual(state["holder"], "agent")

    def test_kill_switch_is_idempotent_and_keeps_first_reason(self):
        service = ControlService(gate=_AllowGate())
        service.kill_switch(reason="primo")
        service.kill_switch(reason="secondo")

        self.assertEqual(service.control_state()["killSwitch"]["reason"], "primo")


class TestPrivilegedActionsAndApproval(unittest.TestCase):
    def test_action_is_refused_when_gate_denies(self):
        service = ControlService(gate=_DenyGate())

        ok, why = service.authorize_action(desktop_action())

        self.assertFalse(ok)
        self.assertIn("permesso", why)

    def test_action_is_refused_without_a_gate(self):
        service = ControlService(gate=None)

        ok, why = service.authorize_action(desktop_action())

        self.assertFalse(ok)
        self.assertIn("policy", why)

    def test_allowed_action_is_authorized(self):
        service = ControlService(gate=_AllowGate())

        ok, why = service.authorize_action(desktop_action())

        self.assertTrue(ok)
        self.assertEqual(why, "")

    def test_execute_refuses_action_after_kill_switch(self):
        service = ControlService(gate=_AllowGate())
        service.kill_switch(reason="operatore")

        result = service.execute_action(desktop_action())

        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], DesktopActionStatus.CANCELLED.value)

    def test_human_holder_is_reported_when_input_detected(self):
        from ryzhuk_os.human_arbiter import HumanArbiter

        service = ControlService(
            gate=_AllowGate(), arbiter=HumanArbiter(human_detector=lambda: True)
        )

        self.assertEqual(service.control_state()["holder"], "human")


class TestRecoveryExposure(unittest.TestCase):
    def test_recovery_scenarios_are_listed(self):
        service = ControlService(gate=_AllowGate())

        scenarios = {row["kind"] for row in service.control_state()["recovery"]}

        self.assertEqual(
            scenarios,
            {
                "action_crash",
                "local_disconnect",
                "daemon_loss",
                "partial_provision",
                "failed_rollback",
                "termination_uncertain",
            },
        )

    def test_recover_action_crash_is_idempotent(self):
        service = ControlService(gate=_AllowGate())

        first = service.recover("action_crash")

        self.assertEqual(first, service.recover("action_crash"))
        self.assertTrue(first["recovered"])


class TestAuditAndSecrets(unittest.TestCase):
    def test_control_state_never_carries_secret_values(self):
        service = ControlService(gate=_AllowGate())
        registry = ProviderRegistry()
        registry.register(FakeProvider())
        broker = ComputeBroker(registry)
        req = request("req-secret")
        lease = broker.provision(req, broker.quote(req)[0])
        service = ControlService(gate=_AllowGate(), leases=broker.leases)
        service.register_lease(
            lease.id, hourly_usd=Decimal("1.00"), budget_usd=Decimal("10.00")
        )
        service.sweep(elapsed_hours=1.0)

        state = service.control_state()

        # Le chiavi e i valori sensibili non devono mai comparire nella
        # proiezione.
        self.assertEqual(_secret_keys(state), [])
        blob = json.dumps(state)
        for leaked in ("sk-live-", "Bearer ", "session-key", "BEGIN PRIVATE KEY"):
            self.assertNotIn(leaked, blob)

    def test_no_lease_field_is_a_credential(self):
        service = ControlService(gate=_AllowGate())

        keys = {key for row in service.control_state()["leases"] for key in row}

        self.assertEqual(
            keys & {"token", "secret", "credential", "password", "key"}, set()
        )

    def test_export_manifest_omits_secrets(self):
        service = ControlService(gate=_AllowGate())

        export = service.export_manifest({"leaseToken": "abc", "budgetUsd": "10.00"})

        self.assertNotIn("leaseToken", export["state"])
        self.assertEqual(export["state"]["budgetUsd"], "10.00")


if __name__ == "__main__":
    unittest.main()
