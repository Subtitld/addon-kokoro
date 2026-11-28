# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Subtitld Kokoro add-on.

Copyright 2026 Subtitld contributors
SPDX-License-Identifier: Apache-2.0

Produces `dist/kokoro-addon/` (launcher + `_internal/`): the add-on's code
with misaki and what its languages need (spaCy and its English model, eSpeak
NG through espeakng_loader, fugashi with unidic-lite, pyopenjtalk, jieba and
pypinyin), and audio.cpp in `_internal/audiocpp/`. The model is not in it; it
downloads on the first line. The release step
copies the folder to `bin/` inside the archive, next to manifest.json.

Run from the add-on root:

    python tools/build_native.py      # Linux: tools/build_native_linux.sh
    pyinstaller pyinstaller.spec --noconfirm
    dist/kokoro-addon/kokoro-addon --self-test
"""

# ruff: noqa: F821  # PyInstaller injects Analysis/PYZ/EXE/COLLECT at runtime.

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

SPEC_ROOT = Path(SPECPATH).resolve()
ASSETS = SPEC_ROOT / 'build' / 'assets'
PACKAGE = SPEC_ROOT / 'kokoro_addon'
_PLATFORM = {'win32': 'windows', 'darwin': 'macos'}.get(sys.platform, 'linux')

# Fail the build, loudly, if the runtime is missing. Otherwise the frozen
# add-on would answer the handshake and then fail the first request.
try:
    _NATIVE = json.loads((ASSETS / 'native.json').read_text(encoding='utf-8'))
except OSError:
    raise SystemExit(f'FATAL: no {ASSETS / "native.json"}. Run `python tools/build_native.py` first.')
if _NATIVE['platform'] != _PLATFORM:
    raise SystemExit(f'FATAL: build/assets holds the {_NATIVE["platform"]} runtime, not {_PLATFORM}\'s')
_FILES = [*_NATIVE['files'], 'native.json']
_MISSING = [name for name in _FILES if not (ASSETS / name).is_file()]
if _MISSING:
    raise SystemExit(f'FATAL: build/assets lacks {", ".join(_MISSING)}. Run `python tools/build_native.py` again.')


# ---------------------------------------------------------------------------
# libexpat sanity check (from addon-whispercpp): a stale expat on the build
# host makes the frozen binary die before Python starts.
# ---------------------------------------------------------------------------
_EXPAT_SYMBOL = 'XML_SetReparseDeferralEnabled'


def _exports_symbol(path: str, symbol: str) -> bool:
    try:
        out = subprocess.run(['nm', '-D', '--defined-only', path],
                             capture_output=True, text=True, timeout=30)
        return symbol in out.stdout
    except Exception:
        return True  # no nm (macOS/Windows): assume fine rather than break the build


def _fix_libexpat(entries):
    if not sys.platform.startswith('linux'):
        return entries
    out = []
    for entry in entries:
        name = entry[0] if entry else ''
        src = entry[1] if len(entry) > 1 else ''
        if not os.path.basename(name).startswith('libexpat.so') or _exports_symbol(src, _EXPAT_SYMBOL):
            out.append(entry)
            continue
        for cand in ('/usr/lib/x86_64-linux-gnu/libexpat.so.1', '/usr/lib64/libexpat.so.1',
                     '/lib/x86_64-linux-gnu/libexpat.so.1'):
            if os.path.exists(cand) and _exports_symbol(cand, _EXPAT_SYMBOL):
                print(f'WARNING: {src} lacks {_EXPAT_SYMBOL}; substituting {cand}')
                out.append((name, cand) + tuple(entry[2:]))
                break
        else:
            print(f'ERROR: bundled libexpat lacks {_EXPAT_SYMBOL}; the frozen binary will not start.')
            out.append(entry)
    return out


# What misaki's languages import, and the data they read, which PyInstaller
# does not find on its own (most of it is loaded with importlib.resources):
# misaki's lexicons; phonemizer and, through segments and csvw,
# language_tags's JSON dataset (1.0.2 crashed without it); eSpeak NG's
# library and data in espeakng_loader; spaCy and en_core_web_sm, with its
# dist-info, by which spaCy decides the model is installed (without it misaki
# downloaded the model at run time, which hung 1.0.6); fugashi's MeCab with
# unidic-lite, cutlet's tables, pyopenjtalk; jieba's and pypinyin's
# dictionaries.
G2P_PACKAGES = ['misaki', 'phonemizer', 'segments', 'csvw', 'language_tags', 'espeakng_loader', 'spacy',
                'en_core_web_sm', 'fugashi', 'unidic_lite', 'jaconv', 'mojimoji', 'pyopenjtalk', 'jieba',
                'pypinyin', 'pypinyin_dict', 'cn2an', 'ordered_set', 'num2words', 'addict', 'regex']
hiddenimports = [m for package in G2P_PACKAGES for m in collect_submodules(package)]
datas = [d for package in G2P_PACKAGES for d in collect_data_files(package)] + copy_metadata('en_core_web_sm')

a = Analysis(
    [str(PACKAGE / '__main__.py')],
    pathex=[str(SPEC_ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'PySide6', 'PyQt6', 'PyQt5', 'tkinter', 'Tkinter', '_tkinter',
        # thinc imports these when they are installed; Kokoro needs none.
        'torch', 'torchaudio', 'tensorflow', 'jax', 'cupy', 'transformers', 'spacy_curated_transformers',
        'onnxruntime', 'pytest', 'IPython',
        # GPL (readline) and ncurses: for interactive terminals, which the
        # add-on never has.
        'readline', 'curses', '_curses', '_curses_panel',
    ],
    noarchive=False,
)

a.binaries = _fix_libexpat(a.binaries)

pyz = PYZ(a.pure, a.zipped_data)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='kokoro-addon',
    debug=False,
    bootloader_ignore_signals=False,
    # strip=False: stripping the native libraries saves little and breaks
    # macOS code signatures.
    strip=False,
    upx=False,
    console=True,  # stdio is the protocol channel
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='kokoro-addon',
)

# audio.cpp is loaded by the add-on with ctypes from a path it knows, so it is
# copied in after COLLECT rather than handed to PyInstaller. Given to
# PyInstaller, even as data, the libraries are reclassified as binaries, their
# dependencies are collected beside them and on macOS they are re-signed.
# Copied here, they stay byte for byte as built, each finding the others in
# its own folder.
_out = Path(DISTPATH) / 'kokoro-addon' / '_internal'
if (_out / 'audiocpp').exists():
    shutil.rmtree(_out / 'audiocpp')
for _name in _FILES:
    (_out / _name).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ASSETS / _name, _out / _name)
