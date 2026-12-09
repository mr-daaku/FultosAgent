from ipaddress import IPv4Network

from fultos.link import netinfo


def test_on_link_adapter_accepts_only_its_subnet() -> None:
    adapter = netinfo.Adapter("Wi-Fi", "192.168.7.2", IPv4Network("192.168.7.0/24"))
    assert adapter.allows("192.168.7.1")
    assert not adapter.allows("192.168.8.1")
    assert not adapter.allows("not-an-ip")
