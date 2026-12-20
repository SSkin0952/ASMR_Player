"""Find time-compatible SE variants without matching across projects."""
from collections import Counter, defaultdict
from functools import lru_cache
import re
import unicodedata

from .library import subtitle_names


SE_LABEL = r'(?:se|効果音|音效|音効|環境音)'
NO_SE = re.compile(
    r'(?<![a-z])(?:no[\s_-]*se|without[\s_-]*se)(?![a-z])'
    + r'|' + SE_LABEL + r'[\s_-]*(?:なし|無し|無)(?:版|ver)?'
    + r'|無[\s_-]*' + SE_LABEL
)
WITH_SE = re.compile(
    r'(?<![a-z])with[\s_-]*se(?![a-z])'
    + r'|' + SE_LABEL + r'[\s_-]*(?:あり|有り|有|付き|つき)(?:版|ver)?'
    + r'|有[\s_-]*' + SE_LABEL
)
FORMAT_TAG = re.compile(r'[\s\[(【『]*(?:wav|mp3)(?:版)?[\s\])】』]*$')
CHAPTER = re.compile(r'^(?:特典\s*)?(?:track|tr|トラック|第)?[\s_]*(\d+)(?:\s*[-_]\s*(\d+))?')


def normalize(text):
    return unicodedata.normalize('NFKC', text).casefold()


def strip_markers(text):
    return WITH_SE.sub('', NO_SE.sub('', text))


def compact(text):
    return ''.join(char for char in text if char.isalnum())


def track_info(relative):
    parts = tuple(normalize(part) for part in (*relative.parts[:-1], relative.stem))
    if any(NO_SE.search(part) for part in parts):
        variant = 'quiet'
    elif any(WITH_SE.search(part) for part in parts):
        variant = 'effects'
    else:
        variant = None
    stem = strip_markers(parts[-1])
    title = compact(FORMAT_TAG.sub('', stem))
    number = CHAPTER.match(stem.lstrip(' _-()[]'))
    number = (int(number[1]), int(number[2] or 0)) if number else None
    folders = []
    for part in parts[:-1]:
        # Remove only numbering/format decorations from SE and format folders.
        clean = strip_markers(part)
        if NO_SE.search(part) or WITH_SE.search(part):
            clean = re.sub(r'^[\W_]*\d+[\W_]+', '', clean)
            clean = FORMAT_TAG.sub('', clean)
        key = compact(clean)
        if re.fullmatch(r'\d*(?:wav|mp3)(?:版)?', key):
            continue
        if key:
            folders.append(key)
    return variant, title, (tuple(folders), number)


def duration_seconds(audio):
    import av

    try:
        with av.open(str(audio)) as media:
            if media.duration is not None:
                return media.duration / av.time_base
    except (av.FFmpegError, OSError, ValueError):
        pass
    return None


def plan_se_reuse(tracks_by_project, subtitles_by_folder, cancelled, duration=duration_seconds):
    durations = lru_cache(maxsize=None)(duration)
    reuse = {}

    def has_original(path):
        files = subtitles_by_folder.get(path.parent, {})
        return any(name.casefold() in files for name in subtitle_names(path, False))

    def match(target, candidates):
        if not candidates or cancelled():
            return None
        target_duration = durations(target)
        if target_duration is None:
            return None
        compatible = []
        for candidate in candidates:
            if cancelled():
                return None
            seconds = durations(candidate)
            if seconds is not None and abs(seconds - target_duration) <= 1.0:
                compatible.append(candidate)
        # Multiple source tracks in a single format indicate an ambiguous pairing.
        if any(count > 1 for count in Counter(p.suffix.casefold() for p in compatible).values()):
            return None
        if compatible:
            return min(compatible, key=lambda path: (not has_original(path), path.suffix.casefold() != '.wav'))
        return None

    for project, tracks in tracks_by_project.items():
        if cancelled():
            break
        info = {audio: track_info(audio.relative_to(project)) for audio in tracks}
        quiet_by_title = defaultdict(list)
        quiet_by_chapter = defaultdict(list)
        for audio, (variant, title, chapter) in info.items():
            if variant == 'quiet':
                if title:
                    quiet_by_title[title].append(audio)
                if chapter[1] is not None:
                    quiet_by_chapter[chapter].append(audio)

        reused_groups = set()
        for audio, (variant, title, chapter) in info.items():
            if cancelled():
                return reuse
            if variant == 'quiet':
                continue
            source = match(audio, quiet_by_title.get(title))
            if source is None and variant == 'effects' and chapter[1] is not None:
                source = match(audio, quiet_by_chapter.get(chapter))
            if source is not None:
                reuse[audio] = source
                reused_groups.add(source)

        for source in reused_groups:
            # Keep one clean recording when both WAV and MP3 are present.
            for alternate in quiet_by_title.get(info[source][1], ()):
                if (alternate != source and alternate.suffix.casefold() != source.suffix.casefold()
                        and alternate not in reused_groups and match(alternate, [source])):
                    reuse[alternate] = source
    return reuse
