"""Shared fixtures: the request handler with a stand-in for the model.

Copyright 2026 Subtitld contributors
SPDX-License-Identifier: Apache-2.0
"""

from __future__ import annotations

import math
import os
import sys
from array import array
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kokoro_addon import __main__ as addon  # noqa: E402
from kokoro_addon import engine, g2p  # noqa: E402

# As the add-on does at start (__main__.main), before misaki imports
# pyopenjtalk: on Haiku, Japanese reads the dictionary from the model cache.
os.environ.setdefault('OPEN_JTALK_DICT_DIR', str(engine.jtalk_dir()))


class FakeModel:
    """Records each chunk spoken and returns a short tone for it."""

    def __init__(self):
        self.calls: list[dict] = []
        self.loads = 0
        self.on_speak = None

    def load(self, path, threads=0):
        self.loads += 1
        return engine.Loaded(lib=None, registry=None, model=None, session=None, threads=threads or 4)

    def speak(self, loaded, text, phonemes, voice, language, *, speed=1.0, seed=None):
        self.calls.append({'text': text, 'phonemes': phonemes, 'voice': voice, 'language': language,
                           'speed': speed, 'seed': seed})
        if self.on_speak is not None:
            self.on_speak(len(self.calls))
        return array('f', (0.25 * math.sin(i / 10.0) for i in range(2400)))


@pytest.fixture
def run(monkeypatch, tmp_path):
    """run(params, chunks=None, state=None, on_speak=None) -> (frames, fake): one
    tts.synthesize request through the handler.

    `chunks`, when given, stands in for g2p.chunks: a list of (text, phonemes).
    `on_speak(count)` runs after each chunk is spoken."""
    frames: list[dict] = []
    fake = FakeModel()
    monkeypatch.setattr(addon, '_emit', frames.append)
    monkeypatch.setattr(addon, '_loaded', None)
    monkeypatch.setattr(engine, 'weights_present', lambda folder: True)
    monkeypatch.setattr(engine, 'load', fake.load)
    monkeypatch.setattr(engine, 'speak', fake.speak)
    monkeypatch.setenv('SUBTITLD_MODELS_DIR', str(tmp_path / 'models'))
    for name in ('KOKORO_MODEL_DIR', 'KOKORO_SPEED', 'KOKORO_THREADS'):
        monkeypatch.delenv(name, raising=False)

    def _run(params: dict, chunks=None, state=None, on_speak=None):
        fake.on_speak = on_speak
        if chunks is not None:
            monkeypatch.setattr(g2p, 'chunks', lambda text, code: [g2p.Chunk(t, p) for t, p in chunks])
        state = state or addon._Request('req-1')
        frames.clear()
        addon._handle_synthesize(state, params)
        return list(frames), fake
    return _run


def pytest_configure(config):
    # Also declared in pyproject.toml, which tools/test_archive.sh does not mount.
    config.addinivalue_line('markers', 'weights: needs the 212 MB Kokoro model (local runs only)')
