"""Neutral MP4 fixture: embedded playback, pause/seek, subtitle suppression, mixed queue."""
from pathlib import Path
import sys,tempfile,time,subprocess,wave
import tkinter as tk
from contextlib import ExitStack
HOME=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(HOME),str(HOME/'_runtime')]
from asmr_player.app import App
from asmr_player.library import media_files


def pump(root,seconds):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        root.update();time.sleep(0.01)


with tempfile.TemporaryDirectory() as temp, ExitStack() as cleanup:
    base=Path(temp);project=base/'音视频项目';project.mkdir()
    def wav(name,seconds):
        path=project/name
        with wave.open(str(path),'wb') as file:
            file.setparams((1,2,22050,0,'NONE','not compressed'));file.writeframes(b'\0\0'*22050*seconds)
        path.with_suffix('.vtt').write_text('WEBVTT\n\n00:00.000 --> 00:10.000\n这是音频字幕。\n',encoding='utf-8')
        return path
    audio1=wav('01 音频.wav',1)
    audio2=wav('03 音频.wav',2)
    video=project/'02 演示.MP4'
    video.with_suffix('.vtt').write_text('WEBVTT\n\n00:00.000 --> 00:10.000\n视频期间绝不显示这条字幕。\n',encoding='utf-8')
    embedded=base/'embedded.srt'
    embedded.write_text('1\n00:00:00,000 --> 00:00:04,000\n内封字幕也应关闭\n',encoding='utf-8')
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=1280x720:rate=24:duration=4',
        '-f','lavfi','-i','sine=frequency=440:sample_rate=44100:duration=4','-i',str(embedded),
        '-map','0:v','-map','1:a','-map','2:s','-c:v','libx264','-preset','ultrafast','-pix_fmt','yuv420p',
        '-c:a','aac','-af','volume=0.05','-c:s','mov_text','-shortest',str(video)],
        check=True,creationflags=subprocess.CREATE_NO_WINDOW)
    root=tk.Tk();app=App(root,base/'settings.json');cleanup.callback(lambda:app.close() if not app.closed else None);app.auto_next.set(False)
    app.open_project(project)
    pump(root,0.3)
    assert [p.name for p in app.tracks]==[p.name for p in media_files(project)]
    assert len(app.tracks)==3
    assert app.overlay.visible and '音频字幕' in app.caption_label.cget('text')
    app.play_track(1)
    pump(root,0.9)
    assert app.audio.is_video and app.playing,app.status.get()
    assert app.audio.length>=3500,app.audio.length
    assert app.video_last_frame is not None,app.status.get()
    assert app.audio.backend.frames_seen>2
    assert app.video_label.winfo_ismapped()
    assert not app.overlay.visible
    assert app.caption_label.cget('text')==''
    assert app.subs_enabled.get() and app.overlay_enabled.get(), 'User subtitle preferences must remain unchanged'
    native_player=app.audio.backend.player
    before_position=app.audio.position()
    root.iconify()
    from unittest.mock import patch
    with patch.object(app,'draw_video_frame',wraps=app.draw_video_frame) as draw:
        pump(root,.25)
        assert draw.call_count==0,'Minimized video must not redraw pixels'
    assert app.audio.position()>before_position
    root.deiconify();pump(root,.25)
    app.set_fullscreen(True);pump(root,.25)
    app.set_fullscreen(False);pump(root,.25)
    assert app.audio.backend.player is native_player,'Window changes must not reopen the decoder'
    assert app.audio.backend.output_size is not None
    assert not app.overlay.visible
    app.reload_subtitles();pump(root,0.1)
    assert not app.caption.cues and not app.overlay.visible
    output=HOME/'artifacts';output.mkdir(exist_ok=True)
    app.video_last_frame.save(output/'video-frame.png')
    app.toggle();paused=app.audio.position();pump(root,0.25)
    assert abs(app.audio.position()-paused)<150,(app.audio.position(),paused)
    app.toggle()
    app.progress.set(2200);app.seek_release();pump(root,0.7)
    assert app.audio.position()>=2000,app.audio.position()
    app.set_volume(35);assert abs(app.audio.backend.player.get_volume()-0.35)<0.02
    app.play_track(0);pump(root,0.25)
    assert not app.audio.is_video and not app.video_label.winfo_ismapped()
    assert app.overlay.visible and '音频字幕' in app.caption_label.cget('text')
    app.auto_next.set(True)
    pump(root,1.0)
    assert app.track_index==1 and app.audio.is_video
    assert not app.overlay.visible
    pump(root,0.4)
    app.progress.set(3400);app.seek_release();pump(root,1.3)
    assert app.track_index==2 and not app.audio.is_video,(app.track_index,app.status.get())
    assert app.overlay.visible
    pump(root,2.2)
    assert not app.playing and app.track_index==2
    app.close()
print('PASS: Unicode MP4 H264/AAC, embedded frame rendering, native/external subtitle suppression, pause, seek, volume, audio subtitle restoration, mixed-media autoplay, final stop')
