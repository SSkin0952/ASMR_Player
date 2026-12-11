"""Exercise project image gallery scrolling, preview gestures and persistence."""
from pathlib import Path
import sys,tempfile,time,hashlib
from types import SimpleNamespace
from contextlib import ExitStack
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


with tempfile.TemporaryDirectory() as temp,ExitStack() as cleanup:
    base=Path(temp);library=base/'library';project=library/'测试项目'
    folder=project/'图片';folder.mkdir(parents=True)
    for n in range(48):
        im=Image.new('RGB',(440,300),(40+n*3,50+n*2,80+n))
        ImageDraw.Draw(im).text((30,30),f'Cover {n+1:02}',fill='white')
        im.save(folder/f'{n+1:02}.png')
    chosen=folder/'48.png';raw=hashlib.sha256(chosen.read_bytes()).hexdigest()
    root=tk.Tk();app=App(root,base/'data/settings.json')
    cleanup.callback(lambda:app.close() if not app.closed else None)
    app.library_path.set(str(library));app.refresh()
    wait(root,lambda:len(app.projects)==1)
    app.open_project(project);app.pick_cover();picker=app.cover_picker
    cleanup.callback(lambda:picker.pool.shutdown(wait=True,cancel_futures=True))
    wait(root,lambda:len(picker.paths)==48 and picker.preview_image is not None)
    assert picker.window.winfo_exists()
    top=picker.gallery.yview()[0]
    picker.wheel(SimpleNamespace(widget=picker.gallery,delta=-120))
    root.update();assert picker.gallery.yview()[0]>top
    picker.gallery.yview_moveto(0.2);root.update()
    before=picker.gallery.yview()[0]
    picker.gallery_press(SimpleNamespace(x_root=100,y_root=200,x=10,y=100))
    picker.gallery_drag(SimpleNamespace(x_root=100,y_root=100))
    picker.gallery_release(SimpleNamespace())
    root.update();assert picker.gallery.yview()[0]>before
    picker.select(picker.paths.index(chosen),True)
    wait(root,lambda:picker.preview_image is not None)
    picker.wheel(SimpleNamespace(widget=picker.preview,delta=120))
    assert picker.zoom>1
    picker.preview_press(SimpleNamespace(x_root=100,y_root=100))
    picker.preview_move(SimpleNamespace(x_root=145,y_root=125))
    assert picker.pan==(45,25)
    picker.fit();root.update()
    assert picker.zoom==1 and picker.pan==(0,0)
    time.sleep(.05);root.update()
    (HOME/'artifacts').mkdir(exist_ok=True)
    capture(picker.window,HOME/'artifacts/cover-picker.png')
    picker.apply();assert picker.closed
    assert app.projects[0].cover==chosen
    assert CoverStore(base/'data/project-covers.json').get(project)==chosen
    assert hashlib.sha256(chosen.read_bytes()).hexdigest()==raw
    app.refresh();wait(root,lambda:app.import_percent.get()==100 and app.projects[0].cover==chosen)
    app.pick_cover();second=app.cover_picker
    cleanup.callback(lambda:second.pool.shutdown(wait=True,cancel_futures=True))
    wait(root,lambda:len(second.paths)==48 and second.preview_image is not None)
    assert second.paths[second.selected]==chosen
    second.reset()
    assert app.cover_store.get(project) is None
    assert app.projects[0].cover.name=='01.png'
    app.close()
print('PASS: in-project cover button, all-image gallery, wheel/drag browsing, preview zoom/pan, save, refresh persistence, current selection, reset, original image unchanged')
