"""MZ0b, criterio 1b: da `waiting_input` si esce solo verso `return_to` o `cancelled`."""

import unittest

from ryzhuk_os.contracts.common import ContractValidationError
from ryzhuk_os.contracts.work_order import (
    DataClassification,
    Office,
    RiskLevel,
    WorkOrder,
    WorkOrderStatus,
    uscita_waiting_input_ammessa,
)


def ordine(**campi) -> WorkOrder:
    return WorkOrder(
        id="wo-contratto",
        project_id="progetto-finto",
        requesting_office=Office.DIRECTION,
        owning_office=Office.WEB,
        responsible_role="Engineer",
        objective="Contratto della pausa",
        acceptance_criteria=("torna dove era",),
        required_evidence=("test@1",),
        risk_level=RiskLevel.LOW,
        data_classification=DataClassification.INTERNAL,
        **campi,
    )


class WaitingInputTest(unittest.TestCase):
    def test_waiting_input_torna_solo_alla_provenienza(self):
        stati = [s.value for s in WorkOrderStatus]
        for provenienza in ("draft", "risk_assessed", "running", "independent_review"):
            for verso in stati:
                with self.subTest(provenienza=provenienza, verso=verso):
                    atteso = verso in (provenienza, "cancelled")
                    self.assertEqual(uscita_waiting_input_ammessa(provenienza, verso), atteso)

    def test_provenienza_vuota_dei_dati_vecchi(self):
        ammessi = {s.value for s in WorkOrderStatus if uscita_waiting_input_ammessa("", s.value)}
        self.assertEqual(ammessi, {"clarified", "scoped", "cancelled"})

    def test_return_to_nel_dizionario(self):
        order = ordine(status=WorkOrderStatus.WAITING_INPUT, return_to="planned")
        dati = order.to_dict()
        self.assertEqual(dati["returnTo"], "planned")
        self.assertEqual(WorkOrder.from_dict(dati), order)
        senza = dict(dati)
        del senza["returnTo"]
        self.assertEqual(WorkOrder.from_dict(senza).return_to, "")
        self.assertEqual(ordine().to_dict()["returnTo"], "")

    def test_return_to_sconosciuto_rifiutato(self):
        with self.assertRaises(ContractValidationError):
            ordine(return_to="altrove")


if __name__ == "__main__":
    unittest.main()
