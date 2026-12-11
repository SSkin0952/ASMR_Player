from pathlib import Path
import tempfile
import json
import unittest
from asmr_player.auto_translate import foreign_indexes, translate_document, TranslationCancelled, LunaClient
from asmr_player.subtitles import parse_vtt


class StubClient:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def translate(self, text, engine, source, cancelled, target='zh'):
        self.calls.append(text)
        if self.fail: raise RuntimeError('offline')
        return {'Hello there.': '你好。', 'Good night.': '晚安。'}.get(text, '中文译文')


class AutoTranslationTests(unittest.TestCase):
    def test_background_config_prevents_repeated_first_run_docs(self):
        with tempfile.TemporaryDirectory() as temp:
            app_home=Path(temp)/'app'
            config=app_home/'tools/LunaTranslator-Windows/LunaTranslator_x64/LunaTranslator/defaultconfig/config.json'
            config.parent.mkdir(parents=True)
            config.write_text(json.dumps({'fanyi':{'google':{'use':False},'bing':{'use':False}},'sourcestatus2':{}}),encoding='utf-8')
            client=LunaClient(app_home,Path(temp)/'data')
            client.configure()
            target=client.config_home/'config.json'
            data=json.loads(target.read_text(encoding='utf-8'))
            self.assertIn('load_doc_or_log',data)
            data['load_doc_or_log']=[12,1,4,8]
            target.write_text(json.dumps(data),encoding='utf-8')
            client.configure()
            data=json.loads(target.read_text(encoding='utf-8'))
            self.assertEqual(data['load_doc_or_log'],[12,1,4,8])

    def fixture(self, root):
        source = root / 'track.mp3.vtt'
        source.write_text('WEBVTT\n\n00:00.000 --> 00:01.000\nHello there.\n\n00:01.000 --> 00:02.000\nGood night.\n\n00:02.000 --> 00:03.000\n已经是中文。\n', encoding='utf-8')
        return source, parse_vtt(source.read_text(encoding='utf-8'))

    def test_detect_chinese_english_japanese_han_and_manual_source(self):
        chinese = parse_vtt('WEBVTT\n\n00:00.000 --> 00:02.000\n你好，欢迎回来。')
        self.assertEqual(foreign_indexes(chinese), [])
        self.assertEqual(foreign_indexes(chinese, 'ja'), [0])
        japanese = parse_vtt('WEBVTT\n\n00:00.000 --> 00:01.000\nこんにちは。\n\n00:01.000 --> 00:02.000\n深呼吸')
        self.assertEqual(foreign_indexes(japanese), [0, 1])

    def test_translation_preserves_original_times_and_offline_cache(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, cues = self.fixture(root)
            original = source.read_bytes()
            client = StubClient()
            events = []
            output = translate_document(source, cues, root / 'data', client, 'google', on_update=lambda *args: events.append(args))
            translated = parse_vtt(output.read_text(encoding='utf-8'))
            self.assertEqual([c.text for c in translated], ['你好。', '晚安。', '已经是中文。'])
            self.assertEqual([(c.start, c.end) for c in translated], [(c.start,c.end) for c in cues])
            self.assertEqual(source.read_bytes(), original)
            self.assertEqual(len(client.calls), 2)
            offline = StubClient(fail=True)
            cached = translate_document(source, cues, root / 'data', offline, 'google')
            self.assertEqual(cached, output)
            self.assertEqual(offline.calls, [])
            self.assertTrue(events[-1][-1])
            # Engine changes use an independent translation cache.
            bing = StubClient()
            translate_document(source, cues, root / 'data', bing, 'bing')
            self.assertEqual(len(bing.calls), 2)

    def test_interruption_resumes_cached_cues_and_errors_are_retryable(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, cues = self.fixture(root)
            cancelled = False
            def update(updates, done, total, finished):
                nonlocal cancelled
                if done == 1: cancelled = True
            first = StubClient()
            with self.assertRaises(TranslationCancelled):
                translate_document(source,cues,root/'data',first,'google',cancelled=lambda:cancelled,on_update=update)
            self.assertEqual(len(first.calls),1)
            second = StubClient()
            translate_document(source,cues,root/'data',second,'google')
            self.assertEqual(second.calls,['Good night.'])
            failing = StubClient(fail=True)
            with self.assertRaises(RuntimeError):
                translate_document(source,cues,root/'newdata',failing,'google')
            retry = StubClient()
            translate_document(source,cues,root/'newdata',retry,'google')
            self.assertEqual(len(retry.calls),2)

    def test_source_edit_uses_new_content_but_reuses_unchanged_phrases(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, cues = self.fixture(root)
            first = StubClient()
            old_cache = translate_document(source,cues,root/'data',first,'google')
            source.write_text(source.read_text(encoding='utf-8').replace('Good night.','Thank you.'),encoding='utf-8')
            updated = parse_vtt(source.read_text(encoding='utf-8'))
            client = StubClient()
            new_cache = translate_document(source,updated,root/'data',client,'google')
            self.assertNotEqual(old_cache,new_cache)
            self.assertEqual(client.calls,['Thank you.'])

    def test_chinese_never_calls_engine(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            source=root/'中文.vtt'
            source.write_text('WEBVTT\n\n00:00.000 --> 00:01.000\n你好。',encoding='utf-8')
            cues=parse_vtt(source.read_text(encoding='utf-8'))
            client=StubClient(fail=True)
            self.assertIsNone(translate_document(source,cues,root/'data',client,'google'))
            self.assertEqual(client.calls,[])


class TargetLanguageTests(unittest.TestCase):
    def test_matching_language_and_explicit_source(self):
        zh=parse_vtt('WEBVTT\n\n00:00.000 --> 00:01.000\n你好。')
        en=parse_vtt('WEBVTT\n\n00:00.000 --> 00:01.000\nGood night.')
        ja=parse_vtt('WEBVTT\n\n00:00.000 --> 00:01.000\nこんにちは。')
        self.assertEqual(foreign_indexes(zh,target='en'),[0])
        self.assertEqual(foreign_indexes(en,target='en'),[])
        self.assertEqual(foreign_indexes(ja,target='ja'),[])
        self.assertEqual(foreign_indexes(zh,source='ja',target='ja'),[])

    def test_target_caches_are_isolated_and_original_retained(self):
        from asmr_player.auto_translate import cached_document
        class Client:
            def __init__(self):self.calls=[]
            def translate(self,text,engine,source,cancelled,target='zh'):
                self.calls.append(target);return {'zh':'晚安。','ja':'おやすみ。'}[target]
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);path=root/'track.vtt'
            raw='WEBVTT\n\n00:00.000 --> 00:01.000\nGood night.'
            path.write_text(raw,encoding='utf-8');cues=parse_vtt(raw);client=Client()
            zh=translate_document(path,cues,root/'data',client,'google',target='zh')
            ja=translate_document(path,cues,root/'data',client,'google',target='ja')
            self.assertNotEqual(zh,ja);self.assertEqual(client.calls,['zh','ja'])
            for target,text in [('zh','晚安。'),('ja','おやすみ。')]:
                self.assertEqual(cached_document(path,cues,root/'data','google',target=target)[0].text,text)
                translate_document(path,cues,root/'data',client,'google',target=target)
            self.assertEqual(client.calls,['zh','ja'])
            self.assertEqual(path.read_text(encoding='utf-8'),raw)

    def test_client_sends_target_and_source(self):
        from unittest.mock import Mock
        from urllib.parse import parse_qs,urlsplit
        with tempfile.TemporaryDirectory() as temp:
            client=LunaClient(temp,temp);client.ensure_started=Mock()
            client.request=Mock(return_value={'result':'Hello'})
            self.assertEqual(client.translate('你好','google','zh',target='en'),'Hello')
            query=parse_qs(urlsplit(client.request.call_args.args[0]).query)
            self.assertEqual(query['target'],['en']);self.assertEqual(query['source'],['zh'])
