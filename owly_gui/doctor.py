"""``owly doctor --json``, used for the banner and diagnostics."""

from __future__ import annotations

import json
import subprocess
import threading
from typing import Callable, Optional


def run(owly_path: str = "owly", timeout: float = 25.0) -> Optional[dict]:
    try:
        result = subprocess.run(
            [owly_path, "doctor", "--json"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0 or not result.stdout.strip():
        return None
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def run_async(owly_path: str, callback: Callable[[Optional[dict]], None]) -> None:
    def worker() -> None:
        report = run(owly_path)
        from gi.repository import GLib

        GLib.idle_add(callback, report)

    threading.Thread(target=worker, daemon=True, name="owly-doctor").start()


def summary(report: Optional[dict]) -> tuple[str, list[str], bool]:
    """Return (mode, issues, exclusive_warning)."""

    if not report:
        return ("", [], False)
    mode = str(report.get("mode", "") or "")
    issues = [str(issue) for issue in report.get("issues", []) or []]
    exclusive = mode in {"exclusive", "active_monitor"}
    return (mode, issues, exclusive)
