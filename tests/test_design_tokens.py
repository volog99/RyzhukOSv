import unittest

from ryzhuk_os.design_tokens import PRESETS, get_preset, list_presets, validate_tokens


class TestDesignTokens(unittest.TestCase):
    def test_every_builtin_preset_is_valid(self):
        for preset in PRESETS.values():
            self.assertEqual(validate_tokens(preset), (), preset["name"])

    def test_the_library_lists_three_presets(self):
        self.assertEqual(len(list_presets()), 3)

    def test_get_preset_returns_a_copy(self):
        preset = get_preset("chiaro")
        self.assertEqual(preset["name"], "Chiaro")
        preset["name"] = "alterato"
        self.assertEqual(get_preset("chiaro")["name"], "Chiaro")

    def test_an_unknown_preset_is_none(self):
        self.assertIsNone(get_preset("sconosciuto"))

    def test_a_missing_required_color_is_reported(self):
        preset = get_preset("chiaro")
        del preset["colors"]["primary"]
        self.assertTrue(any("primary" in p for p in validate_tokens(preset)))

    def test_a_non_hex_color_is_reported(self):
        preset = get_preset("chiaro")
        preset["colors"]["primary"] = "blu"
        self.assertTrue(any("primary" in p for p in validate_tokens(preset)))

    def test_a_non_positive_spacing_is_reported(self):
        preset = get_preset("chiaro")
        preset["spacing"] = 0
        self.assertIn("spacing deve essere un intero positivo", validate_tokens(preset))


if __name__ == "__main__":
    unittest.main()
