"""Kokoro for the add-on: fetch the model, load it in audio.cpp, speak phonemes.

Copyright 2026 Subtitld contributors
SPDX-License-Identifier: Apache-2.0

Runtime
-------
Speech is made by audio.cpp (Apache-2.0), a ggml runtime, through its C API
with ctypes: build/assets/audiocpp/ from source, `audiocpp/` inside the frozen
bundle. tools/build_native.py builds it with only Kokoro in. The add-on hands
it misaki's phonemes (g2p.py), one chunk per run, so a cancel stops a line
between two chunks; audio.cpp's own eSpeak and MeCab front ends are never
loaded. ggml picks the CPU backend for the processor it runs on.

Model
-----
Kokoro 82M v1.0 as audio.cpp's GGUF, its weights in bfloat16 (212 MB, the 54
voices inside): converted from hexgrad/Kokoro-82M by audio.cpp, fetched on the
first line from Hugging Face at a pinned revision of audio.cpp's model
repository, checked against its sha256, into the host's model cache
($SUBTITLD_MODELS_DIR/kokoro/Kokoro-82M-GGUF). An interrupted download
resumes. $HF_ENDPOINT points it at a mirror; $KOKORO_MODEL_DIR at a folder
that already holds the file, which is then used as it is.

On Haiku, misaki's Japanese runs on pyopenjtalk, which needs the OpenJTalk
dictionary: fetched the same way, from its GitHub release, on the first
Japanese line, and unpacked into the model cache.

Threads
-------
On a CPU with performance and efficiency cores, the slower cores hold every
step back: synthesis uses one thread per performance core, and on Linux the
process is kept on those cores. Elsewhere it uses one thread per core.
"""

from __future__ import annotations

import ctypes
import hashlib
import logging
import os
import shutil
import ssl
import subprocess
import sys
import tarfile
import urllib.error
import urllib.request
from array import array
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from kokoro_addon import __version__

log = logging.getLogger('kokoro_addon.engine')

_PACKAGE = Path(__file__).resolve().parent

MODEL_REPO = 'audio-cpp/audio.cpp-gguf'
MODEL_REVISION = '260c7cdefe0c7508190235869deae079782dd5e4'
MODEL_DIRNAME = 'Kokoro-82M-GGUF'

# What audio.cpp reads, at MODEL_REVISION: (path in the repository, bytes,
# sha256). Each is saved under its file name.
MODEL_FILES = (
    ('Kokoro-82M-GGUF/kokoro-82m-bf16.gguf', 211956384,
     '0d2c2afac39b0ff01fb20b5633a6a5543735e612942b3af571424502b9c2dfaa'),
)
MODEL_FILE = 'kokoro-82m-bf16.gguf'
MODEL_BYTES = sum(size for _name, size, _sha in MODEL_FILES)

# The OpenJTalk dictionary pyopenjtalk reads, for Japanese on Haiku.
JTALK_URL = 'https://github.com/r9y9/open_jtalk/releases/download/v1.11.1/open_jtalk_dic_utf_8-1.11.tar.gz'
JTALK_BYTES = 23646843
JTALK_SHA256 = 'fe6ba0e43542cef98339abdffd903e062008ea170b04e7e2a35da805902f382a'
JTALK_DIRNAME = 'open_jtalk_dic_utf_8-1.11'

SAMPLE_RATE = 24000

_CHUNK = 1 << 20
_VERIFIED = '.verified'


class Cancelled(Exception):
    """The request was cancelled."""


class DownloadError(Exception):
    """The model could not be fetched or did not check out."""


class EngineError(Exception):
    """audio.cpp failed, or could not be loaded."""


# ---------------------------------------------------------------------------
# Where the model lives
# ---------------------------------------------------------------------------
def cache_root() -> Path:
    """$SUBTITLD_MODELS_DIR/kokoro: the model, and on Haiku the Japanese dictionary."""
    base = (os.environ.get('SUBTITLD_MODELS_DIR') or '').strip()
    root = Path(os.path.expanduser(base)) if base else Path.home() / '.cache' / 'subtitld' / 'models'
    return root / 'kokoro'


def _user_folder() -> bool:
    return bool((os.environ.get('KOKORO_MODEL_DIR') or '').strip())


def model_dir() -> Path:
    if _user_folder():
        return Path(os.path.expanduser(os.environ['KOKORO_MODEL_DIR'].strip()))
    return cache_root() / MODEL_DIRNAME


def _local(name: str) -> str:
    return name.rsplit('/', 1)[-1]


def weights_present(folder: Path) -> bool:
    """True when every file is there at its expected size, checked once by sha256."""
    if _user_folder():
        return all((folder / _local(name)).is_file() for name, _size, _sha in MODEL_FILES)
    marker = folder / _VERIFIED
    try:
        if marker.read_text(encoding='utf-8').strip() != MODEL_REVISION:
            return False
    except OSError:
        return False
    return all((folder / _local(name)).is_file() and (folder / _local(name)).stat().st_size == size
               for name, size, _sha in MODEL_FILES)


def missing_bytes(folder: Path) -> int:
    """Bytes still to download, counting partial files as progress."""
    total = 0
    for name, size, _sha in MODEL_FILES:
        path = folder / _local(name)
        if path.is_file() and path.stat().st_size == size:
            continue
        part = folder / (_local(name) + '.part')
        have = part.stat().st_size if part.is_file() else 0
        total += max(0, size - have)
    return total


def _ssl_context() -> ssl.SSLContext:
    # kokoro_addon.tls has set SSL_CERT_FILE for the frozen Linux and macOS
    # builds; elsewhere this is the platform's own trust store.
    return ssl.create_default_context()


def _sha256(path: Path, cancel: Callable[[], bool]) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        while chunk := handle.read(_CHUNK * 8):
            if cancel():
                raise Cancelled()
            digest.update(chunk)
    return digest.hexdigest()


def _fetch(url: str, dest: Path, size: int, sha256: str,
           on_bytes: Callable[[int], None], cancel: Callable[[], bool]) -> None:
    part = dest.with_name(dest.name + '.part')
    have = part.stat().st_size if part.is_file() else 0
    if have > size:
        part.unlink()
        have = 0
    if have < size:
        headers = {'User-Agent': f'subtitld-kokoro-addon/{__version__}'}
        if have:
            headers['Range'] = f'bytes={have}-'
        request = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=60, context=_ssl_context()) as response:
                if have and response.status != 206:
                    have = 0  # the server ignored the range: start over
                on_bytes(have)
                with part.open('ab' if have else 'wb') as out:
                    while chunk := response.read(_CHUNK):
                        if cancel():
                            raise Cancelled()
                        out.write(chunk)
                        on_bytes(len(chunk))
        except urllib.error.HTTPError as exc:
            raise DownloadError(f'{dest.name}: HTTP {exc.code} from {url}') from exc
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            raise DownloadError(f'{dest.name}: {getattr(exc, "reason", exc)}') from exc
    got = part.stat().st_size
    if got != size:
        raise DownloadError(f'{dest.name}: got {got:,} bytes, expected {size:,}. Try again to resume.')
    if _sha256(part, cancel) != sha256:
        part.unlink()
        raise DownloadError(f'{dest.name} does not match its pinned sha256; the download was discarded.')
    os.replace(part, dest)


def ensure_weights(folder: Path, progress: Callable[[int, int], None],
                   cancel: Callable[[], bool]) -> None:
    """Download whatever is missing. `progress(done, total)` is in bytes."""
    if weights_present(folder):
        return
    if _user_folder():
        missing = [_local(name) for name, _s, _h in MODEL_FILES if not (folder / _local(name)).is_file()]
        raise DownloadError(f'KOKORO_MODEL_DIR={folder} lacks {", ".join(missing)}')
    folder.mkdir(parents=True, exist_ok=True)
    endpoint = (os.environ.get('HF_ENDPOINT') or 'https://huggingface.co').rstrip('/')
    total = missing_bytes(folder)
    done = 0

    def on_bytes(count: int) -> None:
        nonlocal done
        done += count
        progress(min(done, total), total)

    for name, size, sha256 in MODEL_FILES:
        dest = folder / _local(name)
        if dest.is_file() and dest.stat().st_size == size and _sha256(dest, cancel) == sha256:
            continue
        part = folder / (_local(name) + '.part')
        before = part.stat().st_size if part.is_file() else 0
        done -= before  # _fetch reports the bytes already on disk again
        url = f'{endpoint}/{MODEL_REPO}/resolve/{MODEL_REVISION}/{name}'
        log.info('fetching %s (%s bytes)', url, f'{size:,}')
        _fetch(url, dest, size, sha256, on_bytes, cancel)
    (folder / _VERIFIED).write_text(MODEL_REVISION + '\n', encoding='utf-8')




# ---------------------------------------------------------------------------
# The OpenJTalk dictionary (Japanese on Haiku)
# ---------------------------------------------------------------------------
def jtalk_dir() -> Path:
    """Where the OpenJTalk dictionary is unpacked. pyopenjtalk reads it from
    $OPEN_JTALK_DICT_DIR, which __main__ sets at start, so pyopenjtalk never
    downloads one itself into its own (on Haiku, read-only) folder."""
    return cache_root() / JTALK_DIRNAME


def jtalk_present() -> bool:
    return (jtalk_dir() / '.ok').is_file()


def ensure_jtalk(progress: Callable[[int, int], None], cancel: Callable[[], bool]) -> None:
    """Download and unpack the OpenJTalk dictionary, once."""
    if jtalk_present():
        return
    target = jtalk_dir()
    target.parent.mkdir(parents=True, exist_ok=True)
    archive = target.parent / (JTALK_DIRNAME + '.tar.gz')
    done = 0

    def on_bytes(count: int) -> None:
        nonlocal done
        done += count
        progress(min(done, JTALK_BYTES), JTALK_BYTES)

    if not (archive.is_file() and archive.stat().st_size == JTALK_BYTES):
        log.info('fetching %s', JTALK_URL)
        _fetch(JTALK_URL, archive, JTALK_BYTES, JTALK_SHA256, on_bytes, cancel)
    scratch = target.with_name(target.name + '.part')
    shutil.rmtree(scratch, ignore_errors=True)
    scratch.mkdir(parents=True)
    with tarfile.open(archive, 'r:gz') as tar:
        tar.extractall(scratch, filter='data')
    unpacked = scratch / JTALK_DIRNAME
    if not (unpacked / 'sys.dic').is_file():
        shutil.rmtree(scratch, ignore_errors=True)
        raise DownloadError(f'{archive.name} holds no {JTALK_DIRNAME}/sys.dic')
    shutil.rmtree(target, ignore_errors=True)
    os.replace(unpacked, target)
    shutil.rmtree(scratch, ignore_errors=True)
    archive.unlink(missing_ok=True)
    (target / '.ok').write_text(JTALK_SHA256 + '\n', encoding='utf-8')


# ---------------------------------------------------------------------------
# Threads
# ---------------------------------------------------------------------------
def _cpu_list(text: str) -> list[int]:
    """'0-3,8,10-11' -> [0, 1, 2, 3, 8, 10, 11]"""
    cpus: list[int] = []
    for part in text.strip().split(','):
        if '-' in part:
            low, high = part.split('-', 1)
            cpus.extend(range(int(low), int(high) + 1))
        elif part:
            cpus.append(int(part))
    return cpus


def performance_cpus() -> list[int]:
    """The logical CPUs of a hybrid processor's performance cores, on Linux; [] otherwise."""
    if not sys.platform.startswith('linux'):
        return []
    try:
        return _cpu_list(Path('/sys/devices/cpu_core/cpus').read_text())
    except (OSError, ValueError):
        return []


def _physical(cpus: list[int]) -> int:
    """How many physical cores the logical CPUs `cpus` are, on Linux."""
    cores = set()
    for cpu in cpus:
        topology = Path(f'/sys/devices/system/cpu/cpu{cpu}/topology')
        try:
            cores.add(((topology / 'physical_package_id').read_text().strip(),
                       (topology / 'core_id').read_text().strip()))
        except OSError:
            cores.add(('cpu', str(cpu)))
    return len(cores)


def _sysctl(*names: str) -> list[int]:
    out = subprocess.run(['sysctl', '-n', *names], capture_output=True, text=True, timeout=5)
    return [int(line) for line in out.stdout.split()]


def default_threads() -> int:
    """One thread per performance core of a hybrid CPU, else one per core."""
    try:
        if sys.platform.startswith('linux'):
            cpus = performance_cpus() or sorted(os.sched_getaffinity(0))
            return max(1, _physical(cpus))
        if sys.platform == 'darwin':
            counts = _sysctl('hw.perflevel0.physicalcpu')
            return max(1, counts[0]) if counts else max(1, _sysctl('hw.physicalcpu')[0])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        pass
    logical = os.cpu_count() or 4
    return max(1, logical // 2 if logical >= 4 else logical)


def keep_to_performance_cores() -> list[int]:
    """On Linux with a hybrid CPU, keep this process on its performance cores. Returns them, or []."""
    cpus = performance_cpus()
    if not cpus:
        return []
    try:
        allowed = os.sched_getaffinity(0)
        chosen = [cpu for cpu in cpus if cpu in allowed]
        if chosen and set(chosen) != allowed:
            os.sched_setaffinity(0, chosen)
        return chosen
    except OSError:
        return []


# ---------------------------------------------------------------------------
# audio.cpp's C API (include/audiocpp.h)
# ---------------------------------------------------------------------------
LIBRARY = {'linux': 'libaudiocpp.so.0', 'darwin': 'libaudiocpp.0.dylib', 'win32': 'audiocpp.dll'}
ABI_MAJOR = 0

OK = 0
ERR_OUT_OF_MEMORY = 5
ERR_CANCELLED = 8

_LOG_LEVELS = {1: logging.DEBUG, 2: logging.DEBUG, 3: logging.WARNING, 4: logging.ERROR}


class _BackendConfig(ctypes.Structure):
    _fields_ = [('backend', ctypes.c_char_p), ('device', ctypes.c_int), ('threads', ctypes.c_int)]


class _ModelConfig(ctypes.Structure):
    _fields_ = [('family_hint', ctypes.c_char_p), ('config_id', ctypes.c_char_p),
                ('weight_id', ctypes.c_char_p), ('model_spec_override', ctypes.c_char_p)]


_LOG_CALLBACK = ctypes.CFUNCTYPE(None, ctypes.c_int, ctypes.c_char_p, ctypes.c_void_p)


def runtime_dir() -> Path:
    """Where audio.cpp is: $KOKORO_AUDIOCPP_DIR, the frozen bundle's, or build/assets/audiocpp/."""
    override = (os.environ.get('KOKORO_AUDIOCPP_DIR') or '').strip()
    if override:
        return Path(os.path.expanduser(override))
    if getattr(sys, 'frozen', False):
        return Path(getattr(sys, '_MEIPASS', Path(sys.executable).parent)) / 'audiocpp'
    return _PACKAGE.parent / 'build' / 'assets' / 'audiocpp'


_lib = None
_log_callback = None  # kept alive for as long as the library may call it


def _on_log(level: int, text: bytes, _user) -> None:
    message = (text or b'').decode('utf-8', 'replace').rstrip()
    if message:
        log.log(_LOG_LEVELS.get(level, logging.DEBUG), 'audio.cpp: %s', message)


def load_library():
    """audio.cpp's C library, loaded once, with its functions typed."""
    global _lib, _log_callback
    if _lib is not None:
        return _lib
    folder = runtime_dir()
    path = folder / LIBRARY.get(sys.platform, LIBRARY['linux'])
    if not path.is_file():
        raise EngineError(f'audio.cpp is missing: no {path}')
    if sys.platform == 'win32':
        os.add_dll_directory(str(folder))
    try:
        lib = ctypes.CDLL(str(path))
    except OSError as exc:
        raise EngineError(f'could not load {path.name}: {exc}') from exc

    c = ctypes
    handle = c.POINTER(c.c_void_p)
    signatures = {
        'audiocpp_abi_version': (c.c_uint32, []),
        'audiocpp_build_version': (c.c_char_p, []),
        'audiocpp_last_error': (c.c_char_p, []),
        'audiocpp_log_set': (None, [_LOG_CALLBACK, c.c_void_p]),
        'audiocpp_registry_create': (c.c_int, [c.c_char_p, handle]),
        'audiocpp_registry_free': (None, [c.c_void_p]),
        'audiocpp_registry_family_count': (c.c_size_t, [c.c_void_p]),
        'audiocpp_registry_family': (c.c_int, [c.c_void_p, c.c_size_t, c.POINTER(c.c_char_p)]),
        'audiocpp_options_create': (c.c_void_p, []),
        'audiocpp_options_set': (c.c_int, [c.c_void_p, c.c_char_p, c.c_char_p]),
        'audiocpp_options_free': (None, [c.c_void_p]),
        'audiocpp_model_load': (c.c_int, [c.c_void_p, c.c_char_p, c.POINTER(_ModelConfig), c.c_void_p, handle]),
        'audiocpp_model_free': (None, [c.c_void_p]),
        'audiocpp_session_create': (c.c_int, [c.c_void_p, c.c_char_p, c.c_char_p, c.POINTER(_BackendConfig),
                                              c.c_void_p, handle]),
        'audiocpp_session_free': (None, [c.c_void_p]),
        'audiocpp_session_run': (c.c_int, [c.c_void_p, c.c_void_p, handle]),
        'audiocpp_request_create': (c.c_void_p, []),
        'audiocpp_request_free': (None, [c.c_void_p]),
        'audiocpp_request_set_text': (c.c_int, [c.c_void_p, c.c_char_p, c.c_char_p]),
        'audiocpp_request_set_option': (c.c_int, [c.c_void_p, c.c_char_p, c.c_char_p]),
        'audiocpp_request_set_option_array': (c.c_int, [c.c_void_p, c.c_char_p, c.POINTER(c.c_char_p),
                                                        c.c_size_t]),
        'audiocpp_result_free': (None, [c.c_void_p]),
        'audiocpp_result_audio': (c.c_int, [c.c_void_p, c.POINTER(c.POINTER(c.c_float)), c.POINTER(c.c_size_t),
                                            c.POINTER(c.c_int), c.POINTER(c.c_int)]),
    }
    for name, (restype, argtypes) in signatures.items():
        try:
            function = getattr(lib, name)
        except AttributeError as exc:
            raise EngineError(f'{path.name} has no {name}: not the build tools/build_native.py makes') from exc
        function.restype = restype
        function.argtypes = argtypes
    abi = lib.audiocpp_abi_version()
    if abi >> 16 != ABI_MAJOR:
        raise EngineError(f'{path.name} has C ABI {abi >> 16}.{(abi >> 8) & 0xFF}, the add-on needs {ABI_MAJOR}.x')
    _log_callback = _LOG_CALLBACK(_on_log)
    lib.audiocpp_log_set(_log_callback, None)
    _lib = lib
    return lib


def runtime_version() -> str:
    lib = load_library()
    abi = lib.audiocpp_abi_version()
    return f'audio.cpp {lib.audiocpp_build_version().decode()} (C ABI {abi >> 16}.{(abi >> 8) & 0xFF})'


def families() -> list[str]:
    """The model families this build of audio.cpp has; ['kokoro_tts'] for ours."""
    lib = load_library()
    registry = ctypes.c_void_p()
    _check(lib, lib.audiocpp_registry_create(None, ctypes.byref(registry)), 'registry')
    try:
        names = []
        for index in range(lib.audiocpp_registry_family_count(registry)):
            name = ctypes.c_char_p()
            _check(lib, lib.audiocpp_registry_family(registry, index, ctypes.byref(name)), 'registry')
            names.append(name.value.decode())
        return names
    finally:
        lib.audiocpp_registry_free(registry)


def _check(lib, status: int, what: str) -> None:
    if status == OK:
        return
    detail = (lib.audiocpp_last_error() or b'').decode('utf-8', 'replace')
    if status == ERR_CANCELLED:
        raise Cancelled()
    if status == ERR_OUT_OF_MEMORY:
        raise MemoryError(f'{what}: {detail}')
    raise EngineError(f'{what}: {detail}')


# ---------------------------------------------------------------------------
# Loading and synthesis
# ---------------------------------------------------------------------------
# audio.cpp's ggml contexts for Kokoro hold only tensor and graph metadata,
# but reserve 512 MB (weights) and 384, 256 and 640 MB (the predictor's
# graphs) by default. Linux and macOS overcommit; Haiku doesn't, so there the
# reservations alone take 1.8 GB.
HAIKU_ARENA_MB = 64
ARENA_OPTIONS = ('kokoro_tts.weight_context_mb', 'kokoro_tts.predictor_duration_graph_arena_mb',
                 'kokoro_tts.predictor_text_graph_arena_mb', 'kokoro_tts.predictor_tail_graph_arena_mb')


def session_options() -> dict[str, str]:
    """audio.cpp session options for this platform."""
    if sys.platform.startswith('haiku'):
        return {key: str(HAIKU_ARENA_MB) for key in ARENA_OPTIONS}
    return {}


@dataclass
class Loaded:
    lib: object
    registry: ctypes.c_void_p
    model: ctypes.c_void_p
    session: ctypes.c_void_p
    threads: int
    cpus: list[int] = field(default_factory=list)


def load(path: Path, threads: int = 0) -> Loaded:
    """Kokoro from the GGUF file at `path`, in a session on the CPU."""
    lib = load_library()
    cpus = keep_to_performance_cores()
    threads = threads if threads > 0 else default_threads()
    registry, model, session = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    options = lib.audiocpp_options_create()
    try:
        _check(lib, lib.audiocpp_registry_create(None, ctypes.byref(registry)), 'registry')
        _check(lib, lib.audiocpp_model_load(registry, str(path).encode(),
                                            ctypes.byref(_ModelConfig(b'kokoro_tts', None, None, None)),
                                            None, ctypes.byref(model)), 'loading Kokoro')
        for key, value in session_options().items():
            _check(lib, lib.audiocpp_options_set(options, key.encode(), value.encode()), 'session options')
        _check(lib, lib.audiocpp_session_create(model, b'tts', b'offline',
                                                ctypes.byref(_BackendConfig(b'cpu', 0, threads)),
                                                options, ctypes.byref(session)), 'session')
    except BaseException:
        lib.audiocpp_session_free(session)
        lib.audiocpp_model_free(model)
        lib.audiocpp_registry_free(registry)
        raise
    finally:
        lib.audiocpp_options_free(options)
    return Loaded(lib=lib, registry=registry, model=model, session=session, threads=threads, cpus=cpus)


def close(loaded: Loaded) -> None:
    loaded.lib.audiocpp_session_free(loaded.session)
    loaded.lib.audiocpp_model_free(loaded.model)
    loaded.lib.audiocpp_registry_free(loaded.registry)


def speak(loaded: Loaded, text: str, phonemes: str, voice: str, language: str, *,
          speed: float = 1.0, seed: int | None = None) -> array:
    """float32 mono samples at SAMPLE_RATE: `phonemes` (one chunk, in Kokoro's
    vocabulary) in Kokoro's `voice` (af_heart). `text` is the chunk's text and
    `language` audio.cpp's name for its language; audio.cpp checks that they
    match the voice, but speaks the phonemes."""
    lib = loaded.lib
    request = lib.audiocpp_request_create()
    result = ctypes.c_void_p()
    try:
        _check(lib, lib.audiocpp_request_set_text(request, text.encode('utf-8'), language.encode()), 'text')
        _check(lib, lib.audiocpp_request_set_option(request, b'voice_id', voice.encode()), 'voice')
        _check(lib, lib.audiocpp_request_set_option(request, b'speed', f'{float(speed):g}'.encode()), 'speed')
        if seed is not None:
            _check(lib, lib.audiocpp_request_set_option(request, b'seed', str(int(seed) & 0xFFFFFFFF).encode()),
                   'seed')
        values = (ctypes.c_char_p * 1)(phonemes.encode('utf-8'))
        _check(lib, lib.audiocpp_request_set_option_array(request, b'phonemes', values, 1), 'phonemes')
        _check(lib, lib.audiocpp_session_run(loaded.session, request, ctypes.byref(result)), 'synthesis')
        data, frames = ctypes.POINTER(ctypes.c_float)(), ctypes.c_size_t()
        rate, channels = ctypes.c_int(), ctypes.c_int()
        _check(lib, lib.audiocpp_result_audio(result, ctypes.byref(data), ctypes.byref(frames),
                                              ctypes.byref(rate), ctypes.byref(channels)), 'synthesis')
        if rate.value != SAMPLE_RATE or channels.value != 1:
            raise EngineError(f'Kokoro made {channels.value} channel(s) at {rate.value} Hz')
        out = array('f')
        out.frombytes(ctypes.string_at(data, frames.value * 4))
        return out
    finally:
        lib.audiocpp_result_free(result)
        lib.audiocpp_request_free(request)
