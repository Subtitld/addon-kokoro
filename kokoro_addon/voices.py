"""Kokoro's 54 voices and the languages they speak.

Copyright 2026 Subtitld contributors
SPDX-License-Identifier: Apache-2.0

A voice's id is Subtitld's (`kokoro-af-heart`); Kokoro's own name for it
(`af_heart`) starts with its language: the first letter is misaki's language
code, the second the voice's gender. The manifest lists the same voices,
which tests/test_manifest.py checks.
"""

from __future__ import annotations

from dataclasses import dataclass

# misaki's language code -> (the manifest's language, audio.cpp's language).
LANGUAGE = {
    'a': ('en-us', 'en-us'),
    'b': ('en-gb', 'en-gb'),
    'e': ('es', 'es'),
    'f': ('fr', 'fr-fr'),
    'h': ('hi', 'hi'),
    'i': ('it', 'it'),
    'j': ('ja', 'ja'),
    'p': ('pt-br', 'pt-br'),
    'z': ('zh-cn', 'zh'),
}
LANGUAGES = ('en-us', 'en-gb', 'es', 'fr', 'hi', 'it', 'ja', 'pt-br', 'zh-cn')


@dataclass(frozen=True)
class Voice:
    id: str              # Subtitld's id, kokoro-af-heart
    name: str            # Kokoro's, af_heart
    display_name: str

    @property
    def code(self) -> str:
        """misaki's language code: 'a' for af_heart."""
        return self.name[0]

    @property
    def language(self) -> str:
        return LANGUAGE[self.code][0]


_TABLE = (
    ('af_heart', 'Heart — American female (default)'), ('af_alloy', 'Alloy — American female'),
    ('af_aoede', 'Aoede — American female'), ('af_bella', 'Bella — American female'),
    ('af_jessica', 'Jessica — American female'), ('af_kore', 'Kore — American female'),
    ('af_nicole', 'Nicole — American female'), ('af_nova', 'Nova — American female'),
    ('af_river', 'River — American female'), ('af_sarah', 'Sarah — American female'),
    ('af_sky', 'Sky — American female'), ('am_adam', 'Adam — American male'),
    ('am_echo', 'Echo — American male'), ('am_eric', 'Eric — American male'),
    ('am_fenrir', 'Fenrir — American male'), ('am_liam', 'Liam — American male'),
    ('am_michael', 'Michael — American male'), ('am_onyx', 'Onyx — American male'),
    ('am_puck', 'Puck — American male'), ('am_santa', 'Santa — American male'),
    ('bf_alice', 'Alice — British female'), ('bf_emma', 'Emma — British female'),
    ('bf_isabella', 'Isabella — British female'), ('bf_lily', 'Lily — British female'),
    ('bm_daniel', 'Daniel — British male'), ('bm_fable', 'Fable — British male'),
    ('bm_george', 'George — British male'), ('bm_lewis', 'Lewis — British male'),
    ('jf_alpha', 'Alpha — Japanese female'), ('jf_gongitsune', 'Gongitsune — Japanese female'),
    ('jf_nezumi', 'Nezumi — Japanese female'), ('jf_tebukuro', 'Tebukuro — Japanese female'),
    ('jm_kumo', 'Kumo — Japanese male'),
    ('zf_xiaobei', 'Xiaobei — Chinese female'), ('zf_xiaoni', 'Xiaoni — Chinese female'),
    ('zf_xiaoxiao', 'Xiaoxiao — Chinese female'), ('zf_xiaoyi', 'Xiaoyi — Chinese female'),
    ('zm_yunjian', 'Yunjian — Chinese male'), ('zm_yunxi', 'Yunxi — Chinese male'),
    ('zm_yunxia', 'Yunxia — Chinese male'), ('zm_yunyang', 'Yunyang — Chinese male'),
    ('ef_dora', 'Dora — Spanish female'), ('em_alex', 'Alex — Spanish male'),
    ('em_santa', 'Santa — Spanish male'),
    ('ff_siwis', 'Siwis — French female'),
    ('hf_alpha', 'Alpha — Hindi female'), ('hf_beta', 'Beta — Hindi female'),
    ('hm_omega', 'Omega — Hindi male'), ('hm_psi', 'Psi — Hindi male'),
    ('if_sara', 'Sara — Italian female'), ('im_nicola', 'Nicola — Italian male'),
    ('pf_dora', 'Dora — Brazilian Portuguese female'), ('pm_alex', 'Alex — Brazilian Portuguese male'),
    ('pm_santa', 'Santa — Brazilian Portuguese male'),
)

VOICES = tuple(Voice('kokoro-' + name.replace('_', '-'), name, display) for name, display in _TABLE)
BY_ID = {voice.id: voice for voice in VOICES}
DEFAULT = BY_ID['kokoro-af-heart']


def find(voice_id: str) -> Voice | None:
    """The voice Subtitld names `voice_id`; Kokoro's own name (af_heart) is taken too."""
    voice_id = (voice_id or '').strip()
    bare = voice_id[len('kokoro-'):] if voice_id.startswith('kokoro-') else voice_id
    return BY_ID.get('kokoro-' + bare.replace('_', '-'))


def manifest_voices() -> list[dict]:
    return [{'id': v.id, 'language': v.language, 'display_name': v.display_name} for v in VOICES]
