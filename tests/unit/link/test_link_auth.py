from unittest.mock import Mock

import keyring

from fultos.link import auth
from fultos.security.secrets import redact


def test_shared_hmac_vector_and_crockford_aliases() -> None:
    key = auth.normalize_key("k7qm-92xd-4t8z")
    nonce = "00112233445566778899aabbccddeeff"
    expected = "0c93d62486a09e3b4e5b2ab998f75a0b78f304279675b9fc557efab7ccc2b3a4"
    assert auth.proof(key, nonce, "device-1") == expected
    assert auth.verify(key, nonce, "device-1", expected)
    assert not auth.verify(key, "a" * 32, "device-1", expected)
    assert auth.normalize_key("ol1a-bc dE-FgHj") == "011ABCDEFGHJ"
    assert len(set(auth.new_key() for _ in range(4))) == 4


def test_lockout_is_per_ip_and_expires() -> None:
    now = 0.0
    lock = auth.Lockout(lambda: now)
    for _ in range(4):
        lock.failure("a")
        assert not lock.blocked("a")
    now = 61.0
    lock.failure("a")
    for _ in range(4):
        lock.failure("a")
    assert lock.blocked("a") and not lock.blocked("b")
    now = 361.0
    assert not lock.blocked("a")


def test_persistent_key_uses_keyring(monkeypatch) -> None:
    sample = auth.new_key()
    get = Mock(return_value=sample)
    store = Mock()
    monkeypatch.setattr(keyring, "get_password", get)
    monkeypatch.setattr(keyring, "set_password", store)
    assert auth.load_key("persistent") == sample
    assert redact(auth.format_key(sample)) == "***"
    assert not store.called
    changed = auth.load_key("persistent", regenerate=True)
    assert sample != changed
    store.assert_called_once_with(auth.KEYRING_SERVICE, "pairing", changed)
