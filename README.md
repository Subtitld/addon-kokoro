# Kokoro 82M add-on for Subtitld

The light end of Subtitld's TTS catalog. Apache-2.0,
[hexgrad/Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M): a 212 MB
model, about twice as fast as real time on a midrange CPU, no GPU required.
On Linux, macOS, Windows and Haiku.

## Voices and languages

54 preset voices spread across 9 languages:

- **English (American)** — Heart (default), Alloy, Aoede, Bella, Jessica,
  Kore, Nicole, Nova, River, Sarah, Sky (female); Adam, Echo, Eric,
  Fenrir, Liam, Michael, Onyx, Puck, Santa (male).
- **English (British)** — Alice, Emma, Isabella, Lily; Daniel, Fable,
  George, Lewis.
- **Japanese** — Alpha, Gongitsune, Nezumi, Tebukuro, Kumo.
- **Mandarin** — Xiaobei, Xiaoni, Xiaoxiao, Xiaoyi; Yunjian, Yunxi,
  Yunxia, Yunyang.
- **Spanish** — Dora; Alex, Santa.
- **French** — Siwis.
- **Hindi** — Alpha, Beta; Omega, Psi.
- **Italian** — Sara; Nicola.
- **Brazilian Portuguese** — Dora; Alex, Santa.

Voice cloning is **not supported** — Kokoro doesn't have an audio
encoder path. Use Coqui XTTS, Qwen3-TTS, or F5-TTS for cloning.

## How it runs

The text is turned into phonemes by [misaki](https://github.com/hexgrad/misaki),
the G2P Kokoro was trained with, exactly as upstream's `kokoro` pipeline does
(`kokoro_addon/g2p.py`): misaki's lexicons and spaCy for English, with
eSpeak NG for unknown words; eSpeak NG for Spanish, French, Hindi, Italian and
Portuguese; misaki's pinyin G2P for Chinese; misaki's cutlet G2P (fugashi with
unidic-lite) for Japanese, or on Haiku, which has neither, misaki's
pyopenjtalk G2P. Text longer than Kokoro takes at once (510 phonemes) is
spoken in chunks, split at sentences and then clauses.

The phonemes are spoken by [audio.cpp](https://github.com/0xShug0/audio.cpp)
(Apache-2.0), a ggml runtime, through its C API: `tools/build_native.py`
builds it with only Kokoro in. Up to 26.11.2 the add-on ran the `kokoro`
package on PyTorch; the voices, languages and pronunciation are the same, the
bundle is half the size, and nothing of PyTorch is in it.

## Building

```bash
pip install -e '.[build,dev]'
python tools/build_native.py     # audio.cpp; Linux releases: tools/build_linux.sh
pytest -q                        # KOKORO_TEST_MODEL=.../kokoro-82m-bf16.gguf for the model tests
pyinstaller pyinstaller.spec --noconfirm
dist/kokoro-addon/kokoro-addon --self-test
```

The release workflow does the same on Linux (in an AlmaLinux 8 container, for
glibc 2.28), macOS and Windows for a tag `v<version>` matching
`manifest.json`, then installs each archive the way Subtitld does and fails
if the frozen add-on can't speak a line in each of the nine languages.

On Haiku the add-on runs on HaikuPorts' Python 3.14, unfrozen, with spaCy,
numpy, espeak-ng and pyopenjtalk from Haiku packages (some from
hpkg.subtitld.org) and audio.cpp built on Haiku; see `tools/build_haiku.py`.

spaCy's English model (`en_core_web_sm`, MIT) is part of the bundle. Before
26.11.1 it wasn't: misaki then asked spaCy to download it on the first English
line, spaCy ran `sys.executable -m pip`, which in a frozen add-on is the
add-on itself, and the line never finished. The add-on refuses any such
download, and keeps stdout for protocol frames only.

## Model storage

The model is *not* bundled: on the first line the add-on downloads Kokoro 82M
as audio.cpp's GGUF (`kokoro-82m-bf16.gguf`, 212 MB, with all 54 voices) from
[audio-cpp/audio.cpp-gguf](https://huggingface.co/audio-cpp/audio.cpp-gguf)
at a pinned revision, checks its sha256, and keeps it in Subtitld's model
cache (`kokoro/Kokoro-82M-GGUF/`). On Haiku the first Japanese line also
fetches the OpenJTalk dictionary (24 MB).

## License

Wrapper code: Apache-2.0. Kokoro 82M weights: Apache-2.0 — commercial
use is permitted, no extra license needed. audio.cpp: Apache-2.0, with ggml,
cJSON and libyaml (MIT).

Bundled text front ends: misaki (Apache-2.0), spaCy and en_core_web_sm (MIT),
espeak-ng (GPL-3.0, through espeakng_loader), phonemizer (GPL-3.0), fugashi
(MIT) with MeCab (BSD-3-Clause, chosen from its BSD/GPL/LGPL triple licence)
and unidic-lite (MIT; the UniDic 2.1.2 dictionary in it is BSD-3-Clause),
pyopenjtalk (MIT), jieba (MIT), pypinyin (MIT) and cn2an (MIT). Every archive
carries the notices in `THIRD_PARTY_LICENSES/`.
