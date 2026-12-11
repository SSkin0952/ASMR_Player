"""Dedicated Windows message thread for background subtitle visibility control."""
import ctypes
from ctypes import wintypes
import threading


class OverlayHotkey:
    ID=0xA51
    def __init__(self,on_toggle):
        self.on_toggle=on_toggle
        self.registered=False;self.thread_id=0
        self.ready=threading.Event();self.stopped=threading.Event()
        self.thread=threading.Thread(target=self.run,daemon=True,name='subtitle-hotkey')
        self.thread.start()

    def run(self):
        user=ctypes.WinDLL('user32',use_last_error=True)
        kernel=ctypes.WinDLL('kernel32')
        kernel.GetCurrentThreadId.restype=wintypes.DWORD
        user.RegisterHotKey.argtypes=[wintypes.HWND,ctypes.c_int,wintypes.UINT,wintypes.UINT]
        user.UnregisterHotKey.argtypes=[wintypes.HWND,ctypes.c_int]
        user.PeekMessageW.argtypes=[ctypes.POINTER(wintypes.MSG),wintypes.HWND,wintypes.UINT,wintypes.UINT,wintypes.UINT]
        user.GetMessageW.argtypes=[ctypes.POINTER(wintypes.MSG),wintypes.HWND,wintypes.UINT,wintypes.UINT]
        self.thread_id=kernel.GetCurrentThreadId()
        message=wintypes.MSG()
        user.PeekMessageW(ctypes.byref(message),None,0,0,0)
        self.registered=bool(user.RegisterHotKey(None,self.ID,0x0001|0x0002|0x4000,ord('S')))
        self.ready.set()
        if not self.registered:return
        try:
            while not self.stopped.is_set():
                status=user.GetMessageW(ctypes.byref(message),None,0,0)
                if status<=0:break
                if message.message==0x0312 and message.wParam==self.ID:
                    self.on_toggle()
        finally:
            user.UnregisterHotKey(None,self.ID)
            self.registered=False

    def close(self):
        self.stopped.set()
        if self.thread_id:
            user=ctypes.WinDLL('user32')
            user.PostThreadMessageW.argtypes=[wintypes.DWORD,wintypes.UINT,wintypes.WPARAM,wintypes.LPARAM]
            user.PostThreadMessageW(self.thread_id,0x0012,0,0)
        self.thread.join(timeout=.2)
