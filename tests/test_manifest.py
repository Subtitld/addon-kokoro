"""manifest.json agrees with the code: voices, languages, settings, version, model.

Copyright 2026 Subtitld contributors
SPDX-License-Identifier: Apache-2.0
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from kokoro_addon import __version__, engine, voices
from kokoro_addon import __main__ as addon

REPO = Path(__file__).resolve().parents[1]
MANIFEST = json.loads((REPO / 'manifest.json').read_text(encoding='utf-8'))
FIELDS = {field['key']: field for field in MANIFEST['config_schema']['fields']}


def test_identity_and_version():
    assert MANIFEST['id'] == 'kokoro'
    assert MANIFEST['executable'] == 'bin/kokoro-addon'
    assert MANIFEST['tasks'] == ['tts.synthesize']
    pyproject = (REPO / 'pyproject.toml').read_text(encoding='utf-8')
    assert re.search(r'^version = "([^"]+)"', pyproject, re.M).group(1) == __version__
    assert MANIFEST['version'] == __version__ == addon.ADDON_VERSION


def test_voices_and_languages_match_the_code():
    assert MANIFEST['voices'] == voices.manifest_voices()
    assert MANIFEST['languages'] == list(voices.LANGUAGES)
    assert MANIFEST['voice_clone'] is False
    assert {v.language for v in voices.VOICES} == set(voices.LANGUAGES)
    assert voices.DEFAULT.name == 'af_heart'


def test_every_setting_the_code_reads_is_declared():
    assert set(addon._options()) <= set(FIELDS)
    assert 'device' not in FIELDS  # went with PyTorch


def test_the_code_clamps_numbers_to_the_declared_range(monkeypatch):
    for key in ('speed', 'threads'):
        field = FIELDS[key]
        monkeypatch.setenv(f'KOKORO_{key.upper()}', str(field['max'] * 10 + 1))
        assert addon._options()[key] == field['max'], key
        monkeypatch.setenv(f'KOKORO_{key.upper()}', str(field['min'] - 1))
        assert addon._options()[key] == field['min'], key
        assert field['min'] <= field['default'] <= field['max'], key


def test_the_model_entry_is_the_pinned_revision():
    model = MANIFEST['models'][0]
    assert model['repo'] == engine.MODEL_REPO
    assert model['revision'] == engine.MODEL_REVISION
    assert model['size_mb'] == round(engine.MODEL_BYTES / 2**20)
    assert model['bundled'] is False
    assert MANIFEST['disk_required_mb'] > model['size_mb']
    assert engine.MODEL_FILE == engine.MODEL_FILES[0][0].rsplit('/', 1)[-1]


def test_cpu_lists_parse():
    assert engine._cpu_list('0-3,8,10-11\n') == [0, 1, 2, 3, 8, 10, 11]
