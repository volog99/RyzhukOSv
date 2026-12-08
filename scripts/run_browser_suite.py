"""Run the browser suite with a hang diagnostic.

The `browser` quality-gate check was observed to hang for minutes on the
owner's Windows PC (3 runs out of 5) while the very same suite always passes
when launched by hand. The cause is NOT proven yet. This wrapper runs the
suite exactly like `python -W error::ResourceWarning -m unittest <suite> -v`
and, if the run lasts longer than `--dump-after` seconds, periodically dumps
the stack of every thread into a file, so the next hang leaves evidence.

The file is opened at start (faulthandler needs an open handle) and removed at
the end of the run if nothing was written into it.
"""

from __future__ import annotations

import argparse
import faulthandler
import sys
import unittest
from pathlib import Path
from typing import Sequence, TextIO

DEFAULT_SUITE = "tests.test_guscio_browser"
DEFAULT_DUMP_AFTER = 600.0


class _BrowserResult(unittest.TextTestResult):
    passed = 0

    def addSuccess(self, test):
        self.passed += 1
        super().addSuccess(test)


def run_suite(
    suite: str,
    dump_file: Path,
    dump_after: float = DEFAULT_DUMP_AFTER,
    stream: TextIO | None = None,
    *,
    require_pass: bool = False,
) -> int:
    """Run `suite`; an empty successful result is not browser evidence."""
    output = stream if stream is not None else sys.stderr
    dump_file.parent.mkdir(parents=True, exist_ok=True)
    handle = dump_file.open("w", encoding="utf-8")
    try:
        faulthandler.dump_traceback_later(dump_after, repeat=True, file=handle)
        try:
            loaded = unittest.defaultTestLoader.loadTestsFromName(suite)
            runner = unittest.TextTestRunner(stream=output, verbosity=2, resultclass=_BrowserResult)
            result = runner.run(loaded)
        finally:
            faulthandler.cancel_dump_traceback_later()
    finally:
        handle.close()
        try:
            if dump_file.stat().st_size == 0:
                dump_file.unlink()
        except OSError:
            pass
    if not result.wasSuccessful():
        return 1
    if isinstance(result, _BrowserResult) and result.passed == 0:
        print("No browser tests passed; the browser is not verified by this run.", file=output)
        if require_pass:
            return 1
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.run_browser_suite",
        description="Run the browser unittest suite; dump all thread stacks if it hangs.",
    )
    parser.add_argument(
        "--suite", default=DEFAULT_SUITE, help="dotted test module name"
    )
    parser.add_argument(
        "--dump-file",
        type=Path,
        required=True,
        help="file receiving the thread stacks (removed if the run ends before the dump)",
    )
    parser.add_argument(
        "--dump-after",
        type=float,
        default=DEFAULT_DUMP_AFTER,
        help="seconds before the first (then repeated) stack dump",
    )
    parser.add_argument(
        "--require-pass", action="store_true",
        help="fail if no test passed, including when Chromium is missing and all tests skip",
    )
    args = parser.parse_args(argv)
    return run_suite(args.suite, args.dump_file, args.dump_after, require_pass=args.require_pass)


if __name__ == "__main__":
    raise SystemExit(main())
