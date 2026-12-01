"""Runs ``owly radio up`` and keeps its lifetime tied to the window."""

from __future__ import annotations

import ctypes
import os
import signal
import subprocess
import threading
from typing import Callable, Optional

from gi.repository import GLib, GObject

from . import wifi
from .readers import LineReader

_PR_SET_PDEATHSIG = 1

try:
    _LIBC = ctypes.CDLL("libc.so.6", use_errno=True)
except OSError:  # pragma: no cover - Linux is the target
    _LIBC = None


def _pdeathsig() -> None:
    """Ask the kernel to SIGTERM this child if the GUI dies."""

    if _LIBC is not None:
        _LIBC.prctl(_PR_SET_PDEATHSIG, signal.SIGTERM)
    if os.getppid() == 1:
        os._exit(1)


class RadioManager(GObject.Object):
    """State machine around ``owly radio up``.

    States: ``off``, ``starting``, ``up``, ``stopping``, ``error``.
    """

    __gsignals__ = {
        "state-changed": (GObject.SignalFlags.RUN_FIRST, None, (str, str)),
        "log": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
    }

    def __init__(self, owly_path: str = "owly") -> None:
        super().__init__()
        self._owly = owly_path
        self._proc: Optional[subprocess.Popen] = None
        self._state = "off"
        self._detail = "Radio apagada"
        self._stderr_tail: list[str] = []
        self._wifi_before: list[wifi.WifiConnection] = []
        self._stop_callbacks: list[Callable[[], None]] = []
        self._stopping = False
        self._lock = threading.Lock()

    @property
    def state(self) -> str:
        return self._state

    @property
    def detail(self) -> str:
        return self._detail

    def start(self) -> None:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return
            self._stderr_tail = []
            self._stopping = False
            self._wifi_before = wifi.active()
            try:
                self._proc = subprocess.Popen(
                    [self._owly, "radio", "up"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    bufsize=0,
                    preexec_fn=_pdeathsig,
                )
            except OSError as error:
                self._proc = None
                self._set_state("error", f"No se pudo ejecutar owly: {error}")
                return
            proc = self._proc

        self._set_state("starting", "Encendiendo radio…")
        LineReader(proc.stderr, self._on_stderr, name="owly-radio-stderr").start()
        LineReader(proc.stdout, self._on_stdout, name="owly-radio-stdout").start()
        threading.Thread(target=self._wait, args=(proc,), daemon=True, name="owly-radio-wait").start()

    def stop(self, on_done: Optional[Callable[[], None]] = None) -> None:
        with self._lock:
            proc = self._proc
            if on_done is not None:
                self._stop_callbacks.append(on_done)

            if proc is None or proc.poll() is not None:
                self._proc = None

        if proc is None or proc.poll() is not None:
            self._set_state("off", "Radio apagada")
            self._run_stop_callbacks()
            return

        self._stopping = True
        self._set_state("stopping", "Apagando radio…")
        try:
            proc.terminate()
        except OSError:
            pass

        def watchdog() -> None:
            try:
                proc.wait(timeout=12)
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                except OSError:
                    pass

        threading.Thread(target=watchdog, daemon=True, name="owly-radio-watchdog").start()

    def force_kill(self) -> None:
        with self._lock:
            proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass

    # -- internals ---------------------------------------------------------

    def _set_state(self, state: str, detail: str) -> None:
        self._state = state
        self._detail = detail
        GLib.idle_add(self._emit_state, state, detail)

    def _emit_state(self, state: str, detail: str) -> bool:
        self.emit("state-changed", state, detail)
        return False

    def _emit_log(self, line: str) -> bool:
        self.emit("log", line)
        return False

    def _on_stderr(self, line: str) -> None:
        line = line.strip()
        if not line:
            return
        self._stderr_tail.append(line)
        del self._stderr_tail[:-40]
        GLib.idle_add(self._emit_log, line)

        if line.startswith("bringing the radio up"):
            self._set_state("starting", "Encendiendo radio…")
        elif " is up: " in line:
            self._set_state("up", line)
        elif line.startswith("giving the radio back"):
            self._set_state("stopping", "Apagando radio…")
        elif line.startswith("owly: the radio went down:"):
            self._set_state("error", line.split(":", 3)[-1].strip() or "La radio se ha caído")
        elif line.startswith("owly: "):
            self._set_state("error", line[6:].strip())

    def _on_stdout(self, line: str) -> None:
        if line.strip():
            GLib.idle_add(self._emit_log, line)

    def _wait(self, proc: subprocess.Popen) -> None:
        code = proc.wait()
        with self._lock:
            if self._proc is proc:
                self._proc = None

        # owly radio up restores Wi-Fi before it exits; this is the fallback
        # for the case where NetworkManager could not get the keyring secret.
        restored = wifi.restore(self._wifi_before)
        if restored:
            GLib.idle_add(
                self._emit_log,
                "Wi-Fi restaurada: "
                + ", ".join(connection.device for connection in restored),
            )

        if self._stopping or code == 0:
            self._set_state("off", "Radio apagada")
        else:
            reason = self._stderr_tail[-1] if self._stderr_tail else f"owly salió con código {code}"
            self._set_state("error", reason)

        self._run_stop_callbacks()

    def _run_stop_callbacks(self) -> None:
        with self._lock:
            callbacks = self._stop_callbacks
            self._stop_callbacks = []
        for callback in callbacks:
            GLib.idle_add(callback)
