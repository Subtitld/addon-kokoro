#!/usr/bin/env bash
# Compile espeak-ng for the Linux build and put it into the installed
# espeakng-loader, in place of the wheel's library.
#
# Copyright 2026 Subtitld contributors
# SPDX-License-Identifier: Apache-2.0
#
# The espeakng-loader wheel's Linux libespeak-ng needs glibc 2.29 (pow and
# exp), although the wheel is tagged manylinux_2_17, and the add-on runs on
# glibc 2.28. So the Linux build compiles the espeak-ng commit the wheel
# carries (tag 1.52.0), with espeakng-loader's CMake options, on the build's
# own glibc, and replaces the wheel's library with it; the wheel's
# espeak-ng-data, of the same commit, stays. tools/build_linux.sh runs this
# inside the AlmaLinux 8 container, with the build's Python, before the tests
# and PyInstaller. As addon-inflect's tools/build_espeak.sh does.
#
#     tools/build_espeak.sh [work dir]      # default: build/espeak-ng

set -euo pipefail

# espeakng-loader 0.2.4's espeak-ng submodule: tag 1.52.0.
ESPEAK_NG_COMMIT=4870adfa25b1a32b4361592f1be8a40337c58d6c
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="$(realpath -m "${1:-$ROOT/build/espeak-ng}")"
SRC="$WORK/src"
PREFIX="$WORK/prefix"

if [ ! -d "$SRC/.git" ]; then
    rm -rf "$SRC"
    git clone --quiet https://github.com/espeak-ng/espeak-ng "$SRC"
fi
git -C "$SRC" checkout --quiet "$ESPEAK_NG_COMMIT"
head="$(git -C "$SRC" rev-parse HEAD)"
[ "$head" = "$ESPEAK_NG_COMMIT" ] || { echo "espeak-ng is at $head, not $ESPEAK_NG_COMMIT" >&2; exit 1; }

rm -rf "$WORK/build" "$PREFIX"
# espeakng-loader's options (build.sh), and its -pthread on Linux. Two more:
# libsonic speeds up synthesized audio, which misaki never asks espeak for (it
# only takes phonemes), and espeak-ng's CMake compiles the copy it fetches
# without -fPIC, which the AlmaLinux toolchain refuses in a shared library;
# and position-independent code throughout, for the same reason.
cmake -S "$SRC" -B "$WORK/build" -DBUILD_SHARED_LIBS=ON -DENABLE_TESTS=OFF -DCOMPILE_INTONATIONS=OFF \
    -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$PREFIX" \
    -DCMAKE_C_FLAGS=-pthread -DCMAKE_EXE_LINKER_FLAGS=-pthread \
    -DUSE_LIBSONIC=OFF -DCMAKE_POSITION_INDEPENDENT_CODE=ON >/dev/null
cmake --build "$WORK/build" --config Release -j "$(nproc)" >/dev/null
cmake --install "$WORK/build" >/dev/null

PYTHON="${PYTHON:-python3}"
"$PYTHON" - "$PREFIX" <<'PY'
import pathlib, shutil, sys
import espeakng_loader
built = sorted(pathlib.Path(sys.argv[1]).rglob('libespeak-ng.so.1.*'))
if len(built) != 1:
    raise SystemExit(f'FATAL: expected one libespeak-ng.so.1.* in {sys.argv[1]}, found {built}')
folder = pathlib.Path(espeakng_loader.__file__).parent
replaced = []
for old in folder.glob('libespeak-ng.so*'):
    old.unlink()
    shutil.copyfile(built[0], old)
    replaced.append(old.name)
if not replaced:
    raise SystemExit(f'FATAL: no libespeak-ng.so* in {folder}')
print('espeak-ng', built[0].name, 'in', folder, 'as', ', '.join(sorted(replaced)))
PY
