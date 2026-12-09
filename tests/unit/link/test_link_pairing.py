from urllib.parse import parse_qs, urlsplit

import pytest

from fultos.link.pairing import pairing_endpoint, pairing_uri

KEY = "K7QM-92XD-4T8Z"  # Public contract example.


def test_pairing_uri_matches_protocol_example() -> None:
    uri = pairing_uri("192.168.1.20", 8766, "k7qm-92xd-4t8z", "My PC",
                      alt=("10.23.38.230", "192.168.1.20", "10.23.38.230", "172.16.1.50"))
    assert uri == ("fultos://pair?v=1&host=192.168.1.20&port=8766"
                   "&key=K7QM-92XD-4T8Z&name=My%20PC&alt=10.23.38.230,172.16.1.50")


def test_pairing_uri_encodes_pc_name_and_omits_empty_alt(monkeypatch) -> None:
    name = "काम PC / & + Québec"
    monkeypatch.setattr("fultos.link.pairing.gethostname", lambda: name)
    uri = pairing_uri("10.0.0.1", 65535, KEY)
    assert "+" not in uri
    assert parse_qs(urlsplit(uri).query) == {
        "v": ["1"], "host": ["10.0.0.1"], "port": ["65535"], "key": [KEY], "name": [name],
    }


@pytest.mark.parametrize("port", [-1, 0, 65536, True, "8766"])
def test_out_of_range_and_non_integer_ports_are_rejected(port: int) -> None:
    with pytest.raises(ValueError, match="Port"):
        pairing_uri("192.168.1.20", port, KEY)


@pytest.mark.parametrize("key", ["short", "UUUU-UUUU-UUUU", ""])
def test_invalid_key_is_rejected(key: str) -> None:
    with pytest.raises(ValueError, match="12-character"):
        pairing_uri("192.168.1.20", 8766, key)


@pytest.mark.parametrize("host", ["127.0.0.1", "0.0.0.0", "2001:db8::1", "192.168.257.1"])
def test_invalid_lan_hosts_are_rejected(host: str) -> None:
    with pytest.raises(ValueError, match="LAN IPv4"):
        pairing_uri(host, 8766, KEY)
    assert pairing_endpoint(f"{host}:8766") is None
