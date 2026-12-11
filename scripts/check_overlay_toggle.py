from pathlib import Path
from contextlib import ExitStack
import sys,tempfile,time,wave,json,ctypes
from ctypes import wintypes
import tkinter as tk
HOME=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(HOME),str(HOME/'_runtime')]
from asmr_player.app import App


def wait(root,predicate):
    end=time.monotonic()+4
    while time.monotonic()<end:
        root.update();time.sleep(.02)
        if predicate():return
    raise AssertionError('UI condition timed out')


with tempfile.TemporaryDirectory() as temp,ExitStack() as cleanup:
    base=Path(temp);audio=base/'audio.wav'
    with wave.open(str(audio),'wb') as file:
        file.setparams((1,2,22050,0,'NONE','not compressed'));file.writeframes(b'\0\0'*22050*30)
    audio.with_suffix('.vtt').write_text('WEBVTT\n\n00:00.000 --> 00:30.000\n用于显隐测试的字幕。\n',encoding='utf-8')
    root=tk.Tk();app=App(root,base/'settings.json')
    cleanup.callback(lambda:app.close() if not app.closed else None)
    app.tracks=[audio];app.play_track(0)
    wait(root,lambda:app.overlay.visible and app.overlay_hotkey.ready.is_set())
    app.overlay_toggle_button.invoke()
    assert not app.overlay.visible and not app.overlay_enabled.get()
    assert '显示悬浮字幕'==app.overlay_toggle_button.cget('text')
    assert '用于显隐' in app.caption_label.cget('text')
    app.overlay_toggle_button.invoke()
    assert app.overlay.visible and app.overlay_enabled.get()
    app.overlay.menu.invoke(0)
    assert not app.overlay.visible
    app.toggle_overlay();assert app.overlay.visible
    assert app.overlay_hotkey.registered,'Global shortcut unavailable in test environment'
    root.iconify();root.update()
    user=ctypes.WinDLL('user32')
    user.PostThreadMessageW.argtypes=[wintypes.DWORD,wintypes.UINT,wintypes.WPARAM,wintypes.LPARAM]
    user.PostThreadMessageW(app.overlay_hotkey.thread_id,0x0312,app.overlay_hotkey.ID,0)
    wait(root,lambda:not app.overlay.visible)
    user.PostThreadMessageW(app.overlay_hotkey.thread_id,0x0312,app.overlay_hotkey.ID,0)
    wait(root,lambda:app.overlay.visible)
    app.toggle_overlay()
    assert json.loads((base/'settings.json').read_text(encoding='utf-8'))['overlay'] is False
    app.close()
    assert not app.overlay_hotkey.thread.is_alive()
print('PASS: show/hide button, central captions retained, right-click hide, background hotkey message delivery, preference saved, hotkey released on close')
