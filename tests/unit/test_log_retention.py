from pathlib import Path

from fultos.core.logger import prune_empty_logs


def test_cleanup_removes_only_empty_log_files(tmp_path: Path) -> None:
    empty = tmp_path / "process.log"
    important = tmp_path / "security.log"
    other = tmp_path / "agent.pid"
    nested = tmp_path / "other"
    nested.mkdir()
    empty.touch()
    other.touch()
    important.write_text("audit event\n", encoding="utf-8")
    (nested / "keep.log").touch()

    assert prune_empty_logs(tmp_path) == 1
    assert not empty.exists()
    assert important.read_text(encoding="utf-8") == "audit event\n"
    assert other.exists() and (nested / "keep.log").exists()
