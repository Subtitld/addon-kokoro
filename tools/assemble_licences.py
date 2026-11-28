#!/usr/bin/env python3
"""Assemble THIRD_PARTY_LICENSES/ for a release archive.

Copyright 2026 Subtitld contributors
SPDX-License-Identifier: Apache-2.0

Besides the add-on's own code, the frozen bundle carries audio.cpp
(Apache-2.0), built unmodified by tools/build_native.py, with ggml (MIT),
cJSON (MIT) and libyaml (MIT) compiled in, and on Linux parts of the GCC
runtime; misaki and the Python packages its languages need, some with native
code (eSpeak NG, GPL-3.0-or-later, through espeakng-loader; MeCab inside
fugashi; OpenJTalk inside pyopenjtalk; numpy; spaCy's); CPython with the
native libraries its standard modules link against, the PyInstaller
bootloader (GPL-2.0-or-later with the bootloader exception) and, on Windows,
the C runtime. The model is downloaded, not bundled; models/README.md
describes it.

The notices committed in THIRD_PARTY_LICENSES/ are copied as they are,
but each platform drops the runtimes it does not ship; audio.cpp's own (its licence and
the licences of what the library compiles in) from build/licences/audiocpp/,
where tools/build_native.py puts them. CPython's licence comes from the
interpreter running this script (the one that froze the bundle), and
PyInstaller's from its installed distribution.

Each Python distribution installed for the build, but the build and test
tools, gets a folder under python-packages/ with the licence files it ships.
One that ships none gets its metadata's licence field instead, and must be
named in NO_LICENCE_FILE, with where its licence is covered; a distribution
that ships none and is not named there fails the build. The result is
indexed in THIRD_PARTY_LICENSES/README.md.

    python tools/assemble_licences.py --bundle dist/kokoro-addon \
        --out release-staging/THIRD_PARTY_LICENSES
"""

from __future__ import annotations

import argparse
import platform
import re
import shutil
import sys
import sysconfig
from importlib.metadata import PackageNotFoundError, distribution, distributions
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
AUDIOCPP_LICENCES = REPO_ROOT / 'build' / 'licences' / 'audiocpp'

# Installed only to build or test the add-on; none of it is in the bundle
# (PyInstaller's bootloader is, and is covered under pyinstaller/).
BUILD_TOOLS = {
    'pip', 'setuptools', 'wheel', 'pyinstaller', 'pyinstaller-hooks-contrib', 'altgraph', 'macholib',
    'pefile', 'pywin32-ctypes', 'pytest', 'pluggy', 'iniconfig', 'packaging', 'pygments', 'colorama',
    'exceptiongroup', 'tomli', 'subtitld-addon-kokoro',
}

# Distributions that ship no licence file, and what covers them.
NO_LICENCE_FILE = {
    'espeakng-loader': 'MIT (its repository); eSpeak NG, which it carries, in ../espeak-ng/',
    'jieba': 'MIT (its metadata and repository, https://github.com/fxsjy/jieba)',
    'ordered-set': 'MIT (its metadata and repository, https://github.com/rspeer/ordered-set)',
}

_LICENCE_NAME = re.compile(r'(^|/)(licen[cs]e|copying|notice|authors)[^/]*$', re.I)


def cpython_licence() -> Path:
    candidates = [Path(sysconfig.get_paths()['stdlib']) / 'LICENSE.txt',
                  Path(sys.base_prefix) / 'LICENSE.txt',
                  Path(sys.base_prefix) / 'share' / 'doc' / f'python{sys.version_info.major}.{sys.version_info.minor}' / 'LICENSE']
    for path in candidates:
        if path.is_file():
            return path
    raise SystemExit(f'FATAL: no CPython LICENSE.txt in {[str(p) for p in candidates]}')


def pyinstaller_licence() -> tuple[Path, str]:
    try:
        dist = distribution('pyinstaller')
    except PackageNotFoundError as exc:
        raise SystemExit('FATAL: PyInstaller is not installed in this environment') from exc
    for entry in dist.files or []:
        if Path(str(entry)).name == 'COPYING.txt':
            path = Path(dist.locate_file(entry))
            if path.is_file():
                return path, dist.version
    raise SystemExit('FATAL: PyInstaller is installed but ships no COPYING.txt')


def _normal(name: str) -> str:
    return re.sub(r'[-_.]+', '-', name).lower()


def python_packages(out: Path) -> tuple[list[tuple[str, str, str]], list[str]]:
    """Copy each bundled distribution's licence files. Returns (rows, problems)."""
    rows: list[tuple[str, str, str]] = []
    problems: list[str] = []
    seen: set[str] = set()
    for dist in sorted(distributions(), key=lambda d: _normal(d.metadata['Name'] or '')):
        name = _normal(dist.metadata['Name'] or '')
        if not name or name in seen or name in BUILD_TOOLS:
            continue
        seen.add(name)
        folder = out / 'python-packages' / name
        copied = []
        for entry in dist.files or []:
            text = str(entry)
            if not _LICENCE_NAME.search(text) or text.endswith(('.py', '.pyc')):
                continue
            path = Path(dist.locate_file(entry))
            if not path.is_file():
                continue
            target = folder / text.replace('/', '__')
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            copied.append(target.name)
        field = (dist.metadata.get('License-Expression') or dist.metadata.get('License') or '').strip()
        field = field.splitlines()[0][:80] if field else ''
        classifiers = [c.split('::')[-1].strip() for c in dist.metadata.get_all('Classifier') or []
                       if c.startswith('License ::')]
        summary = field or ', '.join(classifiers) or 'see the files here'
        if not copied:
            if name not in NO_LICENCE_FILE:
                problems.append(f'{name} {dist.version} ships no licence file; add it to NO_LICENCE_FILE')
                continue
            folder.mkdir(parents=True, exist_ok=True)
            (folder / 'LICENSE-NOTE.txt').write_text(
                f'{dist.metadata["Name"]} {dist.version} ships no licence file.\n'
                f'Its metadata: {summary}.\nCovered by: {NO_LICENCE_FILE[name]}\n', encoding='utf-8')
            summary = NO_LICENCE_FILE[name]
        rows.append((f'{dist.metadata["Name"]} {dist.version}', summary, f'python-packages/{name}/'))
    return rows, problems


def assemble(bundle: Path, out: Path) -> list[tuple[str, str, str]]:
    if not (bundle / '_internal' / 'audiocpp').is_dir():
        raise SystemExit(f'FATAL: {bundle} has no _internal/audiocpp/; build the bundle first')
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(REPO_ROOT / 'THIRD_PARTY_LICENSES', out)
    if not (AUDIOCPP_LICENCES / 'LICENSE').is_file():
        raise SystemExit(f'FATAL: no {AUDIOCPP_LICENCES}; run tools/build_native.py first')
    shutil.copytree(AUDIOCPP_LICENCES, out / 'audiocpp')
    if not sys.platform.startswith('linux'):
        shutil.rmtree(out / 'gcc-runtime', ignore_errors=True)
    if sys.platform != 'win32':
        shutil.rmtree(out / 'msvc-runtime', ignore_errors=True)

    python_licence = cpython_licence()
    (out / 'python').mkdir()
    shutil.copyfile(python_licence, out / 'python' / 'LICENSE.txt')
    (out / 'python' / 'SOURCE.txt').write_text(
        f'CPython {platform.python_version()}, the interpreter that froze this add-on.\n'
        f'Licence copied from {python_licence}.\n', encoding='utf-8')
    licence, version = pyinstaller_licence()
    (out / 'pyinstaller').mkdir()
    shutil.copyfile(licence, out / 'pyinstaller' / 'COPYING.txt')
    (out / 'pyinstaller' / 'SOURCE.txt').write_text(
        f'PyInstaller {version}. Its bootloader is the add-on executable; the GPL-2.0\n'
        f'bootloader exception in COPYING.txt allows distributing it with this program.\n',
        encoding='utf-8')

    rows = [('audio.cpp, with ggml, cJSON and libyaml', 'Apache-2.0; MIT', 'audiocpp/'),
            ('Kokoro 82M (downloaded, not in the archive)', 'Apache-2.0', 'models/'),
            ("kokoro's pipeline, adapted in kokoro_addon/g2p.py", 'Apache-2.0', 'kokoro/'),
            ('eSpeak NG (in espeakng_loader)', 'GPL-3.0-or-later', 'espeak-ng/'),
            (f'CPython {platform.python_version()}', 'PSF-2.0', 'python/'),
            ('PyInstaller bootloader', 'GPL-2.0-or-later with the bootloader exception', 'pyinstaller/'),
            ("CPython's native libraries", 'see the files here', 'python-runtime-libs/')]
    if (out / 'gcc-runtime').is_dir():
        rows.append(('GCC runtime parts, linked into the libraries', 'GPL-3.0 with the runtime exception',
                     'gcc-runtime/'))
    if (out / 'msvc-runtime').is_dir():
        rows.append(('Microsoft C runtime', 'Microsoft Distributable Code', 'msvc-runtime/'))
    packages, problems = python_packages(out)
    rows += packages
    required = ['audiocpp/LICENSE', 'audiocpp/third_party/ggml/LICENSE', 'models/README.md',
                'models/Apache-2.0.txt', 'kokoro/LICENSE', 'espeak-ng/COPYING']
    problems += [f'THIRD_PARTY_LICENSES/{notice} is not there' for notice in required if not (out / notice).is_file()]
    if problems:
        raise SystemExit('FATAL: licences are incomplete:\n  ' + '\n  '.join(problems))

    lines = ['# Third-party licences', '',
             'Everything frozen into this add-on, and where in this folder its licence is.', '',
             'audio.cpp is built unmodified from its source at the commit `bin/_internal/native.json` names.', '',
             '| Component | Licence | Notices |', '|-----------|---------|---------|']
    lines += [f'| {component} | {licence} | [{folder}]({folder}) |' for component, licence, folder in rows]
    (out / 'README.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return rows


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--bundle', type=Path, required=True, help='the PyInstaller onedir output')
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    rows = assemble(args.bundle, args.out)
    print(f'{len(rows)} components covered')
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
