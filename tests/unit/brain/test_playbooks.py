from pathlib import Path

import pytest

from fultos.brain import playbooks


def test_seed_playbooks_and_ranked_hinglish_retrieval() -> None:
    assert len(playbooks.load()) == 10
    books = playbooks.retrieve('Notepad kholo, hello likho, Documents mein test.txt save karo.')
    assert {book.name for book in books} == {"notepad-write-save", "save-as-dialog"}
    assert "notepad-write-save (" in playbooks.render(books)
    assert len(playbooks.render(books).encode()) <= 1500
    assert playbooks.retrieve("What is recursion?", ("notepad.exe",)) == ()


def test_process_breaks_ties_and_hints_are_labeled(monkeypatch: pytest.MonkeyPatch) -> None:
    plain = playbooks.Playbook("other", ("open",), (), True, "Look at the UI")
    active = playbooks.Playbook("present", ("open",), ("calc.exe",), False, "x" * 3000)
    monkeypatch.setattr(playbooks, "load", lambda: (plain, active))
    ranked = playbooks.retrieve("open", ("CALC.EXE",))
    assert ranked == (active, plain)
    rendered = playbooks.render(ranked)
    assert "present (UNVERIFIED hint)" in rendered and "other (verified)" in rendered
    assert len(rendered.encode()) <= 1500


def test_invalid_metadata_is_skipped(tmp_path: Path) -> None:
    invalid = "---\nname: bad\napps: calc.exe\ntriggers: [open]\n---\n# Steps\n"
    (tmp_path / "bad.md").write_text(invalid, encoding="utf-8")
    assert playbooks.load(tmp_path) == ()
