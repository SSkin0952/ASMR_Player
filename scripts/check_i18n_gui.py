from pathlib import Path
from contextlib import ExitStack
import sys,tempfile,time,wave,json
import tkinter as tk
HOME=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(HOME),str(HOME/'_runtime')]
from PIL import Image
from asmr_player.app import App


def pump(root,seconds=.2):
    end=time.monotonic()+seconds
    while time.monotonic()<end:root.update();time.sleep(.01)


def close(app):
    if not app.closed:app.close()
    app.audio_picture.pool.shutdown(wait=True,cancel_futures=True)
    app.cover_pool.shutdown(wait=True,cancel_futures=True)


with tempfile.TemporaryDirectory() as temp,ExitStack() as cleanup:
    base=Path(temp);project=base/'暂停';project.mkdir()
    audio=project/'播放■◆.wav'
    with wave.open(str(audio),'wb') as file:
        file.setparams((1,2,22050,0,'NONE','not compressed'));file.writeframes(b'\0\0'*22050*30)
    audio.with_suffix('.vtt').write_text('WEBVTT\n\n00:00.000 --> 00:30.000\n播放\n',encoding='utf-8')
    Image.new('RGB',(100,100),'blue').save(project/'播放.png')
    root=tk.Tk();app=App(root,base/'settings.json');cleanup.callback(lambda:close(app))
    app.auto_translate_enabled.set(False)
    app.change_language('en');pump(root)
    assert app.track_title.get()=='Nothing playing'
    assert app.folder_title.get()=='Select a project'
    app.change_language('zh_CN')
    app.open_project(project);pump(root)
    backend=app.audio.backend
    app.change_language('en');pump(root)
    assert 'Media Library' in root.title()
    assert app.play_button.cget('text')=='Pause'
    assert app.overlay_toggle_button.cget('text')=='Hide overlay'
    assert app.caption_label.cget('text')=='播放'
    assert app.overlay.label.cget('text')=='播放'
    assert app.translation_source.get()=='自动检测'
    from gui_capture import capture
    (HOME/'artifacts').mkdir(exist_ok=True)
    capture(root,HOME/'artifacts/i18n-en.png')
    app.pick_cover();picker=app.cover_picker
    cleanup.callback(lambda:picker.pool.shutdown(wait=True,cancel_futures=True));pump(root,.4)
    assert picker.window.title()=='Change project cover'
    assert picker.apply_button.cget('text')=='Use as cover'
    app.change_language('ja');pump(root)
    assert app.play_button.cget('text')=='一時停止'
    assert picker.window.title()=='カバーを変更'
    assert picker.apply_button.cget('text')=='カバーに設定'
    assert picker.filename.cget('text')=='播放.png'
    assert app.current==audio and app.audio.backend is backend and app.playing
    assert app.caption_label.cget('text')=='播放'
    assert json.loads((base/'settings.json').read_text(encoding='utf-8'))['ui_language']=='ja'
    picker.close();close(app)
    root2=tk.Tk();second=App(root2,base/'settings.json');cleanup.callback(lambda:close(second))
    assert second.locale.language=='ja' and 'メディア' in root2.title()
    second.change_language('zh_CN');assert second.overlay_toggle_button.cget('text')=='隐藏悬浮字幕'
    close(second)
print('PASS: live Chinese/English/Japanese UI, popup localization, saved preference, unchanged playback, filenames and subtitle payloads')
