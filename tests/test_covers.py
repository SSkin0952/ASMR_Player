from pathlib import Path
import tempfile
import unittest
import sys
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'_runtime'))
from PIL import Image
from asmr_player.covers import CoverStore,project_images,load_cover_thumbnail


class CoverChoiceTests(unittest.TestCase):
    def test_cover_thumbnail_cache_avoids_redecoding_original_and_tracks_edits(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);source=root/'cover.png';cache=root/'cache'
            Image.new('RGB',(300,200),'red').save(source)
            first=load_cover_thumbnail(source,cache)
            original_open=Image.open
            opened=[]
            def record(path,*args,**kwargs):
                opened.append(Path(path));return original_open(path,*args,**kwargs)
            with patch('PIL.Image.open',side_effect=record):
                second=load_cover_thumbnail(source,cache)
            self.assertNotIn(source,opened)
            self.assertEqual(first.tobytes(),second.tobytes())
            Image.new('RGB',(300,200),'blue').save(source)
            third=load_cover_thumbnail(source,cache)
            self.assertNotEqual(first.getpixel((0,0)),third.getpixel((0,0)))

    def test_images_are_recursive_natural_and_include_supported_formats(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            (root/'2插图').mkdir();(root/'10图片').mkdir()
            for name in ['.hidden.PNG','root.PNG','2插图/2.jpg','2插图/10.webp','10图片/1.GIF','10图片/2.bmp','10图片/3.tiff','notes.txt']:
                (root/name).touch()
            self.assertEqual([str(p.relative_to(root)).replace(chr(92),'/') for p in project_images(root)],
                ['.hidden.PNG','root.PNG','2插图/2.jpg','2插图/10.webp','10图片/1.GIF','10图片/2.bmp','10图片/3.tiff'])
            self.assertEqual(list(project_images(root,lambda:True)),[])

    def test_cover_survives_restart_and_project_rename_and_can_reset(self):
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp);project=base/'项目';project.mkdir()
            image=project/'image.png';Image.new('RGB',(10,20),'red').save(image)
            raw=image.read_bytes()
            settings=base/'data/project-covers.json'
            store=CoverStore(settings);store.set(project,image)
            self.assertEqual(CoverStore(settings).get(project),image.resolve())
            renamed=base/'【日文版】项目';project.rename(renamed)
            self.assertEqual(CoverStore(settings).get(renamed),(renamed/'image.png').resolve())
            self.assertEqual((renamed/'image.png').read_bytes(),raw)
            store=CoverStore(settings);store.reset(renamed)
            self.assertIsNone(CoverStore(settings).get(renamed))

    def test_outside_project_rejected_and_deleted_cover_falls_back(self):
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp);project=base/'project';project.mkdir()
            outside=base/'outside.png';outside.touch()
            store=CoverStore(base/'covers.json')
            with self.assertRaises(ValueError):store.set(project,outside)
            inside=project/'cover.png';inside.touch();store.set(project,inside)
            inside.unlink()
            self.assertIsNone(store.get(project))
