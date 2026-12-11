# Local validation

Verified on Windows x64, CPython 3.10, 2026-12-11.

- Installed requirements.txt into a new virtual environment.
- Extracted the source archive into a separate directory without the portable runtime, local library data or downloaded LunaTranslator.
- All 32 offline unit tests passed there.
- Live GUI checks passed: Chinese/English/Japanese switching and persistence, cover dialog localization, unchanged media names/subtitle payloads, MP4 rendering and subtitle suppression, mixed-media autoplay, audio artwork fullscreen and overlay restoration.
- Optional Luna installation was checked against the existing official archive, including its recorded SHA-256. Official program code is retained and integration uses user configuration.
- Python syntax compilation passed.

The GitHub workflow defines Windows Python 3.10/3.11/3.12 jobs. Those remote jobs have not run as part of local preparation. Live online translation availability is outside the offline suite.
