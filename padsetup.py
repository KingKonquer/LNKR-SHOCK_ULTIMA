"""Hand the connected controllers to an emulator when it starts.

Most emulators find controllers on their own through SDL, XInput or DirectInput, and the
launcher never takes a controller away from them. RetroArch is the one that benefits from
being told which controller is which player, so it is given the launcher's player order.
"""

from pathlib import Path

MAX_PLAYERS = 8


def is_retroarch(command: list[str]) -> bool:
    return bool(command) and Path(command[0]).stem.lower().startswith("retroarch")


def retroarch_config(indices: list[int]) -> str:
    """A RetroArch config fragment: player N uses the Nth controller in the launcher's order."""
    players = indices[:MAX_PLAYERS]
    lines = [
        '# written by the launcher before each RetroArch start',
        'input_autodetect_enable = "true"',
        f'input_max_users = "{max(2, len(players))}"',
    ]
    for player, index in enumerate(players, start=1):
        lines.append(f'input_player{player}_joypad_index = "{index}"')
    return "\n".join(lines) + "\n"


def adapt_command(command: list[str], indices: list[int], folder: Path) -> list[str]:
    """The command to run, with controller setup added for emulators that take it.

    Needs two or more controllers; with one, the emulator's own detection is left alone.
    Any problem writing the file just means the emulator is started as it was.
    """
    if len(indices) < 2 or not is_retroarch(command):
        return command
    try:
        folder.mkdir(parents=True, exist_ok=True)
        config = folder / "retroarch_players.cfg"
        config.write_text(retroarch_config(indices), encoding="utf-8")
    except OSError:
        return command
    return [command[0], f"--appendconfig={config}", *command[1:]]
