# ASMR Player

[简体中文](README.zh-CN.md) · **English** · [日本語](README.ja.md)

A Windows desktop media library for folder-based audio projects, floating VTT subtitles, optional subtitle translation and fullscreen artwork. The interface switches live between **Chinese, English and Japanese**.

## Features

- Treat each top-level library folder as a project; browse nested folders and naturally ordered WAV / MP3 / MP4 episodes.
- Automatically discover covers, or choose a cover/background from a draggable, scrollable image gallery.
- Show draggable, always-on-top VTT subtitles while the player is in the background or minimized. Customize font/size and toggle with `Ctrl+Alt+S`.
- Play MP4 inside the player. External and embedded subtitles are disabled during video playback; audio subtitle preferences return afterward.
- Display project artwork during audio playback; enter/exit image-only fullscreen, change the background, and retain floating subtitles above it.
- Optionally translate foreign VTT text into the **selected interface language (Chinese, Japanese or English)** through a separate LunaTranslator process. Reuse local translations and pretranslate projects prefixed `【日文版】`.
- Cache library information and thumbnails, remember playback position and keep original media/subtitles unchanged.

## Requirements

- Windows 10/11, 64-bit.
- Python **3.10–3.12 x64**, with Tkinter. Python 3.13+ is currently unsupported because the audio backend uses `audioop`.
- Optional: Internet access and LunaTranslator for automatic translation. Online translation sends subtitle text to the chosen provider; audio and images stay local.

This repository is a **source distribution**. It does not contain Python wheels, third-party executables, user libraries or prebuilt application binaries.

## Quick start

Download/extract this repository, then run in PowerShell from its folder:

```powershell
.\setup.ps1
.\start.cmd
```

Or install manually without activating the environment:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe run.py
```

Select the language using the top-right language button. The selection is saved, and switching does not restart playback. Filenames and paths stay unchanged. When automatic translation is enabled, subtitles are translated into the selected interface language without changing their source files.

## Library layout

```text
Library/
  Project A/
    Artwork/cover.png
    Chapter 1/
      01.wav
      01.vtt
      02.mp3
      02.mp3.vtt
    Videos/demo.mp4
  【日文版】Project B/
    Audio/01.wav
    Audio/01.wav.vtt
```

Choose **Library folder → Browse**. Enter a project, then a media folder to start playback. Autoplay continues within that folder and stops at its end. Filesystem links and reparse points are not traversed.

The player matches `track.vtt` and `track.wav.vtt` / `track.mp3.vtt`. Matching `.zh.vtt`, `.ja.vtt` or `.en.vtt` translations take priority for the selected language; legacy `luna_*.vtt` files are Chinese-only. VTT must be UTF-8; text/timing are displayed, while rich positioning/styling is ignored.

## Artwork and shortcuts

Inside a project, use **Cover** for its library cover or **Background** for an independent audio-playback image. Use **Artwork** to turn the image effect on/off. **Image view**, a double-click on the image, or `F11` enters image fullscreen; `Esc` / `F11` exits. Changes are stored locally.

| Action | Shortcut |
| --- | --- |
| Pause / resume | Space |
| Seek backward / forward | Left / Right, 5 seconds |
| Fullscreen or image view | F11 |
| Exit fullscreen / image view | Esc |
| Show / hide floating subtitles, also in background | Ctrl+Alt+S |

## Optional translation

```powershell
.\setup.ps1 -WithTranslator
# Or, after the normal setup:
.venv\Scripts\python.exe scripts\install_luna.py
```

The installer downloads the official [LunaTranslator](https://github.com/HIllya51/LunaTranslator) Windows archive into ignored `tools/`, records its SHA-256, and preserves the official program files. Translation uses a separate loopback-only service on `127.0.0.1:22333` and a user extension.

Enable **Auto-translate subtitles**, select Google or Bing, and choose the source language if automatic script detection is ambiguous. The translation target follows the interface language: Chinese → Simplified Chinese, Japanese → Japanese, English → English. Switching languages cancels old subtitle work and loads the matching cache; cues already in the target language remain unchanged. Until a cue is ready, or if a provider fails, the original remains visible. Provider availability/rate limits can change.

Tagged `【日文版】` projects are recursively scanned for VTT and pretranslated as Japanese. Projects without VTT are skipped; pause/resume is available. TXT/PDF scripts and audio transcription are not part of this workflow. See [translation details](docs/TRANSLATION.md).

### Generate subtitles from audio

Install the optional recognition engine with `.\setup.ps1 -WithSpeech -WithTranslator`. In **Tools**, choose **Generate subtitles** to process the projects shown on the library shelf, or the project you are browsing. Faster-whisper runs locally on the CPU and downloads its multilingual model on first use. It saves time-coded source subtitles as `track.wav.vtt` and LunaTranslator saves Simplified Chinese as `track.wav.zh.vtt`. Existing subtitles are preserved. If translation fails, run the batch again from the same project to reuse its saved transcript. Compatible sound-effects variants in the same project reuse subtitles from the recording without effects.


## Local data and privacy

`data/` stores settings, library indexes, thumbnails, custom artwork choices and translation caches. It is ignored by Git. The source archive excludes local paths, media, downloaded tools and runtime caches. Optional manual VTT import creates a separate subtitle for the job’s selected language without overwriting the original.

## Development

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe scripts\check_i18n_gui.py
```

Unit tests are offline and do not need LunaTranslator. Additional GUI checks generate neutral temporary fixtures; selected video checks require `ffmpeg` on PATH. Live translation checks contact an online provider and are opt-in. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License and release

[GPL-3.0-or-later](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md). Source packaging and upload instructions are in [docs/RELEASING.md](docs/RELEASING.md). No repository URL or published release is assumed in this source checkout.
