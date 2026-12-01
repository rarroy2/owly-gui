"""Parent-death handling for our child processes.

Owly-GUI owns every process it starts.  If the GUI is killed (a crash, a
logout, ``kill -9``) the children must not keep the radio up or hold the
AirDrop ports.  ``PR_SET_PDEATHSIG`` asks the kernel to send SIGTERM when
the parent dies; ``owly radio up`` handles SIGTERM and releases the radio.
"""

from __future__ import annotations

import ctypes
import os
import signal

_PR_SET_PDEATHSIG = 1

try:
    _LIBC = ctypes.CDLL("libc.so.6", use_errno=True)
except OSError:  # pragma: no cover - Linux is the target
    _LIBC = None


def pdeathsig() -> None:
    """Run in the child between fork and exec (``preexec_fn``)."""

    if _LIBC is not None:
        _LIBC.prctl(_PR_SET_PDEATHSIG, signal.SIGTERM)

    # If the parent died between fork() and prctl(), no death signal will
    # arrive for it.  Don't let that child linger.
    if os.getppid() == 1:
        os._exit(1)
