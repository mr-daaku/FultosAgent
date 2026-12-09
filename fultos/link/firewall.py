"""Launch the local-subnet Windows firewall rule through the owner's UAC prompt."""

from __future__ import annotations

import ctypes
import os
from pathlib import Path


def rule_args(port: int) -> str:
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Invalid Link port.")
    return (f'advfirewall firewall add rule name="FultosAgent Link {port}" '
            f"dir=in action=allow protocol=TCP localport={port} remoteip=localsubnet profile=any")


def request_allow(port: int) -> bool:
    params = rule_args(port)
    netsh = Path(os.environ["SystemRoot"]) / "System32" / "netsh.exe"
    run = ctypes.windll.shell32.ShellExecuteW
    run.restype = ctypes.c_void_p
    return int(run(None, "runas", str(netsh), params, None, 0) or 0) > 32
