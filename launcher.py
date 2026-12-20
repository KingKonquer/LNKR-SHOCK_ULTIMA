import os
import shlex
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from string import Formatter

from . import padsetup, pausing, steam
from .shortcuts import resolve_shortcut
from .models import EmulatorProfile, Game
from .storage import LibraryDatabase


@dataclass
class ActiveLaunch:
    game_id: int
    session_id: int
    process: subprocess.Popen[bytes]
    started_at: float
    paused_at: float | None = None
    paused_total: float = 0.0
    started_steam: bool = False
    frozen: list = field(default_factory=list)
    hidden_windows: list[int] = field(default_factory=list)

    @property
    def paused(self) -> bool:
        return self.paused_at is not None

    def elapsed(self) -> int:
        """Play time in seconds, not counting time spent paused."""
        end = self.paused_at if self.paused_at is not None else time.monotonic()
        return max(0, int(end - self.started_at - self.paused_total))


def build_command(
    game: Game, profile: EmulatorProfile | None = None
) -> list[str]:
    game_path = Path(game.path)
    if not game_path.is_file():
        raise FileNotFoundError(f"Game file does not exist: {game_path}")
    if profile is None:
        if game.kind == "rom":
            raise ValueError(f"Assign an emulator profile to {game.title} before launching.")
        if game_path.suffix.lower() == ".py":
            return [sys.executable, str(game_path)]
        if game_path.suffix.lower() == ".lnk":
            target, arguments, _workdir = resolve_shortcut(game_path)
            return [target, *arguments]
        if os.name == "nt" and game_path.suffix.lower() not in {".exe", ".com"}:
            raise ValueError(
                "Direct launches on Windows must be .exe, .com or .lnk (shortcut) files."
            )
        return [str(game_path)]

    emulator_path = Path(profile.executable_path).expanduser()
    if not emulator_path.is_file():
        raise FileNotFoundError(
            f"Configure an installed executable for the {profile.name} profile."
        )
    fields = {
        "game": str(game_path),
        "core": profile.core_path,
    }
    try:
        tokens = shlex.split(profile.arguments_template, posix=False)
        arguments: list[str] = []
        for token in tokens:
            if len(token) >= 2 and token[0] == token[-1] and token[0] in {"'", '"'}:
                token = token[1:-1]
            parsed_fields = {
                field_name
                for _, field_name, _, _ in Formatter().parse(token)
                if field_name is not None
            }
            unknown_fields = parsed_fields.difference(fields)
            if unknown_fields:
                raise ValueError(
                    "Unknown emulator argument placeholder(s): "
                    + ", ".join(sorted(unknown_fields))
                )
            if "core" in parsed_fields and not profile.core_path:
                raise ValueError(f"Set a core path for the {profile.name} profile.")
            if "core" in parsed_fields and not Path(profile.core_path).is_file():
                raise FileNotFoundError(f"RetroArch core does not exist: {profile.core_path}")
            arguments.append(token.format_map(fields))
    except (ValueError, KeyError) as error:
        if isinstance(error, ValueError) and str(error).startswith(
            ("Unknown emulator argument", "Set a core path")
        ):
            raise
        raise ValueError(f"Invalid argument template for {profile.name}: {error}") from error
    return [str(emulator_path.resolve()), *arguments]


def launch_spec(game: Game, profile: EmulatorProfile | None = None) -> tuple[list[str], str]:
    """The command to run and the folder to run it in."""
    game_path = Path(game.path)
    if profile is None and game.kind != "rom" and game_path.suffix.lower() == ".lnk":
        target, arguments, workdir = resolve_shortcut(game_path)
        cwd = workdir if workdir and Path(workdir).is_dir() else str(Path(target).parent)
        return [target, *arguments], cwd
    return build_command(game, profile), str(game_path.parent)


# A program that exits sooner than this probably handed the game to another process
# (a shortcut that just asks Steam to start it), so Steam is left running.
STEAM_HANDOFF_SECONDS = 20


class LaunchManager:
    def __init__(self, database: LibraryDatabase) -> None:
        self.database = database
        self.active: list[ActiveLaunch] = []
        self.steam_path = ""  # .exe or .lnk; empty means auto-detect
        self.close_steam_when_done = True
        self.auto_pads = True  # give emulators the controller player order
        self.pad_indices = None  # callable returning controller numbers in player order
        self.pad_indices_first = None  # callable(key) -> numbers with that controller first

    def launch(
        self, game: Game, profile: EmulatorProfile | None, started_steam: bool = False
    ) -> ActiveLaunch:
        if self.current_launch() is not None:
            raise ValueError("A game is already open. Close it before starting another.")
        command, cwd = launch_spec(game, profile)
        extra = self.database.get_game_options(game.id).get("extra_arguments", "")
        if extra:
            try:
                extra_list = shlex.split(extra, posix=False)
            except ValueError:
                extra_list = extra.split()
            extra_list = [a[1:-1] if len(a) > 1 and a[0] == a[-1] == '"' else a for a in extra_list]
            if len(command) > 1 and command[-1] == str(game.path):
                command = [*command[:-1], *extra_list, command[-1]]
            else:
                command = [*command, *extra_list]
        if self.auto_pads and self.pad_indices is not None and profile is not None:
            indices = self.pad_indices()
            first = self.database.get_game_options(game.id).get("pad_first", "")
            if first and self.pad_indices_first is not None:
                indices = self.pad_indices_first(first)
            command = padsetup.adapt_command(
                command,
                indices,
                Path(self.database.data_directory) / "controllers",
            )
        session_id = self.database.start_play_session(game.id, 0)
        try:
            process = subprocess.Popen(
                command,
                cwd=cwd,
                shell=False,
            )
        except OSError:
            self.database.finish_play_session(session_id, 0)
            raise
        self.database.update_play_session_process(session_id, process.pid)
        active = ActiveLaunch(
            game_id=game.id,
            session_id=session_id,
            process=process,
            started_at=time.monotonic(),
            started_steam=started_steam,
        )
        self.active.append(active)
        return active

    # -- pause / resume (one game at a time) ---------------------------------

    def paused_launch(self) -> ActiveLaunch | None:
        return next((launch for launch in self.active if launch.paused), None)

    def current_launch(self) -> ActiveLaunch | None:
        """The game that is open right now, running or paused."""
        for launch in reversed(self.active):
            if launch.process.poll() is None:
                return launch
        return None

    def close_current(self, keep_steam: bool = False) -> ActiveLaunch | None:
        """Close the open game (resuming it first if paused) and record its play time.

        ``keep_steam`` leaves Steam running even if the launcher started it, for when the
        next game needs it too.
        """
        launch = self.current_launch()
        if launch is None:
            return None
        if keep_steam:
            launch.started_steam = False
        pausing.terminate_tree(launch.process, launch.frozen, launch.hidden_windows)
        launch.frozen = []
        launch.hidden_windows = []
        self.poll()
        return launch

    def running_launch(self) -> ActiveLaunch | None:
        """The most recently started game that is alive and not paused."""
        for launch in reversed(self.active):
            if not launch.paused and launch.process.poll() is None:
                return launch
        return None

    def pause_running(self) -> ActiveLaunch | None:
        """Hide and freeze the running game. Returns it, or None if nothing is running."""
        if self.paused_launch() is not None:
            raise ValueError("A game is already paused. Resume it first.")
        launch = self.running_launch()
        if launch is None:
            return None
        processes = pausing.process_tree(launch.process.pid)
        windows = pausing.find_windows({process.pid for process in processes})
        pausing.hide_windows(windows)
        try:
            frozen = pausing.suspend_processes(processes)
        except RuntimeError:
            pausing.show_windows(windows)
            raise
        launch.frozen = frozen
        launch.hidden_windows = windows
        launch.paused_at = time.monotonic()
        return launch

    def resume(self) -> ActiveLaunch | None:
        """Unfreeze and show the paused game. Returns it, or None if none is paused."""
        launch = self.paused_launch()
        if launch is None:
            return None
        pausing.resume_processes(launch.frozen)
        pausing.show_windows(launch.hidden_windows)
        if launch.paused_at is not None:
            launch.paused_total += time.monotonic() - launch.paused_at
        launch.paused_at = None
        launch.frozen = []
        launch.hidden_windows = []
        return launch

    # -- bookkeeping -----------------------------------------------------------

    def poll(self) -> list[int]:
        finished: list[int] = []
        still_active: list[ActiveLaunch] = []
        for launch in self.active:
            if launch.process.poll() is None:
                still_active.append(launch)
                continue
            self.database.finish_play_session(launch.session_id, launch.elapsed())
            finished.append(launch.game_id)
            if (
                launch.started_steam
                and self.close_steam_when_done
                and launch.elapsed() >= STEAM_HANDOFF_SECONDS
            ):
                steam.shutdown(self.steam_path)  # only Steam we started ourselves
        self.active = still_active
        return finished

    def finish_all(self) -> None:
        # never leave a frozen game behind when the launcher closes
        self.resume()
        for launch in self.active:
            self.database.finish_play_session(launch.session_id, launch.elapsed())
        self.active.clear()
