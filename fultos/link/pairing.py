"""Build the local Link v1 pairing URI without storing it."""

from __future__ import annotations

from collections.abc import Iterable
from ipaddress import IPv4Address
from socket import gethostname
from urllib.parse import quote, urlencode

from fultos.link.auth import format_key, normalize_key
from fultos.link.protocol import VERSION


def pairing_uri(
    host: str, port: int, key: str, name: str | None = None, *, alt: Iterable[str] = (),
) -> str:
    host, port = _lan_ipv4(host), _port(port)
    if not isinstance(key, str):
        raise ValueError("Use a 12-character pairing key.")
    key = format_key(normalize_key(key))
    name = gethostname() if name is None else name
    if not isinstance(name, str) or not name.strip():
        raise ValueError("A PC name is required.")
    query = urlencode({"v": VERSION, "host": host, "port": port, "key": key, "name": name},
                      quote_via=quote)
    alternatives = dict.fromkeys(_lan_ipv4(address) for address in alt)
    alternatives.pop(host, None)
    if alternatives:
        query += "&alt=" + ",".join(alternatives)
    return "fultos://pair?" + query


def pairing_endpoint(address: str) -> tuple[str, int] | None:
    host, _, port = address.partition(":")
    try:
        return _lan_ipv4(host), _port(int(port))
    except ValueError:
        return None


def _lan_ipv4(address: str) -> str:
    try:
        ip = IPv4Address(address)
    except ValueError:
        raise ValueError("Use a LAN IPv4 address.") from None
    if ip.is_unspecified or ip.is_loopback or ip.is_multicast or ip.is_reserved:
        raise ValueError("Use a LAN IPv4 address.")
    return str(ip)


def _port(port: int) -> int:
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Port must be between 1 and 65535.")
    return port
