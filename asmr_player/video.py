"""MP4 video/audio playback, rendered inside Tk with FFPyPlayer/FFmpeg."""
from pathlib import Path
import math
import os
import sys
import site
import time
from PIL import Image
from .audio import AudioError

_DLL_HANDLES = []


def media_player_class():
    # pip --target stores the wheel's FFmpeg/SDL data under _runtime/share.
    if not _DLL_HANDLES and hasattr(os, 'add_dll_directory'):
        roots=[Path(__file__).resolve().parents[1]/'_runtime/share/ffpyplayer',Path(sys.prefix)/'share/ffpyplayer',Path(site.USER_BASE)/'share/ffpyplayer']
        for root in roots:
            for folder in root.glob('*/bin'):
                _DLL_HANDLES.append(os.add_dll_directory(str(folder.resolve())))
    os.environ.setdefault('SDL_AUDIODRIVER','wasapi')
    from ffpyplayer.player import MediaPlayer
    return MediaPlayer


class VideoPlayer:
    def __init__(self):
        self.player = None
        self.opened = False
        self.length = 0
        self.volume = 70
        self.paused = True
        self.eof = False
        self.error = None
        self.frame_revision = 0
        self.loaded_at = 0
        self.frames_seen = 0
        self.path = None
        self.start_offset = 0
        self.metadata_ready = False
        self.output_size = None

    def callback(self, selector, value):
        if self.opened and selector.endswith(':error') and value:
            self.error = str(value)

    def _open_at(self, position, playing):
        if self.player is not None:
            old,self.player = self.player,None
            old.close_player()
        self.error = None
        self.eof = False
        self.metadata_ready = False
        self.output_size = None
        self.start_offset = max(0,int(position))
        self.opened = True
        self.loaded_at = time.monotonic()
        options = {'paused':not playing,'out_fmt':'rgb24','sn':True,'volume':self.volume/100,
                   'autoexit':False,'framedrop':True}
        if self.start_offset:
            seconds=self.start_offset/1000
            # Seek to the preceding keyframe, then trim BOTH streams to the same
            # absolute timestamp. Avoid FFPyPlayer's single-stream accurate seek.
            options.update(ss=seconds,vf=[f'trim=start={seconds}'],af=f'atrim=start={seconds}')
        self.player=media_player_class()(str(self.path),callback=self.callback,loglevel='error',ff_opts=options)
        self.paused=not playing
        self.frame_revision+=1

    def load(self, path):
        self.close()
        self.path=Path(path).resolve()
        if not self.path.is_file(): raise AudioError(f'文件不存在：{self.path}')
        try:
            self.frames_seen=0
            self._open_at(0,False)
            self.refresh_metadata()
        except Exception as exc:
            self.close()
            raise AudioError(str(exc)) from exc

    def refresh_metadata(self):
        if self.error: raise AudioError(self.error)
        if not self.player: return
        duration = self.player.get_metadata().get('duration')
        if duration is not None and math.isfinite(duration) and duration > 0:
            self.length = round(duration * 1000)
            self.metadata_ready = True

    def position(self):
        if not self.player: return 0
        self.refresh_metadata()
        if self.eof and self.length: return self.length
        if not self.metadata_ready: return self.start_offset
        pts = self.player.get_pts()
        if pts is None or not math.isfinite(pts): return self.start_offset
        value = max(self.start_offset, round(pts*1000))
        return min(self.length,value) if self.length else value

    def play(self, position=None):
        if not self.player: raise AudioError('尚未载入视频')
        if position is not None and (self.eof or abs(int(position)-self.position())>100):
            self.seek(position, True)
        self.eof = False
        self.player.set_pause(False)
        self.paused = False

    def pause(self):
        if self.player: self.player.set_pause(True)
        self.paused = True

    def seek(self, position, playing):
        if not self.player: return
        target=max(0,int(position))
        if self.length: target=min(target,self.length-1)
        try:
            self._open_at(target,playing)
        except Exception as exc:
            self.close()
            raise AudioError(str(exc)) from exc

    def set_volume(self,value):
        self.volume = max(0,min(100,int(float(value))))
        if self.player: self.player.set_volume(self.volume/100)

    def mode(self):
        if self.error: raise AudioError(self.error)
        return 'stopped' if self.eof else ('paused' if self.paused else 'playing')

    def set_surface_size(self,width,height):
        if not self.player:return False
        self.refresh_metadata()
        if not self.metadata_ready:return False
        source=self.player.get_metadata().get('src_vid_size',(0,0))
        if not source or not source[0] or not source[1]:return False
        scale=min(width/source[0],height/source[1],1.)
        target=(max(2,int(source[0]*scale)//2*2),max(2,int(source[1]*scale)//2*2))
        if target!=self.output_size:
            self.player.set_size(*target)
            self.output_size=target
        return True

    def frame(self, force=False, show=True):
        if not self.player: return None,0.02
        self.refresh_metadata()
        frame,value = self.player.get_frame(force_refresh=force,show=show)
        if value=='eof':
            self.eof = True
            return None,0.05
        if frame is None:
            if not self.length and time.monotonic()-self.loaded_at>8:
                raise AudioError('视频读取失败或没有可播放的媒体流')
            return None,0.02
        image,pts = frame
        if not show or image is None:
            return None,max(0,float(value)) if isinstance(value,(int,float)) else .02
        self.frames_seen += 1
        width,height = image.get_size()
        picture = Image.frombytes('RGB',(width,height),bytes(image.to_bytearray()[0]))
        return picture,max(0,float(value)) if isinstance(value,(int,float)) else 0

    def close(self):
        self.opened = False
        if self.player is not None:
            player,self.player = self.player,None
            player.close_player()
        self.length = 0
        self.paused = True
        self.eof = False
        self.error = None


class MediaBackend:
    """Keep the existing playback controls identical for audio and video."""
    def __init__(self):
        from .audio import AudioPlayer
        self.backend = AudioPlayer()
        self.volume = 70
        self.is_video = False

    @property
    def opened(self): return self.backend.opened
    @property
    def length(self): return self.backend.length
    @property
    def frame_revision(self): return id(self.backend),getattr(self.backend,'frame_revision',0)

    def load(self,path):
        from .audio import AudioPlayer
        self.close()
        self.is_video = Path(path).suffix.lower()=='.mp4'
        self.backend = VideoPlayer() if self.is_video else AudioPlayer()
        self.backend.set_volume(self.volume)
        self.backend.load(path)

    def play(self,position=None): self.backend.play(position)
    def pause(self): self.backend.pause()
    def position(self): return self.backend.position()
    def mode(self): return self.backend.mode()
    def seek(self,position,playing): self.backend.seek(position,playing)
    def set_volume(self,value):
        self.volume = max(0,min(100,int(float(value))))
        self.backend.set_volume(value)
    def set_surface_size(self,width,height):
        return self.backend.set_surface_size(width,height) if self.is_video else False
    def frame(self,force=False,show=True):
        return self.backend.frame(force,show) if self.is_video else (None,0.05)
    def close(self): self.backend.close()
