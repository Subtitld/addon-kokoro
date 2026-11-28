"""Write PCM WAV with the standard library.

Copyright 2026 Subtitld contributors
SPDX-License-Identifier: Apache-2.0
"""

from __future__ import annotations

import sys
import wave
from array import array
from pathlib import Path


def write_wav(path, samples: array, rate: int, channels: int = 1) -> float:
    """16-bit mono PCM, which the host's dubbing pipeline expects, written beside
    `path` and renamed into place. Several channels are mixed down. Returns seconds."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if channels > 1:
        samples = array('f', (sum(samples[i:i + channels]) / channels
                              for i in range(0, len(samples) - channels + 1, channels)))
    pcm = array('h', (int(round(max(-1.0, min(1.0, x)) * 32767.0)) for x in samples))
    if sys.byteorder != 'little':
        pcm.byteswap()
    part = path.with_name(path.name + '.part')
    with wave.open(str(part), 'wb') as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(int(rate))
        out.writeframes(pcm.tobytes())
    part.replace(path)
    return len(pcm) / float(rate)
