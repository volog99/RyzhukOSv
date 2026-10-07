import unittest

from ryzhuk_os.dataset_factory import DatasetFactory, deduplicate, split
from ryzhuk_os.experience import ExperienceRecord, ExperienceStore


def _seed(store, texts):
    for i, text in enumerate(texts):
        record = ExperienceRecord(id=f"e{i}", category="conversazione", text=text)
        store.capture(record)
        store.normalize(record.id)
        store.verify(record.id)
        store.mark_training_eligible(record.id)


class TestDatasetFactory(unittest.TestCase):
    def setUp(self):
        self.store = ExperienceStore()
        self.factory = DatasetFactory(self.store)

    def test_deduplicate_keeps_one_copy_per_text(self):
        records = (
            ExperienceRecord(id="a", category="c", text="stesso"),
            ExperienceRecord(id="b", category="c", text="stesso"),
            ExperienceRecord(id="c", category="c", text="diverso"),
        )
        self.assertEqual(len(deduplicate(records)), 2)

    def test_split_has_no_overlap_between_train_and_test(self):
        records = tuple(
            ExperienceRecord(id=str(i), category="c", text=f"t{i}") for i in range(10)
        )
        train, _, test = split(records, train=0.8, validation=0.1)
        train_ids = {r.id for r in train}
        test_ids = {r.id for r in test}
        self.assertTrue(train_ids.isdisjoint(test_ids))

    def test_split_is_deterministic(self):
        records = tuple(
            ExperienceRecord(id=str(i), category="c", text=f"t{i}") for i in range(10)
        )
        first = split(records)
        second = split(records)
        self.assertEqual(first, second)

    def test_build_uses_only_training_eligible_records(self):
        _seed(self.store, ["uno", "due", "tre"])
        self.store.capture(
            ExperienceRecord(id="x", category="conversazione", text="segreto sk-abc")
        )
        self.store.normalize("x")  # finisce in quarantena
        manifest = self.factory.build(category="conversazione")
        self.assertEqual(
            manifest.splits["train"]
            + manifest.splits["validation"]
            + manifest.splits["test"],
            3,
        )

    def test_build_is_reproducible(self):
        _seed(self.store, ["uno", "due", "tre"])
        first = self.factory.build(category="conversazione")
        second = self.factory.build(category="conversazione")
        self.assertEqual(first.hash, second.hash)
        self.assertEqual(first.splits, second.splits)

    def test_build_deduplicates_identical_text(self):
        _seed(self.store, ["stesso", "stesso", "altro"])
        manifest = self.factory.build(category="conversazione")
        total = sum(manifest.splits.values())
        self.assertEqual(total, 2)


if __name__ == "__main__":
    unittest.main()
