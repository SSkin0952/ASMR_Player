# Third-party notices

ASMR Player source is offered under GPL-3.0-or-later. Third-party components retain their own licenses; their executables, wheels and source checkouts are not included in this repository or its source archive.

| Component | Use | Upstream license / source |
| --- | --- | --- |
| Python / Tkinter | Runtime and Windows interface | PSF / Tcl-Tk licenses — https://www.python.org/ |
| Pillow | Image loading and previews | HPND and bundled component notices — https://python-pillow.github.io/ |
| miniaudio Python bindings | Streaming audio | MIT — https://github.com/irmen/pyminiaudio |
| FFPyPlayer | Video decoding and synchronization | LGPL-3.0 — https://github.com/matham/ffpyplayer |
| FFmpeg / SDL in FFPyPlayer wheels | Native media dependencies | Build-dependent upstream licenses; see the installed wheel's notices |
| faster-whisper (optional) | Offline speech recognition | MIT — https://github.com/SYSTRAN/faster-whisper |
| LunaTranslator (optional) | Local translation service | GPL-3.0 — https://github.com/HIllya51/LunaTranslator |

The Luna integration is a separate user extension under `data/luna-auto/copyed/` at runtime. It keeps the official Luna program files unchanged. Google/Bing service availability and terms are controlled by their providers. No provider credentials or third-party API keys are supplied by this repository.

Before publishing a binary bundle, review and include the licenses, notices and source obligations of the exact native builds being redistributed. The prepared release is a source archive only.
