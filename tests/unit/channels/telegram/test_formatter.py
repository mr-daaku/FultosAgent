"""T1.6 — telegram/formatter.py: MarkdownV2 escaping, 4096 chunking, redaction (05 §5)."""

from __future__ import annotations

from fultos.channels.telegram import formatter


def test_escape_covers_all_markdownv2_specials() -> None:
    specials = "_*[]()~`>#+-=|{}.!\\"
    escaped = formatter.escape(specials)
    for char in specials:
        assert f"\\{char}" in escaped, f"missing escape for {char!r}"
    assert formatter.escape("plain text 123") == "plain text 123"


def test_chunk_respects_limit_and_keeps_content() -> None:
    text = " ".join(f"word{i}" for i in range(500))  # ~2800 chars
    pieces = formatter.chunk(text, limit=400)
    assert len(pieces) > 1
    assert all(len(piece) <= 400 for piece in pieces)
    # only boundary spaces may be dropped — no words lost:
    assert "".join(pieces).replace(" ", "") == text.replace(" ", "")


def test_chunk_hard_cuts_without_word_boundary() -> None:
    pieces = formatter.chunk("x" * 10, limit=4)
    assert pieces == ["xxxx", "xxxx", "xx"]


def test_chunk_never_splits_an_escape_pair() -> None:
    # "aaaaa\ bbbb" with limit 7: the boundary would fall after a lone backslash
    pieces = formatter.chunk("aaaaa\\ bbbb", limit=7)
    assert all(not piece.endswith("\\") for piece in pieces)
    assert "".join(pieces).replace(" ", "") == "aaaaa\\bbbb".replace(" ", "")


def test_chunk_empty_text() -> None:
    assert formatter.chunk("") == []


def test_outgoing_redacts_then_escapes() -> None:
    pieces = formatter.outgoing("le key=sk-abcdefgh done!")
    assert len(pieces) == 1
    text = pieces[0]
    assert "abcdefgh" not in text  # secret shape redacted (11 §7)
    assert "\\!" in text  # MarkdownV2 escaped after redaction
    assert "\\=" in text


def test_outgoing_chunks_long_text() -> None:
    pieces = formatter.outgoing("hello world " * 600)  # > 4096 chars
    assert len(pieces) >= 2
    assert all(len(piece) <= formatter.LIMIT for piece in pieces)
