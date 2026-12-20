from dataclasses import dataclass
from pathlib import Path
import os
import re
import unicodedata
import time

AUDIO = {'.wav', '.mp3'}
VIDEO = {'.mp4'}
MEDIA = AUDIO | VIDEO


def natural_key(value):
    # Normalize only the sort key: circled/full-width/superscript digits become
    # decimal digits, while actual filesystem names remain untouched.
    normalized = unicodedata.normalize('NFKC', str(value))
    # isdigit() also accepts characters such as Ethiopic digits that int()
    # cannot parse. Only Unicode decimal runs may be converted to integers.
    return tuple((1, int(p)) if p.isdecimal() else (0, p.casefold())
                 for p in re.split(r'(\d+)', normalized))


def entries(directory):
    return sorted((p for p in Path(directory).iterdir()
                   if not p.name.startswith('.') and not p.is_symlink()
                   and not (getattr(p.stat(), 'st_file_attributes', 0) & 0x400)),
                  key=lambda p: natural_key(p.name))


def audio_files(directory):
    return [p for p in entries(directory) if p.is_file() and p.suffix.lower() in AUDIO]


def media_files(directory):
    return [p for p in entries(directory) if p.is_file() and p.suffix.lower() in MEDIA]


@dataclass
class Project:
    path: Path
    cover: Path | None
    has_vtt: bool = False


class ScanCancelled(Exception):
    pass


def first_cover(directory, visit=None):
    # Current-level artwork wins. Only descend when this level has no cover.
    # Among descendants, mixed audio/track-list folders remain fallback choices.
    def find(current, allow_audio, is_root=False):
        if visit: visit(current)
        try:
            children = entries(current)
        except OSError:
            return None
        has_audio = any(p.is_file() and p.suffix.lower() in AUDIO for p in children)
        if is_root or allow_audio or not has_audio:
            for child in children:
                if child.is_file() and child.suffix.lower() in {'.jpg', '.jpeg', '.png'}:
                    return child
        for child in children:
            if child.is_dir():
                found = find(child, allow_audio)
                if found:
                    return found
        return None
    return find(directory, False, True) or find(directory, True, True)


def project_has_vtt(directory, visit):
    folders = [directory]
    while folders:
        folder = folders.pop()
        visit(folder)
        try:
            children = entries(folder)
        except OSError:
            continue
        for child in children:
            if child.suffix.casefold() == '.vtt' and child.is_file():
                return True
            if child.is_dir():
                folders.append(child)
    return False


def scan_projects(directory, progress=None, cancelled=lambda: False):
    projects, warnings = [], []
    if cancelled(): raise ScanCancelled()
    directory=Path(directory).resolve()
    folders = [p for p in entries(directory) if p.is_dir()]
    total = len(folders)
    if progress: progress(0, total, '准备扫描')
    last_detail = 0.0
    for index, p in enumerate(folders):
        def visit(current):
            nonlocal last_detail
            if cancelled(): raise ScanCancelled()
            now = time.monotonic()
            if progress and now - last_detail >= 0.1:
                progress(index, total, str(Path(current).relative_to(directory)))
                last_detail = now
        visit(p)
        try:
            projects.append(Project(p, first_cover(p, visit), project_has_vtt(p, visit)))
        except OSError as exc:
            warnings.append(f'{p.name}: {exc}')
        if progress: progress(index + 1, total, p.name)
    if cancelled(): raise ScanCancelled()
    return projects, warnings


def subtitle_names(audio, prefer_translation=True, target='zh'):
    audio = Path(audio)
    originals = [audio.with_suffix('.vtt').name, audio.name + '.vtt']
    translated = [audio.stem + '.'+target+'.vtt', audio.name + '.'+target+'.vtt']
    if target=='zh':translated += ['luna_' + name for name in originals]
    return translated + originals if prefer_translation else originals


def subtitle_for(audio, prefer_translation=True, target='zh'):
    audio = Path(audio)
    names = subtitle_names(audio, prefer_translation, target)
    files = {p.name.casefold(): p for p in entries(audio.parent)
             if p.is_file() and p.suffix.lower() == '.vtt'}
    for name in names:
        if name.casefold() in files:
            return files[name.casefold()]
    return None


def is_japanese_project(path, library):
    if not library: return False
    try:
        relative = Path(path).resolve().relative_to(Path(library).resolve())
        return bool(relative.parts) and relative.parts[0].startswith('【日文版】')
    except (OSError, ValueError):
        return False
