# Contributing

Use Windows and 64-bit Python 3.10–3.12. Run `./setup.ps1`, then:

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Keep source files UTF-8. Add matching entries to all three `asmr_player/locales/*.json` catalogs for UI changes. Do not translate filenames, library paths or subtitle payloads when changing UI language.

GUI checks in `scripts/check_*.py` generate neutral temporary fixtures. Video checks need `ffmpeg` on PATH. `check_auto_translation.py` additionally needs optional LunaTranslator and sends neutral sample text to the selected online engine; do not run it as an offline unit test.

User media, settings, translation databases, downloaded tools and dependency binaries stay outside Git. Original media and subtitles must remain unchanged. Include a short problem/behavior description and validation in pull requests.
