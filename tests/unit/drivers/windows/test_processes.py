"""T1.3 — drivers/windows/processes: list/find/kill via psutil (03 §6)."""

from __future__ import annotations

import os

import psutil
import pytest

from fultos.drivers.windows import processes


def test_list_processes_includes_current_process() -> None:
    found = processes.list_processes()
    assert any(p.pid == os.getpid() for p in found)
    # sorted by memory, biggest first:
    assert all(
        a.memory_mb >= b.memory_mb for a, b in zip(found, found[1:], strict=False)
    )
    for p in found[:5]:
        assert p.name and p.status


def test_find_process_by_pid_and_name(monkeypatch: pytest.MonkeyPatch) -> None:
    me = processes.find_process(pid=os.getpid())
    assert len(me) == 1 and me[0].pid == os.getpid()
    # no filter → exactly the full table. Two live psutil snapshots race with
    # process churn, so pin list_processes() to one snapshot for this check:
    table = [processes.ProcessInfo(7, "x.exe", 0.0, 1.0, "running")]
    with monkeypatch.context() as patch:
        patch.setattr(processes, "list_processes", lambda: table)
        assert processes.find_process() == table
    by_name = processes.find_process(name="python")
    assert any(p.pid == os.getpid() for p in by_name)  # tests run under python.exe
    assert processes.find_process(pid=2**22 - 1) == []  # no such pid
    assert processes.find_process(name="zzz-no-such-proc") == []


def test_process_alive() -> None:
    assert processes.process_alive(os.getpid()) is True
    assert processes.process_alive(2**22 - 1) is False


def test_kill_nonexistent_raises_no_such_process() -> None:
    with pytest.raises(psutil.NoSuchProcess):
        processes.kill_process(pid=2**22 - 1)


def test_is_elevated_returns_bool() -> None:
    assert isinstance(processes.is_elevated(), bool)


def test_process_info_as_dict_shape() -> None:
    info = processes.find_process(pid=os.getpid())[0].as_dict()
    assert set(info) == {"pid", "name", "cpu_percent", "memory_mb", "status"}
    assert info["pid"] == os.getpid()
