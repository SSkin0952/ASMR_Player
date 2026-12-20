"""Independent topmost subtitle window; remains visible when the player is minimized."""
import ctypes
from ctypes import wintypes
from .i18n import tk


class SubtitleOverlay:
    def __init__(self, root, family, size, center_point=None, moved=None, hide=None, *, legacy_location=None):
        self.root = root
        self.window = tk.Toplevel(root)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.attributes('-topmost', True)
        self.window.configure(bg='#303b4c')
        self.label = tk.Label(self.window, text='', localize=False, font=(family, size), fg='#edf1f5', bg='#111923',
                              padx=24, pady=16, justify='center', cursor='fleur')
        self.label.pack(fill='both', expand=True, padx=1, pady=1)
        self.center_point = center_point
        self.legacy_location = legacy_location
        self.bounds = None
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

    def place(self, center_point, width, height, workarea):
        left, top, right, bottom = workarea
        center_x, center_y = center_point
        x = max(left, min(center_x - width // 2, right - width))
        y = max(top, min(center_y - height // 2, bottom - height))
        self.bounds = (x, y, width, height)
        self.window.geometry(f'{width}x{height}+{x}+{y}')
        return x + width // 2, y + height // 2

    def show(self, text):
        if not text:
            if self.visible:
                self.window.withdraw()
                self.visible = False
            return
        if text != self.text:
            self.text = text
            workarea = self.workarea()
            left, top, right, bottom = workarea
            self.label.configure(text=text, wraplength=min(1000, max(300, right - left - 100)))
            self.window.update_idletasks()
            width = min(self.window.winfo_reqwidth(), right - left - 30)
            height = min(self.window.winfo_reqheight(), bottom - top - 30)
            if self.center_point is None:
                if self.legacy_location is None:
                    self.center_point = ((left + right) // 2, (top + bottom) // 2)
                else:
                    x, y = self.legacy_location
                    self.center_point = (x + width // 2, y + height // 2)
                    self.legacy_location = None
                    if self.moved:
                        self.moved(self.center_point)
            self.place(self.center_point, width, height, workarea)
        if not self.visible:
            self.window.deiconify()
            self.window.update_idletasks()
            self.detach_owner()
            self.window.attributes('-topmost', True)
            self.visible = True

    def center(self):
        workarea = self.workarea()
        left, top, right, bottom = workarea
        self.center_point = ((left + right) // 2, (top + bottom) // 2)
        self.legacy_location = None
        if self.bounds is not None:
            _, _, width, height = self.bounds
            self.place(self.center_point, width, height, workarea)
        if self.moved:
            self.moved(self.center_point)

    def drag_start(self, event):
        if self.bounds is not None:
            x, y, width, height = self.bounds
            self.drag = (event.x_root - (x + width // 2), event.y_root - (y + height // 2))
        return 'break'

    def drag_move(self, event):
        if self.drag is not None:
            _, _, width, height = self.bounds
            center = (event.x_root - self.drag[0], event.y_root - self.drag[1])
            self.center_point = self.place(center, width, height, self.workarea())
        return 'break'

    def drag_end(self, event):
        if self.drag is not None and self.moved:
            self.moved(self.center_point)
        self.drag = None
        return 'break'

    def close(self):
        self.window.destroy()
