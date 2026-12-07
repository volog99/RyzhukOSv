"""No Claude process, external account, network, or secret is needed."""

import json
import tempfile
import unittest
from pathlib import Path

from ryzhuk_os.session_log_reader import read_session_metadata


class SessionLogReaderTests(unittest.TestCase):
    def test_incremental_reads_without_exposing_content(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.jsonl"
            path.write_text(
                json.dumps(
                    {
                        "type": "assistant",
                        "sessionId": "s1",
                        "uuid": "u1",
                        "message": {
                            "content": [
                                {"type": "text", "text": "PRIVATE PROMPT"},
                                {
                                    "type": "tool_use",
                                    "name": "Bash",
                                    "input": {"command": "SECRET"},
                                },
                            ],
                            "usage": {"input_tokens": 21, "output_tokens": 5},
                        },
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            events, cursor = read_session_metadata(path)
            self.assertEqual(1, len(events))
            self.assertEqual(["Bash"], events[0]["tool_names"])
            self.assertEqual({"input_tokens": 21, "output_tokens": 5}, events[0]["usage"])
            self.assertNotIn("PRIVATE PROMPT", repr(events))
            self.assertNotIn("SECRET", repr(events))
            self.assertEqual(([], cursor), read_session_metadata(path, offset=cursor))
            with path.open("a", encoding="utf-8") as log:
                log.write('{"type":"progress"')
            self.assertEqual(([], cursor), read_session_metadata(path, offset=cursor))
            with path.open("a", encoding="utf-8") as log:
                log.write("}\n")
            more, cursor2 = read_session_metadata(path, offset=cursor)
            self.assertEqual("progress", more[0]["type"])
            self.assertGreater(cursor2, cursor)

    def test_truncation_and_invalid_json(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.jsonl"
            path.write_bytes(b"invalid\n" + b'{"type":"user"}\n')
            events, offset = read_session_metadata(path, offset=1000)
            self.assertEqual([{"type": "user"}], events)
            self.assertEqual(path.stat().st_size, offset)

    def test_oversized_line_skipped(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "session.jsonl"
            path.write_bytes(b"x" * 200 + b"\n" + b'{"type":"system"}\n')
            events, _ = read_session_metadata(path, max_line_bytes=128)
            self.assertEqual([{"type": "system"}], events)

    def test_limits(self):
        with self.assertRaises(ValueError):
            read_session_metadata("unused", offset=-1)
        with self.assertRaises(ValueError):
            read_session_metadata("unused", max_events=0)


if __name__ == "__main__":
    unittest.main()
