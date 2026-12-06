"""T1.4 — files.read_file: truncation, binary guard, clean errors (SAFE)."""

from __future__ import annotations

from pathlib import Path

from fultos.tools.base import ToolContext
from fultos.tools.files import read_file


def test_tool_contract() -> None:
    assert read_file.TOOL.name == "files.read_file"
    assert int(read_file.TOOL.risk) == 0  # SAFE (11 §3)


async def test_read_text_file(tmp_path: Path) -> None:
    target = tmp_path / "notes.md"
    target.write_bytes(b"# title\nline two\n")  # bytes: no CRLF translation on write
    result = await read_file.TOOL.run(
        read_file.ReadFileParams(path=str(target)), ToolContext(task_id="t-1")
    )
    assert result.ok, result.error
    assert result.data["text"] == "# title\nline two\n"
    assert result.data["truncated"] is False
    assert result.data["lines"] == 3
    assert result.data["path"] == str(target)


async def test_read_truncates_large_file(tmp_path: Path) -> None:
    target = tmp_path / "big.txt"
    target.write_text("A" * 5000, encoding="utf-8")
    result = await read_file.TOOL.run(
        read_file.ReadFileParams(path=str(target), max_bytes=100), ToolContext(task_id="t-1")
    )
    assert result.ok
    assert len(result.data["text"]) == 100
    assert result.data["truncated"] is True
    assert result.data["total_bytes"] == 5000


async def test_read_binary_is_clean_error(tmp_path: Path) -> None:
    target = tmp_path / "img.png"
    target.write_bytes(b"\x89PNG\x00\x00binary\x00data")
    result = await read_file.TOOL.run(
        read_file.ReadFileParams(path=str(target)), ToolContext(task_id="t-1")
    )
    assert not result.ok and "binary" in (result.error or "")


async def test_read_utf8_replacement_for_bad_bytes(tmp_path: Path) -> None:
    target = tmp_path / "weird.txt"
    target.write_bytes(b"caf\xe9 latin1")  # not valid utf-8
    result = await read_file.TOOL.run(
        read_file.ReadFileParams(path=str(target)), ToolContext(task_id="t-1")
    )
    assert result.ok and "caf" in result.data["text"]


async def test_read_clean_errors(tmp_path: Path) -> None:
    missing = await read_file.TOOL.run(
        read_file.ReadFileParams(path=str(tmp_path / "nope.txt")), ToolContext(task_id="t-1")
    )
    assert not missing.ok and "no such file" in (missing.error or "")
    folder = await read_file.TOOL.run(
        read_file.ReadFileParams(path=str(tmp_path)), ToolContext(task_id="t-1")
    )
    assert not folder.ok and "directory" in (folder.error or "")
