from pathlib import Path
import tempfile
import unittest
from asmr_player.batch_translate import find_japanese_vtts, run_japanese_batch
from asmr_player.library import is_japanese_project
from asmr_player.auto_translate import cached_document
from asmr_player.subtitles import parse_vtt


class Client:
    def __init__(self, fail=False): self.calls=[]; self.fail=fail
    def translate(self,text,engine,source,cancelled,target='zh'):
        self.calls.append((text,engine,source,target))
        if self.fail: raise RuntimeError('provider offline')
        return {'zh':'你好，欢迎回来。','en':'Welcome back.','ja':'こんにちは。'}[target]


class BatchTests(unittest.TestCase):
    def test_nested_prefix_scan_translate_cache_and_existing_sidecar(self):
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp);root=base/'library'
            nested=root/'【日文版】项目'/'二级'/'三级'
            nested.mkdir(parents=True)
            (root/'未标记').mkdir()
            (root/'【日文版】无字幕').mkdir()
            raw='WEBVTT\n\n00:00.000 --> 00:05.000\nこんにちは。\n'
            for name in ['01.mp3.vtt','02.wav.vtt','luna_03.vtt','04.zh.vtt','05.vtt']:
                (nested/name).write_text(raw,encoding='utf-8')
            (nested/'05.zh.vtt').write_text(raw,encoding='utf-8')
            (root/'未标记'/'06.vtt').write_text(raw,encoding='utf-8')
            projects,files,errors=find_japanese_vtts(root)
            self.assertEqual(len(projects),2)
            self.assertEqual([p.name for p in files],['01.mp3.vtt','02.wav.vtt','05.vtt'])
            self.assertFalse(errors)
            self.assertTrue(is_japanese_project(nested/'01.mp3',root))
            client=Client();events=[]
            state=run_japanese_batch(root,base/'data',client,on_event=events.append)
            self.assertEqual(state['phase'],'completed')
            self.assertEqual((state['total'],state['done'],state['skipped'],state['failed']),(3,3,1,0))
            self.assertEqual(len(client.calls),1)  # Identical cues/content reuse translations.
            self.assertEqual(client.calls[0][2],'ja')
            self.assertEqual((nested/'01.mp3.vtt').read_text(encoding='utf-8'),raw)
            cues=parse_vtt(raw)
            self.assertEqual(cached_document(nested/'01.mp3.vtt',cues,base/'data','google','ja')[0].text,'你好，欢迎回来。')
            offline=Client(fail=True)
            repeated=run_japanese_batch(root,base/'data',offline)
            self.assertEqual(repeated['failed'],0)
            self.assertFalse(offline.calls)
            self.assertTrue(list((base/'data/japanese-batches').glob('*.json')))

    def test_missing_vtt_is_skipped_without_starting_luna(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/'library';(root/'【日文版】音频').mkdir(parents=True)
            client=Client(fail=True)
            state=run_japanese_batch(root,Path(temp)/'data',client)
            self.assertEqual(state['phase'],'completed')
            self.assertEqual((state['projects'],state['total']),(1,0))
            self.assertFalse(client.calls)

    def test_repeated_errors_pause_batch(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/'library';folder=root/'【日文版】项目';folder.mkdir(parents=True)
            for i in range(5):
                (folder/f'{i}.vtt').write_text('WEBVTT\n\n00:00.000 --> 00:01.000\nこんにちは。',encoding='utf-8')
            state=run_japanese_batch(root,Path(temp)/'data',Client(fail=True))
            self.assertEqual(state['phase'],'paused-error')
            self.assertEqual((state['done'],state['failed']),(3,3))


class BatchTargetTests(unittest.TestCase):
    def test_batch_target_and_generated_sidecars(self):
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp);library=base/'library';folder=library/'【日文版】Test';folder.mkdir(parents=True)
            raw='WEBVTT\n\n00:00.000 --> 00:01.000\nこんにちは。'
            original=folder/'01.vtt';original.write_text(raw,encoding='utf-8')
            for lang in ('zh','en','ja'):(folder/('02.'+lang+'.vtt')).write_text(raw,encoding='utf-8')
            client=Client()
            state=run_japanese_batch(library,base/'data',client,target='en')
            self.assertEqual((state['total'],state['failed'],state['target']),(1,0,'en'))
            self.assertEqual(client.calls[0][3],'en')
            cues=parse_vtt(raw)
            self.assertEqual(cached_document(original,cues,base/'data','google','ja',target='en')[0].text,'Welcome back.')
            same=Client(fail=True)
            state=run_japanese_batch(library,base/'data',same,target='ja')
            self.assertEqual(state['failed'],0);self.assertFalse(same.calls)
