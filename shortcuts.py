"""Read Windows shortcuts (.lnk) so they can be launched like programs.

A shortcut is resolved to the real program it points at (plus its arguments and
working folder) and that program is started directly, which lets the launcher track,
pause and close it like any other game. Uses PowerShell's built-in shortcut reader,
so nothing extra needs installing. Windows only.
"""

import json
import os
import shlex
import subprocess
from pathlib import Path

_SCRIPT = (
    "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8;"
    "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:LNKR_SHORTCUT);"
    "@{t = $s.TargetPath; a = $s.Arguments; w = $s.WorkingDirectory} | ConvertTo-Json -Compress"
)


def split_arguments(text: str) -> list[str]:
    """Split a shortcut's argument string the same way the emulator templates are split."""
    tokens = shlex.split(text, posix=False) if text.strip() else []
    return [
        token[1:-1] if len(token) >= 2 and token[0] == token[-1] and token[0] in "\"'" else token
        for token in tokens
    ]


def parse_shortcut_output(output: str) -> tuple[str, list[str], str]:
    try:
        data = json.loads(output.strip().lstrip("﻿"))
    except ValueError as error:
        raise OSError("Windows could not read this shortcut.") from error
    target = str(data.get("t") or "").strip()
    if not target:
        raise ValueError(
            "This shortcut doesn't point to a program (it may be a folder or a Store app)."
        )
    return target, split_arguments(str(data.get("a") or "")), str(data.get("w") or "").strip()


def resolve_shortcut(path: str | Path) -> tuple[str, list[str], str]:
    """Return (program, arguments, working folder) for a .lnk file."""
    shortcut = Path(path)
    if os.name != "nt":
        raise ValueError("Shortcuts (.lnk) can only be launched on Windows.")
    if not shortcut.is_file():
        raise FileNotFoundError(f"Shortcut does not exist: {shortcut}")
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", _SCRIPT],
            env={**os.environ, "LNKR_SHORTCUT": str(shortcut)},
            capture_output=True,
            text=True,
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise OSError(f"Could not read the shortcut {shortcut.name}: {error}") from error
    if result.returncode != 0:
        raise OSError(f"Could not read the shortcut {shortcut.name}.")
    target, arguments, workdir = parse_shortcut_output(result.stdout)
    if not Path(target).exists():
        raise FileNotFoundError(f"The shortcut {shortcut.name} points to a missing file: {target}")
    return target, arguments, workdir
