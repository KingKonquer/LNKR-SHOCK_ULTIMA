import json
import os
import shutil
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from .models import EmulatorProfile, Game, GameDraft

DEFAULT_PROFILES = (
    ("RetroArch - NES", ("NES",), "-L {core} {game}"),
    ("RetroArch - SNES", ("SNES",), "-L {core} {game}"),
    ("RetroArch - Game Boy", ("Game Boy", "Game Boy Color"), "-L {core} {game}"),
    ("RetroArch - GBA", ("Game Boy Advance",), "-L {core} {game}"),
    ("RetroArch - N64", ("Nintendo 64",), "-L {core} {game}"),
    ("RetroArch - PlayStation", ("PlayStation",), "-L {core} {game}"),
    ("RetroArch - PSP", ("PSP",), "-L {core} {game}"),
    ("RetroArch - Dreamcast", ("Dreamcast",), "-L {core} {game}"),
    ("RetroArch - Arcade", ("Arcade",), "-L {core} {game}"),
    ("Dolphin", ("GameCube", "Wii"), "-e {game}"),
    ("Eden", ("Nintendo Switch",), "{game}"),
    ("RPCS3", ("PS3", "PlayStation 3"), "--no-gui {game}"),
)


@dataclass
class StoredAccount:
    id: int
    user_id: str
    email: str
    username: str
    access_token: str
    refresh_token: str
    expires_at: int
    needs_signin: bool

    @property
    def display_name(self) -> str:
        return self.username.strip() or self.email.split("@")[0]


def default_data_directory() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "LNKR OS"
    return Path.home() / ".local" / "share" / "lnkr-os"


class LibraryDatabase:
    def __init__(self, path: str | Path | None = None) -> None:
        self.data_directory = default_data_directory() if path is None else Path(path).parent
        self.data_directory.mkdir(parents=True, exist_ok=True)
        self.artwork_directory = self.data_directory / "assets" / "artwork"
        self.artwork_directory.mkdir(parents=True, exist_ok=True)
        database_path = self.data_directory / "library.sqlite3" if path is None else Path(path)
        database_path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(database_path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self._initialize()
        self.ensure_default_profiles()

    def _initialize(self) -> None:
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS emulator_profiles (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                platforms_json TEXT NOT NULL DEFAULT '[]',
                executable_path TEXT NOT NULL DEFAULT '',
                arguments_template TEXT NOT NULL DEFAULT '{game}',
                core_path TEXT NOT NULL DEFAULT '',
                save_state_directory TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS games (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                path TEXT NOT NULL COLLATE NOCASE UNIQUE,
                kind TEXT NOT NULL CHECK (kind IN ('executable', 'rom')),
                platform TEXT NOT NULL DEFAULT '',
                profile_id INTEGER REFERENCES emulator_profiles(id) ON DELETE SET NULL,
                artwork_path TEXT,
                background_artwork_path TEXT,
                description TEXT NOT NULL DEFAULT '',
                developer TEXT NOT NULL DEFAULT '',
                publisher TEXT NOT NULL DEFAULT '',
                release_date TEXT NOT NULL DEFAULT '',
                last_played TEXT,
                total_play_seconds INTEGER NOT NULL DEFAULT 0,
                favorite INTEGER NOT NULL DEFAULT 0,
                added_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS collections (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL UNIQUE
            );
            CREATE TABLE IF NOT EXISTS collection_games (
                collection_id INTEGER NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
                game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
                PRIMARY KEY (collection_id, game_id)
            );
            CREATE TABLE IF NOT EXISTS play_sessions (
                id INTEGER PRIMARY KEY,
                game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
                started_at TEXT NOT NULL,
                ended_at TEXT,
                elapsed_seconds INTEGER NOT NULL DEFAULT 0,
                process_id INTEGER
            );
            CREATE TABLE IF NOT EXISTS game_options (
                game_id INTEGER PRIMARY KEY REFERENCES games(id) ON DELETE CASCADE,
                requires_steam INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS accounts (
                id INTEGER PRIMARY KEY,
                user_id TEXT NOT NULL UNIQUE,
                email TEXT NOT NULL,
                username TEXT NOT NULL DEFAULT '',
                access_token TEXT NOT NULL DEFAULT '',
                refresh_token TEXT NOT NULL DEFAULT '',
                expires_at INTEGER NOT NULL DEFAULT 0,
                needs_signin INTEGER NOT NULL DEFAULT 0,
                added_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        profile_columns = {
            row["name"]
            for row in self.connection.execute("PRAGMA table_info(emulator_profiles)")
        }
        if "core_path" not in profile_columns:
            self.connection.execute(
                "ALTER TABLE emulator_profiles ADD COLUMN core_path TEXT NOT NULL DEFAULT ''"
            )
        if "save_state_directory" not in profile_columns:
            self.connection.execute(
                """
                ALTER TABLE emulator_profiles
                ADD COLUMN save_state_directory TEXT NOT NULL DEFAULT ''
                """
            )
        game_columns = {
            row["name"] for row in self.connection.execute("PRAGMA table_info(games)")
        }
        if "background_artwork_path" not in game_columns:
            self.connection.execute(
                "ALTER TABLE games ADD COLUMN background_artwork_path TEXT"
            )
        option_columns = {
            row["name"] for row in self.connection.execute("PRAGMA table_info(game_options)")
        }
        for column, ddl in (
            ("extra_arguments", "TEXT NOT NULL DEFAULT ''"),
            ("fullscreen", "TEXT NOT NULL DEFAULT ''"),
            ("notes", "TEXT NOT NULL DEFAULT ''"),
            ("tags", "TEXT NOT NULL DEFAULT ''"),
            ("queue_order", "INTEGER NOT NULL DEFAULT 0"),
            ("status", "TEXT NOT NULL DEFAULT ''"),
            ("pad_first", "TEXT NOT NULL DEFAULT ''"),
            ("save_path", "TEXT NOT NULL DEFAULT ''"),
        ):
            if column not in option_columns:
                self.connection.execute(f"ALTER TABLE game_options ADD COLUMN {column} {ddl}")
        self.connection.commit()

    def ensure_default_profiles(self) -> None:
        with self.connection:
            for name, platforms, arguments_template in DEFAULT_PROFILES:
                self.connection.execute(
                    """
                    INSERT OR IGNORE INTO emulator_profiles
                        (name, platforms_json, arguments_template)
                    VALUES (?, ?, ?)
                    """,
                    (name, json.dumps(platforms), arguments_template),
                )

    @staticmethod
    def _game(row: sqlite3.Row) -> Game:
        return Game(
            id=row["id"],
            title=row["title"],
            path=row["path"],
            kind=row["kind"],
            platform=row["platform"],
            profile_id=row["profile_id"],
            artwork_path=row["artwork_path"],
            description=row["description"],
            developer=row["developer"],
            publisher=row["publisher"],
            release_date=row["release_date"],
            last_played=row["last_played"],
            total_play_seconds=row["total_play_seconds"],
            favorite=bool(row["favorite"]),
            background_artwork_path=row["background_artwork_path"],
            added_at=row["added_at"],
        )

    @staticmethod
    def _profile(row: sqlite3.Row) -> EmulatorProfile:
        return EmulatorProfile(
            id=row["id"],
            name=row["name"],
            platforms=tuple(json.loads(row["platforms_json"])),
            executable_path=row["executable_path"],
            arguments_template=row["arguments_template"],
            core_path=row["core_path"],
            save_state_directory=row["save_state_directory"],
        )

    def list_profiles(self) -> list[EmulatorProfile]:
        rows = self.connection.execute(
            "SELECT * FROM emulator_profiles ORDER BY name COLLATE NOCASE"
        )
        return [self._profile(row) for row in rows]

    def get_profile(self, profile_id: int) -> EmulatorProfile | None:
        row = self.connection.execute(
            "SELECT * FROM emulator_profiles WHERE id = ?", (profile_id,)
        ).fetchone()
        return None if row is None else self._profile(row)

    def save_profile(
        self,
        name: str,
        platforms: Iterable[str],
        executable_path: str = "",
        arguments_template: str = "{game}",
        core_path: str = "",
        profile_id: int | None = None,
        save_state_directory: str = "",
    ) -> int:
        normalized_platforms = tuple(
            dict.fromkeys(platform.strip() for platform in platforms if platform.strip())
        )
        if not name.strip():
            raise ValueError("An emulator profile needs a name.")
        values = (
            name.strip(),
            json.dumps(normalized_platforms),
            executable_path.strip(),
            arguments_template.strip() or "{game}",
            core_path.strip(),
            save_state_directory.strip(),
        )
        with self.connection:
            if profile_id is None:
                cursor = self.connection.execute(
                    """
                    INSERT INTO emulator_profiles
                        (name, platforms_json, executable_path, arguments_template,
                         core_path, save_state_directory)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    values,
                )
                return int(cursor.lastrowid)
            cursor = self.connection.execute(
                """
                UPDATE emulator_profiles
                SET name = ?, platforms_json = ?, executable_path = ?,
                    arguments_template = ?, core_path = ?, save_state_directory = ?
                WHERE id = ?
                """,
                (*values, profile_id),
            )
            if cursor.rowcount == 0:
                raise ValueError(f"Emulator profile {profile_id} does not exist.")
            return profile_id

    @staticmethod
    def normalize_path(path: str | Path) -> str:
        return os.path.normcase(str(Path(path).expanduser().resolve()))

    def import_game(self, draft: GameDraft) -> Game:
        normalized_path = self.normalize_path(draft.path)
        title = draft.title.strip() or Path(normalized_path).stem
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO games
                    (title, path, kind, platform, profile_id, artwork_path,
                     background_artwork_path, description, developer, publisher,
                     release_date)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(path) DO UPDATE SET
                    title = excluded.title,
                    kind = excluded.kind,
                    platform = excluded.platform,
                    profile_id = excluded.profile_id
                """,
                (
                    title,
                    normalized_path,
                    draft.kind,
                    draft.platform.strip(),
                    draft.profile_id,
                    draft.artwork_path,
                    draft.background_artwork_path,
                    draft.description.strip(),
                    draft.developer.strip(),
                    draft.publisher.strip(),
                    draft.release_date.strip(),
                ),
            )
        game = self.get_game_by_path(normalized_path)
        if game is None:
            raise RuntimeError("The imported game could not be loaded from the library.")
        return game

    def add_shortcut(self, path: str | Path) -> Game:
        """Add a Windows shortcut (.lnk) as an application. Already-added ones are kept."""
        if Path(path).suffix.lower() != ".lnk":
            raise ValueError(f"Not a shortcut: {path}")
        normalized_path = self.normalize_path(path)
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO games (title, path, kind, platform)
                VALUES (?, ?, 'executable', '')
                ON CONFLICT(path) DO NOTHING
                """,
                (Path(path).stem, normalized_path),
            )
        game = self.get_game_by_path(normalized_path)
        if game is None:
            raise RuntimeError("The shortcut could not be added to the library.")
        return game

    def get_requires_steam(self, game_id: int) -> bool:
        row = self.connection.execute(
            "SELECT requires_steam FROM game_options WHERE game_id = ?", (game_id,)
        ).fetchone()
        return bool(row["requires_steam"]) if row else False

    def set_requires_steam(self, game_id: int, required: bool) -> None:
        if self.get_game(game_id) is None:
            raise ValueError(f"Game {game_id} does not exist.")
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO game_options (game_id, requires_steam) VALUES (?, ?)
                ON CONFLICT(game_id) DO UPDATE SET requires_steam = excluded.requires_steam
                """,
                (game_id, int(required)),
            )

    def get_game_options(self, game_id: int) -> dict:
        row = self.connection.execute(
            "SELECT * FROM game_options WHERE game_id = ?", (game_id,)
        ).fetchone()
        if row is None:
            return {"extra_arguments": "", "fullscreen": "", "notes": "", "tags": "",
                    "queue_order": 0, "status": "", "pad_first": "", "save_path": ""}
        result = {key: row[key] or "" for key in ("extra_arguments", "fullscreen", "notes", "tags", "status", "pad_first", "save_path")}
        result["queue_order"] = int(row["queue_order"] or 0)
        return result

    def _ensure_options_row(self, game_id: int) -> None:
        self.connection.execute("INSERT OR IGNORE INTO game_options (game_id) VALUES (?)", (game_id,))

    def set_pad_first(self, game_id: int, key: str) -> None:
        with self.connection:
            self._ensure_options_row(game_id)
            self.connection.execute("UPDATE game_options SET pad_first = ? WHERE game_id = ?", (key, game_id))

    def set_save_path(self, game_id: int, path: str) -> None:
        with self.connection:
            self._ensure_options_row(game_id)
            self.connection.execute("UPDATE game_options SET save_path = ? WHERE game_id = ?", (path.strip(), game_id))

    def all_game_status(self) -> dict[int, str]:
        rows = self.connection.execute("SELECT game_id, status FROM game_options WHERE status != ''")
        return {int(r["game_id"]): r["status"] for r in rows}

    def set_status(self, game_id: int, status: str) -> None:
        with self.connection:
            self._ensure_options_row(game_id)
            self.connection.execute("UPDATE game_options SET status = ? WHERE game_id = ?", (status, game_id))

    def queue_ids(self) -> list[int]:
        rows = self.connection.execute(
            "SELECT game_id FROM game_options WHERE queue_order > 0 ORDER BY queue_order, game_id"
        ).fetchall()
        return [int(r["game_id"]) for r in rows]

    def _write_queue(self, ids: list[int]) -> None:
        with self.connection:
            self.connection.execute("UPDATE game_options SET queue_order = 0")
            for position, game_id in enumerate(ids, start=1):
                self._ensure_options_row(game_id)
                self.connection.execute(
                    "UPDATE game_options SET queue_order = ? WHERE game_id = ?", (position, game_id)
                )

    def queue_add(self, game_id: int) -> None:
        ids = self.queue_ids()
        if game_id not in ids:
            self._write_queue(ids + [game_id])

    def queue_remove(self, game_id: int) -> None:
        self._write_queue([i for i in self.queue_ids() if i != game_id])

    def queue_move(self, game_id: int, delta: int) -> None:
        ids = self.queue_ids()
        if game_id not in ids:
            return
        old = ids.index(game_id)
        new = max(0, min(len(ids) - 1, old + delta))
        ids.insert(new, ids.pop(old))
        self._write_queue(ids)

    def set_game_options(self, game_id: int, extra_arguments: str = "", fullscreen: str = "",
                         notes: str = "", tags: str = "") -> None:
        if fullscreen not in ("", "on", "off"):
            fullscreen = ""
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO game_options (game_id, extra_arguments, fullscreen, notes, tags)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(game_id) DO UPDATE SET
                    extra_arguments = excluded.extra_arguments,
                    fullscreen = excluded.fullscreen,
                    notes = excluded.notes,
                    tags = excluded.tags
                """,
                (game_id, extra_arguments.strip(), fullscreen, notes.strip(), tags.strip()),
            )

    def all_game_tags(self) -> dict[int, list[str]]:
        result: dict[int, list[str]] = {}
        for row in self.connection.execute("SELECT game_id, tags FROM game_options WHERE tags != ''"):
            result[row["game_id"]] = [t.strip() for t in row["tags"].split(",") if t.strip()]
        return result

    def play_sessions_since(self, days: int = 400) -> list[dict]:
        rows = self.connection.execute(
            """
            SELECT s.game_id, g.title, g.platform, s.started_at, s.elapsed_seconds
            FROM play_sessions s JOIN games g ON g.id = s.game_id
            WHERE s.started_at >= datetime('now', ?)
            ORDER BY s.started_at DESC
            """,
            (f"-{int(days)} days",),
        ).fetchall()
        return [dict(row) for row in rows]

    def get_game(self, game_id: int) -> Game | None:
        row = self.connection.execute(
            "SELECT * FROM games WHERE id = ?", (game_id,)
        ).fetchone()
        return None if row is None else self._game(row)

    def get_game_by_path(self, path: str | Path) -> Game | None:
        normalized_path = self.normalize_path(path)
        row = self.connection.execute(
            "SELECT * FROM games WHERE path = ?", (normalized_path,)
        ).fetchone()
        return None if row is None else self._game(row)

    def list_games(
        self,
        profile_id: int | None = None,
        favorites_only: bool = False,
        recently_played: bool = False,
        query: str = "",
        item_kind: str | None = None,
        collection_id: int | None = None,
    ) -> list[Game]:
        clauses: list[str] = []
        parameters: list[object] = []
        if profile_id is not None:
            clauses.append("profile_id = ?")
            parameters.append(profile_id)
        if favorites_only:
            clauses.append("favorite = 1")
        if query.strip():
            clauses.append("title LIKE ?")
            parameters.append(f"%{query.strip()}%")
        if item_kind is not None:
            clauses.append("kind = ?")
            parameters.append(item_kind)
        if collection_id is not None:
            clauses.append(
                "id IN (SELECT game_id FROM collection_games WHERE collection_id = ?)"
            )
            parameters.append(collection_id)
        order = "last_played DESC, added_at DESC" if recently_played else "title COLLATE NOCASE"
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.connection.execute(
            f"SELECT * FROM games{where} ORDER BY {order}", parameters
        )
        return [self._game(row) for row in rows]

    def rename_game(self, game_id: int, title: str) -> None:
        title = " ".join(title.split())
        if not title:
            raise ValueError("The title cannot be empty.")
        with self.connection:
            cursor = self.connection.execute("UPDATE games SET title = ? WHERE id = ?", (title, game_id))
            if cursor.rowcount == 0:
                raise ValueError(f"Game {game_id} does not exist.")

    def update_game_metadata(
        self,
        game_id: int,
        *,
        description: str,
        developer: str,
        publisher: str,
        release_date: str,
        artwork_path: str | None,
        background_artwork_path: str | None,
        favorite: bool,
        profile_id: int | None,
    ) -> None:
        with self.connection:
            cursor = self.connection.execute(
                """
                UPDATE games
                SET description = ?, developer = ?, publisher = ?,
                release_date = ?, artwork_path = ?, background_artwork_path = ?,
                favorite = ?, profile_id = ?
                WHERE id = ?
                """,
                (
                    description.strip(),
                    developer.strip(),
                    publisher.strip(),
                    release_date.strip(),
                    artwork_path,
                    background_artwork_path,
                    int(favorite),
                    profile_id,
                    game_id,
                ),
            )
            if cursor.rowcount == 0:
                raise ValueError(f"Game {game_id} does not exist.")

    def start_play_session(self, game_id: int, process_id: int) -> int:
        with self.connection:
            cursor = self.connection.execute(
                """
                INSERT INTO play_sessions (game_id, started_at, process_id)
                VALUES (?, CURRENT_TIMESTAMP, ?)
                """,
                (game_id, process_id),
            )
            return int(cursor.lastrowid)

    def update_play_session_process(self, session_id: int, process_id: int) -> None:
        with self.connection:
            self.connection.execute(
                "UPDATE play_sessions SET process_id = ? WHERE id = ?",
                (process_id, session_id),
            )

    def finish_play_session(self, session_id: int, elapsed_seconds: int) -> None:
        elapsed_seconds = max(0, int(elapsed_seconds))
        with self.connection:
            row = self.connection.execute(
                "SELECT game_id FROM play_sessions WHERE id = ? AND ended_at IS NULL",
                (session_id,),
            ).fetchone()
            if row is None:
                return
            self.connection.execute(
                """
                UPDATE play_sessions
                SET ended_at = CURRENT_TIMESTAMP, elapsed_seconds = ?
                WHERE id = ?
                """,
                (elapsed_seconds, session_id),
            )
            self.connection.execute(
                """
                UPDATE games
                SET total_play_seconds = total_play_seconds + ?,
                    last_played = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (elapsed_seconds, row["game_id"]),
            )

    def create_collection(self, name: str) -> int:
        if not name.strip():
            raise ValueError("A collection needs a name.")
        with self.connection:
            cursor = self.connection.execute(
                "INSERT INTO collections (name) VALUES (?)", (name.strip(),)
            )
            return int(cursor.lastrowid)

    def list_collections(self) -> list[tuple[int, str, int]]:
        rows = self.connection.execute(
            """
            SELECT c.id, c.name, COUNT(cg.game_id) AS game_count
            FROM collections c
            LEFT JOIN collection_games cg ON cg.collection_id = c.id
            GROUP BY c.id
            ORDER BY c.name COLLATE NOCASE
            """
        )
        return [(row["id"], row["name"], row["game_count"]) for row in rows]

    def add_game_to_collection(self, collection_id: int, game_id: int) -> None:
        with self.connection:
            self.connection.execute(
                """
                INSERT OR IGNORE INTO collection_games (collection_id, game_id)
                VALUES (?, ?)
                """,
                (collection_id, game_id),
            )

    def copy_artwork(
        self, source: str | Path, game_id: int, *, background: bool = False
    ) -> str:
        source_path = Path(source).expanduser().resolve()
        if not source_path.is_file():
            raise FileNotFoundError(f"Artwork file does not exist: {source_path}")
        suffix = source_path.suffix.lower() or ".png"
        stem = f"{game_id}_background" if background else str(game_id)
        destination = self.artwork_directory / f"{stem}{suffix}"
        try:
            # re-using the image that is already stored is fine, not an error
            if destination.exists() and os.path.samefile(source_path, destination):
                return str(destination)
        except OSError:
            pass
        try:
            shutil.copy2(source_path, destination)
        except shutil.SameFileError:
            pass
        return str(destination)

    def set_favorite(self, game_id: int, favorite: bool) -> None:
        with self.connection:
            cursor = self.connection.execute(
                "UPDATE games SET favorite = ? WHERE id = ?", (int(favorite), game_id)
            )
            if cursor.rowcount == 0:
                raise ValueError(f"Game {game_id} does not exist.")

    def delete_game(self, game_id: int) -> None:
        """Remove a game from the library (its file on disk is never touched)."""
        if self.get_game(game_id) is None:
            raise ValueError(f"Game {game_id} does not exist.")
        with self.connection:
            # collection links and play sessions go too (ON DELETE CASCADE)
            self.connection.execute("DELETE FROM games WHERE id = ?", (game_id,))
        # only the artwork copies this app made, named after the game id
        for pattern in (f"{game_id}.*", f"{game_id}_background.*"):
            for artwork in self.artwork_directory.glob(pattern):
                try:
                    artwork.unlink()
                except OSError:
                    pass

    def delete_collection(self, collection_id: int) -> None:
        """Delete a collection. The games in it stay in the library."""
        with self.connection:
            cursor = self.connection.execute(
                "DELETE FROM collections WHERE id = ?", (collection_id,)
            )
            if cursor.rowcount == 0:
                raise ValueError(f"Collection {collection_id} does not exist.")

    # -- signed-in accounts (several at once; the app picks which one is active) --

    @staticmethod
    def _account(row: sqlite3.Row) -> StoredAccount:
        return StoredAccount(
            id=row["id"],
            user_id=row["user_id"],
            email=row["email"],
            username=row["username"],
            access_token=row["access_token"],
            refresh_token=row["refresh_token"],
            expires_at=row["expires_at"],
            needs_signin=bool(row["needs_signin"]),
        )

    def save_account(self, session) -> StoredAccount:
        """Add an account, or refresh it if that user is already signed in."""
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO accounts
                    (user_id, email, username, access_token, refresh_token, expires_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    email = excluded.email,
                    username = excluded.username,
                    access_token = excluded.access_token,
                    refresh_token = excluded.refresh_token,
                    expires_at = excluded.expires_at,
                    needs_signin = 0
                """,
                (
                    session.user_id,
                    session.email,
                    session.username,
                    session.access_token,
                    session.refresh_token,
                    int(session.expires_at),
                ),
            )
        account = self.get_account(session.user_id)
        if account is None:
            raise RuntimeError("The account could not be saved.")
        return account

    def get_account(self, user_id: str) -> StoredAccount | None:
        row = self.connection.execute(
            "SELECT * FROM accounts WHERE user_id = ?", (user_id,)
        ).fetchone()
        return None if row is None else self._account(row)

    def list_accounts(self) -> list[StoredAccount]:
        rows = self.connection.execute("SELECT * FROM accounts ORDER BY id")
        return [self._account(row) for row in rows]

    def mark_account_needs_signin(self, user_id: str) -> None:
        with self.connection:
            self.connection.execute(
                "UPDATE accounts SET needs_signin = 1 WHERE user_id = ?", (user_id,)
            )

    def delete_account(self, user_id: str) -> None:
        with self.connection:
            self.connection.execute("DELETE FROM accounts WHERE user_id = ?", (user_id,))

    def close(self) -> None:
        self.connection.close()
