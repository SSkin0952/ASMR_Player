from pathlib import Path
import tempfile
import unittest

from asmr_player.library import scan_projects, audio_files, subtitle_for, natural_key, first_cover
from asmr_player.subtitles import parse_vtt, Subtitles


class LibraryTests(unittest.TestCase):
    def test_projects_cover_and_natural_audio_order(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / '项目 2'
            chapter = project / '章节'
            chapter.mkdir(parents=True)
            (root / '项目 10').mkdir()
            (chapter / '10.jpg').touch()
            (chapter / '2.JPG').touch()
            for name in ('10.mp3', '2.WAV', '1.mp3', '1.VTT', 'other.txt'):
                (chapter / name).touch()
            projects, warnings = scan_projects(root)
            self.assertEqual([p.path.name for p in projects], ['项目 2', '项目 10'])
            self.assertEqual(projects[0].cover.name, '2.JPG')
            self.assertIsNone(projects[1].cover)
            self.assertEqual([p.name for p in audio_files(chapter)], ['1.mp3', '2.WAV', '10.mp3'])
            self.assertEqual(subtitle_for(chapter / '1.mp3').name.casefold(), '1.vtt')
            self.assertIsNone(subtitle_for(chapter / '10.mp3'))
            self.assertEqual(warnings, [])


class CoverFolderOrderTests(unittest.TestCase):
    def test_04_artwork_before_05_intro_and_audio_tracklist(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ['01_正篇含SE', '04_插图', '05_介绍图']:
                (root / name).mkdir()
            tracklist = root / '01_正篇含SE' / '音轨列表.jpg'
            tracklist.touch()
            (root / '01_正篇含SE' / '01.wav').touch()
            cover = root / '04_插图' / '01_带logo.jpg'
            cover.touch()
            intro = root / '05_介绍图' / '01_故事简介.jpg'
            intro.touch()
            self.assertEqual(first_cover(root), cover)
            cover.unlink()
            self.assertEqual(first_cover(root), intro)
            intro.unlink()
            self.assertEqual(first_cover(root), tracklist)

    def test_parent_images_before_descendants_and_folder_order(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / '2目录').mkdir()
            (root / '10目录').mkdir()
            parent = root / '00.png'
            parent.touch()
            (root / '01.wav').touch()  # Project-level image wins even beside audio.
            cover = root / '2目录' / '99.png'
            cover.touch()
            (root / '10目录' / '01.jpg').touch()
            self.assertEqual(first_cover(root), parent)
            parent.unlink()
            self.assertEqual(first_cover(root), cover)
            (root / '2目录' / '3子目录').mkdir()
            nested = root / '2目录' / '3子目录' / '100.PNG'
            nested.touch()
            self.assertEqual(first_cover(root), cover)
            cover.unlink()
            self.assertEqual(first_cover(root), nested)

    def test_skip_empty_folders_and_prefer_current_level_images(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / '1空目录').mkdir()
            (root / '2有图').mkdir()
            image = root / '2有图' / '10.jpg'
            image.touch()
            parent = root / '2.png'
            parent.touch()
            (root / '10.jpg').touch()
            self.assertEqual(first_cover(root), parent)
            parent.unlink()
            self.assertEqual(first_cover(root), root / '10.jpg')
            (root / '10.jpg').unlink()
            self.assertEqual(first_cover(root), image)


class UnicodeFilenameTests(unittest.TestCase):
    def test_compatibility_digit_order(self):
        self.assertEqual(sorted(['⑩', '③', '①', '②'], key=natural_key),
                         ['①', '②', '③', '⑩'])
        self.assertLess(natural_key('音轨２'), natural_key('音轨１０'))
        self.assertLess(natural_key('音轨²'), natural_key('音轨¹⁰'))
        for name in ['③', '⑩', '²', '፫', '٣', '３', 'Ⅲ', '三', '½', '🎧③ 夜晚']:
            natural_key(name)  # Unsupported numeric symbols stay text, never crash.

    def test_special_digit_project_cover_audio_and_vtt(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ['⑩', '③', '②']:
                chapter = root / name / '③'
                chapter.mkdir(parents=True)
                (chapter / '③.jpg').touch()
                (chapter / '③.mp3').touch()
                (chapter / '③.vtt').touch()
            projects, warnings = scan_projects(root)
            self.assertEqual([p.path.name for p in projects], ['②', '③', '⑩'])
            self.assertEqual(warnings, [])
            self.assertEqual(projects[0].cover.name, '③.jpg')
            tracks = audio_files(root / '③' / '③')
            self.assertEqual([p.name for p in tracks], ['③.mp3'])
            self.assertEqual(subtitle_for(tracks[0]).name, '③.vtt')


class SubtitleTests(unittest.TestCase):
    def test_vtt_identifier_settings_markup_overlap_seek(self):
        cues = parse_vtt('\ufeffWEBVTT\n\nNOTE ignored\n00:00.000 --> 00:02.000\nno\n\n'
                         'cue-1\n00:00.100 --> 00:01.500 align:center\n<v speaker>你好 &amp; <b>世界</b></v>\n第二行\n\n'
                         '00:01.000 --> 00:02.000\n重叠\n\n'
                         '00:00:03.000 --> 00:00:04.000\n最后\n\n'
                         'broken --> nope\nignore')
        self.assertEqual(len(cues), 3)
        subs = Subtitles(cues)
        self.assertEqual(subs.at(0), '')
        self.assertEqual(subs.at(100), '你好 & 世界\n第二行')
        self.assertEqual(subs.at(1000), '你好 & 世界\n第二行\n重叠')
        self.assertEqual(subs.at(1500), '重叠')
        self.assertEqual(subs.at(2000), '')
        self.assertEqual(subs.at(3100), '最后')
        self.assertEqual(subs.at(100), '你好 & 世界\n第二行')


if __name__ == '__main__':
    unittest.main()
