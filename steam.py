"""Start Steam hidden in the background for games that need it, and close it afterwards.

Steam's own ``-silent`` switch starts it minimized to the tray with no window, and
``-shutdown`` asks it to exit cleanly. Steam is only closed by the launcher when the
launcher was the one that started it.
"""

import os
import shutil
import subprocess
from pathlib import Path

from .shortcuts import resolve_shortcut

try:
    import psutil
except ImportError:
    psutil = None

_STEAM_NAMES = {"steam.exe", "steam"}


def is_running() -> bool:
    if psutil is None:
        return False
    for process in psutil.process_iter(["name", "status"]):
        try:
            if (
                (process.info["name"] or "").lower() in _STEAM_NAMES
                and process.info["status"] != psutil.STATUS_ZOMBIE
            ):
                return True
        except psutil.Error:
            continue
    return False


def detect_steam() -> str:
    """Find Steam on this computer. Returns "" when it can't be found."""
    if os.name == "nt":
        try:
            import winreg
        except ImportError:
            winreg = None
        if winreg is not None:
            for hive, key, value in (
                (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamExe"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
            ):
                try:
                    with winreg.OpenKey(hive, key) as handle:
                        found = Path(str(winreg.QueryValueEx(handle, value)[0]))
                except OSError:
                    continue
                if found.is_dir():
                    found = found / "steam.exe"
                if found.is_file():
                    return str(found)
        for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
            if base and (Path(base) / "Steam" / "steam.exe").is_file():
                return str(Path(base) / "Steam" / "steam.exe")
        return ""
    return shutil.which("steam") or ""


def _command(path: str) -> tuple[list[str], str]:
    """The command (and folder) that starts Steam, from the configured .exe / .lnk."""
    chosen = path.strip() or detect_steam()
    if not chosen:
        raise RuntimeError("Steam wasn't found. Set where it is in Settings → Steam.")
    target = Path(chosen).expanduser()
    if not target.is_file():
        raise RuntimeError(f"Steam wasn't found at {target}. Check Settings → Steam.")
    if target.suffix.lower() == ".lnk":
        program, arguments, workdir = resolve_shortcut(target)
        return [program, *arguments], workdir or str(Path(program).parent)
    return [str(target)], str(target.parent)


def start_silent(path: str = "") -> None:
    """Start Steam with no window. Safe to call when Steam is already running."""
    command, cwd = _command(path)
    if "-silent" not in command:
        command.append("-silent")
    options: dict = {"cwd": cwd, "stdin": subprocess.DEVNULL}
    if os.name == "nt":
        # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW: Steam must keep
        # running on its own, and never flash a console
        options["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000
    else:
        options["start_new_session"] = True
    subprocess.Popen(command, **options)


def shutdown(path: str = "") -> None:
    """Ask Steam to exit cleanly (so cloud saves finish syncing). Never raises."""
    try:
        command, cwd = _command(path)
        if "-shutdown" not in command:
            command.append("-shutdown")
        options: dict = {"cwd": cwd, "stdin": subprocess.DEVNULL}
        if os.name == "nt":
            options["creationflags"] = 0x08000000
        subprocess.Popen(command, **options)
    except (RuntimeError, OSError, ValueError):
        pass
