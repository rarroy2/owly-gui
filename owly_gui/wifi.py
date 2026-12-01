"""The small part of owly-cli/src/wifi.rs the GUI needs.

``owly radio up`` brings Wi-Fi back itself after exclusive mode, as the
user who holds the lease.  It can still fail when NetworkManager cannot
get the keyring secret, so the GUI records the active Wi-Fi connections
before taking the radio and retries them afterwards.  Calling this after
the CLI has already done its own restore is harmless.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass


@dataclass(frozen=True)
class WifiConnection:
    uuid: str
    device: str


def parse_active(text: str) -> list[WifiConnection]:
    """Parse ``nmcli -t -f UUID,TYPE,DEVICE connection show --active``."""

    connections: list[WifiConnection] = []
    for line in text.splitlines():
        parts = line.split(":")
        if len(parts) != 3:
            continue
        uuid, kind, device = parts
        if kind == "802-11-wireless" and device:
            connections.append(WifiConnection(uuid=uuid, device=device))
    return connections


def active() -> list[WifiConnection]:
    if shutil.which("nmcli") is None:
        return []
    try:
        result = subprocess.run(
            [
                "nmcli",
                "-t",
                "-f",
                "UUID,TYPE,DEVICE",
                "connection",
                "show",
                "--active",
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if result.returncode != 0:
        return []
    return parse_active(result.stdout)


def restore(before: list[WifiConnection]) -> list[WifiConnection]:
    """Bring up any connection in ``before`` that is not active now.

    Returns the connections that were actually restored.
    """

    if not before or shutil.which("nmcli") is None:
        return []

    now = active()
    restored: list[WifiConnection] = []
    for connection in before:
        if connection in now:
            continue
        try:
            result = subprocess.run(
                [
                    "nmcli",
                    "-w",
                    "10",
                    "connection",
                    "up",
                    "uuid",
                    connection.uuid,
                    "ifname",
                    connection.device,
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if result.returncode == 0:
            restored.append(connection)
    return restored
