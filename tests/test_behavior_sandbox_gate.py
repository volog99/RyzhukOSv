"""T-008b, punto 3: `sandbox_required_effective` agganciato a un consumatore
reale — `Hub.edit_code`, sul solo passo «applica» (l'unico che tocca
davvero un file, per il docstring gia' in hub.py). Bersaglio scelto apposta
piccolo: `tests/test_ryzhuk_os.py::TestSelfEdit` usa `selfedit.Editor`
direttamente, mai `Hub.edit_code`, quindi questo aggancio non la tocca.

Gli altri due effetti richiesti (`tool_search_limits`, `cost_mode_for`) non
hanno un consumatore reale nel codice: vedi il report di T-008b per le prove
di ricerca (nessuno strumento di ricerca web/esterna esiste nel repository, e
`model_routing.route()`/`CostMode` non sono mai chiamati fuori da
`model_routing.py` e da `behavior_profiles.py` stesso).
"""

from __future__ import annotations
import unittest

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))


from test_ryzhuk_os import HubCase  # noqa: E402

from ryzhuk_os import permissions, selfedit  # noqa: E402


class TestSandboxRequiredGatesApply(HubCase):
    def setUp(self):
        super().setUp()
        self.store.set_setting("cap.codice", permissions.ON)
        self._root = Path(tempfile.mkdtemp())
        (self._root / "mini.py").write_text(
            "def saluta():\n    return 'ciao'\n", encoding="utf-8"
        )
        self._original_root = selfedit.ROOT
        selfedit.ROOT = self._root
        self.addCleanup(self._restore_root)

    def _restore_root(self) -> None:
        selfedit.ROOT = self._original_root

    def _agent_with_approved_plan(self) -> dict:
        agent = self.store.add_agent(name="Dora")
        self.hub.edit_code(agent, [{"azione": "piano", "testo": "test"}])
        return agent

    def test_apply_is_blocked_without_confirmation_when_sandbox_is_required(self):
        agent = self._agent_with_approved_plan()
        report = self.hub.edit_code(
            agent,
            [{"azione": "applica", "proposta": "non-esiste"}],
            sandbox_required=True,
        )
        self.assertIn("bloccato", report)
        self.assertIn("sandbox", report)

    def test_apply_proceeds_when_sandbox_is_not_required(self):
        agent = self._agent_with_approved_plan()
        report = self.hub.edit_code(
            agent,
            [{"azione": "applica", "proposta": "non-esiste"}],
            sandbox_required=False,
        )
        self.assertNotIn(
            "bloccato: il profilo comportamento richiede la sandbox", report
        )

    def test_apply_proceeds_once_the_sandbox_is_confirmed(self):
        agent = self._agent_with_approved_plan()
        report = self.hub.edit_code(
            agent,
            [
                {
                    "azione": "applica",
                    "proposta": "non-esiste",
                    "sandbox_confermato": True,
                }
            ],
            sandbox_required=True,
        )
        self.assertNotIn(
            "bloccato: il profilo comportamento richiede la sandbox", report
        )

    def test_the_default_is_not_to_require_a_sandbox(self):
        """Nessun call site esistente diverso da `Hub._call` passa
        `sandbox_required`: il default resta permissivo, a comportamento
        invariato per tutto cio' che chiamava `edit_code` prima di T-008b."""
        agent = self._agent_with_approved_plan()
        report = self.hub.edit_code(
            agent, [{"azione": "applica", "proposta": "non-esiste"}]
        )
        self.assertNotIn(
            "bloccato: il profilo comportamento richiede la sandbox", report
        )


if __name__ == "__main__":
    unittest.main()
