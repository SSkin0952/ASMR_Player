"""Actual end-to-end neutral English VTT -> Luna -> Chinese UI -> offline cache."""
from pathlib import Path
import sys
import tempfile
import time
import tkinter as tk
import wave
HOME=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(HOME),str(HOME/'_runtime')]
from asmr_player.app import App
from asmr_player.auto_translate import HAN


def wait(root,app):
    end=time.monotonic()+70
    while time.monotonic()<end:
        root.update()
        if '已就绪' in app.translation_status.get() or '已优先载入' in app.translation_status.get(): return
        if '未完成' in app.translation_status.get() and '保留原文' in app.translation_status.get():
            raise AssertionError(app.status.get())
        time.sleep(0.03)
    raise AssertionError(app.translation_status.get())


with tempfile.TemporaryDirectory() as temp:
    base=Path(temp)
    audio=base/'neutral.wav'
    with wave.open(str(audio),'wb') as file:
        file.setparams((1,2,22050,0,'NONE','not compressed'))
        file.writeframes(b'\0\0'*22050*60)
    source=base/'neutral.wav.vtt'
    source.write_text('WEBVTT\n\n00:00.000 --> 00:30.000\nGood evening. Please rest well.\n\n00:30.000 --> 00:45.000\n原本就是中文。\n',encoding='utf-8')
    raw=source.read_bytes()
    root=tk.Tk()
    app=App(root,base/'settings.json')
    app.tracks=[audio];app.play_track(0)
    wait(root,app)
    assert HAN.search(app.caption.cues[0].text)
    assert app.caption.cues[1].text=='原本就是中文。'
    assert source.read_bytes()==raw
    root.update()
    assert HAN.search(app.caption_label.cget('text'))
    assert app.overlay.visible and HAN.search(app.overlay.label.cget('text'))
    assert list((base/'subtitle-translations').glob('*.zh.vtt'))
    print('LIVE CHINESE:',app.caption.cues[0].text.encode('unicode_escape').decode())
    app.close()
    root=tk.Tk()
    app=App(root,base/'settings.json')
    def offline(*args,**kwargs): raise AssertionError('Cached replay must not contact Luna')
    app.translator.translate=offline
    app.tracks=[audio];app.play_track(0)
    wait(root,app)
    assert HAN.search(app.caption.cues[0].text)
    # A stale result from a previous selection cannot overwrite the current subtitle.
    before=list(app.caption.cues)
    app.translation_event('subtitle-update',app.subtitle_generation-1,([(0,'错误字幕')],1,1,True))
    assert app.caption.cues==before
    app.close()
    # Verify forced Japanese source through the patched local API.
    source.write_text('WEBVTT\n\n00:00.000 --> 00:50.000\nこんにちは。お元気ですか。\n',encoding='utf-8')
    root=tk.Tk()
    app=App(root,base/'settings.json')
    app.translation_source.set('日语')
    app.tracks=[audio];app.play_track(0)
    wait(root,app)
    assert HAN.search(app.caption.cues[0].text)
    assert 'こんにちは' not in app.caption.cues[0].text
    print('LIVE JAPANESE TO CHINESE:',app.caption.cues[0].text.encode('unicode_escape').decode())
    app.close()
    # A network/provider failure leaves the loaded original visible and is retryable.
    source.write_text('WEBVTT\n\n00:00.000 --> 00:50.000\nA new uncached neutral sentence.\n',encoding='utf-8')
    root=tk.Tk()
    app=App(root,base/'settings.json')
    def fail(*args,**kwargs): raise RuntimeError('simulated provider offline')
    app.translator.translate=fail
    app.tracks=[audio];app.play_track(0)
    end=time.monotonic()+3
    while time.monotonic()<end and '保留原文' not in app.translation_status.get():
        root.update();time.sleep(0.02)
    assert '保留原文' in app.translation_status.get()
    assert app.caption.cues[0].text=='A new uncached neutral sentence.'
    app.close()
print('PASS: real automatic English/Japanese-to-Chinese translation, failure fallback, UI/overlay switch, original retained, offline cache replay, stale result protection')
