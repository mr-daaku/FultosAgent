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
