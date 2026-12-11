"""Automatic VTT translation via the bundled, loopback-only Luna service."""
from pathlib import Path
import hashlib
import json
import re
import sqlite3
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import uuid
from .subtitles import Cue, parse_vtt
from .translation import vtt_time
from .luna_adapter import ADAPTER_SOURCE

ENGINES = {'Google': 'google', 'Bing': 'bing'}
SOURCES = {'自动检测': 'auto', '日语': 'ja', '英语': 'en', '韩语': 'ko', '中文': 'zh'}
KANA = re.compile(r'[\u3040-\u30ff\uff66-\uff9f]')
HANGUL = re.compile(r'[\uac00-\ud7af\u1100-\u11ff]')
HAN = re.compile(r'[\u3400-\u9fff]')
LATIN = re.compile(r'[a-zA-Z]')


class TranslationCancelled(Exception):
    pass


def foreign_indexes(cues, source='auto', target='zh'):
    if target not in ('zh','ja','en'):raise ValueError('Unsupported subtitle target language')
    if source == target:return []
    if source != 'auto':
        return [i for i, c in enumerate(cues) if any(ch.isalpha() for ch in c.text)]
    joined = ' '.join(c.text for c in cues)
    japanese = bool(KANA.search(joined))
    korean = bool(HANGUL.search(joined))
    if target != 'zh':
        result=[]
        for i,cue in enumerate(cues):
            text=cue.text
            if not any(ch.isalpha() for ch in text):continue
            detected=('ja' if KANA.search(text) or (HAN.search(text) and japanese) else
                      'ko' if HANGUL.search(text) else 'zh' if HAN.search(text) else
                      'en' if LATIN.search(text) else 'other')
            if detected!=target:result.append(i)
        return result
    result = []
    for i, cue in enumerate(cues):
        text = cue.text
        han, latin = len(HAN.findall(text)), len(LATIN.findall(text))
        if KANA.search(text) or HANGUL.search(text) or (han and (japanese or korean)) or latin >= max(3, han * 2):
            result.append(i)
        elif not han and any(ch.isalpha() for ch in text):
            result.append(i)
    return result


class LunaClient:
    def __init__(self, app_home, data_home, port=22333):
        self.runtime = Path(app_home) / 'tools/LunaTranslator-Windows/LunaTranslator_x64'
        self.config_home = (Path(data_home) / 'luna-auto').resolve()
        self.port = port
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.process = None
        self.lock = threading.Lock()
        self.stopped = threading.Event()

    def request(self, path, timeout=30):
        with self.opener.open(f'http://127.0.0.1:{self.port}' + path, timeout=timeout) as response:
            data = response.read(2 * 1024 * 1024)
        return json.loads(data.decode('utf-8'))

    def available(self):
        try:
            engines = self.request('/api/list/translator', 1)
            return isinstance(engines, list) and {'google', 'bing'} <= {item.get('id') for item in engines}
        except Exception:
            return False

    def configure(self):
        target = self.config_home / 'config.json'
        try:
            data = json.loads(target.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            data = json.loads((self.runtime / 'LunaTranslator/defaultconfig/config.json').read_text(encoding='utf-8'))
        # Luna opens its documentation when this key is absent. A headless
        # worker may exit before Luna persists it, so always seed it on disk.
        data.setdefault('load_doc_or_log', [])
        for item in data['fanyi'].values(): item['use'] = False
        for key in ('google', 'bing'): data['fanyi'][key]['use'] = True
        data['fanyi']['asmr_local_adapter'] = {'name': 'ASMR 本机适配', 'type': 'free', 'use': True}
        extension = self.config_home / 'copyed/asmr_local_adapter.py'
        extension.parent.mkdir(parents=True, exist_ok=True)
        extension.write_text(ADAPTER_SOURCE, encoding='utf-8')
        for item in data['sourcestatus2'].values(): item['use'] = False
        data.update(networktcpenable=False, networktcpport=self.port, srclang4='auto', tgtlang4='zh',
                    languageuse2='zh', startupautohide=True, autoupdate=False, requestinterval=0.25)
        self.config_home.mkdir(parents=True, exist_ok=True)
        temp = target.with_suffix('.tmp')
        temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        temp.replace(target)

    def ensure_started(self, cancelled):
        if self.stopped.is_set() or cancelled(): raise TranslationCancelled()
        if self.available(): return
        if self.process is not None and self.process.poll() is None:
            raise RuntimeError('Luna 服务暂未就绪，可稍后重试翻译')
        executable = self.runtime / 'LunaTranslator.exe'
        if not executable.is_file(): raise RuntimeError('LunaTranslator is optional. Run: python scripts/install_luna.py')
        self.configure()
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = 0
        self.process = subprocess.Popen([str(executable.resolve()), '--userconfig', str(self.config_home)],
            cwd=str(self.runtime.resolve()), startupinfo=startup, creationflags=subprocess.CREATE_NO_WINDOW)
        for _ in range(50):
            if self.stopped.is_set() or cancelled(): raise TranslationCancelled()
            if self.available(): return
            if self.process.poll() is not None:
                raise RuntimeError('LunaTranslator 启动失败，请检查工具目录')
            self.stopped.wait(0.3)
        raise RuntimeError('Luna 本地服务启动超时，可稍后重试翻译')

    def translate(self, text, engine, source='auto', cancelled=lambda: False, target='zh'):
        # Keep requests serial: Luna's language configuration is shared internally.
        with self.lock:
            self.ensure_started(cancelled)
            if cancelled() or self.stopped.is_set(): raise TranslationCancelled()
            query = urllib.parse.urlencode({'id': engine, 'text': text, 'source': source, 'target': target})
            response = self.request('/api/translate?' + query, 35)
            if not isinstance(response, dict) or response.get('error'):
                raise RuntimeError(str(response.get('error', 'Luna 接口响应无效')) if isinstance(response, dict) else 'Luna 接口响应无效')
            result = response.get('result')
            if not isinstance(result, str) or not result.strip():
                raise RuntimeError('翻译引擎未返回有效译文，请切换引擎重试')
            return result.strip()

    def close(self):
        self.stopped.set()
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()  # Only the dedicated process started by this client.
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass


def document_digest(raw,engine,source,target):
    prefix=b'asmr-luna-v1' if target=='zh' else b'asmr-luna-v2|'+target.encode()+b'|'
    return hashlib.sha256(prefix+engine.encode()+source.encode()+raw).hexdigest()


def cached_document(source_path, cues, data_home, engine, source='auto', target='zh'):
    try:
        raw = Path(source_path).read_bytes()
        if parse_vtt(raw.decode('utf-8-sig')) != list(cues): return None
        digest = document_digest(raw,engine,source,target)
        path = Path(data_home) / 'subtitle-translations' / (digest + '.'+target+'.vtt')
        translated = parse_vtt(path.read_text(encoding='utf-8'))
        if [(c.start,c.end) for c in translated] != [(c.start,c.end) for c in cues]: return None
        return translated
    except (OSError, UnicodeError, ValueError):
        return None


def translate_document(source_path, cues, data_home, client, engine, source='auto',
                       cancelled=lambda: False, on_update=lambda *args: None, position=lambda: 0, target='zh'):
    original = list(cues)
    indexes = foreign_indexes(original, source, target)
    if not indexes:
        on_update([], 0, 0, True)
        return None
    raw = Path(source_path).read_bytes()
    if parse_vtt(raw.decode('utf-8-sig')) != original:
        raise RuntimeError('原字幕已变化，请重新载入字幕')
    digest = document_digest(raw,engine,source,target)
    folder = Path(data_home) / 'subtitle-translations'
    folder.mkdir(parents=True, exist_ok=True)
    full_cache = folder / (digest + '.'+target+'.vtt')
    try:
        cached = parse_vtt(full_cache.read_text(encoding='utf-8'))
        if [(c.start, c.end) for c in cached] == [(c.start, c.end) for c in original]:
            if cancelled(): raise TranslationCancelled()
            on_update([(i, c.text) for i, c in enumerate(cached)], len(indexes), len(indexes), True)
            return full_cache
    except (OSError, UnicodeError, ValueError):
        pass
    db = sqlite3.connect(folder / 'phrases.sqlite3', timeout=10)
    try:
        db.execute('PRAGMA journal_mode=WAL')
        db.execute('CREATE TABLE IF NOT EXISTS translations (key TEXT PRIMARY KEY, text TEXT NOT NULL)')
        db.commit()
        pending, updates, keys = [], [], {}
        result = list(original)
        for index in indexes:
            text = original[index].text
            key = hashlib.sha256(('luna-v1|' + engine + '|' + source + '|' + target + '|' + text).encode('utf-8')).hexdigest()
            keys[index] = key
            row = db.execute('SELECT text FROM translations WHERE key=?', (key,)).fetchone()
            if row:
                result[index] = Cue(original[index].start, original[index].end, row[0])
                updates.append((index, row[0]))
            else:
                pending.append(index)
        done = len(updates)
        if cancelled(): raise TranslationCancelled()
        on_update(updates, done, len(indexes), False)
        while pending:
            if cancelled(): raise TranslationCancelled()
            now = position()
            index = next((i for i in pending if original[i].end > now), pending[0])
            # A repeated line may have been cached by an earlier cue in this file.
            row = db.execute('SELECT text FROM translations WHERE key=?', (keys[index],)).fetchone()
            text = row[0] if row else client.translate(original[index].text, engine, source, cancelled, target=target)
            if not row:
                db.execute('INSERT OR REPLACE INTO translations VALUES (?, ?)', (keys[index], text))
                db.commit()  # Interrupted files resume using every completed cue.
            result[index] = Cue(original[index].start, original[index].end, text)
            pending.remove(index)
            done += 1
            if cancelled(): raise TranslationCancelled()
            on_update([(index, text)], done, len(indexes), False)
        if cancelled(): raise TranslationCancelled()
        # A source edit during translation must not be presented as its current version.
        if Path(source_path).read_bytes() != raw:
            raise RuntimeError('原字幕已变化，请重新载入字幕')
        text = 'WEBVTT\n\n' + '\n\n'.join(f'{vtt_time(c.start)} --> {vtt_time(c.end)}\n{c.text}' for c in result) + '\n'
        temp = full_cache.with_suffix('.' + uuid.uuid4().hex + '.tmp')
        temp.write_text(text, encoding='utf-8')
        temp.replace(full_cache)
        on_update([], done, len(indexes), True)
        return full_cache
    finally:
        db.close()
