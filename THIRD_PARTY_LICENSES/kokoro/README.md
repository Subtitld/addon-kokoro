# kokoro

`kokoro_addon/g2p.py` adapts the text half of `KPipeline` from hexgrad's
[kokoro](https://github.com/hexgrad/kokoro) 0.9.4 (Apache-2.0, `LICENSE` here):
which misaki G2P each language uses, and how text is split into chunks of at
most 510 phonemes. The model itself runs in audio.cpp, not in this code.
