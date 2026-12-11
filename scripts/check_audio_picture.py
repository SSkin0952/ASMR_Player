from pathlib import Path
from contextlib import ExitStack
import sys,tempfile,time,wave,hashlib
import tkinter as tk
HOME=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(HOME),str(HOME/'_runtime')]
from PIL import Image,ImageDraw
from asmr_player.app import App
from asmr_player.covers import CoverStore
from gui_capture import capture


def wait(root,predicate,seconds=8):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        root.update();time.sleep(.02)
        if predicate():return
    raise AssertionError('GUI condition timed out')


def cleanup_app(app):
    if not app.closed:app.close()
    app.audio_picture.pool.shutdown(wait=True,cancel_futures=True)
    app.cover_pool.shutdown(wait=True,cancel_futures=True)


with tempfile.TemporaryDirectory() as temp,ExitStack() as cleanup:
    base=Path(temp);library=base/'library';project=library/'图片项目';project.mkdir(parents=True)
    cover=project/'00_cover.png';other=project/'01_background.png'
    for path,color,text,size in [(cover,'#375c73','Default cover',(800,500)),(other,'#73513f','Custom background',(500,800))]:
        image=Image.new('RGB',size,color);ImageDraw.Draw(image).text((40,40),text,fill='white');image.save(path)
    original={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in (cover,other)}
    audio=project/'track.wav'
    with wave.open(str(audio),'wb') as file:
        file.setparams((1,2,22050,0,'NONE','not compressed'));file.writeframes(b'\0\0'*22050*30)
    audio.with_suffix('.vtt').write_text('WEBVTT\n\n00:00.000 --> 00:30.000\n字幕悬浮在图片上方。\n',encoding='utf-8')
    settings=base/'data/settings.json'
    root=tk.Tk();app=App(root,settings);cleanup.callback(lambda:cleanup_app(app))
    app.library_path.set(str(library));app.refresh();wait(root,lambda:len(app.projects)==1)
    app.open_project(project)
    wait(root,lambda:app.audio_picture.path==cover and app.audio_picture.photo is not None)
    assert app.audio_picture.normal.winfo_ismapped() and app.overlay.visible
    app.enter_picture()
    wait(root,lambda:app.picture_fullscreen and app.audio_picture.visible_surface is app.audio_picture.full)
    assert app.root.attributes('-fullscreen')
    assert app.audio_picture.full_frame.winfo_ismapped()
    assert app.overlay.visible and app.overlay.window.attributes('-topmost')
    (HOME/'artifacts').mkdir(exist_ok=True);capture(root,HOME/'artifacts/audio-picture-fullscreen.png')
    app.exit_picture();wait(root,lambda:not app.picture_fullscreen)
    assert not app.root.attributes('-fullscreen')
    app.picture_enabled.set(False);root.update()
    assert not app.audio_picture.normal.winfo_ismapped()
    app.picture_enabled.set(True)
    app.set_background(project,other)
    wait(root,lambda:app.audio_picture.path==other and app.audio_picture.photo is not None)
    assert app.projects[0].cover==cover
    assert CoverStore(base/'data/project-backgrounds.json').get(project)==other
    app.pick_background();picker=app.cover_picker
    cleanup.callback(lambda:picker.pool.shutdown(wait=True,cancel_futures=True))
    wait(root,lambda:len(picker.paths)==2)
    assert picker.purpose=='background';picker.close()
    cleanup_app(app)
    root2=tk.Tk();second=App(root2,settings);cleanup.callback(lambda:cleanup_app(second))
    wait(root2,lambda:len(second.projects)==1)
    second.open_project(project)
    wait(root2,lambda:second.audio_picture.path==other and second.audio_picture.photo is not None)
    second.set_background(project,None)
    wait(root2,lambda:second.audio_picture.path==cover)
    second.enter_picture();second.picture_enabled.set(False);root2.update()
    assert not second.picture_fullscreen and not second.root.attributes('-fullscreen')
    for path,digest in original.items():assert hashlib.sha256(path.read_bytes()).hexdigest()==digest
    cleanup_app(second)
print('PASS: default cover during audio, image-only fullscreen and exit, floating subtitles above picture, effect toggle, independent background selection/persistence/reset, originals retained')
