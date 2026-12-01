"""``owly browse``: nearby AirDrop receivers."""

from __future__ import annotations

import subprocess
import threading
from typing import Optional

from gi.repository import GLib, GObject

from . import parse
from .proc import pdeathsig
from .readers import LineReader


class Browser(GObject.Object):
    __gsignals__ = {
        "device": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "warning": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "log": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "exited": (GObject.SignalFlags.RUN_FIRST, None, (int, str)),
    }

    def __init__(self, owly_path: str = "owly") -> None:
        super().__init__()
        self._owly = owly_path
        self._proc: Optional[subprocess.Popen] = None
        self._stopping = False
        self._tail: list[str] = []

    def start(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            return

        self._stopping = False
        self._tail = []
        try:
            self._proc = subprocess.Popen(
                [self._owly, "browse", "--seconds", "86400"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                bufsize=0,
                preexec_fn=pdeathsig,
            )
        except OSError as error:
            GLib.idle_add(self._emit_warning, f"No se pudo ejecutar owly browse: {error}")
            return

        proc = self._proc
        LineReader(proc.stdout, self._on_stdout, name="owly-browse-stdout").start()
        LineReader(proc.stderr, self._on_stderr, name="owly-browse-stderr").start()
        threading.Thread(target=self._wait, args=(proc,), daemon=True, name="owly-browse-wait").start()

    def stop(self) -> None:
        self._stopping = True
        proc = self._proc
        if proc is None or proc.poll() is not None:
            self._proc = None
            return
        try:
            proc.terminate()
        except OSError:
            pass

        def watchdog() -> None:
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                except OSError:
                    pass

        threading.Thread(target=watchdog, daemon=True, name="owly-browse-watchdog").start()

    def _on_stdout(self, line: str) -> None:
        device = parse.parse_browse_line(line)
        if device is not None:
            GLib.idle_add(self._emit_device, device)
        elif line.strip():
            GLib.idle_add(self._emit_log, line)

    def _on_stderr(self, line: str) -> None:
        line = line.strip()
        if not line:
            return
        self._tail.append(line)
        del self._tail[:-30]
        GLib.idle_add(self._emit_log, line)
        if line.startswith("not advertising over Bluetooth: "):
            GLib.idle_add(self._emit_warning, line.split(": ", 1)[1])
        elif line.startswith("not trying the radio"):
            GLib.idle_add(self._emit_warning, line)

    def _wait(self, proc: subprocess.Popen) -> None:
        code = proc.wait()
        reason = self._tail[-1] if self._tail else ""
        if not self._stopping:
            GLib.idle_add(self._emit_exited, code, reason)

    def _emit_device(self, device: parse.BrowseDevice) -> bool:
        self.emit("device", device)
        return False

    def _emit_warning(self, message: str) -> bool:
        self.emit("warning", message)
        return False

    def _emit_log(self, line: str) -> bool:
        self.emit("log", line)
        return False

    def _emit_exited(self, code: int, reason: str) -> bool:
        self.emit("exited", code, reason)
        return False
