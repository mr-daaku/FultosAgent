"""Identify on-link IPv4 adapters for the Link listener."""

from __future__ import annotations

import re
import socket
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Interface, IPv4Network

import psutil
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

_VIRTUAL = re.compile(r"virtual|vethernet|tunnel|vpn|vmware|tailscale|wireguard|hyper-v", re.I)


@dataclass(frozen=True)
class Adapter:
    name: str
    address: str
    network: IPv4Network

    def allows(self, peer: str) -> bool:
        try:
            ip = IPv4Address(peer)
        except ValueError:
            return False
        return ip in self.network


LOOPBACK = Adapter("Loopback", "127.0.0.1", IPv4Network("127.0.0.0/8"))


def adapters() -> list[Adapter]:
    result: list[Adapter] = []
    stats = psutil.net_if_stats()
    for name, addresses in psutil.net_if_addrs().items():
        if name in stats and not stats[name].isup:
            continue
        for address in addresses:
            if address.family != socket.AF_INET:
                continue
            try:
                interface = IPv4Interface(f"{address.address}/{address.netmask or '32'}")
            except ValueError:
                continue
            ip = interface.ip
            if (ip.is_private and not ip.is_loopback and not ip.is_unspecified
                    and not ip.is_multicast):
                result.append(Adapter(name, str(ip), interface.network))
    return sorted(result, key=lambda item: bool(_VIRTUAL.search(item.name)))


def select(address: str = "") -> Adapter:
    if address == LOOPBACK.address:
        return LOOPBACK
    choices = adapters()
    if not address:
        return choices[0] if choices else LOOPBACK
    for adapter in choices:
        if adapter.address == address:
            return adapter
    raise ValueError("The selected LAN address is unavailable.")


async def check_listener(address: str, port: int) -> bool:
    try:
        async with connect(f"ws://{address}:{port}/link", proxy=None, open_timeout=2,
                           close_timeout=1):
            return True
    except (OSError, TimeoutError, WebSocketException):
        return False
