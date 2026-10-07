"""Osservazione desktop con scope (Task 3).

Verifica che finestre nascoste/protette e fuori scope siano negate, che i frame
siano hashati con timestamp e strategia, e che un adapter mancante degradi in
modo esplicito invece di simulare un successo.
"""

from __future__ import annotations

import unittest

from ryzhuk_os.contracts import decode_contract, encode_contract
from ryzhuk_os.contracts.observation import ObservationResult, ScopedFrame, WindowNode
from ryzhuk_os.desktop_observers import (
    DesktopObserver,
    ObservationError,
    ObservationScope,
    frame_hash,
)


class FakeSource:
    """Un adapter di prova: finestre note e un frame deterministico."""

    def __init__(self, windows=None, png=b"\x89PNG-fake", width=64, height=48):
        self._windows = windows or []
        self._png = png
        self._width = width
        self._height = height

    def list_windows(self):
        return list(self._windows)

    def capture(self, rect=None):
        return self._png, self._width, self._height


def window(title="Editor", *, hidden=False, protected=False, **overrides):
    base = {
        "title": title,
        "window_id": title.lower(),
        "hidden": hidden,
        "protected": protected,
    }
    base.update(overrides)
    return WindowNode(**base)


class TestScopeDeniesUnsafeWindows(unittest.TestCase):
    def test_hidden_window_is_denied(self):
        source = FakeSource([window("Pythonista", hidden=True)])
        result = DesktopObserver(source).observe()
        self.assertEqual(result.windows, ())
        self.assertTrue(any("nascosta" in d for d in result.denied))

    def test_protected_window_is_denied(self):
        source = FakeSource([window("Secure Desktop", protected=True)])
        result = DesktopObserver(source).observe()
        self.assertEqual(result.windows, ())
        self.assertTrue(any("protetta" in d for d in result.denied))

    def test_out_of_scope_title_is_denied(self):
        source = FakeSource([window("App non autorizzata")])
        scope = ObservationScope(allowed_titles=("Pythonista",))
        result = DesktopObserver(source).observe(scope)
        self.assertEqual(result.windows, ())
        self.assertTrue(any("scope" in d for d in result.denied))

    def test_in_scope_window_is_included(self):
        source = FakeSource([window("Pythonista")])
        scope = ObservationScope(allowed_titles=("Pythonista",))
        result = DesktopObserver(source).observe(scope)
        self.assertEqual([w.title for w in result.windows], ["Pythonista"])


class TestFramesHaveProof(unittest.TestCase):
    def test_frame_carries_hash_and_dimensions(self):
        png = b"finto-frame"
        source = FakeSource(png=png, width=128, height=96)
        result = DesktopObserver(source).observe()
        self.assertEqual(len(result.frames), 1)
        frame = result.frames[0]
        self.assertEqual(frame.sha256, frame_hash(png))
        self.assertEqual((frame.width, frame.height), (128, 96))
        self.assertTrue(frame.timestamp)

    def test_frame_hash_is_deterministic(self):
        self.assertEqual(frame_hash(b"abc"), frame_hash(b"abc"))
        self.assertNotEqual(frame_hash(b"abc"), frame_hash(b"abd"))


class TestUnavailableIsExplicit(unittest.TestCase):
    def test_missing_source_raises_observation_error(self):
        with self.assertRaises(ObservationError):
            DesktopObserver(None).observe()

    def test_capture_failure_produces_no_frames_but_no_false_success(self):
        class BrokenSource(FakeSource):
            def capture(self, rect=None):
                raise ObservationError("schermo non disponibile")

        result = DesktopObserver(BrokenSource([window("Ide")])).observe()
        self.assertEqual(result.frames, ())


class TestObservationRoundTrip(unittest.TestCase):
    def test_result_round_trips_through_codec(self):
        result = DesktopObserver(FakeSource([window("Ide")], png=b"z")).observe()
        restored = decode_contract(encode_contract(result))
        self.assertEqual(restored, result)


if __name__ == "__main__":
    unittest.main()
