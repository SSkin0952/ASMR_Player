"""Exercise the real Windows audio device and Tk GUI against temporary fixtures."""
from pathlib import Path
import sys
import tempfile
import time
import wave
import tkinter as tk
import ctypes
from ctypes import wintypes
import subprocess
from types import SimpleNamespace

HOME = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HOME), str(HOME / '_runtime')]
from PIL import Image, ImageDraw
from asmr_player.app import App


def pump(root, seconds):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        root.update()
        time.sleep(0.02)


def capture(widget, path):
    # PrintWindow renders the window even when the desktop capture is unavailable.
    user, gdi = ctypes.windll.user32, ctypes.windll.gdi32
    user.GetParent.argtypes = [wintypes.HWND]
    user.GetParent.restype = wintypes.HWND
    hwnd = user.GetParent(widget.winfo_id()) or widget.winfo_id()
    user.GetWindowDC.argtypes = [wintypes.HWND]
    user.GetWindowDC.restype = wintypes.HDC
    gdi.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi.CreateCompatibleDC.restype = wintypes.HDC
    gdi.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    gdi.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    gdi.SelectObject.argtypes = [wintypes.HDC, wintypes.HANDLE]
    gdi.SelectObject.restype = wintypes.HANDLE
    user.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
    gdi.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]
    gdi.DeleteObject.argtypes = [wintypes.HANDLE]
    gdi.DeleteDC.argtypes = [wintypes.HDC]
    user.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    rect = wintypes.RECT(); user.GetWindowRect(hwnd, ctypes.byref(rect))
    width, height = rect.right - rect.left, rect.bottom - rect.top
    dc = user.GetWindowDC(hwnd); memory = gdi.CreateCompatibleDC(dc)
    bitmap = gdi.CreateCompatibleBitmap(dc, width, height)
    old = gdi.SelectObject(memory, bitmap)
    try:
        assert user.PrintWindow(hwnd, memory, 2)
        header = ctypes.create_string_buffer(40)
        import struct
        header.raw = struct.pack('<IiiHHIIiiII', 40, width, -height, 1, 32, 0, width * height * 4, 0, 0, 0, 0)
        pixels = ctypes.create_string_buffer(width * height * 4)
        gdi.GetDIBits(memory, bitmap, 0, height, pixels, header, 0)
        image = Image.frombuffer('RGB', (width, height), pixels, 'raw', 'BGRX', 0, 1)
        assert image.getbbox(), 'Window capture is blank'
        image.save(path)
    finally:
        gdi.SelectObject(memory, old); gdi.DeleteObject(bitmap); gdi.DeleteDC(memory); user.ReleaseDC(hwnd, dc)


with tempfile.TemporaryDirectory(prefix='asmr-smoke-') as temp:
    base = Path(temp)
    library = base / '音频库'
    chapter = library / '月夜私语 · Midnight' / '01 日语音轨'
    chapter.mkdir(parents=True)
    for name in ('01 欢迎', '02 晚安'):
        with wave.open(str(chapter / f'{name}.wav'), 'wb') as audio:
            audio.setparams((1, 2, 22050, 0, 'NONE', 'not compressed'))
            audio.writeframes(b'\0\0' * 22050 * 2)
        (chapter / f'{name}.vtt').write_text('WEBVTT\n\n00:00.000 --> 00:02.000\n今晚，安心休息吧。\n', encoding='utf-8')
    image = Image.new('RGB', (400, 400), '#263449')
    draw = ImageDraw.Draw(image)
    draw.ellipse((90, 70, 310, 290), fill='#f5b39b')
    draw.ellipse((145, 40, 345, 250), fill='#263449')
    image.save(chapter / '01.jpg')
    (library / '雨声与书页').mkdir()
    (library / '森林来信').mkdir()
    root = tk.Tk()
    app = App(root, base / 'settings.json')
    app.library_path.set(str(library)); app.refresh()
    pump(root, 0.6)
    assert len(app.projects) == 3
    app.open_project(chapter.parent)
    app.enter_folder(chapter)
    assert not app.playing
    app.browser.focus(app.browser.get_children()[0])
    app.choose_item()
    pump(root, 0.3)
    assert app.playing and app.track_index == 0, (app.status.get(), app.track_index, app.audio.opened)
    assert '安心' in app.caption_label.cget('text')
    app.toggle(); paused = app.audio.position()
    pump(root, 0.2)
    assert abs(app.audio.position() - paused) < 100
    app.audio.seek(1000, False)
    app.toggle()
    assert app.overlay.visible and '安心' in app.overlay.label.cget('text')
    root.iconify(); pump(root, 0.3)
    assert app.overlay.window.winfo_ismapped(), 'Overlay must stay mapped while minimized'
    user = ctypes.windll.user32
    user.IsWindowVisible.argtypes = [wintypes.HWND]
    hwnd = user.GetParent(app.overlay.window.winfo_id()) or app.overlay.window.winfo_id()
    assert user.IsWindowVisible(hwnd), 'Overlay must stay visible while minimized'
    assert not user.GetParent(hwnd), 'Overlay must not have a minimizing owner'
    root.deiconify(); pump(root, 0.2)
    app.subtitle_size.set('36'); app.subtitle_font.set('SimSun')
    pump(root, 0.1)
    assert '36' in str(app.overlay.label.cget('font'))
    app.overlay.drag_start(SimpleNamespace(x_root=app.overlay.window.winfo_x()+5, y_root=app.overlay.window.winfo_y()+5))
    app.overlay.drag_move(SimpleNamespace(x_root=125, y_root=145))
    app.overlay.drag_end(None)
    root.update_idletasks()
    width, height = app.overlay.window.winfo_width(), app.overlay.window.winfo_height()
    dragged_center = (120 + width // 2, 140 + height // 2)
    assert app.overlay.center_point == dragged_center
    app.center_subtitles()
    left, top, right, bottom = app.overlay.workarea()
    screen_center = ((left + right) // 2, (top + bottom) // 2)
    assert app.overlay.center_point == screen_center
    for cue in ('短字幕', '较长的字幕内容用来检查宽度\n第二行用来检查高度'):
        app.overlay.show(cue)
        root.update_idletasks()
        window = app.overlay.window
        assert (window.winfo_x() + window.winfo_width() // 2,
                window.winfo_y() + window.winfo_height() // 2) == screen_center
    app.subtitle_font.set('Microsoft YaHei UI'); app.subtitle_size.set('28')
    pump(root, 1.3)
    assert app.track_index == 1 and app.playing, 'Must advance automatically'
    pump(root, 2.4)
    assert not app.playing and app.track_index == 1
    assert '全部播放完毕' in app.status.get()
    app.play_track(0)
    app.audio.seek(500, True)
    app.toggle(); app.remember(); app.save()
    assert app.settings['history'][str(chapter / '01 欢迎.wav')] >= 450
    app.resume_last()
    assert app.audio.position() >= 450
    app.toggle()
    # Use a long track for an inspectable final screen.
    with wave.open(str(chapter / '03 月下轻语.wav'), 'wb') as audio:
        audio.setparams((1, 2, 22050, 0, 'NONE', 'not compressed'))
        audio.writeframes(b'\0\0' * 22050 * 60)
    (chapter / '03 月下轻语.vtt').write_text('WEBVTT\n\n00:00.000 --> 01:00.000\n今晚，安心休息吧。\n让一天的疲惫慢慢散去。\n', encoding='utf-8')
    app.enter_folder(chapter)
    app.browser.focus(app.progress_rows[sorted(app.progress_rows)[2]])
    app.choose_item()
    pump(root, 0.3)
    app.toggle()
    output = HOME / 'artifacts'
    pump(root, 0.1)
    output.mkdir(exist_ok=True)
    capture(root, output / 'player.png')
    capture(app.overlay.window, output / 'overlay.png')
    app.show_library(); pump(root, 0.4)
    capture(root, output / 'library.png')
    mp3 = chapter / '04 MP3 测试.mp3'
    subprocess.run(['ffmpeg', '-v', 'error', '-i', str(chapter / '01 欢迎.wav'), str(mp3)], check=True, creationflags=subprocess.CREATE_NO_WINDOW)
    app.enter_folder(chapter)
    app.browser.focus(app.progress_rows[sorted(app.progress_rows)[3]])
    app.choose_item(); pump(root, 0.2)
    assert app.playing and app.current == mp3 and app.audio.position() > 100
    app.toggle(); app.audio.seek(700, False); app.toggle(); pump(root, 0.1)
    assert app.audio.position() >= 700
    app.close()
print('PASS: JPG shelf, Unicode WAV/MP3, VTT sync, pause, seek, automatic next, final stop, resume, minimized overlay, font/size, drag, recenter, window screenshots')
