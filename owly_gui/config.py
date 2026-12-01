"""Tiny JSON configuration, kept in ~/.config/owly-gui/config.json."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path


def config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base).expanduser() if base else Path.home() / ".config"
    return root / "owly-gui" / "config.json"


def default_download_dir() -> str:
    try:
        from gi.repository import GLib

        path = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD)
        if path:
            return path
    except Exception:
        pass
    return str(Path.home() / "Downloads")


@dataclass
class Config:
    download_dir: str
    window_width: int = 520
    window_height: int = 700

    @classmethod
    def load(cls) -> "Config":
        path = config_path()
        try:
            data = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            data = {}
        return cls(
            download_dir=str(data.get("download_dir") or default_download_dir()),
            window_width=int(data.get("window_width") or 520),
            window_height=int(data.get("window_height") or 700),
        )

    def save(self) -> None:
        path = config_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".tmp")
            temporary.write_text(
                json.dumps(
                    {
                        "download_dir": self.download_dir,
                        "window_width": self.window_width,
                        "window_height": self.window_height,
                    },
                    indent=2,
                )
                + "\n"
            )
            temporary.replace(path)
        except OSError:
            pass
