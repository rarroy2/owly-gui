"""``owly send`` with progress and a final outcome."""

from __future__ import annotations

import subprocess
import threading
from typing import Optional

from gi.repository import GLib, GObject

from . import parse
from .proc import pdeathsig
from .readers import LineReader


class Sender(GObject.Object):
    __gsignals__ = {
        "progress": (GObject.SignalFlags.RUN_FIRST, None, (int, int)),
        "accepted": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "status": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "warning": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "log": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "finished": (GObject.SignalFlags.RUN_FIRST, None, (str, str)),
    }

    def __init__(self, owly_path: str = "owly") -> None:
        super().__init__()
        self._owly = owly_path
        self._proc: Optional[subprocess.Popen] = None
        self._readers: list[LineReader] = []
        self._result: Optional[parse.SendResult] = None
        self._tail: list[str] = []
        self._cancelled = False
        self._finished = False

    @property
    def active(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def start(self, files: list[str], target: str) -> None:
        if self.active:
            return
        if not files:
            GLib.idle_add(self._emit_finished, "failed", "No hay archivos que enviar")
            return

        self._result = None
        self._tail = []
        self._cancelled = False
        self._finished = False
        self._readers = []

        try:
            self._proc = subprocess.Popen(
                [self._owly, "send", "--to", target, *files],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                bufsize=0,
                preexec_fn=pdeathsig,
            )
        except OSError as error:
            self._proc = None
            GLib.idle_add(self._emit_finished, "failed", f"No se pudo ejecutar owly send: {error}")
            return

        proc = self._proc
        stdout = LineReader(proc.stdout, self._on_stdout, name="owly-send-stdout")
        stderr = LineReader(proc.stderr, self._on_stderr, split_cr=True, name="owly-send-stderr")
        self._readers = [stdout, stderr]
        for reader in self._readers:
            reader.start()
        threading.Thread(target=self._wait, args=(proc,), daemon=True, name="owly-send-wait").start()

    def cancel(self) -> None:
        if not self.active:
            return
        self._cancelled = True
        proc = self._proc
        if proc is not None:
            try:
                proc.terminate()
            except OSError:
                pass

            def watchdog() -> None:
                try:
                    proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    try:
                        proc.kill()
                    except OSError:
                        pass

            threading.Thread(target=watchdog, daemon=True, name="owly-send-watchdog").start()

    def _on_stdout(self, line: str) -> None:
        result = parse.parse_send_result(line)
        if result is not None:
            self._result = result
        elif line.strip():
            GLib.idle_add(self._emit_log, line)

    def _on_stderr(self, line: str) -> None:
        line = line.strip()
        if not line:
            return
        self._tail.append(line)
        del self._tail[:-30]
        kind, value = parse.parse_send_stderr_line(line)
        if kind == "progress":
            GLib.idle_add(self._emit_progress, value.sent, value.total)
        elif kind == "accepted":
            GLib.idle_add(self._emit_accepted)
        elif kind == "status":
            GLib.idle_add(self._emit_status, value)
        elif kind == "warning":
            GLib.idle_add(self._emit_warning, value)
        else:
            GLib.idle_add(self._emit_log, line)

    def _wait(self, proc: subprocess.Popen) -> None:
        code = proc.wait()
        for reader in self._readers:
            reader.join(timeout=2)

        if self._cancelled:
            GLib.idle_add(self._emit_finished, "cancelled", "Envío cancelado")
            return

        if self._result is not None:
            GLib.idle_add(self._emit_finished, self._result.outcome, self._result.message)
            return

        if code == 0:
            GLib.idle_add(self._emit_finished, "delivered", "Enviado")
        elif code == 1:
            GLib.idle_add(self._emit_finished, "declined", "El dispositivo lo rechazó")
        else:
            reason = self._tail[-1] if self._tail else f"owly send salió con código {code}"
            GLib.idle_add(self._emit_finished, "failed", reason)

    def _emit_finished(self, outcome: str, message: str) -> bool:
        if self._finished:
            return False
        self._finished = True
        self.emit("finished", outcome, message)
        return False

    def _emit_progress(self, sent: int, total: int) -> bool:
        self.emit("progress", sent, total)
        return False

    def _emit_accepted(self) -> bool:
        self.emit("accepted")
        return False

    def _emit_status(self, message: str) -> bool:
        self.emit("status", message)
        return False

    def _emit_warning(self, message: str) -> bool:
        self.emit("warning", message)
        return False

    def _emit_log(self, line: str) -> bool:
        self.emit("log", line)
        return False
