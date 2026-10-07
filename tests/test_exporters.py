import unittest

from ryzhuk_os.experience import ExperienceRecord
from ryzhuk_os.exporters import export, export_dpo


def _records(texts):
    return [
        ExperienceRecord(id=str(i), category="conversazione", text=t)
        for i, t in enumerate(texts)
    ]


class TestExporters(unittest.TestCase):
    def test_sft_exporter_produces_instruction_response(self):
        examples = export(_records(["saluta l'utente"]), "sft")
        self.assertEqual(examples[0]["instruction"], "saluta l'utente")
        self.assertIn("response", examples[0])

    def test_coding_exporter_produces_task_patch_tests(self):
        examples = export(_records(["correggi il bug"]), "coding")
        self.assertEqual(set(examples[0]), {"task", "patch", "tests"})

    def test_dpo_exporter_pairs_chosen_and_rejected(self):
        chosen = _records(["risposta buona"])
        rejected = _records(["risposta cattiva"])
        pairs = export_dpo(chosen, rejected)
        self.assertEqual(pairs[0]["chosen"], "risposta buona")
        self.assertEqual(pairs[0]["rejected"], "risposta cattiva")

    def test_an_unknown_kind_is_rejected(self):
        with self.assertRaises(ValueError):
            export(_records(["x"]), "fantasma")


if __name__ == "__main__":
    unittest.main()
