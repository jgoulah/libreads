"""Config loading for libreads."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_CONFIG_PATH = Path("config.toml")
DEFAULT_DB_PATH = Path("libreads.db")


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Library:
    key: str
    name: str


@dataclass(frozen=True)
class Config:
    goodreads_user_id: str
    shelf: str = "to-read"
    libraries: tuple[Library, ...] = ()
    media_types: tuple[str, ...] = ("ebook", "audiobook")
    concurrency: int = 4
    match_threshold: float = 0.72
    language: str = "en"
    db_path: Path = field(default=DEFAULT_DB_PATH)


def load_config(path: Path | str = DEFAULT_CONFIG_PATH) -> Config:
    path = Path(path)
    if not path.exists():
        raise ConfigError(
            f"No config at {path}. Copy config.example.toml to config.toml and fill it in."
        )

    with path.open("rb") as fh:
        raw = tomllib.load(fh)

    goodreads = raw.get("goodreads") or {}
    user_id = str(goodreads.get("user_id", "")).strip()
    if not user_id or user_id == "12345678":
        raise ConfigError(
            "Set [goodreads].user_id in config.toml to your numeric Goodreads user id."
        )

    libraries = tuple(
        Library(key=str(lib["key"]).strip(), name=str(lib.get("name") or lib["key"]).strip())
        for lib in raw.get("libraries", [])
        if lib.get("key")
    )
    if not libraries:
        raise ConfigError("Add at least one [[libraries]] entry to config.toml.")

    sync = raw.get("sync") or {}
    return Config(
        goodreads_user_id=user_id,
        shelf=str(goodreads.get("shelf", "to-read")),
        libraries=libraries,
        media_types=tuple(sync.get("media_types") or ("ebook", "audiobook")),
        concurrency=max(1, int(sync.get("concurrency", 4))),
        match_threshold=float(sync.get("match_threshold", 0.72)),
        language=str(sync.get("language", "en")),
        db_path=Path(raw.get("db_path", DEFAULT_DB_PATH)),
    )
