"""Offline GUI regression: target switching cancels stale subtitle work."""
from pathlib import Path
from contextlib import ExitStack
import sys,tempfile,time,wave,threading
import tkinter as tk
HOME=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(HOME),str(HOME/'_runtime')]
from asmr_player.app import App
from asmr_player.auto_translate import TranslationCancelled


def wait(root,predicate,seconds=5):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        root.update();time.sleep(.01)
        if predicate():return
    raise AssertionError('Timed out')


class Client:
    def __init__(self):self.calls=[];self.started=threading.Event();self.cancelled=threading.Event()
    def translate(self,text,engine,source,cancelled,target='zh'):
        self.calls.append(target)
        if target=='zh':
            self.started.set()
            while not cancelled():time.sleep(.01)
            self.cancelled.set();raise TranslationCancelled()
        return 'おやすみ。'
    def close(self):pass


with tempfile.TemporaryDirectory() as temp,ExitStack() as cleanup:
    base=Path(temp);audio=base/'neutral.wav'
    with wave.open(str(audio),'wb') as file:
        file.setparams((1,2,22050,0,'NONE','not compressed'));file.writeframes(b'\0\0'*22050*30)
    vtt=audio.with_suffix('.vtt');raw='WEBVTT\n\n00:00.000 --> 00:30.000\nGood night.'
    vtt.write_text(raw,encoding='utf-8')
    root=tk.Tk();app=App(root,base/'settings.json')
    cleanup.callback(lambda:app.close() if not app.closed else None)
    client=Client();app.translator=client;app.batch_auto.set(False)
    app.tracks=[audio];app.play_track(0)
    wait(root,client.started.is_set);backend=app.audio.backend
    app.change_language('ja')
    wait(root,lambda:client.cancelled.is_set() and app.caption.cues[0].text=='おやすみ。')
    wait(root,lambda:app.overlay.label.cget('text')=='おやすみ。')
    app.change_language('en')
    wait(root,lambda:app.overlay.label.cget('text')=='Good night.')
    assert client.calls==['zh','ja']  # Already-English cues never call the provider.
    app.change_language('ja')
    wait(root,lambda:app.overlay.label.cget('text')=='おやすみ。')
    assert client.calls==['zh','ja']  # Target-specific offline cache is preferred.
    assert app.audio.backend is backend and app.playing
    assert vtt.read_text(encoding='utf-8')==raw
    app.close()
print('PASS: language follows UI, old translation cancelled, target cache restored, same-language original retained, playback unchanged')
