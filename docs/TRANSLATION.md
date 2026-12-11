# Translation integration

The automatic translation target follows the interface language: `zh_CN → zh`, `ja → ja`, `en → en`. Source language remains a separate setting; choose Chinese/Japanese/English/Korean explicitly when script-based detection is ambiguous. Cues already in the target language are displayed directly.

## Installation and execution

Run `python scripts/install_luna.py` using the project's virtual environment, or use `setup.ps1 -WithTranslator`. The official binary is downloaded separately into `tools/LunaTranslator-Windows/LunaTranslator_x64/`.

Automatic translation uses `data/luna-auto/`, enabling only Google and Bing free adapters. The source project supplies no provider API keys. A supported Luna user extension adds source/target-language handling and loopback-only binding to the HTTP API. Official executable/Python files remain unchanged. The private instance disables automatic updates and seeds the first-run flag so it does not repeatedly open the documentation website.

The API listens on `127.0.0.1:22333`. If that port is occupied by another application, translation may fail; original subtitles remain visible.

## Caching and recovery

`data/subtitle-translations/` contains a phrase SQLite cache and completed target-language VTT documents keyed by source contents, engine, source language and target language. Completed cues are committed as they arrive. Switching tracks or interface language cancels stale display updates while keeping completed cache entries. Source edits invalidate the document cache; unchanged phrases remain reusable.

Existing neighboring `.zh.vtt`, `.ja.vtt` or `.en.vtt` files are preferred only for the matching target language. Legacy `luna_*.vtt` files remain Chinese-only. Existing Chinese cache entries remain usable and cannot be reused as Japanese/English translations. VTT inputs may use a BOM, cue identifiers, multiple lines and timing settings; the player extracts text and timings. Its automatic API workflow does not depend on Luna's simpler VTT file parser.

## Tagged Japanese projects

A top-level project starting with the exact `【日文版】` prefix is treated as Japanese. All nested original VTT files are scanned. Existing sidecars for the current target language are skipped. All generated language sidecars are excluded from source scans. Selecting Japanese causes already-Japanese originals to be displayed directly. No-VTT projects are skipped. Foreground playback translation takes priority over background pretranslation. Three consecutive file failures pause the batch. Reports live in `data/japanese-batches/`.

## Manual workflow

The player’s VTT button opens Luna’s UI with separate `data/luna-manual/` settings and defaults its target to the selected language. The legacy `启动字幕翻译.cmd` opens Luna directly; `VTT翻译辅助.cmd` prepares compatible single-line copies and imports translated results. Import verifies source digest, cue count and timing, then creates a new `.zh.vtt`, `.ja.vtt` or `.en.vtt` according to the language recorded when preparing the job without replacing existing files.

## Privacy

Only subtitle text requested for online translation is sent to the chosen engine. Audio, video and images are not uploaded by this integration. Caches, original subtitles and provider settings must not be attached to public issues without review.
