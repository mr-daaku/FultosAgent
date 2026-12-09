import io
import wave

import pytest

from fultos.channels.voice.audio_in import Utterance, to_wav
from fultos.link.protocol import MAX_UTTERANCE, ProtocolError


def test_energy_endpoint_after_twelve_silent_chunks() -> None:
    utterance = Utterance("one", "auto", "hi")
    silence = bytes(3200)
    assert not utterance.append(silence)
    assert not utterance.accepted()
    speech = b"\x00\x20" * 1600
    assert not utterance.append(speech)
    for _ in range(11):
        assert not utterance.append(silence)
    assert utterance.append(silence)
    assert utterance.accepted()


def test_limit_and_wav_format() -> None:
    audio = Utterance("one", "hold", "auto")
    audio.append(bytes(MAX_UTTERANCE))
    with pytest.raises(ProtocolError, match="60 seconds"):
        audio.append(b"\x00\x00")
    with wave.open(io.BytesIO(to_wav(b"\x01\x00")), "rb") as data:
        assert (data.getframerate(), data.getnchannels(), data.getsampwidth()) == (16000, 1, 2)
        assert data.readframes(1) == b"\x01\x00"


def test_odd_splits_reassemble_exact_pcm_and_empty_last_is_a_noop() -> None:
    audio = Utterance("one", "auto", "auto")
    pcm = b"\x01\x20" * 5
    for start, end in ((0, 1), (1, 4), (4, 9), (9, 10)):
        assert not audio.append(pcm[start:end])
    assert not audio.append(b"", last=True)
    audio.finish()
    assert audio.pcm == pcm
    assert audio.accepted()
    assert (audio.chunks, audio.first_sizes, audio.received_bytes) == (5, [1, 3, 5], 10)
    assert audio.last_flag and audio.last_size == 0


def test_unmatched_end_byte_is_dropped() -> None:
    audio = Utterance("one", "hold", "auto")
    audio.append(b"\x01\x00\x7f", last=True)
    audio.finish()
    assert audio.pcm == b"\x01\x00"
    assert audio.last_flag and audio.last_size == 3
