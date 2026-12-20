"""Generate and translate missing audio sidecars in a background batch."""
from dataclasses import dataclass, replace
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from .auto_translate import SOURCES, TranslationCancelled, translate_document
from .library import AUDIO, entries, subtitle_names
from .se_versions import plan_se_reuse
from .subtitles import Cue, parse_vtt
from .translation import render_vtt


SOURCE_NOTE = 'ASMR Player speech source='
SOURCE_HEADER = re.compile(
    r'\AWEBVTT\n\nNOTE ' + re.escape(SOURCE_NOTE) + r'(auto|[a-z]{2,3})\n\n'
)


@dataclass
class SpeechProgress:
    phase: str = 'scan'
    current: str = ''
    total: int = 0
    done: int = 0
    translated: int = 0
    silent: int = 0
    reused: int = 0
    failed: int = 0
    error: str = ''


class SpeechModel:
    def __init__(self, cache_dir):
        from faster_whisper import WhisperModel
        from faster_whisper.utils import download_model
        from huggingface_hub.errors import LocalEntryNotFoundError

        try:
            model_path = download_model('small', cache_dir=str(cache_dir), local_files_only=True)
        except LocalEntryNotFoundError:
            model_path = download_model('small', cache_dir=str(cache_dir))
        self.model = WhisperModel(
            model_path, device='cpu', compute_type='int8',
            cpu_threads=max(1, min(4, (os.cpu_count() or 2) - 1)),
        )

    def transcribe(self, audio, cancelled):
        segments, info = self.model.transcribe(
            str(audio), task='transcribe', vad_filter=True,
            vad_parameters={'threshold': 0.35}, condition_on_previous_text=False,
        )
        cues = []
        for segment in segments:
            check_cancelled(cancelled)
            text = ' '.join(segment.text.split())
            start = max(0, round(segment.start * 1000))
            end = round(segment.end * 1000)
            if text and end > start:
                cues.append(Cue(start, end, text))
        check_cancelled(cancelled)
        return info.language, sorted(cues, key=lambda cue: (cue.start, cue.end))


def check_cancelled(cancelled):
    if cancelled():
        raise TranslationCancelled()


def pending_audio(audio, subtitles):
    """Accept untouched audio, or resume only our own unfinished sidecars."""
    chinese = {name.casefold() for name in subtitle_names(audio, target='zh')}
    known = chinese | {
        name.casefold()
        for target in ('ja', 'en')
        for name in subtitle_names(audio, target=target)
    }
    matched = known.intersection(subtitles)
    if not matched:
        return None, None
    original = subtitles.get((audio.name + '.vtt').casefold())
    translated_chinese = chinese - {
        name.casefold() for name in subtitle_names(audio, prefer_translation=False)
    }
    if original is not None and not translated_chinese.intersection(subtitles):
        with original.open(encoding='utf-8-sig') as file:
            header = file.read(128)
        match = SOURCE_HEADER.match(header)
        if match:
            return original, match.group(1)
    return None  # User-provided subtitles or an already translated track.


def vtt_files(children):
    return {p.name.casefold(): p for p in children
            if p.suffix.casefold() == '.vtt' and p.is_file()}


def collect_audio(projects, cancelled, on_error, tracks_by_project=None, subtitles_by_folder=None):
    pending = []
    folders = [(project, project) for project in reversed(projects)]
    while folders:
        check_cancelled(cancelled)
        project, folder = folders.pop()
        try:
            children = entries(folder)
            subtitles = vtt_files(children)
            if subtitles_by_folder is not None:
                subtitles_by_folder[folder] = subtitles
            folders.extend((project, p) for p in reversed(children) if p.is_dir())
            for child in children:
                check_cancelled(cancelled)
                if child.suffix.casefold() in AUDIO and child.is_file():
                    if tracks_by_project is not None:
                        tracks_by_project.setdefault(project, []).append(child)
                    try:
                        if pending_audio(child, subtitles) is not None:
                            pending.append(child)
                    except (OSError, UnicodeError) as exc:
                        on_error(exc)
        except OSError as exc:
            on_error(exc)
    return pending


def write_sidecar(path, text):
    """Publish a complete file and fail if an existing sidecar owns the name."""
    with NamedTemporaryFile(mode='w', encoding='utf-8', newline='\n',
                            dir=path.parent, suffix='.tmp', delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(text)
            stream.close()
            if os.name == 'nt':
                temporary.rename(path)
            else:
                os.link(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def read_reusable_subtitles(audio):
    """Prefer a matching original and, when present, the same-timed Chinese file."""
    files = vtt_files(entries(audio.parent))
    originals = subtitle_names(audio, prefer_translation=False)
    original = next((files[name.casefold()] for name in originals if name.casefold() in files), None)
    if original is None:
        return None
    text = original.read_text(encoding='utf-8-sig')
    cues = parse_vtt(text)
    if not cues:
        return None
    marker = SOURCE_HEADER.match(text)
    original_text = text if marker else render_vtt(cues, SOURCE_NOTE + 'auto')
    translated_names = [name for name in subtitle_names(audio) if name not in originals]
    for name in translated_names:
        translated = files.get(name.casefold())
        if translated is not None:
            translated_text = translated.read_text(encoding='utf-8-sig')
            expected = [(cue.start, cue.end) for cue in cues]
            if [(cue.start, cue.end) for cue in parse_vtt(translated_text)] == expected:
                return original_text, translated_text, marker[1] if marker else 'auto'
    return original_text, None, marker[1] if marker else 'auto'


def prioritize_sources(audio_files, reuse):
    pending = set(audio_files)
    ordered = {audio: None for audio in audio_files if audio in reuse and reuse[audio] not in pending}
    dependents = {}
    for audio in audio_files:
        source = reuse.get(audio)
        if source in pending:
            dependents.setdefault(source, []).append(audio)
    for audio in audio_files:
        source = reuse.get(audio, audio)
        if source in pending:
            ordered[source] = None
            ordered.update(dict.fromkeys(dependents.get(source, ())))
        ordered[audio] = None
    return ordered



def simplify_chinese(text):
    from ctypes import WinDLL, WinError, create_unicode_buffer, c_void_p
    from ctypes import wintypes

    map_string = WinDLL('kernel32', use_last_error=True).LCMapStringEx
    map_string.argtypes = (
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.LPCWSTR, wintypes.INT,
        wintypes.LPWSTR, wintypes.INT, c_void_p, c_void_p, wintypes.LPARAM,
    )
    map_string.restype = wintypes.INT
    flags = 0x02000000  # LCMAP_SIMPLIFIED_CHINESE
    length = map_string('zh-CN', flags, text, -1, None, 0, None, None, 0)
    if not length:
        raise WinError()
    result = create_unicode_buffer(length)
    if not map_string('zh-CN', flags, text, -1, result, length, None, None, 0):
        raise WinError()
    return result.value


def process_speech_batch(projects, data_home, client, engine, cancelled,
                         on_progress, on_written, model_factory=SpeechModel, *, duration_reader=None):
    state = SpeechProgress()
    model = None

    def emit(phase):
        state.phase = phase
        on_progress(replace(state))

    def failure(exc):
        state.failed += 1
        state.error = str(exc)

    emit('scan')
    try:
        tracks_by_project, subtitles_by_folder = {}, {}
        audio_files = collect_audio(projects, cancelled, failure, tracks_by_project, subtitles_by_folder)
        state.total = len(audio_files)
        if audio_files:
            emit('pair')
            options = {} if duration_reader is None else {'duration': duration_reader}
            reuse = plan_se_reuse(tracks_by_project, subtitles_by_folder, cancelled, **options)
        else:
            reuse = {}
        check_cancelled(cancelled)
        for audio in prioritize_sources(audio_files, reuse):
            check_cancelled(cancelled)
            state.current = audio.name
            try:
                siblings = vtt_files(entries(audio.parent))
                job = pending_audio(audio, siblings)
                if job is None:
                    state.done += 1
                    continue
                original, language = job
                translated_copy = None
                if original is None and audio in reuse:
                    donor = reuse[audio]
                    try:
                        available = read_reusable_subtitles(donor)
                    except (OSError, UnicodeError, ValueError):
                        available = None
                    if available is not None:
                        emit('reuse')
                        original_text, translated_copy, language = available
                        original = audio.with_name(audio.name + '.vtt')
                        check_cancelled(cancelled)
                        write_sidecar(original, original_text)
                        state.reused += 1
                        on_written(audio)
                if original is None:
                    if model is None:
                        emit('model')
                        model = model_factory(data_home / 'whisper-models')
                    check_cancelled(cancelled)
                    emit('transcribe')
                    language, cues = model.transcribe(audio, cancelled)
                    if not cues:
                        state.silent += 1
                        state.done += 1
                        continue
                    check_cancelled(cancelled)
                    if pending_audio(audio, vtt_files(entries(audio.parent))) != (None, None):
                        state.done += 1
                        continue
                    original = audio.with_name(audio.name + '.vtt')
                    write_sidecar(original, render_vtt(cues, SOURCE_NOTE + language))
                    on_written(audio)
                cues = parse_vtt(original.read_text(encoding='utf-8-sig'))
                if not cues:
                    raise ValueError(str(original))
                if translated_copy is None:
                    emit('translate')
                    source = language if language in SOURCES.values() else 'auto'
                    result = translate_document(
                        original, cues, data_home, client, engine, source,
                        cancelled=cancelled, target='zh',
                    )
                    translated_copy = result.read_text(encoding='utf-8') if result else render_vtt(cues)
                check_cancelled(cancelled)
                if pending_audio(audio, vtt_files(entries(audio.parent))) is None:
                    state.done += 1
                    continue
                chinese = audio.with_name(audio.name + '.zh.vtt')
                text = simplify_chinese(translated_copy) if os.name == 'nt' else translated_copy
                write_sidecar(chinese, text)
                on_written(audio)
                state.translated += 1
            except TranslationCancelled:
                raise
            except Exception as exc:
                failure(exc)
                # A failed model installation/download affects all new transcriptions.
                if state.phase == 'model':
                    emit('error')
                    return
            state.done += 1
        emit('complete')
    except TranslationCancelled:
        emit('cancelled')
    except Exception as exc:
        failure(exc)
        emit('error')
