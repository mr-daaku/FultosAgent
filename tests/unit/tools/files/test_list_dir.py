"""T1.4 — files.list_dir: entries, truncation, clean path errors (SAFE)."""

from __future__ import annotations

from pathlib import Path

from fultos.tools.base import ToolContext
from fultos.tools.files import list_dir


def test_tool_contract() -> None:
    assert list_dir.TOOL.name == "files.list_dir"
    assert int(list_dir.TOOL.risk) == 0  # SAFE (11 §3)


async def test_list_dir_entries_shape(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("x", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    result = await list_dir.TOOL.run(
        list_dir.ListDirParams(path=str(tmp_path)), ToolContext(task_id="t-1")
    )
    assert result.ok, result.error
    names = {e["name"] for e in result.data["entries"]}
    assert names == {"a.txt", "sub"}
    by_name = {e["name"]: e for e in result.data["entries"]}
    assert by_name["sub"]["is_dir"] is True and by_name["sub"]["size"] is None
    assert by_name["a.txt"]["size"] == 1
    assert result.data["count"] == 2 and result.data["truncated"] is False
    assert result.data["path"] == str(tmp_path)


async def test_list_dir_truncates_but_counts_all(tmp_path: Path) -> None:
    for i in range(10):
        (tmp_path / f"f{i:02}.txt").write_text("x", encoding="utf-8")
    result = await list_dir.TOOL.run(
        list_dir.ListDirParams(path=str(tmp_path), limit=4), ToolContext(task_id="t-1")
    )
    assert result.ok
    assert result.data["count"] == 4 and result.data["total"] == 10
    assert result.data["truncated"] is True


async def test_list_dir_clean_errors(tmp_path: Path) -> None:
    missing = await list_dir.TOOL.run(
        list_dir.ListDirParams(path=str(tmp_path / "nope")), ToolContext(task_id="t-1")
    )
    assert not missing.ok and "no such directory" in (missing.error or "")
    file = tmp_path / "file.txt"
    file.write_text("x", encoding="utf-8")
    as_dir = await list_dir.TOOL.run(
        list_dir.ListDirParams(path=str(file)), ToolContext(task_id="t-1")
    )
    assert not as_dir.ok and "not a directory" in (as_dir.error or "")
