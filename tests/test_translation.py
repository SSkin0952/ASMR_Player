from pathlib import Path
import tempfile
import unittest
from asmr_player.translation import prepare_vtt, import_translation
from asmr_player.library import subtitle_for


class TranslationTests(unittest.TestCase):
    def test_double_extension_luna_and_chinese_priority(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            audio = root / '01.mp3'
            original = root / '01.mp3.VTT'; original.touch()
            self.assertEqual(subtitle_for(audio), original)
            luna = root / 'luna_01.mp3.vtt'; luna.touch()
            self.assertEqual(subtitle_for(audio), luna)
            chinese = root / '01.zh.vtt'; chinese.touch()
            self.assertEqual(subtitle_for(audio), chinese)
            self.assertEqual(subtitle_for(audio, prefer_translation=False), original)

    def test_multiline_prepare_and_import_preserves_source_and_timing(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / '01.wav.vtt'
            text = '\ufeffWEBVTT\n\ncue1\n00:00.000 --> 00:01.500 align:center\nこんにちは\nこんばんは\n\n'
            source.write_text(text, encoding='utf-8')
            prepared = prepare_vtt(source, root / 'jobs')
            normalized = prepared.read_text(encoding='utf-8')
            self.assertEqual(normalized, 'WEBVTT\n\n00:00:00.000 --> 00:00:01.500\nこんにちは こんばんは\n')
            translated = prepared.with_name('luna_' + prepared.name)
            translated.write_text(normalized.replace('こんにちは こんばんは', '你好 晚上好'), encoding='utf-8')
            result = import_translation(translated)
            self.assertEqual(result, source.with_name('01.wav.zh.vtt').resolve())
            self.assertEqual(source.read_text(encoding='utf-8'), text)
            self.assertTrue(subtitle_for(root / '01.wav').samefile(result))
            with self.assertRaises(FileExistsError): import_translation(translated)
            result.unlink()
            translated.write_text(normalized.replace('01.500', '02.500'), encoding='utf-8')
            with self.assertRaises(ValueError): import_translation(translated)
            self.assertFalse(result.exists())


class TargetSidecarTests(unittest.TestCase):
    def test_sidecars_follow_selected_language(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);audio=root/'track.wav';original=root/'track.vtt'
            for name in ('track.vtt','track.zh.vtt','track.ja.vtt','track.en.vtt','luna_track.vtt'):
                (root/name).write_text('WEBVTT',encoding='utf-8')
            for target in ('zh','ja','en'):
                self.assertEqual(subtitle_for(audio,target=target).name,'track.'+target+'.vtt')
            (root/'track.en.vtt').unlink()
            self.assertEqual(subtitle_for(audio,target='en'),original)


class ManualTargetTests(unittest.TestCase):
    def test_manual_job_remembers_its_target_language(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);source=root/'track.vtt'
            raw='WEBVTT\n\n00:00.000 --> 00:01.000\n你好。'
            source.write_text(raw,encoding='utf-8')
            for language,text in [('ja','こんにちは。'),('en','Hello.')]:
                prepared=prepare_vtt(source,root/'jobs',target=language)
                output=prepared.with_name('luna_'+prepared.name)
                output.write_text(prepared.read_text(encoding='utf-8').replace('你好。',text),encoding='utf-8')
                imported=import_translation(output)
                self.assertEqual(imported.name,'track.'+language+'.vtt')
            self.assertEqual(source.read_text(encoding='utf-8'),raw)
