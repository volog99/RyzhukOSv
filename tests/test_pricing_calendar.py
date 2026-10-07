"""T-006 criterio 1, 2, 5: Pricing Calendar in configurazione (RFC-003 §3.1)."""

import datetime as dt
import tempfile
import unittest
from pathlib import Path

from ryzhuk_os import pricing

PEAK_WEEKDAY = dt.datetime(
    2026, 9, 28, 2, 0, tzinfo=dt.timezone.utc
)  # lunedi, 02:00 UTC
OFF_PEAK_WEEKDAY = dt.datetime(
    2026, 9, 28, 12, 0, tzinfo=dt.timezone.utc
)  # lunedi, 12:00 UTC
PEAK_WEEKEND = dt.datetime(
    2026, 9, 26, 2, 0, tzinfo=dt.timezone.utc
)  # sabato: mai picco


class CalendarPatchMixin:
    """Sposta CALENDAR_PATH/CALENDAR_EXAMPLE su una cartella temporanea per
    ogni test, cosi' nessun test scrive nel vero `data/pricing/calendar.json`
    e "calendario assente" e "presente" sono scenari isolati e riproducibili.
    """

    def setUp(self):
        self._orig_path = pricing.CALENDAR_PATH
        self._orig_example = pricing.CALENDAR_EXAMPLE
        self._tmp = Path(tempfile.mkdtemp())
        pricing.CALENDAR_PATH = self._tmp / "calendar.json"

    def tearDown(self):
        pricing.CALENDAR_PATH = self._orig_path
        pricing.CALENDAR_EXAMPLE = self._orig_example


class TestCalendarAbsent(CalendarPatchMixin, unittest.TestCase):
    """Criterio 1: senza calendario, `rates()` non cambia rispetto a oggi."""

    def setUp(self):
        super().setUp()
        pricing.CALENDAR_EXAMPLE = self._tmp / "does-not-exist.json"

    def test_no_calendar_file_is_created(self):
        pricing.rates("deepseek", "deepseek-v4-pro", PEAK_WEEKDAY)
        self.assertFalse(pricing.CALENDAR_PATH.exists())

    def test_peak_pro_matches_the_table_default(self):
        row = pricing.rates("deepseek", "deepseek-v4-pro", PEAK_WEEKDAY)
        self.assertEqual(row["in"], 1.32)
        self.assertEqual(row["out"], 3.96)
        self.assertAlmostEqual(row["cacheRead"], 0.044)

    def test_off_peak_pro_is_half_price(self):
        row = pricing.rates("deepseek", "deepseek-v4-pro", OFF_PEAK_WEEKDAY)
        self.assertEqual(row["in"], 0.66)
        self.assertEqual(row["out"], 1.98)
        self.assertAlmostEqual(row["cacheRead"], 0.022)

    def test_weekend_is_never_peak(self):
        row = pricing.rates("deepseek", "deepseek-v4-pro", PEAK_WEEKEND)
        self.assertEqual(row["in"], 0.66)

    def test_flash_peak_and_off_peak(self):
        peak = pricing.rates("deepseek", "deepseek-flash", PEAK_WEEKDAY)
        off = pricing.rates("deepseek", "deepseek-flash", OFF_PEAK_WEEKDAY)
        self.assertEqual(
            (peak["in"], peak["out"], round(peak["cacheRead"], 3)), (0.30, 1.20, 0.006)
        )
        self.assertEqual(
            (off["in"], off["out"], round(off["cacheRead"], 3)), (0.15, 0.60, 0.003)
        )

    def test_unknown_model_is_still_none(self):
        self.assertIsNone(pricing.rates("deepseek", "deepseek-v5-ultra", PEAK_WEEKDAY))


class TestCalendarPresent(CalendarPatchMixin, unittest.TestCase):
    """Criterio 2: con calendario, gli stessi valori vengono dal file."""

    def setUp(self):
        super().setUp()
        # CALENDAR_EXAMPLE resta quello vero del repository: la prima lettura
        # lo copia in CALENDAR_PATH (comportamento di produzione).

    def test_calendar_file_gets_created_from_the_example(self):
        pricing.rates("deepseek", "deepseek-v4-pro", PEAK_WEEKDAY)
        self.assertTrue(pricing.CALENDAR_PATH.exists())

    def test_peak_pro_matches_the_verified_numbers(self):
        row = pricing.rates("deepseek", "deepseek-v4-pro", PEAK_WEEKDAY)
        self.assertEqual(row["in"], 1.32)
        self.assertEqual(row["out"], 3.96)
        self.assertAlmostEqual(row["cacheRead"], 0.044)

    def test_off_peak_pro_matches_the_verified_numbers(self):
        row = pricing.rates("deepseek", "deepseek-v4-pro", OFF_PEAK_WEEKDAY)
        self.assertEqual(row["in"], 0.66)
        self.assertEqual(row["out"], 1.98)
        self.assertAlmostEqual(row["cacheRead"], 0.022)

    def test_peak_and_off_peak_flash_match_the_verified_numbers(self):
        peak = pricing.rates("deepseek", "deepseek-flash", PEAK_WEEKDAY)
        off = pricing.rates("deepseek", "deepseek-flash", OFF_PEAK_WEEKDAY)
        self.assertEqual(
            (peak["in"], peak["out"], round(peak["cacheRead"], 3)), (0.30, 1.20, 0.006)
        )
        self.assertEqual(
            (off["in"], off["out"], round(off["cacheRead"], 3)), (0.15, 0.60, 0.003)
        )

    def test_calendar_window_for_reports_the_window(self):
        self.assertEqual(
            pricing.calendar_window_for("deepseek", "deepseek-v4-pro", PEAK_WEEKDAY),
            "peak",
        )
        self.assertEqual(
            pricing.calendar_window_for(
                "deepseek", "deepseek-v4-pro", OFF_PEAK_WEEKDAY
            ),
            "off_peak",
        )


class TestMissedSaving(CalendarPatchMixin, unittest.TestCase):
    """Criterio 5: il risparmio mancato di un caso Pro in picco e' il 50%."""

    def test_peak_saving_is_half_the_actual_cost(self):
        actual = pricing.cost(
            {"tokensIn": 1_000_000, "tokensOut": 0},
            "deepseek",
            "deepseek-v4-pro",
            PEAK_WEEKDAY,
        )[0]
        missed = pricing.missed_saving(
            "deepseek", "deepseek-v4-pro", PEAK_WEEKDAY, actual
        )
        self.assertAlmostEqual(missed, actual * 0.5, places=6)

    def test_off_peak_has_nothing_missed(self):
        actual = pricing.cost(
            {"tokensIn": 1_000_000, "tokensOut": 0},
            "deepseek",
            "deepseek-v4-pro",
            OFF_PEAK_WEEKDAY,
        )[0]
        self.assertEqual(
            pricing.missed_saving(
                "deepseek", "deepseek-v4-pro", OFF_PEAK_WEEKDAY, actual
            ),
            0.0,
        )

    def test_a_model_without_an_off_peak_discount_never_misses_anything(self):
        actual = pricing.cost(
            {"tokensIn": 1000, "tokensOut": 0},
            "anthropic",
            "claude-sonnet-5",
            PEAK_WEEKDAY,
        )[0]
        self.assertEqual(
            pricing.missed_saving("anthropic", "claude-sonnet-5", PEAK_WEEKDAY, actual),
            0.0,
        )


class TestCalendarState(CalendarPatchMixin, unittest.TestCase):
    def test_absent_calendar_reports_not_present(self):
        pricing.CALENDAR_EXAMPLE = self._tmp / "missing.json"
        self.assertFalse(pricing.calendar_state()["present"])

    def test_freshly_verified_rows_are_not_stale(self):
        pricing.verify_calendar()
        state = pricing.calendar_state()
        self.assertTrue(state["present"])
        self.assertTrue(all(not r["stale"] for r in state["rows"]))

    def test_a_row_verified_long_ago_is_stale(self):
        pricing.rates("deepseek", "deepseek-v4-pro", PEAK_WEEKDAY)  # crea il file
        calendar = pricing.load_calendar()
        for row in calendar["rows"]:
            row["verifiedAt"] = "2020-01-01"
        import json

        pricing.CALENDAR_PATH.write_text(json.dumps(calendar), encoding="utf-8")
        state = pricing.calendar_state()
        self.assertTrue(all(r["stale"] for r in state["rows"]))

    def test_verify_can_target_a_single_model(self):
        pricing.rates("deepseek", "deepseek-v4-pro", PEAK_WEEKDAY)
        calendar = pricing.load_calendar()
        for row in calendar["rows"]:
            row["verifiedAt"] = "2020-01-01"
        import json

        pricing.CALENDAR_PATH.write_text(json.dumps(calendar), encoding="utf-8")
        pricing.verify_calendar(provider="deepseek", model="deepseek-flash")
        state = pricing.calendar_state()
        by_model = {r["model"]: r["stale"] for r in state["rows"]}
        self.assertFalse(by_model["deepseek-flash"])
        self.assertTrue(by_model["deepseek-v4-pro"])


if __name__ == "__main__":
    unittest.main()
