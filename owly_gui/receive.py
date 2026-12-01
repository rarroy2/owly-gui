"""``owly receive`` with a graphical accept/decline prompt."""

from __future__ import annotations

import os
import signal
import subprocess
import threading
from pathlib import Path
from typing import Optional

from gi.repository import GLib, GObject

from . import parse
from .proc import pdeathsig
from .readers import LineReader, PromptReader

_FALLBACK_MS = 450


class Receiver(GObject.Object):
    __gsignals__ = {
        "status": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "offer": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "offer-closed": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "received": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "urls": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "failed": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "warning": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "log": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "exited": (GObject.SignalFlags.RUN_FIRST, None, (int, str)),
    }

    def __init__(self, owly_path: str = "owly") -> None:
        super().__init__()
        self._owly = owly_path
        self._proc: Optional[subprocess.Popen] = None
        self._readers: list[object] = []
        self._stdin = None
        self._stopping = False
        self._tail: list[str] = []
        self._pending_offer: Optional[parse.Offer] = None
        self._offer_timer_id = 0
        self._awaiting_answer = False
        self._directory = ""

    @property
    def active(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    @property
    def awaiting_answer(self) -> bool:
        return self._awaiting_answer

    def start(self, directory: str) -> None:
        if self.active:
            return

        self._directory = directory
        try:
            Path(directory).expanduser().mkdir(parents=True, exist_ok=True)
        except OSError as error:
            GLib.idle_add(self._emit_failed, f"No se pudo crear la carpeta {directory}: {error}")
            return

        self._stopping = False
        self._tail = []
        self._pending_offer = None
        self._awaiting_answer = False

        try:
            self._proc = subprocess.Popen(
                [self._owly, "receive", "--dir", str(Path(directory).expanduser())],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                bufsize=0,
                preexec_fn=pdeathsig,
            )
        except OSError as error:
            self._proc = None
            GLib.idle_add(self._emit_failed, f"No se pudo ejecutar owly receive: {error}")
            return

        proc = self._proc
        self._stdin = proc.stdin
        stdout = LineReader(
            proc.stdout,
            lambda line: GLib.idle_add(self._handle_stdout_line, line),
            name="owly-receive-stdout",
        )
        stderr = PromptReader(
            proc.stderr,
            lambda line: GLib.idle_add(self._handle_stderr_line, line),
            lambda: GLib.idle_add(self._handle_prompt),
            parse.ACCEPT_PROMPT,
            name="owly-receive-stderr",
        )
        self._readers = [stdout, stderr]
        for reader in self._readers:
            reader.start()
        threading.Thread(target=self._wait, args=(proc,), daemon=True, name="owly-receive-wait").start()

    def accept(self) -> None:
        if not self._awaiting_answer:
            return
        self._awaiting_answer = False
        self._write(b"y\n")
        self._emit_status("Aceptado, recibiendo…")

    def decline(self) -> None:
        if not self._awaiting_answer:
            return
        self._awaiting_answer = False
        self._write(b"n\n")
        self._emit_status("Rechazado")

    def stop(self) -> None:
        self._stopping = True
        self._cancel_offer_timer()
        proc = self._proc
        if proc is None or proc.poll() is not None:
            self._proc = None
            return

        try:
            if self._stdin is not None:
                self._stdin.close()
        except (OSError, ValueError):
            pass

        try:
            proc.send_signal(signal.SIGINT)
        except OSError:
            pass

        def watchdog() -> None:
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                try:
                    proc.terminate()
                    proc.wait(timeout=2)
                except (OSError, subprocess.TimeoutExpired):
                    try:
                        proc.kill()
                    except OSError:
                        pass

        threading.Thread(target=watchdog, daemon=True, name="owly-receive-watchdog").start()

    # -- stderr state machine ---------------------------------------------

    def _handle_stderr_line(self, line: str) -> None:
        line = line.rstrip()
        if not line:
            return
        self._tail.append(line)
        del self._tail[:-40]

        if line.startswith("receiving as "):
            name = parse.parse_receiving_line(line)
            self._emit_status(f"Escuchando como {name}" if name else "Escuchando")
            return

        if line.endswith("wants to send:"):
            header = parse.parse_offer_header(line)
            if header is not None:
                sender, model = header
                self._pending_offer = parse.Offer(sender=sender, model=model)
                self._schedule_offer_timer()
                return

        if self._pending_offer is not None and line.startswith('  "'):
            item = parse.parse_offer_item(line)
            if isinstance(item, parse.OfferFile):
                self._pending_offer.files.append(item)
                self._schedule_offer_timer()
                return
            if isinstance(item, str):
                self._pending_offer.urls.append(item)
                self._schedule_offer_timer()
                return

        if line.startswith("the request was withdrawn"):
            self._close_offer("withdrawn")
            return
        if "transfer failed:" in line:
            reason = line.split("transfer failed:", 1)[1].strip()
            self._emit_failed(reason)
            self._close_offer("failed")
            return
        if "timed out" in line:
            self._close_offer("timeout")
            return
        if line.startswith("seen by "):
            return

        self._emit_log(line)

    def _handle_prompt(self) -> None:
        self._finalize_offer()

    def _schedule_offer_timer(self) -> None:
        self._cancel_offer_timer()
        self._offer_timer_id = GLib.timeout_add(_FALLBACK_MS, self._fallback_finalize)

    def _cancel_offer_timer(self) -> None:
        if self._offer_timer_id:
            GLib.source_remove(self._offer_timer_id)
            self._offer_timer_id = 0

    def _fallback_finalize(self) -> bool:
        self._offer_timer_id = 0
        self._finalize_offer()
        return False

    def _finalize_offer(self) -> None:
        offer = self._pending_offer
        if offer is None:
            return
        self._pending_offer = None
        self._cancel_offer_timer()
        self._awaiting_answer = True
        self.emit("offer", offer)

    def _close_offer(self, reason: str) -> None:
        had_offer = self._pending_offer is not None or self._awaiting_answer
        self._pending_offer = None
        self._cancel_offer_timer()
        self._awaiting_answer = False
        if had_offer:
            self.emit("offer-closed", reason)

    # -- stdout ------------------------------------------------------------

    def _handle_stdout_line(self, line: str) -> None:
        item = parse.parse_receive_stdout(line)
        if item is None:
            return
        if item.kind == "url":
            self.emit("urls", [item.value])
            self._emit_status("Enlace recibido")
        else:
            self.emit("received", [item.value])
            name = os.path.basename(item.value.rstrip("/")) or item.value
            self._emit_status(f"Recibido: {name}")

    # -- process -----------------------------------------------------------

    def _write(self, data: bytes) -> None:
        if self._stdin is None:
            return
        try:
            self._stdin.write(data)
            self._stdin.flush()
        except (OSError, ValueError):
            pass

    def _wait(self, proc: subprocess.Popen) -> None:
        code = proc.wait()
        for reader in self._readers:
            try:
                reader.join(timeout=2)
            except Exception:
                pass
        if not self._stopping:
            reason = self._tail[-1] if self._tail else ""
            GLib.idle_add(self._emit_exited, code, reason)

    # -- signal emitters ---------------------------------------------------

    def _emit_status(self, message: str) -> None:
        self.emit("status", message)

    def _emit_failed(self, message: str) -> None:
        self.emit("failed", message)

    def _emit_log(self, line: str) -> None:
        self.emit("log", line)

    def _emit_exited(self, code: int, reason: str) -> bool:
        self.emit("exited", code, reason)
        return False
