"""Independent topmost subtitle window; remains visible when the player is minimized."""
import ctypes
from ctypes import wintypes
from .i18n import tk


class SubtitleOverlay:
    def __init__(self, root, family, size, location=None, moved=None, hide=None):
        self.root = root
        self.window = tk.Toplevel(root)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.attributes('-topmost', True)
        self.window.configure(bg='#303b4c')
        self.label = tk.Label(self.window, text='', localize=False, font=(family, size), fg='#edf1f5', bg='#111923',
                              padx=24, pady=16, justify='center', cursor='fleur')
        self.label.pack(fill='both', expand=True, padx=1, pady=1)
        self.location = location
        self.moved = moved
        self.visible = False
        self.text = None
        self.drag = None
        self.menu=tk.Menu(self.window,tearoff=False,bg='#1b222e',fg='#edf1f5',activebackground='#3b4c63',activeforeground='#edf1f5')
        if hide:self.menu.add_command(label='隐藏字幕  (Ctrl+Alt+S)',command=hide)
        for widget in (self.window, self.label):
            widget.bind('<ButtonPress-1>', self.drag_start)
            widget.bind('<B1-Motion>', self.drag_move)
            widget.bind('<ButtonRelease-1>', self.drag_end)
            if hide:widget.bind('<Button-3>',self.show_menu)

    def show_menu(self,event):
        try:self.menu.tk_popup(event.x_root,event.y_root)
        finally:self.menu.grab_release()
        return 'break'

    def detach_owner(self):
        # Unowned tool windows are not hidden by Windows when their creator minimizes.
        user = ctypes.WinDLL('user32', use_last_error=True)
        user.GetParent.argtypes = [wintypes.HWND]
        user.GetParent.restype = wintypes.HWND
        hwnd = user.GetParent(self.window.winfo_id()) or self.window.winfo_id()
        setter = user.SetWindowLongPtrW if ctypes.sizeof(ctypes.c_void_p) == 8 else user.SetWindowLongW
        setter.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        setter.restype = ctypes.c_ssize_t
        setter(hwnd, -8, 0)  # GWLP_HWNDPARENT
        user.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user.GetWindowLongW.restype = ctypes.c_long
        style = user.GetWindowLongW(hwnd, -20)
        setter(hwnd, -20, (style | 0x80 | 0x08000000) & ~0x40000)  # TOOLWINDOW / NOACTIVATE

    def workarea(self):
        rect = wintypes.RECT()
        ctypes.windll.user32.SystemParametersInfoW(48, 0, ctypes.byref(rect), 0)
        return rect.left, rect.top, rect.right, rect.bottom

    def update_font(self, family, size):
        self.label.configure(font=(family, size))
        self.text = None

    def show(self, text):
        if not text:
            if self.visible: self.window.withdraw(); self.visible = False
            return
        if text != self.text:
            self.text = text
            left, top, right, bottom = self.workarea()
            self.label.configure(text=text, wraplength=min(1000, max(300, right - left - 100)))
            self.window.update_idletasks()
            width = min(self.window.winfo_reqwidth(), right - left - 30)
            height = min(self.window.winfo_reqheight(), bottom - top - 30)
            if self.location is None:
                self.location = ((left + right - width) // 2, (top + bottom - height) // 2)
            x, y = self.location
            x = max(left, min(x, right - width))
            y = max(top, min(y, bottom - height))
            self.location = (x, y)
            self.window.geometry(f'{width}x{height}+{x}+{y}')
        if not self.visible:
            self.window.deiconify()
            self.window.update_idletasks()
            self.detach_owner()
            self.window.attributes('-topmost', True)
            self.visible = True

    def center(self):
        left, top, right, bottom = self.workarea()
        self.window.update_idletasks()
        width, height = self.window.winfo_reqwidth(), self.window.winfo_reqheight()
        self.location = ((left + right - width) // 2, (top + bottom - height) // 2)
        self.window.geometry(f'+{self.location[0]}+{self.location[1]}')
        if self.moved: self.moved(self.location)

    def drag_start(self, event):
        self.drag = (event.x_root - self.window.winfo_x(), event.y_root - self.window.winfo_y())

    def drag_move(self, event):
        if not self.drag: return
        left, top, right, bottom = self.workarea()
        self.location = (max(left, min(event.x_root - self.drag[0], right - self.window.winfo_width())),
                         max(top, min(event.y_root - self.drag[1], bottom - self.window.winfo_height())))
        self.window.geometry(f'+{self.location[0]}+{self.location[1]}')

    def drag_end(self, event):
        self.drag = None
        if self.moved: self.moved(self.location)

    def close(self):
        self.window.destroy()
