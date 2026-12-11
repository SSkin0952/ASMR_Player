"""Streaming WAV/MP3 playback through the bundled miniaudio WASAPI backend."""
import audioop
from pathlib import Path
import time
import miniaudio


class AudioError(RuntimeError):
    pass


class AudioPlayer:
    def __init__(self):
        self.device = self.stream = None
        self.opened = False
        self.length = 0
        self.volume = 70
        self.path = None
        self.offset = 0
        self.started = None
        self.decode_error = None

    def load(self, path):
        self.close()
        self.path = Path(path).resolve()
        try:
            info = miniaudio.get_file_info(str(self.path))
            self.length = round(info.duration * 1000)
            if self.length <= 0: raise ValueError('音频没有可播放的内容')
            self.device = miniaudio.PlaybackDevice(buffersize_msec=80, backends=[miniaudio.Backend.WASAPI, miniaudio.Backend.DSOUND, miniaudio.Backend.WINMM])
            self.opened = True
        except Exception as exc:
            self.close()
            raise AudioError(str(exc)) from exc

    def _samples(self, decoder):
        try:
            frames = yield b''
            while True:
                try:
                    samples = decoder.send(frames)
                    data = audioop.mul(samples.tobytes(), 2, self.volume / 100)
                except StopIteration:
                    data = b'\0' * (frames * 4)
                frames = yield data
        except Exception as exc:
            self.decode_error = str(exc)
        finally:
            decoder.close()

    def _halt(self):
        if self.device: self.device.stop()
        if self.stream:
            self.stream.close()
            self.stream = None

    def play(self, position=None):
        if not self.opened: raise AudioError('尚未载入音频')
        position = self.position() if position is None else position
        try:
            self._halt()
            self.offset = max(0, min(int(position), self.length))
            self.decode_error = None
            decoder = miniaudio.stream_file(str(self.path), seek_frame=round(self.offset * 44.1))
            self.stream = self._samples(decoder)
            next(self.stream)
            self.device.start(self.stream)
            self.started = time.monotonic()
        except Exception as exc:
            self.started = None
            raise AudioError(str(exc)) from exc

    def pause(self):
        self.offset = self.position()
        self.started = None
        try: self._halt()
        except Exception as exc: raise AudioError(str(exc)) from exc

    def position(self):
        if self.decode_error: raise AudioError(self.decode_error)
        elapsed = (time.monotonic() - self.started) * 1000 if self.started is not None else 0
        return min(self.length, int(self.offset + elapsed))

    def mode(self):
        if self.started is not None and self.position() >= self.length:
            self.pause()
            return 'stopped'
        return 'playing' if self.started is not None else 'paused'

    def seek(self, position, playing):
        self.pause()
        self.offset = max(0, min(int(position), max(0, self.length - 1)))
        if playing: self.play(self.offset)

    def set_volume(self, value):
        self.volume = max(0, min(100, int(float(value))))

    def close(self):
        self.started = None
        self._halt()
        if self.device:
            self.device.close()
            self.device = None
        self.opened, self.length, self.offset = False, 0, 0
        self.decode_error = None
