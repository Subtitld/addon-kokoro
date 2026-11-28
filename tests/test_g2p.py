"""misaki's phonemes in chunks Kokoro can speak, as upstream's pipeline makes them.

Copyright 2026 Subtitld contributors
SPDX-License-Identifier: Apache-2.0

These run misaki itself: spaCy's English model, eSpeak NG's data, misaki's
lexicons and the Chinese and Japanese dictionaries, as the bundle carries them.
"""

from __future__ import annotations

import pytest

from kokoro_addon import g2p

LONG = ('The committee met again on Thursday to discuss the plan, which had grown since spring. '
        'Nobody could say, with any certainty, when the work would be finished or who would pay for it. ') * 6


def test_english_is_misakis_with_upstreams_flap():
    (chunk,) = g2p.chunks('The door was already open when I got here, so I walked in.', 'a')
    assert chunk.phonemes == 'ðə dˈɔɹ wʌz ˌɔlɹˈɛdi ˈOpᵊn wˌɛn ˌI ɡɑt hˈɪɹ, sˌO ˌI wˈɔkt ˈɪn.'
    assert 'ɾ' not in g2p.chunks('Better water.', 'a')[0].phonemes


def test_british_english_differs():
    assert g2p.chunks('The weather is lovely.', 'b')[0].phonemes == 'ðə wˈɛðə ɪz lˈʌvli.'


def test_long_english_is_split_at_sentences_under_510():
    chunks = g2p.chunks(LONG, 'a')
    assert len(chunks) > 1
    assert all(0 < len(c.phonemes) <= g2p.MAX_PHONEMES for c in chunks)
    assert all(c.text.endswith('.') for c in chunks[:-1])
    assert ' '.join(c.text for c in chunks).split() == LONG.split()


def test_lines_are_spoken_apart():
    assert [c.text for c in g2p.chunks('First line.\n\nSecond line.', 'a')] == ['First line.', 'Second line.']


@pytest.mark.parametrize('code, text', [('e', 'Hola, buenos días.'), ('f', 'Bonjour à tous.'), ('h', 'नमस्ते।'),
                                        ('i', 'Buongiorno a tutti.'), ('p', 'Bom dia a todos.'),
                                        ('z', '今天天气很好。'), ('j', '今日は良い天気です。')])
def test_every_language_has_phonemes(code, text):
    (chunk,) = g2p.chunks(text, code)
    assert chunk.phonemes and len(chunk.phonemes) <= g2p.MAX_PHONEMES


def test_long_text_in_other_languages_is_split_not_cut():
    text = ('La comisión se reunió de nuevo el jueves para hablar del plan, que había crecido desde la primavera. '
            'Nadie podía decir, con certeza, cuándo terminaría el trabajo ni quién lo pagaría. ') * 6
    chunks = g2p.chunks(text, 'e')
    assert len(chunks) > 1 and all(len(c.phonemes) <= g2p.MAX_PHONEMES for c in chunks)
    assert ' '.join(c.text for c in chunks).split() == text.split()


def test_haiku_speaks_japanese_through_pyopenjtalk(monkeypatch):
    made = {}

    class FakeJA:
        def __init__(self, version='cutlet'):
            made['version'] = version

    import misaki.ja as ja
    monkeypatch.setattr(ja, 'JAG2P', FakeJA)
    monkeypatch.setattr(g2p, 'HAIKU', True)
    g2p._make('j')
    assert made['version'] == 'pyopenjtalk'
    monkeypatch.setattr(g2p, 'HAIKU', False)
    g2p._make('j')
    assert made['version'] == 'cutlet'


def test_english_has_its_espeak_fallback():
    # misaki goes on without it when eSpeak NG does not load, and then drops
    # the words its lexicons lack: a broken eSpeak NG would pass the other tests.
    assert g2p.g2p_for('a').fallback is not None
    assert g2p.chunks('Kwyjibo.', 'a')[0].phonemes.strip('.')


def test_symbols_outside_kokoros_vocabulary_are_dropped(monkeypatch):
    assert len(g2p.VOCAB) == 114
    monkeypatch.setattr(g2p, '_other_chunks', lambda g, text, level=0: iter([g2p.Chunk(text, 'kʲoːᶄ ne.')]))
    monkeypatch.setattr(g2p, 'g2p_for', lambda code: None)
    assert g2p.chunks('x', 'j')[0].phonemes == 'kʲoː ne.'
    monkeypatch.setattr(g2p, '_other_chunks', lambda g, text, level=0: iter([g2p.Chunk(text, 'ᶄ')]))
    assert g2p.chunks('x', 'j') == []
