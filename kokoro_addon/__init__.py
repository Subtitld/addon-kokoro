"""Kokoro add-on for Subtitld.

Copyright 2026 Subtitld contributors
SPDX-License-Identifier: Apache-2.0

The package exists so the entry point can run both from source
(`python -m kokoro_addon`) and as the frozen PyInstaller binary
(`bin/kokoro-addon`).
"""

__version__ = '26.11.2'
ADDON_ID = 'kokoro'
PROTOCOL_VERSION = 1
