# Translation integration

The target language is Simplified Chinese. Interface language and translation source language are separate settings.

## Installation and execution

Run `python scripts/install_luna.py` using the project's virtual environment, or use `setup.ps1 -WithTranslator`. The official binary is downloaded separately into `tools/LunaTranslator-Windows/LunaTranslator_x64/`.

Automatic translation uses `data/luna-auto/`, enabling only Google and Bing free adapters. The source project supplies no provider API keys. A supported Luna user extension adds source-language handling and loopback-only binding to the HTTP API. Official executable/Python files remain unchanged. The private instance disables automatic updates and seeds the first-run flag so it does not repeatedly open the documentation website.

The API listens on `127.0.0.1:22333`. If that port is occupied by another application, translation may fail; original subtitles remain visible.

## Caching and recovery

`data/subtitle-translations/` contains a phrase SQLite cache and completed Chinese VTT documents keyed by source contents, engine and language. Completed cues are committed as they arrive. Switching tracks cancels stale display updates while keeping completed cache entries. Source edits invalidate the document cache; unchanged phrases remain reusable.

Existing neighboring `.zh.vtt` and `luna_*.vtt` files are preferred before automatic translation. VTT inputs may use a BOM, cue identifiers, multiple lines and timing settings; the player extracts text and timings. Its automatic API workflow does not depend on Luna's simpler VTT file parser.

## Tagged Japanese projects

A top-level project starting with the exact `【日文版】` prefix is treated as Japanese. All nested original VTT files are scanned. Existing Chinese sidecars are skipped. No-VTT projects are skipped. Foreground playback translation takes priority over background pretranslation. Three consecutive file failures pause the batch. Reports live in `data/japanese-batches/`.

## Manual workflow

`启动字幕翻译.cmd` opens Luna's normal UI; `VTT翻译辅助.cmd` prepares compatible single-line copies and imports translated results. Import verifies source digest, cue count and timing, then creates a new `.zh.vtt` without replacing existing files.

## Privacy

Only subtitle text requested for online translation is sent to the chosen engine. Audio, video and images are not uploaded by this integration. Caches, original subtitles and provider settings must not be attached to public issues without review.
