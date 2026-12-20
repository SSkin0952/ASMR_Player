from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from asmr_player.subtitles import Cue, parse_vtt
from asmr_player.transcription import process_speech_batch


class Model:
    def __init__(self):
        self.calls = []

    def transcribe(self, audio, cancelled):
        self.calls.append(audio)
        if audio.stem == 'silent':
            return 'ja', []
        return 'ja', [Cue(230, 1500, 'こんにちは <テスト>')]


class Translator:
    def __init__(self, fail=False):
        self.fail = fail
        self.calls = []

    def translate(self, text, engine, source, cancelled, target):
        self.calls.append((text, source, target))
        if self.fail:
            raise RuntimeError('Offline provider')
        return '你好。'


class SpeechBatchTests(unittest.TestCase):
    def test_translation_retry_keeps_timed_original_and_existing_sidecars(self):
        with TemporaryDirectory() as temp:
            base = Path(temp)
            chapter = base / 'project/Disc 1'
            chapter.mkdir(parents=True)
            audio = chapter / '01 音声.WAV'
            audio.touch()
            existing = chapter / '02.MP3'
            existing.touch()
            existing_vtt = existing.with_suffix('.EN.VTT')
            existing_vtt.write_bytes(b'Existing user subtitle')
            model = Model()
            translator = Translator(fail=True)
            progress = []
            written = []
            process_speech_batch(
                [base / 'project'], base, translator, 'google', lambda: False,
                progress.append, written.append, model_factory=lambda _: model,
            )
            source = audio.with_name(audio.name + '.vtt')
            chinese = audio.with_name(audio.name + '.zh.vtt')
            original = source.read_bytes()
            self.assertEqual(parse_vtt(original.decode()), [Cue(230, 1500, 'こんにちは <テスト>')])
            self.assertFalse(chinese.exists())
            self.assertEqual(progress[-1].failed, 1)
            self.assertEqual(translator.calls, [('こんにちは <テスト>', 'ja', 'zh')])

            def no_second_transcription(_):
                self.fail('Retry must reuse the saved source VTT')

            translator = Translator()
            for _ in range(2):
                process_speech_batch(
                    [base / 'project'], base, translator, 'google', lambda: False,
                    progress.append, written.append, model_factory=no_second_transcription,
                )
            self.assertEqual(model.calls, [audio])
            self.assertEqual(translator.calls, [('こんにちは <テスト>', 'ja', 'zh')])
            self.assertEqual(parse_vtt(chinese.read_text(encoding='utf-8')), [Cue(230, 1500, '你好。')])
            self.assertEqual(source.read_bytes(), original)
            self.assertEqual(existing_vtt.read_bytes(), b'Existing user subtitle')

    def test_silence_does_not_create_empty_subtitles(self):
        with TemporaryDirectory() as temp:
            base = Path(temp)
            (base / 'silent.wav').touch()
            progress = []
            process_speech_batch(
                [base], base, Translator(), 'google', lambda: False, progress.append,
                lambda _: self.fail('Silence must not create a file'), model_factory=lambda _: Model(),
            )
            self.assertFalse(list(base.glob('*.vtt')))
            self.assertEqual(progress[-1].silent, 1)


    def test_clean_track_recognized_once_and_both_subtitles_reused(self):
        with TemporaryDirectory() as temp:
            base = Path(temp)
            quiet = base / '02_SEなし' / 'NoSE_Track1.wav'
            other_quiet = quiet.with_suffix('.mp3')
            effects = base / '01_SEあり' / 'Track1.mp3'
            edited = base / '03_alt' / 'Track1.wav'
            for audio in (quiet, other_quiet, effects, edited):
                audio.parent.mkdir(exist_ok=True)
                audio.touch()
            model, translator = Model(), Translator()
            notes = []
            process_speech_batch(
                [base], base / 'data', translator, 'google', lambda: False,
                notes.append, lambda _: None, model_factory=lambda _: model,
                duration_reader=lambda path: 49.5 if path == edited else 30.0,
            )
            self.assertEqual(model.calls, [quiet, edited])
            self.assertEqual(notes[-1].reused, 2)
            for suffix in ('.vtt', '.zh.vtt'):
                reference = quiet.with_name(quiet.name + suffix).read_bytes()
                self.assertEqual(effects.with_name(effects.name + suffix).read_bytes(), reference)
                self.assertEqual(other_quiet.with_name(other_quiet.name + suffix).read_bytes(), reference)

    def test_differently_named_chapters_match_only_explicit_se_pair(self):
        from asmr_player.se_versions import plan_se_reuse
        base = Path('fixture')
        quiet = base / '02_本編「SEなしWAV」' / 'Track02_1_SEなし 【WAV】.wav'
        effects = base / '01_本編「SEありWAV」' / '第2-1章 導入.wav'
        another = base / '03_おまけ' / '第2-1章 導入.wav'
        other_project = base / 'another-project'
        cross_project = other_project / effects.name
        pairs = plan_se_reuse(
            {base: [quiet, effects, another], other_project: [cross_project]},
            {}, lambda: False, duration=lambda _: 35.0,
        )
        self.assertEqual(pairs, {effects: quiet})
