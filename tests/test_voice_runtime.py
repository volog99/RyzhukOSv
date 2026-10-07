import unittest

from ryzhuk_os.voice import VoiceState
from ryzhuk_os.voice_runtime import VoiceRuntime


def _runtime(listen, respond=None, speak=None, greeting=""):
    return VoiceRuntime(
        listen=listen,
        speak=speak or (lambda text: None),
        respond=respond or (lambda text: "risposta: " + text),
        greeting=greeting,
    )


class TestVoiceRuntime(unittest.TestCase):
    def test_a_step_listens_responds_and_speaks(self):
        spoken = []
        rt = _runtime(
            listen=lambda: {"text": "ciao", "utteranceId": "u1"},
            respond=lambda t: "Ciao a te",
            speak=spoken.append,
        )
        self.assertEqual(rt.step(), "Ciao a te")
        self.assertEqual(spoken, ["Ciao a te"])

    def test_a_step_with_an_error_listens_again_without_answering(self):
        rt = _runtime(listen=lambda: {"error": "microfono assente"})
        self.assertIsNone(rt.step())

    def test_an_empty_utterance_is_skipped(self):
        rt = _runtime(listen=lambda: {"text": "   ", "utteranceId": "u1"})
        self.assertIsNone(rt.step())

    def test_an_interrupted_utterance_does_not_trigger_the_assistant(self):
        calls = []
        rt = _runtime(
            listen=lambda: {"text": "crea file", "utteranceId": "u1"},
            respond=lambda t: calls.append(t) or "fatto",
        )
        rt.barge_in("u1")
        self.assertIsNone(rt.step())
        self.assertEqual(calls, [])

    def test_a_repeated_utterance_is_not_processed_twice(self):
        calls = []
        rt = _runtime(
            listen=lambda: {"text": "crea file", "utteranceId": "u1"},
            respond=lambda t: calls.append(t) or "fatto",
        )
        self.assertEqual(rt.step(), "fatto")
        self.assertIsNone(rt.step())  # stesso utteranceId: già processato
        self.assertEqual(calls, ["crea file"])

    def test_silent_mode_does_not_listen(self):
        listened = []
        rt = _runtime(
            listen=lambda: listened.append(1) or {"text": "x", "utteranceId": "u1"}
        )
        rt.mute()
        self.assertIsNone(rt.step())
        self.assertEqual(listened, [])

    def test_start_speaks_the_greeting(self):
        spoken = []
        rt = _runtime(
            listen=lambda: {"error": "stop"}, speak=spoken.append, greeting="Buongiorno"
        )
        rt.start()
        rt.stop()
        rt._thread.join(timeout=2)
        self.assertEqual(spoken[0], "Buongiorno")

    def test_stop_sets_idle(self):
        rt = _runtime(listen=lambda: {"error": "stop"})
        rt.session.start_listening()
        rt.stop()
        self.assertEqual(rt.state, VoiceState.IDLE)


if __name__ == "__main__":
    unittest.main()
