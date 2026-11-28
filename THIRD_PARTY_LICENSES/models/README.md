# The model

The add-on downloads Kokoro the first time a line is spoken; none of it is in
this archive. It is hexgrad's [Kokoro 82M](https://huggingface.co/hexgrad/Kokoro-82M)
v1.0 with its 54 voices, released under the Apache License 2.0
([Apache-2.0.txt](Apache-2.0.txt)), as converted to GGUF by the audio.cpp
project and published in [audio-cpp/audio.cpp-gguf](https://huggingface.co/audio-cpp/audio.cpp-gguf),
which lists it under the same licence. It is fetched at the revision
`engine.MODEL_REVISION` names (in the add-on's source, `kokoro_addon/engine.py`)
and checked against its pinned sha256.

| File | What it is | When it downloads |
|------|------------|-------------------|
| `Kokoro-82M-GGUF/kokoro-82m-bf16.gguf` (212 MB) | Kokoro 82M with its weights in bfloat16, its configuration, vocabulary and the 54 voice packs | The first line |
| `open_jtalk_dic_utf_8-1.11.tar.gz` (24 MB), Haiku only | The OpenJTalk dictionary (modified BSD), from [r9y9/open_jtalk](https://github.com/r9y9/open_jtalk/releases/tag/v1.11.1), for Japanese on Haiku | The first Japanese line |
