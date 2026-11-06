"""Small, dependency-free adapter for OpenHands-inspired terminal input checks.

Provenance: design informed by OpenHands Software Agent SDK
openhands-tools/openhands/tools/terminal/definition.py (MIT).
This is an independent implementation, not a vendored copy. It does not
execute commands, grant permissions, or replace Ryzhuk OS terminal policies.
"""

from __future__ import annotations


class InvalidTerminalCommand(ValueError):
    """Terminal input is not a shell command or exceeds the configured bound."""


def validate_terminal_command(command: str, *, max_chars: int = 8192) -> str:
    """Validate a single shell command before passing it to existing policy gates.

    This function deliberately does not authorize or run the command. It rejects
    likely structured tool arguments accidentally passed as shell input.
    """
    if not isinstance(command, str):
        raise InvalidTerminalCommand("terminal command must be text")
    if not isinstance(max_chars, int) or isinstance(max_chars, bool) or max_chars < 1:
        raise ValueError("max_chars must be a positive integer")
    stripped = command.strip()
    if not stripped:
        raise InvalidTerminalCommand("terminal command cannot be empty")
    if len(command) > max_chars:
        raise InvalidTerminalCommand("terminal command exceeds maximum length")
    if "\\x00" in command:
        raise InvalidTerminalCommand("terminal command contains NUL")
    compact = stripped[0] + stripped[1:].lstrip() if len(stripped) > 1 else stripped
    if compact.startswith(('[{', '["', "['", '{"', "{'")):
        raise InvalidTerminalCommand("structured data is not a shell command")
    if stripped.startswith('[[') and len(stripped) > 2 and not stripped[2].isspace():
        raise InvalidTerminalCommand("nested structured data is not a shell command")
    return command
