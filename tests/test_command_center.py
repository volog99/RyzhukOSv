import unittest

from ryzhuk_os.command_center import CommandCenter


class _Broker:
    def __init__(self, denied=()):
        self.denied = set(denied)
        self.calls = []

    def check(self, action):
        self.calls.append(action)
        if action in self.denied:
            raise PermissionError("negato")


class TestCommandCenter(unittest.TestCase):
    def test_a_known_command_runs_and_goes_through_the_broker(self):
        broker = _Broker()
        center = CommandCenter(broker)
        result = center.run("vai squadra")
        self.assertTrue(result.ok())
        self.assertEqual(result.action, "navigate")
        self.assertIn("navigate", broker.calls)

    def test_an_unknown_command_is_ambiguous(self):
        center = CommandCenter(_Broker())
        result = center.run("teletrasportami")
        self.assertEqual(result.status, "ambiguous")

    def test_a_command_without_a_target_is_ambiguous(self):
        center = CommandCenter(_Broker())
        result = center.run("apri")
        self.assertEqual(result.status, "ambiguous")

    def test_a_denied_command_has_no_effect(self):
        center = CommandCenter(_Broker(denied={"promote_model"}))
        result = center.run("promuovi candidate")
        self.assertEqual(result.status, "denied")

    def test_parsing_maps_verbs_to_actions(self):
        self.assertEqual(CommandCenter.parse("apri file.py"), ("open_file", "file.py"))
        self.assertEqual(
            CommandCenter.parse("missione revisiona"), ("start_mission", "revisiona")
        )
        self.assertIsNone(CommandCenter.parse("boh"))


if __name__ == "__main__":
    unittest.main()
