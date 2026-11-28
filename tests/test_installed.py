"""The frozen binary, unpacked from its release archive the way Subtitld installs it.

Copyright 2026 Subtitld contributors
SPDX-License-Identifier: Apache-2.0

$KOKORO_TEST_BINARY names the binary; without it these tests skip. The
release workflow sets it on every platform. CI proves the bundle with
--self-test (audio.cpp loaded with Kokoro in it, a line of each kind of
language turned into phonemes, a clip written) and the protocol. The tests
marked `weights` also speak and cancel for real; they run when
$KOKORO_TEST_MODELS_DIR holds the model (as $SUBTITLD_MODELS_DIR would,
kokoro/Kokoro-82M-GGUF/ inside), and download it, 212 MB, when it does not:

    KOKORO_TEST_BINARY=... KOKORO_TEST_MODELS_DIR=~/.cache/subtitld/models pytest tests/test_installed.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import wave
from pathlib import Path

import pytest

BINARY = os.environ.get('KOKORO_TEST_BINARY', '')
MODELS = os.environ.get('KOKORO_TEST_MODELS_DIR', '')
pytestmark = pytest.mark.skipif(not BINARY, reason='KOKORO_TEST_BINARY is not set')
needs_weights = pytest.mark.skipif(not MODELS, reason='KOKORO_TEST_MODELS_DIR is not set')


class Addon:
    """The binary on the protocol, with a watchdog so a hang fails instead of stalling CI."""

    def __init__(self, tmp_path: Path, timeout: float):
        env = dict(os.environ, SUBTITLD_TEMP_DIR=str(tmp_path),
                   SUBTITLD_MODELS_DIR=MODELS or str(tmp_path / 'models'))
        self.proc = subprocess.Popen([BINARY], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, env=env)
        self.timer = threading.Timer(timeout, self.proc.kill)
        self.timer.start()

    def send(self, frame: dict) -> None:
        self.proc.stdin.write((json.dumps(frame) + '\n').encode())
        self.proc.stdin.flush()

    def read(self) -> dict:
        line = self.proc.stdout.readline()
        assert line, 'the add-on closed its output (crashed or timed out)'
        return json.loads(line)

    def until_terminal(self, req_id: str, on_progress=None) -> dict:
        while True:
            frame = self.read()
            if frame.get('id') != req_id:
                continue
            if frame['type'] in ('result', 'error'):
                return frame
            if on_progress is not None:
                on_progress(frame)

    def close(self) -> int:
        try:
            self.send({'type': 'shutdown'})
        except (BrokenPipeError, OSError):
            pass
        try:
            return self.proc.wait(timeout=15)
        finally:
            self.timer.cancel()
            self.proc.kill()


def test_version():
    out = subprocess.run([BINARY, '--version'], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0 and out.stdout.startswith('kokoro-addon ')


def test_self_test_loads_audiocpp_and_every_g2p():
    out = subprocess.run([BINARY, '--self-test'], capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stderr[-2000:]
    report = json.loads(out.stdout.strip().splitlines()[-1])
    assert report['ok'] is True and report['seconds'] == 1.0
    assert 'kokoro_tts' in report['families'] and report['runtime'].startswith('audio.cpp ')
    # Japanese's dictionary is a download on Haiku, so its self-test leaves it out.
    expected = {'a', 'b', 'e', 'z'} | (set() if sys.platform.startswith('haiku') else {'j'})
    assert expected <= set(report['phonemes'])


def test_handshake_and_refusals(tmp_path):
    addon = Addon(tmp_path, timeout=120)
    try:
        hello = addon.read()
        assert hello['type'] == 'hello' and hello['addon'] == 'kokoro'
        assert len(hello['capabilities'][0]['voices']) == 54
        addon.send({'type': 'ready', 'host': 'test'})
        addon.send({'id': 'a', 'type': 'tts.synthesize',
                    'params': {'text': 'Hi', 'voice': 'nope', 'output_path': str(tmp_path / 'a.wav')}})
        assert addon.until_terminal('a')['code'] == 'unsupported_voice'
        addon.send({'id': 'b', 'type': 'tts.synthesize',
                    'params': {'text': ' ', 'voice': 'kokoro-af-heart', 'output_path': str(tmp_path / 'b.wav')}})
        assert addon.until_terminal('b')['code'] == 'bad_params'
    finally:
        assert addon.close() == 0


LINES = [('kokoro-af-heart', 'The door was already open when I got here, so I walked in.'),
         ('kokoro-bm-george', 'The weather is lovely in London today.'),
         ('kokoro-ef-dora', 'El tiempo está muy bueno hoy, vamos a la playa.'),
         ('kokoro-ff-siwis', "Il fait très beau aujourd'hui, allons à la plage."),
         ('kokoro-hf-alpha', 'आज मौसम बहुत अच्छा है।'),
         ('kokoro-if-sara', 'Oggi il tempo è bellissimo, andiamo al mare.'),
         ('kokoro-pf-dora', 'O tempo está bom hoje, e nós vamos para a praia.'),
         ('kokoro-zf-xiaobei', '今天天气很好，我们去海边吧。'),
         ('kokoro-jf-alpha', '今日はとても良い天気ですね。')]


@pytest.mark.weights
@needs_weights
def test_speaks_every_language(tmp_path):
    addon = Addon(tmp_path, timeout=1800)
    try:
        addon.read()
        for index, (voice, text) in enumerate(LINES):
            out = tmp_path / f'{index}.wav'
            addon.send({'id': str(index), 'type': 'tts.synthesize',
                        'params': {'text': text, 'voice': voice, 'seed': 5, 'output_path': str(out)}})
            result = addon.until_terminal(str(index))
            assert result['type'] == 'result', (voice, result)
            with wave.open(str(out)) as clip:
                assert clip.getframerate() == 24000 and clip.getnchannels() == 1
                seconds = clip.getnframes() / 24000
                frames = clip.readframes(clip.getnframes())
            assert 1.0 < seconds < 10, (voice, seconds)
            assert any(frames[i] for i in range(0, len(frames), 97)), f'{voice}: the audio is silent'
    finally:
        assert addon.close() == 0


@pytest.mark.weights
@needs_weights
def test_cancel_stops_a_long_line_between_chunks(tmp_path):
    addon = Addon(tmp_path, timeout=1800)
    try:
        addon.read()
        cancelled = []

        def on_progress(frame):
            if frame.get('message') == 'Speaking...' and not cancelled:
                cancelled.append(frame['value'])
                addon.send({'type': 'cancel', 'target': 'a'})

        text = ('The committee met again on Thursday to discuss the plan, which had grown since spring. '
                'Nobody could say, with any certainty, when the work would be finished. ') * 8
        addon.send({'id': 'a', 'type': 'tts.synthesize', 'params': {
            'text': text, 'voice': 'kokoro-am-michael', 'output_path': str(tmp_path / 'a.wav')}})
        error = addon.until_terminal('a', on_progress)
        assert cancelled and error['type'] == 'error' and error['code'] == 'cancelled'
        assert not (tmp_path / 'a.wav').exists()
    finally:
        assert addon.close() == 0
