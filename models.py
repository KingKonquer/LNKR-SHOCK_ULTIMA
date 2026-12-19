from dataclasses import dataclass
from typing import Literal

GameKind = Literal["executable", "rom"]


@dataclass(frozen=True)
class EmulatorProfile:
    id: int
    name: str
    platforms: tuple[str, ...]
    executable_path: str
    arguments_template: str
    core_path: str
    save_state_directory: str


@dataclass(frozen=True)
class Game:
    id: int
    title: str
    path: str
    kind: GameKind
    platform: str
    profile_id: int | None
    artwork_path: str | None
    description: str
    developer: str
    publisher: str
    release_date: str
    last_played: str | None
    total_play_seconds: int
    favorite: bool
    background_artwork_path: str | None
    added_at: str


@dataclass(frozen=True)
class GameDraft:
    title: str
    path: str
    kind: GameKind
    platform: str = ""
    profile_id: int | None = None
    artwork_path: str | None = None
    background_artwork_path: str | None = None
    description: str = ""
    developer: str = ""
    publisher: str = ""
    release_date: str = ""
