"""audio.cpp as built by tools/build_native.py: loaded, typed, with Kokoro in.

Copyright 2026 Subtitld contributors
SPDX-License-Identifier: Apache-2.0

Needs build/assets/audiocpp/ (run tools/build_native.py first). The tests
marked `weights` also need the model: KOKORO_TEST_MODEL names the GGUF file
(local runs only, 212 MB).
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from kokoro_addon import engine, g2p

MODEL = (os.environ.get('KOKORO_TEST_MODEL') or '').strip()
needs_model = pytest.mark.skipif(not MODEL, reason='KOKORO_TEST_MODEL is not set')


def test_the_library_has_kokoro():
    engine.load_library()
    assert engine.runtime_version().startswith('audio.cpp 0.9.5 (C ABI 0.')
    assert 'kokoro_tts' in engine.families()


def test_a_missing_library_is_reported(monkeypatch, tmp_path):
    monkeypatch.setattr(engine, '_lib', None)
    monkeypatch.setenv('KOKORO_AUDIOCPP_DIR', str(tmp_path))
    with pytest.raises(engine.EngineError, match='missing'):
        engine.load_library()


def test_a_model_that_is_not_there_fails_cleanly(tmp_path):
    with pytest.raises(engine.EngineError):
        engine.load(tmp_path / 'nothing.gguf', threads=1)


def test_threads():
    assert engine.default_threads() >= 1
    cpus = engine.performance_cpus()
    assert cpus == sorted(cpus)


def test_haiku_sessions_reserve_small_arenas(monkeypatch):
    monkeypatch.setattr(engine.sys, 'platform', 'linux')
    assert engine.session_options() == {}
    monkeypatch.setattr(engine.sys, 'platform', 'haiku1')
    assert engine.session_options() == {key: str(engine.HAIKU_ARENA_MB) for key in engine.ARENA_OPTIONS}


@pytest.fixture(scope='module')
def loaded():
    model = engine.load(Path(MODEL))
    yield model
    engine.close(model)


@pytest.mark.weights
@needs_model
def test_speaks_misakis_phonemes(loaded):
    (chunk,) = g2p.chunks('We leave at dawn.', 'a')
    samples = engine.speak(loaded, chunk.text, chunk.phonemes, 'af_heart', 'en-us', seed=3)
    seconds = len(samples) / engine.SAMPLE_RATE
    assert 0.6 < seconds < 3
    assert max(abs(x) for x in samples) > 0.05
    slow = engine.speak(loaded, chunk.text, chunk.phonemes, 'af_heart', 'en-us', speed=0.5, seed=3)
    assert len(slow) > 1.5 * len(samples)
    (chunk,) = g2p.chunks('你好。', 'z')
    assert len(engine.speak(loaded, chunk.text, chunk.phonemes, 'zf_xiaobei', 'zh', seed=3)) > 0
