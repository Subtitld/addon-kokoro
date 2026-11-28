"""The tts.synthesize handler: voices, speed, chunks, cancel, the frames it answers with.

Copyright 2026 Subtitld contributors
SPDX-License-Identifier: Apache-2.0
"""

from __future__ import annotations

import wave

from kokoro_addon import __main__ as addon
from kokoro_addon import voices


def _terminal(frames):
    return [f for f in frames if f['type'] in ('result', 'error')]


def test_a_line_is_spoken_chunk_by_chunk_into_one_wav(run, tmp_path):
    out = tmp_path / 'line.wav'
    frames, fake = run({'text': 'One. Two.', 'voice': 'kokoro-bf-emma', 'output_path': str(out)},
                       chunks=[('One.', 'wˈʌn.'), ('Two.', 'tˈu.')])
    (result,) = _terminal(frames)
    assert result['type'] == 'result', result
    assert [c['phonemes'] for c in fake.calls] == ['wˈʌn.', 'tˈu.']
    assert {c['voice'] for c in fake.calls} == {'bf_emma'} and {c['language'] for c in fake.calls} == {'en-gb'}
    with wave.open(str(out)) as clip:
        assert clip.getframerate() == 24000 and clip.getnchannels() == 1 and clip.getnframes() == 4800
    assert result['data']['sample_rate'] == 24000 and result['data']['voice'] == 'kokoro-bf-emma'
    assert result['data']['duration_sec'] == 0.2


def test_the_old_voice_names_and_kokoros_own_are_accepted(run, tmp_path):
    for name in ('kokoro-pf-dora', 'pf_dora', 'kokoro-pf_dora'):
        frames, fake = run({'text': 'Olá.', 'voice': name, 'output_path': str(tmp_path / 'a.wav')},
                           chunks=[('Olá.', 'olˈa.')])
        assert _terminal(frames)[0]['type'] == 'result'
        assert fake.calls[-1]['voice'] == 'pf_dora' and fake.calls[-1]['language'] == 'pt-br'


def test_chinese_and_french_get_audiocpps_language_names(run, tmp_path):
    frames, fake = run({'text': '你好', 'voice': 'kokoro-zf-xiaobei', 'output_path': str(tmp_path / 'a.wav')},
                       chunks=[('你好', 'ni↓xau↓')])
    assert fake.calls[-1]['language'] == 'zh'
    frames, fake = run({'text': 'Salut', 'voice': 'kokoro-ff-siwis', 'output_path': str(tmp_path / 'b.wav')},
                       chunks=[('Salut', 'saly')])
    assert fake.calls[-1]['language'] == 'fr-fr'


def test_rate_maps_to_speed_and_the_setting_is_the_default(run, tmp_path, monkeypatch):
    out = str(tmp_path / 'a.wav')
    for rate, speed in ((100, 1.5), (-100, 0.5), (0, 1.0), (500, 2.0)):
        _, fake = run({'text': 'x', 'voice': 'kokoro-af-heart', 'output_path': out, 'rate': rate}, chunks=[('x', 'ɛks')])
        assert fake.calls[-1]['speed'] == speed
    monkeypatch.setenv('KOKORO_SPEED', '1.25')
    _, fake = run({'text': 'x', 'voice': 'kokoro-af-heart', 'output_path': out}, chunks=[('x', 'ɛks')])
    assert fake.calls[-1]['speed'] == 1.25


def test_a_seed_is_passed_and_none_lets_each_line_draw_its_own(run, tmp_path):
    out = str(tmp_path / 'a.wav')
    _, fake = run({'text': 'x', 'voice': 'kokoro-af-heart', 'output_path': out, 'seed': 7}, chunks=[('x', 'ɛks')])
    assert fake.calls[-1]['seed'] == 7
    _, fake = run({'text': 'x', 'voice': 'kokoro-af-heart', 'output_path': out}, chunks=[('x', 'ɛks')])
    assert fake.calls[-1]['seed'] is None


def test_refusals(run, tmp_path):
    out = str(tmp_path / 'a.wav')
    assert _terminal(run({'text': 'x', 'voice': 'nope', 'output_path': out})[0])[0]['code'] == 'unsupported_voice'
    assert _terminal(run({'text': '  ', 'voice': 'kokoro-af-heart', 'output_path': out})[0])[0]['code'] == 'bad_params'
    assert _terminal(run({'text': 'x', 'voice': 'kokoro-af-heart'})[0])[0]['code'] == 'bad_params'
    frames, _ = run({'text': '...', 'voice': 'kokoro-af-heart', 'output_path': out}, chunks=[])
    assert _terminal(frames)[0]['code'] == 'bad_params'


def test_cancel_stops_between_chunks_and_writes_nothing(run, tmp_path):
    state = addon._Request('req-1')
    out = tmp_path / 'a.wav'

    def cancel_after_first(count):
        if count == 1:
            state.cancel.set()

    frames, fake = run({'text': 'a b c', 'voice': 'kokoro-af-heart', 'output_path': str(out)},
                       chunks=[('a', 'ˈA'), ('b', 'bˈi'), ('c', 'sˈi')], state=state, on_speak=cancel_after_first)
    (error,) = _terminal(frames)
    assert error['type'] == 'error' and error['code'] == 'cancelled'
    assert len(fake.calls) == 1 and not out.exists()


def test_the_model_loads_once(run, tmp_path):
    out = str(tmp_path / 'a.wav')
    _, fake = run({'text': 'x', 'voice': 'kokoro-af-heart', 'output_path': out}, chunks=[('x', 'ɛks')])
    run({'text': 'y', 'voice': 'kokoro-jf-alpha', 'output_path': out}, chunks=[('y', 'wai')])
    assert fake.loads == 1


def test_hello_lists_every_voice(monkeypatch):
    frames = []
    monkeypatch.setattr(addon, '_emit', frames.append)
    addon._send_hello()
    (hello,) = frames
    capability = hello['capabilities'][0]
    assert hello['addon'] == 'kokoro' and capability['voice_clone'] is False
    assert len(capability['voices']) == 54 == len(voices.VOICES)
    assert capability['languages'] == list(voices.LANGUAGES)
