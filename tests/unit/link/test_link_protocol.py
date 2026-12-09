import pytest

from fultos.link import protocol as p


def test_media_matches_shared_little_endian_header() -> None:
    screen = p.pack_screen(15, 1280, 720, b"jpeg")
    assert screen == b"\x01\x01\x0f\x00\x00\x00\x00\x05\xd0\x02jpeg"
    assert p.read_screen(screen) == p.ScreenFrame(15, 1280, 720, b"jpeg")
    audio = p.pack_audio(3, b"\x00\x80", last=True)
    assert audio == b"\x02\x02\x03\x00\x00\x00\x00\x80"
    assert p.read_audio(audio) == p.AudioChunk(3, b"\x00\x80", True)


@pytest.mark.parametrize("pcm", [b"", b"\xff", b"\xff" * 3199])
@pytest.mark.parametrize("last", [False, True])
def test_pcm_chunks_need_not_end_on_sample_boundaries(pcm: bytes, last: bool) -> None:
    assert p.read_audio(p.pack_audio(1, pcm, last=last)) == p.AudioChunk(1, pcm, last)


@pytest.mark.parametrize("frame", [b"", b"\x01" * 8, p.HEADER.pack(2, 4, 1)])
def test_reject_bad_media(frame: bytes) -> None:
    with pytest.raises(p.ProtocolError) as exc:
        p.read_audio(frame)
    assert exc.value.code == "BAD_MEDIA"


def test_limits_count_bytes() -> None:
    with pytest.raises(p.ProtocolError) as exc:
        p.read_json(p.encode_json({"t": "text", "text": "é" * 33000}))
    assert exc.value.close == 1009
    with pytest.raises(p.ProtocolError) as exc:
        p.read_audio(p.HEADER.pack(2, 0, 0) + bytes(65538))
    assert exc.value.code == "TOO_LARGE"
