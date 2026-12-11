from pathlib import Path
import tempfile
import unittest
from asmr_player.library import audio_files,media_files


class MediaLibraryTests(unittest.TestCase):
    def test_audio_and_video_in_one_naturally_ordered_playlist(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            for name in ['10.MP4','2.wav','1.mp3','3.mp4','4.vtt','cover.png']:
                (root/name).touch()
            self.assertEqual([p.name for p in audio_files(root)],['1.mp3','2.wav'])
            self.assertEqual([p.name for p in media_files(root)],['1.mp3','2.wav','3.mp4','10.MP4'])
