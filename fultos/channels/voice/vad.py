"""Energy VAD for experimental automatic end-of-utterance detection."""

from __future__ import annotations

from array import array
from math import sqrt
from sys import byteorder


def rms(pcm: bytes) -> float:
    samples = array("h", pcm)
    if byteorder == "big":
        samples.byteswap()
    return sqrt(sum(sample * sample for sample in samples) / max(1, len(samples)))


class EnergyVAD:
    def __init__(self, threshold: float = 350, hangover: float = 1.2) -> None:
        self.threshold = threshold
        self.silence_limit = round(hangover * 16000)
        self.speech = False
        self.silent_samples = 0

    def feed(self, pcm: bytes) -> bool:
        if rms(pcm) >= self.threshold:
            self.speech = True
            self.silent_samples = 0
        elif self.speech:
            self.silent_samples += len(pcm) // 2
        return self.speech and self.silent_samples >= self.silence_limit
