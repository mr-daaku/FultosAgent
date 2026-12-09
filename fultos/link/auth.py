"""Pairing key storage, challenge proof and per-address failure windows."""

from __future__ import annotations

import hmac
import re
import secrets
from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass, field
from time import monotonic

from fultos.security.secrets import remember_secret

ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
KEYRING_SERVICE = "FultosAgent Link"
_ALIASES = str.maketrans({"O": "0", "I": "1", "L": "1", "-": None})
_MAC = re.compile(r"[0-9a-f]{64}")


def normalize_key(value: str) -> str:
    key = "".join(value.split()).upper().translate(_ALIASES)
    if len(key) != 12 or any(char not in ALPHABET for char in key):
        raise ValueError("Use a 12-character pairing key.")
    return key


def format_key(key: str) -> str:
    return "-".join(key[i:i + 4] for i in range(0, 12, 4))


def new_key() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(12))


def proof(key: str, nonce: str, device_id: str) -> str:
    return hmac.new(key.encode(), f"{nonce}:{device_id}".encode(), "sha256").hexdigest()


def verify(key: str, nonce: str, device_id: str, value: object) -> bool:
    return (isinstance(value, str) and bool(_MAC.fullmatch(value))
            and hmac.compare_digest(proof(key, nonce, device_id), value))


def load_key(mode: str, *, regenerate: bool = False) -> str:
    if mode == "persistent":
        import keyring

        key = None if regenerate else keyring.get_password(KEYRING_SERVICE, "pairing")
        if key:
            key = normalize_key(key)
        else:
            key = new_key()
            keyring.set_password(KEYRING_SERVICE, "pairing", key)
    else:
        key = new_key()
    remember_secret(key)
    remember_secret(format_key(key))
    return key


@dataclass
class _Attempts:
    times: deque[float] = field(default_factory=deque)
    blocked_until: float = 0.0


class Lockout:
    def __init__(self, clock: Callable[[], float] = monotonic) -> None:
        self.clock = clock
        self.peers: OrderedDict[str, _Attempts] = OrderedDict()

    def blocked(self, peer: str) -> bool:
        attempts = self.peers.get(peer)
        return bool(attempts and attempts.blocked_until > self.clock())

    def failure(self, peer: str) -> None:
        now = self.clock()
        attempts = self.peers.setdefault(peer, _Attempts())
        self.peers.move_to_end(peer)
        while attempts.times and attempts.times[0] <= now - 60:
            attempts.times.popleft()
        attempts.times.append(now)
        if len(attempts.times) >= 5:
            attempts.blocked_until = now + 300
            attempts.times.clear()
        if len(self.peers) > 2048:
            self.peers.popitem(last=False)
