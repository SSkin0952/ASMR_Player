from pathlib import Path
import tempfile
import sys,time,wave
import tkinter as tk
HOME=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(HOME),str(HOME/'_runtime')]
from asmr_player.app import App


class Client:
    def __init__(self): self.calls=[]
    def translate(self,text,engine,source,cancelled,target='zh'):
        self.calls.append((text,source));return '你好，欢迎回来。'
    def close(self): pass


with tempfile.TemporaryDirectory() as temp:
    base=Path(temp);library=base/'library'
    folder=library/'【日文版】测试'/'二级目录';folder.mkdir(parents=True)
    (library/'【日文版】无字幕').mkdir()
    (library/'普通项目').mkdir()
    audio=folder/'01.wav'
    with wave.open(str(audio),'wb') as file:
        file.setparams((1,2,22050,0,'NONE','not compressed'));file.writeframes(b'\0\0'*22050*10)
    source=folder/'01.wav.vtt'
    raw='WEBVTT\n\n00:00.000 --> 00:10.000\nこんにちは。\n'
    source.write_text(raw,encoding='utf-8')
    root=tk.Tk();app=App(root,base/'settings.json');client=Client();app.translator=client
    app.library_path.set(str(library));app.refresh()
    end=time.monotonic()+6
    while time.monotonic()<end:
        root.update();time.sleep(0.02)
        if '预翻译完成' in app.batch_status.get():break
    assert '预翻译完成 1/1' in app.batch_status.get(),app.batch_status.get()
    assert len(client.calls)==1 and client.calls[0][1]=='ja'
    app.auto_translate_enabled.set(False)
    app.tracks=[audio];app.play_track(0)
    assert app.caption.cues[0].text=='你好，欢迎回来。'
    assert '目标语言缓存' in app.translation_status.get()
    assert source.read_text(encoding='utf-8')==raw
    app.close()
print('PASS: auto batch on library import, nested VTT, prefix forces Japanese, no-VTT skip, cached Chinese preferred even with live translation off')
