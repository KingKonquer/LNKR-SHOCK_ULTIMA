from pathlib import Path
from typing import Iterable

from .models import Game, GameDraft
from .storage import LibraryDatabase

ROM_EXTENSIONS = {
    ".3ds", ".7z", ".a26", ".a52", ".a78", ".bin", ".ciso", ".cue",
    ".gb", ".gba", ".gbc", ".gcm", ".gcz", ".gen", ".iso", ".m3u",
    ".nds", ".n64", ".nes", ".nsp", ".pbp", ".pce", ".pkg", ".sfc",
    ".smc", ".wad", ".wbfs", ".wud", ".wux", ".xci", ".zip",
}
EXECUTABLE_EXTENSIONS = {".exe", ".py", ".com"}


class GameLibrary:
    def __init__(self, database: LibraryDatabase) -> None:
        self.database = database

    def import_path(
        self,
        path: str | Path,
        *,
        platform: str = "",
        profile_id: int | None = None,
        title: str | None = None,
    ) -> Game:
        source = Path(path).expanduser().resolve()
        if not source.is_file():
            raise FileNotFoundError(f"Library item does not exist: {source}")
        if profile_id is None:
            kind = "executable"
        else:
            kind = "rom"
        if kind == "executable" and source.suffix.lower() not in EXECUTABLE_EXTENSIONS:
            raise ValueError(
                "Items without an emulator profile must be an executable (.exe, .py, or .com)."
            )
        return self.database.import_game(
            GameDraft(
                title=title or source.stem,
                path=str(source),
                kind=kind,
                platform=platform,
                profile_id=profile_id,
            )
        )

    def import_directory(
        self,
        folder: str | Path,
        *,
        profile_id: int,
        platform: str = "",
    ) -> list[Game]:
        root = Path(folder).expanduser().resolve()
        if not root.is_dir():
            raise NotADirectoryError(f"ROM folder does not exist: {root}")
        imported: list[Game] = []
        for path in sorted(root.rglob("*")):
            if path.is_file() and path.suffix.lower() in ROM_EXTENSIONS:
                imported.append(
                    self.database.import_game(
                        GameDraft(
                            title=path.stem,
                            path=str(path),
                            kind="rom",
                            platform=platform,
                            profile_id=profile_id,
                        )
                    )
                )
        return imported

    def import_paths(
        self,
        paths: Iterable[str | Path],
        *,
        profile_id: int | None = None,
        platform: str = "",
    ) -> list[Game]:
        return [
            self.import_path(path, profile_id=profile_id, platform=platform)
            for path in paths
        ]
