"""Uffici -> Squadre (S03): nessun `Office` nuovo fuori da DIRECTION.

I valori vecchi (`web`, `design`, `strategy`, `content`) restano nell'enum solo
per leggere le righe gia' salvate. I percorsi che creano ordini nuovi scrivono
DIRECTION, e nel codice nessun modulo nuovo scrive un ufficio vecchio.
Criterio 10 del piano «Plancia della squadra».
"""

from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

from ryzhuk_os import assistant_adapter
from ryzhuk_os.contracts.improvement import AutonomyClass, ImprovementProposal
from ryzhuk_os.contracts.work_order import Office, WorkOrder
from ryzhuk_os.governor import Governor
from ryzhuk_os.intake import intake_from_request
from ryzhuk_os.store import Store


class _Repository:
    def save(self, contract):
        return 1


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "ryzhuk_os"

LEGACY = {"web", "design", "strategy", "content"}

# Gli unici file che possono ancora nominare un ufficio vecchio: i profili degli
# Uffici (li cancellano S23/S24) e la dichiarazione dell'enum.
ALLOWED_LEGACY_WRITERS = {
    "ryzhuk_os/offices.py",
    "ryzhuk_os/contracts/work_order.py",
}
LEGACY_MEMBER = re.compile(r"\bOffice\.(WEB|DESIGN|STRATEGY|CONTENT)\b")


class TestOfficeValues(unittest.TestCase):
    def test_the_enum_keeps_the_old_values_and_adds_nothing(self):
        self.assertEqual({item.value for item in Office}, {"direction"} | LEGACY)

    def test_an_old_work_order_row_is_still_readable(self):
        order = intake_from_request(
            {"id": "wo-1", "objective": "Pagina"}, project_id="p"
        ).work_order
        row = order.to_dict()
        row["owningOffice"] = "web"
        row["requestingOffice"] = "design"
        decoded = WorkOrder.from_dict(row)
        self.assertEqual(decoded.owning_office, Office.WEB)
        self.assertEqual(decoded.requesting_office, Office.DESIGN)


class TestNewOrdersWriteDirection(unittest.TestCase):
    def test_intake_writes_direction(self):
        order = intake_from_request(
            {"id": "wo-1", "objective": "Pagina"}, project_id="p"
        ).work_order
        self.assertEqual(order.owning_office, Office.DIRECTION)
        self.assertEqual(order.requesting_office, Office.DIRECTION)

    def test_the_governor_plans_for_direction_by_default(self):
        proposal = ImprovementProposal(
            id="prop-1",
            project_id="project-1",
            trigger="drift",
            diagnosis="latenza cresciuta",
            baseline="baseline@1",
            objective="ridurre il p95",
            proposed_solution="aggiungere una cache",
            autonomy_class=AutonomyClass.SAFE_OPTIMIZATION,
        )
        order = Governor(_Repository()).plan(proposal)
        self.assertEqual(order.owning_office, Office.DIRECTION)
        self.assertEqual(order.responsible_role, "Portfolio Director")

    def test_create_task_reads_an_old_office_and_writes_direction(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(path=Path(folder) / "hub.sqlite3")
            try:
                task = assistant_adapter.create_task(store, "web", "Titolo", "dettaglio")
            finally:
                store.close()
        self.assertTrue(task["detail"].startswith("[direction] "))


class TestNoLegacyWriters(unittest.TestCase):
    def test_no_module_names_an_old_office_outside_the_allowed_files(self):
        """Controllo testuale: trova solo i membri scritti `Office.WEB` e simili.

        Limiti dichiarati: non vede un ufficio vecchio che arriva da un valore
        esterno (`Office("web")` da una richiesta, dal CLI o da una riga salvata)
        ne' `propose_handoff` chiamato con un ufficio vecchio preso da un ordine
        esistente. Quei percorsi leggono, non creano ordini nuovi: i test di
        `TestNewOrdersWriteDirection` coprono i percorsi che creano.
        """
        offenders = []
        for path in sorted(PACKAGE.rglob("*.py")):
            relative = path.relative_to(ROOT).as_posix()
            if relative in ALLOWED_LEGACY_WRITERS:
                continue
            text = path.read_text(encoding="utf-8")
            for number, line in enumerate(text.splitlines(), start=1):
                if LEGACY_MEMBER.search(line):
                    offenders.append(f"{relative}:{number}")
        self.assertEqual(offenders, [], "nuovo uso di un ufficio vecchio: usare Office.DIRECTION")


if __name__ == "__main__":
    unittest.main()
