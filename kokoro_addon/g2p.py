"""Text to Kokoro's phonemes, with misaki, in chunks Kokoro can speak.

Copyright 2026 Subtitld contributors
SPDX-License-Identifier: Apache-2.0

This is the text half of upstream's `kokoro.KPipeline` (hexgrad/kokoro 0.9.4,
Apache-2.0), without the model, so torch is never imported: the same misaki
G2P for each language, and the same chunking, at most 510 phonemes a chunk,
which is what Kokoro takes. audio.cpp speaks the chunks (engine.py). English
goes through misaki's lexicons and spaCy with eSpeak NG for unknown words;
Spanish, French, Hindi, Italian and Portuguese through eSpeak NG; Chinese
through misaki's pinyin G2P; Japanese through misaki's cutlet G2P (fugashi
and unidic-lite), or on Haiku, which has neither, misaki's other Japanese
G2P, on pyopenjtalk.

Where upstream truncates a non-English chunk past 510 phonemes, this splits
the text at its sentence and clause marks first.
"""

from __future__ import annotations

import logging
import re
import sys
import threading
from dataclasses import dataclass

log = logging.getLogger('kokoro_addon.g2p')

MAX_PHONEMES = 510

# Kokoro's 114 symbols (hexgrad/Kokoro-82M's config.json, revision
# f3ff3571791e39611d31c381e3a41a3af07b4987). Upstream's model drops whatever a
# G2P makes outside them (KModel: `filter(None, map(vocab.get, phonemes))`);
# audio.cpp refuses them instead, so they are dropped here. misaki's
# pyopenjtalk Japanese, which Haiku uses, makes some (ᶄ).
VOCAB = frozenset(';:,.!?—…"()“” \u0303ʣʥʦʨᵝꭧAIOQSTWYᵊabcdefhijklmnopqrstuvwxyzɑɐɒæβɔɕçɖðʤəɚɛɜɟɡɥɨɪʝɯɰŋɳɲɴøɸθœɹɾɻʁɽʂʃʈʧʊʋʌɣɤχʎʒʔˈˌːʰʲ↓→↗↘ᵻ')
HAIKU = sys.platform.startswith('haiku')

# misaki's language code -> eSpeak NG's voice, for the languages misaki has
# no G2P of its own for.
ESPEAK = {'e': 'es', 'f': 'fr-fr', 'h': 'hi', 'i': 'it', 'p': 'pt-br'}

# Where a text too long for one chunk is split: after these, then anywhere.
_SPLITS = (r'(?<=[.!?…。！？])\s*', r'(?<=[:;：；])\s*', r'(?<=[,—，、])\s*')


@dataclass
class Chunk:
    text: str
    phonemes: str


_g2ps: dict[str, object] = {}
_lock = threading.Lock()


def _make(code: str):
    if code in 'ab':
        from misaki import en, espeak
        try:
            fallback = espeak.EspeakFallback(british=code == 'b')
        except Exception as exc:  # noqa: BLE001 — upstream goes on without it, as here
            log.warning('eSpeak NG fallback unavailable, unknown English words are skipped: %s', exc)
            fallback = None
        return en.G2P(trf=False, british=code == 'b', fallback=fallback, unk='')
    if code == 'j':
        from misaki import ja
        return ja.JAG2P(version='pyopenjtalk') if HAIKU else ja.JAG2P()
    if code == 'z':
        from misaki import zh
        return zh.ZHG2P()
    from misaki import espeak
    return espeak.EspeakG2P(language=ESPEAK[code])


def g2p_for(code: str):
    """misaki's G2P for the language `code`, made once."""
    with _lock:
        made = _g2ps.get(code)
        if made is None:
            made = _g2ps[code] = _make(code)
        return made


# ---- English: upstream's en_tokenize ---------------------------------------

def _tokens_to_ps(tokens) -> str:
    return ''.join(t.phonemes + (' ' if t.whitespace else '') for t in tokens).strip()


def _tokens_to_text(tokens) -> str:
    return ''.join(t.text + t.whitespace for t in tokens).strip()


def _waterfall_last(tokens, next_count: int, waterfall=('!.?…', ':;', ',—'), bumps=(')', '”')) -> int:
    for marks in waterfall:
        z = next((i for i, t in reversed(list(enumerate(tokens))) if t.phonemes in set(marks)), None)
        if z is None:
            continue
        z += 1
        if z < len(tokens) and tokens[z].phonemes in bumps:
            z += 1
        if next_count - len(_tokens_to_ps(tokens[:z])) <= MAX_PHONEMES:
            return z
    return len(tokens)


def _en_chunks(tokens):
    tks: list = []
    pcount = 0
    for t in tokens:
        # American English: ɾ => T (upstream does this for British English too)
        t.phonemes = '' if t.phonemes is None else t.phonemes.replace('ɾ', 'T')
        next_ps = t.phonemes + (' ' if t.whitespace else '')
        next_pcount = pcount + len(next_ps.rstrip())
        if next_pcount > MAX_PHONEMES:
            z = _waterfall_last(tks, next_pcount)
            yield Chunk(_tokens_to_text(tks[:z]), _tokens_to_ps(tks[:z]))
            tks = tks[z:]
            pcount = len(_tokens_to_ps(tks))
            if not tks:
                next_ps = next_ps.lstrip()
        tks.append(t)
        pcount += len(next_ps)
    if tks:
        yield Chunk(_tokens_to_text(tks), _tokens_to_ps(tks))


# ---- the other languages ---------------------------------------------------

def _phonemes(g2p, text: str) -> str:
    out = g2p(text)
    return (out[0] if isinstance(out, tuple) else out) or ''


def _pieces(text: str, level: int) -> list[str]:
    if level >= len(_SPLITS):
        return []
    return [p for p in re.split(_SPLITS[level], text) if p.strip()]


def _other_chunks(g2p, text: str, level: int = 0):
    """`text` in chunks of at most MAX_PHONEMES, split at sentence marks, then clause marks."""
    ps = _phonemes(g2p, text).strip()
    if len(ps) <= MAX_PHONEMES:
        if ps:
            yield Chunk(text.strip(), ps)
        return
    pieces = _pieces(text, level)
    if len(pieces) < 2:
        if level + 1 < len(_SPLITS):
            yield from _other_chunks(g2p, text, level + 1)
            return
        log.warning('%d phonemes in one clause; speaking the first %d', len(ps), MAX_PHONEMES)
        yield Chunk(text.strip(), ps[:MAX_PHONEMES])
        return
    # Pack whole pieces into chunks, measuring each candidate by its phonemes.
    current = ''
    for piece in pieces:
        candidate = f'{current} {piece}'.strip() if current else piece
        if current and len(_phonemes(g2p, candidate).strip()) > MAX_PHONEMES:
            yield from _other_chunks(g2p, current, level + 1)
            current = piece
        else:
            current = candidate
    if current:
        yield from _other_chunks(g2p, current, level + 1)


def chunks(text: str, code: str) -> list[Chunk]:
    """`text` as the phoneme chunks Kokoro speaks, in order. Lines are split
    apart first, as upstream's pipeline does."""
    g2p = g2p_for(code)
    out: list[Chunk] = []
    for line in re.split(r'\n+', text.strip()):
        if not line.strip():
            continue
        if code in 'ab':
            _, tokens = g2p(line)
            out += [c for c in _en_chunks(tokens) if c.phonemes]
        else:
            out += list(_other_chunks(g2p, line))
    for chunk in out:
        chunk.phonemes = ''.join(c for c in chunk.phonemes if c in VOCAB)
        if len(chunk.phonemes) > MAX_PHONEMES:
            log.warning('%d phonemes in one chunk; speaking the first %d', len(chunk.phonemes), MAX_PHONEMES)
            chunk.phonemes = chunk.phonemes[:MAX_PHONEMES]
    return [chunk for chunk in out if chunk.phonemes.strip()]


def no_spacy_download() -> None:
    """Make a missing spaCy model an error instead of a download.

    misaki's English G2P loads spaCy's en_core_web_sm and, when spaCy doesn't
    see it installed, calls spacy.cli.download, which runs
    `sys.executable -m pip install ...`. Frozen, sys.executable is this
    add-on, so that started a second add-on on the host's pipe and the first
    English line hung (1.0.6). The model is bundled; this keeps a broken
    bundle from trying.
    """
    try:
        import spacy.cli  # type: ignore
    except ImportError:
        return

    def refuse(model, *args, **kwargs):
        raise RuntimeError(f'spaCy model {model!r} is missing from the add-on')
    spacy.cli.download = refuse
    try:
        import spacy.cli.download as download_module  # type: ignore
        download_module.download = refuse
    except ImportError:
        pass
