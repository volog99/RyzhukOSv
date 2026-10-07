import unittest

from ryzhuk_os.voice import VoiceSession, VoiceState


class TestVoiceTurnFlow(unittest.TestCase):
    def setUp(self):
        self.session = VoiceSession()

    def test_a_normal_turn_goes_from_idle_to_speaking_and_back(self):
        self.assertEqual(self.session.start_listening(), VoiceState.LISTENING)
        self.assertEqual(self.session.heard(), VoiceState.THINKING)
        self.assertEqual(self.session.start_speaking(), VoiceState.SPEAKING)
        self.assertEqual(self.session.finished_speaking(), VoiceState.IDLE)

    def test_barge_in_stops_speech_and_marks_the_utterance(self):
        self.session.start_listening()
        self.session.heard()
        self.session.start_speaking()
        self.assertEqual(self.session.barge_in("u1"), VoiceState.LISTENING)
        self.assertTrue(self.session.was_interrupted("u1"))
        self.assertFalse(self.session.should_act("u1"))

    def test_an_interrupted_utterance_does_not_repeat_a_tool_call(self):
        # L'utente dice "crea file", poi interrompe: lo stesso enunciato non
        # riparte.
        self.session.barge_in("u1")
        self.assertFalse(self.session.should_act("u1"))

    def test_a_processed_utterance_is_not_processed_twice(self):
        self.session.mark_processed("u1")
        self.assertFalse(self.session.should_act("u1"))

    def test_stop_returns_to_idle(self):
        self.session.start_listening()
        self.assertEqual(self.session.stop(), VoiceState.IDLE)

    def test_pause_and_resume_keep_the_speaking_state(self):
        self.session.start_listening()
        self.session.heard()
        self.session.start_speaking()
        self.assertEqual(self.session.pause(), VoiceState.PAUSED)
        self.assertEqual(self.session.resume(), VoiceState.SPEAKING)

    def test_silent_mode_does_not_listen(self):
        self.assertEqual(self.session.mute(), VoiceState.SILENT)
        self.assertEqual(self.session.start_listening(), VoiceState.SILENT)
        self.assertEqual(self.session.unmute(), VoiceState.IDLE)

    def test_invalid_transitions_are_refused(self):
        with self.assertRaises(RuntimeError):
            self.session.heard()
        with self.assertRaises(RuntimeError):
            self.session.start_speaking()
        with self.assertRaises(RuntimeError):
            self.session.pause()
        with self.assertRaises(RuntimeError):
            self.session.resume()


if __name__ == "__main__":
    unittest.main()
