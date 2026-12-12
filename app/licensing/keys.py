"""keys.py -- the BrailleBuddy licence key format.

Licence keys are signed offline with Ed25519 by the separate BrailleBuddy key
generator, which lives outside the program folder.  The program carries only
the *public* key below, so it can check a key but can never create one.

A key looks like ``BBDY-XXXXX-XXXXX-...`` and contains the licensee's name, the
licence type, the issue date, an optional expiry date and a serial number,
followed by the signature.  Nothing is sent over the network.

This file has no dependency on the rest of the application.  The key generator
keeps an identical copy of it (and of ``ed25519.py``), so the key format has a
single definition.  If you change either file, copy it to the key generator.
"""

from __future__ import annotations

import base64
import datetime as _dt
import re
import struct

try:  # inside the application package
    from . import ed25519
except ImportError:  # the key generator imports this file directly
    import ed25519  # type: ignore[no-redef]

PUBLIC_KEY_HEX = "80b4f57b38ce443f45e26549d4933574c78a49b06465231a563487cdc623c3b5"
KEY_PREFIX = "BBDY"
SIGN_DOMAIN = b"BRAILLEBUDDY-LICENSE-v1\x00"
FORMAT_VERSION = 1
PRODUCT_BRAILLEBUDDY = 1

TYPE_LIFETIME = 1
TYPE_EXPIRING = 2
TYPE_NAMES = {TYPE_LIFETIME: "lifetime", TYPE_EXPIRING: "expiring"}

EPOCH = _dt.date(2024, 1, 1)
MAX_NAME_BYTES = 80

_HEADER = ">BBBHHIB"
_B32 = re.compile(r"[^A-Z2-7]")


class LicenseError(ValueError):
    """A key that cannot be used; ``code`` names the reason for the UI.

    Codes: ``format`` (not a key), ``signature`` (altered or not ours),
    ``version`` (made for another product or a newer format), ``expired``.
    """

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _day_number(day: _dt.date) -> int:
    return max(0, (day - EPOCH).days)


def _day_from_number(number: int) -> _dt.date:
    return EPOCH + _dt.timedelta(days=int(number))


def _encode(raw: bytes) -> str:
    text = base64.b32encode(raw).decode("ascii").rstrip("=")
    groups = [text[i:i + 5] for i in range(0, len(text), 5)]
    return KEY_PREFIX + "-" + "-".join(groups)


_KEY_TOKEN = re.compile(r"[A-Z0-9-]+")
_EDGE_PUNCTUATION = ".,;:!?()[]{}<>\"'«»،؛"


def extract_key(text: str) -> str:
    """The licence key inside *text*, so a whole pasted email still works.

    A bare key (even lower case or split over lines) is returned unchanged.
    Otherwise the key starts at its prefix and ends before the first word
    that cannot belong to a key, such as "Thank" or Arabic text.
    """
    text = str(text or "").strip()
    if re.fullmatch(r"[A-Za-z0-9\s-]*", text) and text.upper().startswith(KEY_PREFIX):
        return text
    found = re.search(re.escape(KEY_PREFIX), text, re.IGNORECASE)
    if not found:
        return text
    tokens = []
    for token in text[found.start():].split():
        clean = token.strip(_EDGE_PUNCTUATION)
        if not _KEY_TOKEN.fullmatch(clean.upper() if not tokens else clean):
            break
        tokens.append(clean)
        if token != token.rstrip(_EDGE_PUNCTUATION):
            break  # a full stop or comma ends the key
    return " ".join(tokens)


def _decode(key: str) -> bytes:
    text = extract_key(key).upper().strip()
    # Tolerate keys pasted from an email: spaces, line breaks, dashes, and the
    # look-alike digits 0 and 1 that are not part of the alphabet.
    text = re.sub(r"\s+", "", text)
    if text.startswith(KEY_PREFIX):
        text = text[len(KEY_PREFIX):]
    text = text.replace("0", "O").replace("1", "I")
    text = _B32.sub("", text)
    if len(text) < 100:
        raise LicenseError("format")
    text += "=" * (-len(text) % 8)
    try:
        return base64.b32decode(text)
    except Exception as exc:  # noqa: BLE001 - any decoding problem is a format error
        raise LicenseError("format") from exc


def normalise(key: str) -> str:
    """The canonical spelling of *key* (raises :class:`LicenseError`)."""
    return _encode(_decode(key))


def make_key(private_key: bytes, name: str, license_type: int = TYPE_LIFETIME,
             expires: _dt.date | None = None, serial: int = 0,
             issued: _dt.date | None = None) -> str:
    """Build a signed key.  Used by the key generator and by the tests only."""
    name_bytes = str(name or "").strip().encode("utf-8")[:MAX_NAME_BYTES]
    # Never cut a multi-byte character (an Arabic letter, say) in half.
    name_bytes = name_bytes.decode("utf-8", "ignore").encode("utf-8")
    if not name_bytes:
        raise ValueError("a licence needs the licensee's name")
    if license_type == TYPE_EXPIRING and expires is None:
        raise ValueError("an expiring licence needs an expiry date")
    if expires is not None and _day_number(expires) <= 0:
        # Day 0 means "never expires" in the key, so it cannot be an expiry.
        raise ValueError("the expiry date must be after %s" % EPOCH.isoformat())
    issued_day = _day_number(issued or _dt.date.today())
    expires_day = _day_number(expires) if expires else 0
    payload = struct.pack(
        _HEADER, FORMAT_VERSION, PRODUCT_BRAILLEBUDDY, license_type,
        issued_day, expires_day, int(serial) & 0xFFFFFFFF, len(name_bytes),
    ) + name_bytes
    signature = ed25519.sign(private_key, SIGN_DOMAIN + payload)
    return _encode(payload + signature)


def parse_key(key: str, today: _dt.date | None = None,
              public_key_hex: str = PUBLIC_KEY_HEX) -> dict:
    """Check a key and return its contents, or raise :class:`LicenseError`."""
    raw = _decode(key)
    header = struct.calcsize(_HEADER)
    if len(raw) < header + 64:
        raise LicenseError("format")
    payload, signature = raw[:-64], raw[-64:]
    if not ed25519.verify(bytes.fromhex(public_key_hex), SIGN_DOMAIN + payload, signature):
        raise LicenseError("signature")
    version, product, license_type, issued, expires, serial, name_len = struct.unpack(
        _HEADER, payload[:header]
    )
    if version != FORMAT_VERSION or product != PRODUCT_BRAILLEBUDDY:
        raise LicenseError("version")
    info = {
        "name": payload[header:header + name_len].decode("utf-8", "replace"),
        "type": TYPE_NAMES.get(license_type, "unknown"),
        "issued": _day_from_number(issued),
        "expires": _day_from_number(expires) if expires else None,
        "serial": serial,
    }
    if info["expires"] is not None and info["expires"] < (today or _dt.date.today()):
        raise LicenseError("expired")
    return info
