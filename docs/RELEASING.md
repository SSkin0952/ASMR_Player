# Preparing and uploading a source release

## Local validation

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe -m compileall -q asmr_player
.venv\Scripts\python.exe scripts\check_i18n_gui.py
```

GUI/audio/video/live-translation checks require an interactive Windows desktop and their documented optional dependencies. CI runs offline unit tests on Python 3.10, 3.11 and 3.12; local verification must state which interpreter was actually used.

## Create the source ZIP

After reviewing/staging the intended files:

```powershell
git add .
python scripts\build_source_release.py
```

The builder uses Git-tracked paths, rejects private/runtime/media directories, checks for personal absolute user paths and oversized files, and writes:

- `dist/ASMR-Player-<version>-source.zip`
- Its `.zip.sha256` checksum.

The ZIP has one `ASMR-Player/` top-level folder and contains no `.git`, dependency wheels, Luna checkout/binary, user media, settings or caches. Keep the local ignored folders when preparing updates.

## Upload to GitHub

Create an empty repository named `ASMR-Player` in the intended account. Review its visibility and this project's GPL-3.0-or-later license before publishing. For an already committed local repository:

```powershell
git remote add origin https://github.com/YOUR_ACCOUNT/ASMR-Player.git
git push -u origin main
```

Replace `YOUR_ACCOUNT` with the intended account. The preparation workflow does not create a remote repository or publish code. For a browser upload, extract the source ZIP and upload its contents, rather than the entire local running installation.

Binary releases need a separate build/redistribution review for Python, codec libraries, LunaTranslator and their exact licenses. Do not relabel this source archive as a standalone executable.
