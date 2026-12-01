"""Small pipe readers used by the subprocess wrappers.

Everything here runs in worker threads; callbacks must hand work back to the
GTK main loop (``GLib.idle_add``) before touching widgets.
"""

from __future__ import annotations

import threading
from typing import Callable, Optional


class LineReader:
    """Read newline-separated text from a binary pipe.

    ``split_cr`` also treats a bare carriage return as a line ending, which
    is how ``owly send`` writes its progress updates.
    """

    def __init__(
        self,
        stream,
        on_line: Callable[[str], None],
        *,
        split_cr: bool = False,
        name: str = "",
    ) -> None:
        self.stream = stream
        self.on_line = on_line
        self.split_cr = split_cr
        self.name = name
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, daemon=True, name=self.name)
        self._thread.start()

    def join(self, timeout: Optional[float] = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    def _loop(self) -> None:
        buffer = b""
        try:
            while True:
                chunk = self.stream.read(4096)
                if not chunk:
                    break
                buffer += chunk

                while True:
                    positions: list[tuple[int, int]] = []
                    newline = buffer.find(b"\n")
                    if newline >= 0:
                        positions.append((newline, 1))
                    if self.split_cr:
                        carriage = buffer.find(b"\r")
                        if carriage >= 0:
                            skip = 2 if buffer[carriage : carriage + 2] == b"\r\n" else 1
                            positions.append((carriage, skip))
                    if not positions:
                        break

                    index, skip = min(positions)
                    raw = buffer[:index]
                    buffer = buffer[index + skip :]
                    line = raw.decode("utf-8", "replace")
                    if line:
                        self.on_line(line)
        finally:
            if buffer:
                line = buffer.decode("utf-8", "replace")
                if line:
                    self.on_line(line)


class PromptReader:
    """Line reader that also notices a marker written without a newline.

    ``owly receive`` prints ``accept? [y/N] `` with ``eprint!`` and then
    blocks on stdin.  A normal line reader would never see it, so this class
    checks the remaining buffer for ``prompt`` after each chunk.
    """

    def __init__(
        self,
        stream,
        on_line: Callable[[str], None],
        on_prompt: Callable[[], None],
        prompt: str,
        *,
        name: str = "",
    ) -> None:
        self.stream = stream
        self.on_line = on_line
        self.on_prompt = on_prompt
        self.prompt = prompt.encode()
        self.name = name
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, daemon=True, name=self.name)
        self._thread.start()

    def join(self, timeout: Optional[float] = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    def _loop(self) -> None:
        buffer = b""
        try:
            while True:
                chunk = self.stream.read(4096)
                if not chunk:
                    break
                buffer += chunk

                while b"\n" in buffer:
                    raw, buffer = buffer.split(b"\n", 1)
                    line = raw.decode("utf-8", "replace").rstrip("\r")
                    if line:
                        self.on_line(line)

                if self.prompt in buffer:
                    _before, _marker, buffer = buffer.partition(self.prompt)
                    self.on_prompt()
        finally:
            if buffer:
                line = buffer.decode("utf-8", "replace").rstrip("\r")
                if line:
                    self.on_line(line)
