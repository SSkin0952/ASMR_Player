from pathlib import Path
from contextlib import ExitStack
import sys,tempfile,time,wave
import tkinter as tk
HOME=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(HOME),str(HOME/'_runtime')]
from asmr_player.app import App


def wait(root,predicate):
    end=time.monotonic()+5
    while time.monotonic()<end:
        root.update();time.sleep(.02)
        if predicate():return
    raise AssertionError('GUI condition timed out')


with tempfile.TemporaryDirectory() as temp,ExitStack() as cleanup:
    base=Path(temp);library=base/'library';project=library/'■◆项目'
    folder=project/'■01_◆音轨';folder.mkdir(parents=True)
    audio=folder/'■◆01 测试.wav'
    with wave.open(str(audio),'wb') as file:
        file.setparams((1,2,22050,0,'NONE','not compressed'));file.writeframes(b'\0\0'*22050*3)
    (folder/'◆02.mp3').touch();(folder/'■03.mp4').touch()
    audio.with_suffix('.vtt').write_text('WEBVTT\n\n00:00.000 --> 00:03.000\n符号名称字幕。\n',encoding='utf-8')
    root=tk.Tk();app=App(root,base/'data/settings.json')
    cleanup.callback(lambda:app.cover_pool.shutdown(wait=True,cancel_futures=True))
    cleanup.callback(lambda:app.close() if not app.closed else None)
    app.auto_next.set(False)
    app.library_path.set(str(library));app.refresh()
    wait(root,lambda:len(app.projects)==1)
    assert app.projects[0].path==project
    app.open_project(project)
    target=next(i for i,p in app.items.items() if p==folder)
    app.browser.selection_set(target)
    wait(root,lambda:app.folder==folder)
    listed=set(app.items.values())
    assert {audio,folder/'◆02.mp3',folder/'■03.mp4'}<=listed
    assert '■◆01 测试.wav' in [p.name for p in listed]
    assert app.current is not None and app.current in listed
    app.play_track(app.tracks.index(audio))
    wait(root,lambda:'符号名称字幕' in app.caption_label.cget('text'))
    app.close()
print('PASS: ■/◆ project, folder and WAV/MP3/MP4 names are listed in the real Tk UI; WAV playback and VTT matching work')
