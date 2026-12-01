"""Parsers for owly 0.4.x's human-readable output.

Owly-GUI deliberately uses the installed ``owly`` binary instead of the
Rust crates, so the formats below are the only coupling to its source.  Keep
them all in this module: if owly changes a line, only this file and its
tests need updating.

The formats implemented here come from crates/owly-cli/src/airdrop.rs:

* browse:   ``{:<14} {:?} ({})``
* receive:  ``{:?} ({:?}) wants to send:`` and ``  {:?} <type> <size> bytes``
* send:     ``\\r{sent} / {total} bytes`` and ``delivered``/``declined``

Names and URLs are printed with Rust's ``{:?}`` for strings, hence the small
Rust-debug-string unescaper.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional, Union


# ---------------------------------------------------------------------------
# Rust {:?} for str
# ---------------------------------------------------------------------------

_SIMPLE_ESCAPES = {
    '"': '"',
    "\\": "\\",
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "0": "\0",
    "'": "'",
    "a": "\a",
    "b": "\b",
    "f": "\f",
    "v": "\v",
}


def parse_debug_string(text: str, start: int = 0) -> tuple[str, int]:
    """Decode a Rust ``{:?}`` string starting at ``start``.

    Returns ``(decoded, index_after_closing_quote)``.  Raises ``ValueError``
    when there is no quoted string or it is unterminated.
    """

    if start >= len(text) or text[start] != '"':
        raise ValueError("expected a quoted string")

    out: list[str] = []
    i = start + 1
    while i < len(text):
        char = text[i]
        if char == '"':
            return "".join(out), i + 1
        if char != "\\":
            out.append(char)
            i += 1
            continue

        i += 1
        if i >= len(text):
            raise ValueError("unterminated escape")

        escape = text[i]
        if escape == "u":
            if i + 1 >= len(text) or text[i + 1] != "{":
                raise ValueError("bad unicode escape")
            end = text.find("}", i + 2)
            if end == -1:
                raise ValueError("unterminated unicode escape")
            out.append(chr(int(text[i + 2 : end], 16)))
            i = end + 1
        elif escape == "x":
            digits = text[i + 1 : i + 3]
            out.append(chr(int(digits, 16)))
            i += 3
        elif escape in _SIMPLE_ESCAPES:
            out.append(_SIMPLE_ESCAPES[escape])
            i += 1
        else:
            # Rust escapes a handful of characters; keeping the character
            # itself is the least surprising fallback for anything new.
            out.append(escape)
            i += 1

    raise ValueError("unterminated quoted string")


def quote_debug_string(value: str) -> str:
    """A small helper used by tests and debug output."""

    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'


# ---------------------------------------------------------------------------
# owly browse
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BrowseDevice:
    instance: str
    name: str
    address: str

    def key(self) -> str:
        """The stable identity: a phone keeps its name, not its service ID."""

        return self.name


def parse_browse_line(line: str) -> Optional[BrowseDevice]:
    """Parse one ``owly browse`` stdout line, or return None.

    Examples::

        36b1c0d1f2a3   "Raúl's iPhone" ([fe80::1c2d:3e4f:5a6b:7c8d%awdl0]:8770)
        7e:7d:62:01:64:d6 "iPhone de Raúl" ([fe80::7c7d:62ff:fe01:64d6%3]:8770)
    """

    line = line.rstrip("\n")
    if not line:
        return None

    # The instance is padded to 14 columns; it never contains whitespace.
    instance_end = 0
    while instance_end < len(line) and not line[instance_end].isspace():
        instance_end += 1
    if instance_end == 0:
        return None
    instance = line[:instance_end]

    rest = line[instance_end:].lstrip()
    if not rest.startswith('"'):
        return None

    try:
        name, after_name = parse_debug_string(rest, 0)
    except ValueError:
        return None

    tail = rest[after_name:].strip()
    if not (tail.startswith("(") and tail.endswith(")")):
        return None

    address = tail[1:-1].strip()
    if not address:
        return None
    return BrowseDevice(instance=instance, name=name, address=address)


# ---------------------------------------------------------------------------
# owly send
# ---------------------------------------------------------------------------


_PROGRESS_RE = re.compile(r"^(\d+)\s*/\s*(\d+)\s+bytes$")


@dataclass(frozen=True)
class SendProgress:
    sent: int
    total: int

    @property
    def fraction(self) -> float:
        if self.total <= 0:
            return 0.0
        return min(1.0, max(0.0, self.sent / self.total))


def parse_send_progress(line: str) -> Optional[SendProgress]:
    match = _PROGRESS_RE.match(line.strip())
    if not match:
        return None
    return SendProgress(int(match.group(1)), int(match.group(2)))


@dataclass(frozen=True)
class SendResult:
    outcome: str  # delivered | declined | failed
    message: str


def parse_send_result(line: str) -> Optional[SendResult]:
    text = line.strip()
    if text == "delivered":
        return SendResult("delivered", "Enviado")
    if text == "declined":
        return SendResult("declined", "El dispositivo lo rechazó")
    if text.startswith("failed: "):
        return SendResult("failed", text[len("failed: ") :])
    return None


def parse_send_stderr_line(line: str) -> tuple[str, object]:
    """Classify a send stderr line.

    Returns ``(kind, value)``, where kind is one of ``progress``,
    ``accepted``, ``status``, ``warning`` or ``log``.
    """

    text = line.strip()
    if not text:
        return ("log", "")

    progress = parse_send_progress(text)
    if progress is not None:
        return ("progress", progress)
    if text == "accepted":
        return ("accepted", "Aceptado, enviando…")
    if text.startswith("sending to "):
        return ("status", text)
    if text.startswith("looking for "):
        return ("status", "Buscando el dispositivo…")
    if text.startswith("waiting for the receiver"):
        return ("status", "Esperando al dispositivo…")
    if text.startswith("not advertising over Bluetooth: "):
        return ("warning", text.split(": ", 1)[1])
    if text.startswith("not trying the radio"):
        return ("warning", text)
    return ("log", text)


# ---------------------------------------------------------------------------
# owly receive
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OfferFile:
    name: str
    file_type: str = ""
    size: Optional[int] = None


@dataclass
class Offer:
    sender: str
    model: str = ""
    files: list[OfferFile] = field(default_factory=list)
    urls: list[str] = field(default_factory=list)


def parse_offer_header(line: str) -> Optional[tuple[str, str]]:
    """Parse ``"Sender" ("Model") wants to send:``."""

    text = line.strip()
    if not text.endswith("wants to send:") or not text.startswith('"'):
        return None

    try:
        sender, end = parse_debug_string(text, 0)
    except ValueError:
        return None

    rest = text[end:].lstrip()
    if not rest.startswith("("):
        return None

    # The model is the next quoted string; allow spaces around it.
    quote_start = rest.find('"', 1)
    if quote_start == -1:
        return None
    try:
        model, model_end = parse_debug_string(rest, quote_start)
    except ValueError:
        return None

    tail = rest[model_end:].lstrip()
    if not tail.startswith(")"):
        return None
    if "wants to send:" not in tail:
        return None
    return sender, model


def parse_offer_item(line: str) -> Optional[Union[OfferFile, str]]:
    """Parse one line below a receive offer.

    File lines look like ``  "name.jpg" public.jpeg 1234 bytes`` (the size
    may be absent).  URL lines look like ``  "https://example.com"``.
    The return value is an ``OfferFile`` or a URL string.
    """

    if not line.startswith('  "'):
        return None
    try:
        name, end = parse_debug_string(line, 2)
    except ValueError:
        return None

    rest = line[end:].strip()
    if not rest:
        # A bare quoted value is a URL.  A file with no type and no size is
        # indistinguishable; owly only prints bare values for URLs.
        return name

    size: Optional[int] = None
    size_match = re.search(r"(\d+)\s+bytes$", rest)
    if size_match:
        size = int(size_match.group(1))
        rest = rest[: size_match.start()].strip()

    return OfferFile(name=name, file_type=rest, size=size)


def parse_receiving_line(line: str) -> Optional[str]:
    """The name in ``receiving as "name" (id) on [addr]:port``."""

    text = line.strip()
    prefix = "receiving as "
    if not text.startswith(prefix + '"'):
        return None
    try:
        name, _ = parse_debug_string(text, len(prefix))
    except ValueError:
        return None
    return name


ACCEPT_PROMPT = "accept? [y/N]"


def has_accept_prompt(buffer: str) -> bool:
    return ACCEPT_PROMPT in buffer


@dataclass(frozen=True)
class ReceiveStdout:
    kind: str  # path | url
    value: str


def parse_receive_stdout(line: str) -> Optional[ReceiveStdout]:
    """Parse a receive stdout line: a received path or a quoted URL."""

    text = line.rstrip("\n")
    if not text:
        return None
    if text.startswith('"'):
        try:
            value, end = parse_debug_string(text, 0)
        except ValueError:
            return ReceiveStdout("path", text)
        if not text[end:].strip():
            return ReceiveStdout("url", value)
    return ReceiveStdout("path", text)
