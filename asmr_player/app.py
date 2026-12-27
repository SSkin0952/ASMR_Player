from pathlib import Path
from importlib.util import find_spec
import json
import os
import subprocess
import queue
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from .i18n import tk,ttk,filedialog,messagebox,LocaleManager,UIStringVar,ChoiceVar,LANGUAGES
from tkinter import font as tkfont
from PIL import Image, ImageTk, ImageOps

from .audio import AudioError
from .video import MediaBackend
from .library import scan_projects, entries, media_files, subtitle_for, ScanCancelled, is_japanese_project, first_cover, natural_key
from .cache import load_index, save_index
from .subtitles import Subtitles, parse_vtt
from .overlay import SubtitleOverlay
from .hotkey import OverlayHotkey
from .audio_picture import AudioPicture
from .auto_translate import LunaClient, translate_document, foreign_indexes, TranslationCancelled, ENGINES, SOURCES, cached_document
from .batch_translate import run_japanese_batch
from .transcription import process_speech_batch
from .covers import CoverStore,load_cover_thumbnail
from .cover_picker import CoverPicker

BG, PANEL, FIELD = '#11151d', '#1b222e', '#111923'
FG, MUTED, ACCENT, BORDER = '#edf1f5', '#93a2b7', '#f5b39b', '#303b4c'
FONT = 'Microsoft YaHei UI'
HOME = Path(__file__).resolve().parent.parent
PROJECT_SORT_FIELDS = ('项目名称', '创建日期', '修改日期')
PROJECT_SORT_DIRECTIONS = ('升序', '降序')
PROJECT_VTT_FILTERS = ('全部项目', '有 VTT', '无 VTT')


class ProjectTitle(tk.Frame):
    def __init__(self, parent, name, open_project):
        super().__init__(parent, bg=PANEL)
        width = 185
        self.title_font = tkfont.Font(root=self, font=(FONT, 11, 'bold'))
        line_height = self.title_font.metrics('linespace')
        height = 3 * line_height
        self.canvas = tk.Canvas(self, width=width, height=height, bg=PANEL,
                                highlightthickness=0, cursor='hand2', takefocus=True,
                                yscrollincrement=line_height)
        self.canvas.pack(side='left')
        title = self.canvas.create_text(width / 2, 0, text=name, anchor='n',
                                        width=width - 8, justify='center',
                                        fill=FG, font=self.title_font, localize=False)
        self.open_project = open_project
        self.press_y = 0
        self.dragged = False
        self.canvas.bind('<ButtonPress-1>', self.press)
        self.canvas.bind('<B1-Motion>', self.drag)
        self.canvas.bind('<ButtonRelease-1>', self.release)
        self.canvas.bind('<Return>', lambda event: self.open_project())

        if self.canvas.bbox(title)[3] > height:
            scrollbar = ttk.Scrollbar(self, orient='vertical', command=self.canvas.yview)
            scrollbar.pack(side='right', fill='y')
            width -= scrollbar.winfo_reqwidth()
            self.canvas.coords(title, width / 2, 0)
            self.canvas.itemconfigure(title, width=width - 8)
            self.canvas.configure(width=width, yscrollcommand=scrollbar.set)
            for widget in (self.canvas, scrollbar):
                widget.bind('<MouseWheel>', self.scroll_title)
            self.canvas.bind('<Up>', lambda event: self.scroll_steps(-1))
            self.canvas.bind('<Down>', lambda event: self.scroll_steps(1))
        self.canvas.configure(scrollregion=(0, 0, width, max(height, self.canvas.bbox(title)[3])))

    def press(self, event):
        self.canvas.focus_set()
        self.press_y = event.y
        self.dragged = False
        self.canvas.scan_mark(0, event.y)

    def drag(self, event):
        if self.dragged or abs(event.y - self.press_y) >= 4:
            self.dragged = True
            self.canvas.scan_dragto(0, event.y, gain=1)

    def release(self, event):
        if not self.dragged and self.canvas.winfo_containing(event.x_root, event.y_root) == self.canvas:
            self.open_project()

    def scroll_steps(self, steps):
        self.canvas.yview_scroll(steps, 'units')
        return 'break'

    def scroll_title(self, event):
        if event.delta:
            steps = max(1, abs(event.delta) // 120)
            return self.scroll_steps(-steps if event.delta > 0 else steps)
        return 'break'


def clock(milliseconds):
    seconds = max(0, int(milliseconds) // 1000)
    return f'{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02}' if seconds >= 3600 else f'{seconds // 60:02}:{seconds % 60:02}'


class App:
    def __init__(self, root, settings_path=None):
        self.root = root
        self.settings_path = Path(settings_path) if settings_path else HOME / 'data' / 'settings.json'
        try:
            self.settings = json.loads(self.settings_path.read_text(encoding='utf-8'))
            if not isinstance(self.settings, dict): self.settings = {}
        except (OSError, ValueError): self.settings = {}
        self.locale=LocaleManager(root,self.settings.get('ui_language','zh_CN'))
        self.ui_language_label=tk.StringVar(value=LANGUAGES[self.locale.language]+' ▾')
        if not isinstance(self.settings.get('history'), dict): self.settings['history'] = {}
        self.cover_store=CoverStore(self.settings_path.parent/'project-covers.json')
        self.background_store=CoverStore(self.settings_path.parent/'project-backgrounds.json')
        self.picture_context=None
        self.picture_project=None
        self.picture_fullscreen=False
        self.picture_previous_fullscreen=False
        self.cover_picker=None
        self.cover_widgets={}
        self.cover_pool=ThreadPoolExecutor(max_workers=2,thread_name_prefix='shelf-thumbnail')
        self.cover_futures=[]
        self.shelf_generation=0
        self.shelf_cards=[]
        self.project_cards = {}
        self.project_dates = {}
        self.search_job = None
        self.project_query = tk.StringVar(master=root)
        self.project_vtt_filter = ChoiceVar(root, PROJECT_VTT_FILTERS[0])
        sort_field = self.settings.get('project_sort_field')
        sort_direction = self.settings.get('project_sort_direction')
        self.project_sort_field = ChoiceVar(root, sort_field if sort_field in PROJECT_SORT_FIELDS else PROJECT_SORT_FIELDS[0])
        self.project_sort_direction = ChoiceVar(root, sort_direction if sort_direction in PROJECT_SORT_DIRECTIONS else PROJECT_SORT_DIRECTIONS[0])
        self.cover_sources={}
        self.layout_columns=0
        self.stage_job=None
        self.resize_until=0
        self.video_target_size=None
        self.audio = MediaBackend()
        self.events = queue.Queue()
        self.generation = 0
        self.subtitle_generation = 0
        self.batch_generation = 0
        self.batch_cancel = threading.Event()
        self.batch_running = False
        self.batch_engine = None
        self.foreground_translation_active = False
        self.batch_percent = tk.DoubleVar(value=0)
        self.batch_status = UIStringVar(master=root,value='【日文版】项目将在导入后预翻译')
        self.translation_cancel = threading.Event()
        self.translation_position = 0
        self.subtitle_finished = False
        self.translator = LunaClient(HOME, self.settings_path.parent)
        self.speech_cancel = None
        self.speech_outputs = set()
        self.speech_percent = tk.DoubleVar(value=0)
        self.speech_status = UIStringVar(master=root)
        self.import_percent = tk.DoubleVar(value=0)
        self.import_status = UIStringVar(master=root,value='尚未导入目录')
        self.projects, self.photos, self.tracks = [], [], []
        self.project = self.folder = self.current = None
        self.track_index = -1
        self.playing = self.dragging = self.closed = False
        self.caption = Subtitles()
        self.subtitle_note = '点击音频或视频开始播放'
        self.stats = self.settings.setdefault('playback_stats', {})
        self.progress_rows = {}
        self.bar_images = {}
        self.completed = False
        self.last_save = time.monotonic()
        self.video_job = None
        self.video_pending = None
        self.video_deadline = 0
        self.video_revision = None
        self.video_last_frame = None
        self.video_photo = None
        self.video_resize = False
        self.library_path = tk.StringVar(value=self.settings.get('library', ''))
        self.status = UIStringVar(master=root,value='选择音频库：目录下的每个一级文件夹会成为一个项目。')
        self.track_title = tk.StringVar(value=self.locale.tr('尚未播放'))
        self.folder_title = tk.StringVar(value=self.locale.tr('选择一个项目'))
        self.timer = tk.StringVar(value='00:00 / 00:00')
        self.volume = tk.DoubleVar(value=self.settings.get('volume', 70))
        self.progress = tk.DoubleVar(value=0)
        self.auto_next = tk.BooleanVar(value=self.settings.get('auto_next', True))
        self.subs_enabled = tk.BooleanVar(value=True)
        self.auto_translate_enabled = tk.BooleanVar(value=self.settings.get('auto_translate', True))
        self.batch_auto = tk.BooleanVar(value=self.settings.get('batch_auto_japanese', True))
        self.translation_engine = tk.StringVar(value=self.settings.get('translation_engine', 'Google'))
        self.translation_source = ChoiceVar(master=root,value=self.settings.get('translation_source', '自动检测'))
        self.translation_status = UIStringVar(master=root,value='字幕将按界面语言翻译 · 译文保存在本地缓存')
        self.overlay_enabled = tk.BooleanVar(value=self.settings.get('overlay', True))
        self.picture_enabled=tk.BooleanVar(value=self.settings.get('audio_picture_enabled',True))
        self.picture_fill=tk.BooleanVar(value=self.settings.get('audio_picture_fill',False))
        self.subtitle_font = tk.StringVar(value=self.settings.get('subtitle_font', FONT))
        self.subtitle_size = tk.StringVar(value=str(self.settings.get('subtitle_size', 28)))
        self.style()
        self.locale.set_title('ASMR Player · 音频书架')
        root.geometry('1360x900'); root.minsize(1050, 700); root.configure(bg=BG)
        self.build()
        self.draw_cards()
        self.overlay = SubtitleOverlay(root, self.subtitle_font.get(), int(self.subtitle_size.get()),
                                       self.settings.get('subtitle_center'), self.overlay_moved,
                                       lambda: self.overlay_enabled.set(False),
                                       legacy_location=self.settings.get('subtitle_location'))
        self.overlay_enabled.trace_add('write',self.overlay_visibility_changed)
        self.picture_enabled.trace_add('write',self.picture_options_changed)
        self.picture_fill.trace_add('write',self.picture_options_changed)
        self.overlay_hotkey=OverlayHotkey(lambda:self.events.put(('overlay-toggle',0,None)))
        self.hotkey_checked=False
        self.subtitle_font.trace_add('write', self.update_subtitle_font)
        self.subtitle_size.trace_add('write', self.update_subtitle_font)
        self.update_subtitle_font()
        for variable in (self.auto_translate_enabled, self.translation_engine, self.translation_source):
            variable.trace_add('write', self.translation_options_changed)
        self.audio.set_volume(self.volume.get())
        root.protocol('WM_DELETE_WINDOW', self.close)
        root.bind('<space>', self.space)
        root.bind('<Left>', lambda e: self.keyboard_seek(-5000))
        root.bind('<Right>', lambda e: self.keyboard_seek(5000))
        root.bind('<F11>',lambda event:self.picture_fullscreen_key())
        root.bind('<Escape>',lambda event:self.exit_picture() if self.picture_fullscreen else self.set_fullscreen(False))
        root.bind('<Map>',self.window_visibility)
        root.bind('<Unmap>',self.window_visibility)
        self.poll_job = root.after(100, self.poll)
        self.video_job = root.after(20, self.render_video)
        if self.library_path.get(): self.refresh(use_cache=True)
        root.after(300, self.offer_resume)

    def style(self):
        style = ttk.Style(self.root); style.theme_use('clam')
        style.configure('TFrame', background=BG)
        style.configure('TLabel', background=BG, foreground=FG, font=(FONT, 10))
        style.configure('Muted.TLabel', foreground=MUTED, font=(FONT, 9))
        style.configure('Title.TLabel', font=(FONT, 23, 'bold'))
        style.configure('TButton', background=PANEL, foreground=FG, padding=(12, 8), font=(FONT, 10), borderwidth=0)
        style.map('TButton', background=[('active', '#303e50')])
        style.configure('Accent.TButton', background=ACCENT, foreground='#2b211e', padding=(14, 9))
        style.map('Accent.TButton', background=[('active', '#ffd0bc')])
        style.configure('TEntry', fieldbackground=FIELD, foreground=FG, insertcolor=FG, padding=7, bordercolor=BORDER)
        style.configure('TCombobox', fieldbackground=FIELD, background=PANEL, foreground=FG, padding=5, arrowsize=14)
        style.map('TCombobox', fieldbackground=[('readonly', FIELD)], foreground=[('readonly', FG)])
        style.configure('TSpinbox', fieldbackground=FIELD, background=PANEL, foreground=FG, insertcolor=FG, padding=5, arrowsize=12)
        style.configure('TCheckbutton', background=BG, foreground=MUTED, font=(FONT, 9))
        style.map('TCheckbutton', background=[('active', BG)], foreground=[('active', FG)])
        style.configure('Treeview', background=FIELD, fieldbackground=FIELD, foreground=FG,
                        rowheight=34, borderwidth=0, font=(FONT, 10))
        style.map('Treeview', background=[('selected', '#3b4c63')])
        style.configure('Import.Horizontal.TProgressbar', background=ACCENT, troughcolor=BORDER, borderwidth=0)
        style.configure('Horizontal.TScale', background=BG, troughcolor=BORDER)
        style.configure('Vertical.TScrollbar', background=PANEL, troughcolor=BG, borderwidth=0)

    def button(self, parent, text, command, accent=False):
        return ttk.Button(parent, text=text, command=command, style='Accent.TButton' if accent else 'TButton')

    def build(self):
        header = ttk.Frame(self.root); header.pack(fill='x', padx=24, pady=(20, 12))
        ttk.Label(header, text='ASMR Player', style='Title.TLabel').pack(side='left')
        ttk.Label(header, text='音频项目  /  连续播放  /  同步字幕', style='Muted.TLabel').pack(side='left', padx=22)
        self.language_button=ttk.Button(header,textvariable=self.ui_language_label,command=self.show_language_menu)
        self.language_button.pack(side='right',padx=(8,0))
        self.language_menu=tk.Menu(header,tearoff=False,localize=False)
        for code,label in LANGUAGES.items():self.language_menu.add_command(label=label,command=lambda lang=code:self.change_language(lang))
        self.button(header, '我的音频库', self.show_library).pack(side='right')
        self.button(header, 'VTT 翻译', self.open_translator).pack(side='right', padx=8)
        self.tools_button = self.button(header, '▸ 工具设置', self.toggle_tools_panel)
        self.tools_button.pack(side='right')
        self.tools_panel = ttk.Frame(self.root)
        paths = ttk.Frame(self.tools_panel); paths.pack(fill='x', pady=(0, 14))
        ttk.Label(paths, text='音频库位置').pack(side='left', padx=(0, 12))
        path_entry = ttk.Entry(paths, textvariable=self.library_path); path_entry.pack(side='left', fill='x', expand=True)
        path_entry.bind('<Return>', lambda e: self.refresh())
        self.button(paths, '选择目录', self.pick_library, True).pack(side='left', padx=8)
        self.button(paths, '刷新', self.refresh).pack(side='left')
        self.speech_button = self.button(paths, '批量生成字幕', self.start_speech_batch)
        self.speech_button.pack(side='left', padx=(8, 0))
        subtitle_tools = ttk.Frame(self.tools_panel); subtitle_tools.pack(fill='x', pady=(0, 12))
        self.overlay_toggle_button=self.button(subtitle_tools,'隐藏悬浮字幕' if self.overlay_enabled.get() else '显示悬浮字幕',self.toggle_overlay)
        self.overlay_toggle_button.pack(side='left')
        ttk.Label(subtitle_tools, text='字体', style='Muted.TLabel').pack(side='left', padx=(18, 6))
        fonts = sorted(set(tkfont.families(root=self.root)))
        font_box = ttk.Combobox(subtitle_tools, textvariable=self.subtitle_font, values=fonts, state='readonly', width=24)
        font_box.pack(side='left')
        ttk.Label(subtitle_tools, text='字号', style='Muted.TLabel').pack(side='left', padx=(14, 6))
        ttk.Spinbox(subtitle_tools, textvariable=self.subtitle_size, from_=12, to=80, width=5).pack(side='left')
        self.button(subtitle_tools, '字幕居中', self.center_subtitles).pack(side='left', padx=10)
        ttk.Label(subtitle_tools, text='Ctrl+Alt+S 显隐 · 字幕右键可隐藏', style='Muted.TLabel').pack(side='left', padx=4)
        translation_tools = ttk.Frame(self.tools_panel); translation_tools.pack(fill='x', pady=(0, 10))
        self.auto_translation_button=ttk.Checkbutton(translation_tools,text='自动翻译 → '+LANGUAGES[self.locale.language],variable=self.auto_translate_enabled)
        self.auto_translation_button.pack(side='left')
        ttk.Label(translation_tools, text='引擎', style='Muted.TLabel').pack(side='left', padx=(12, 5))
        ttk.Combobox(translation_tools, textvariable=self.translation_engine, values=list(ENGINES), state='readonly', width=8).pack(side='left')
        ttk.Label(translation_tools, text='原文', style='Muted.TLabel').pack(side='left', padx=(12, 5))
        ttk.Combobox(translation_tools, textvariable=self.translation_source, values=list(SOURCES), state='readonly', width=12).pack(side='left')
        ttk.Label(translation_tools, textvariable=self.translation_status, style='Muted.TLabel').pack(side='left', padx=12)
        self.batch_button = self.button(translation_tools, '预翻译日文项目', self.toggle_batch)
        self.batch_button.pack(side='right')

        self.content = ttk.Frame(self.root); self.content.pack(fill='both', expand=True, padx=24)
        self.shelf = ttk.Frame(self.content)
        bar = ttk.Frame(self.shelf); bar.pack(fill='x', pady=(0, 12))
        self.count_label = ttk.Label(bar, text='我的音频项目', font=(FONT, 13, 'bold')); self.count_label.pack(side='left')
        self.button(bar, '继续上次播放', self.resume_last).pack(side='right')
        filters = ttk.Frame(self.shelf)
        filters.pack(fill='x', pady=(0, 8))
        ttk.Label(filters, text='搜索项目名称').pack(side='left', padx=(0, 8))
        self.project_search = ttk.Entry(filters, textvariable=self.project_query)
        self.project_search.pack(side='left', fill='x', expand=True)
        self.project_search.bind('<Escape>', self.clear_project_search)
        self.button(filters, '清空搜索', self.clear_project_search).pack(side='left', padx=8)
        ttk.Label(filters, text='项目排序').pack(side='left', padx=(8, 6))
        for variable, options, width in (
            (self.project_sort_field, PROJECT_SORT_FIELDS, 16),
            (self.project_sort_direction, PROJECT_SORT_DIRECTIONS, 12),
        ):
            selector = ttk.Combobox(filters, textvariable=variable, values=options,
                                    state='readonly', width=width)
            selector.pack(side='left', padx=(0, 6))
            selector.bind('<<ComboboxSelected>>', self.project_sort_changed)
        vtt_selector = ttk.Combobox(filters, textvariable=self.project_vtt_filter,
                                    values=PROJECT_VTT_FILTERS, state='readonly', width=13)
        vtt_selector.pack(side='left')
        vtt_selector.bind('<<ComboboxSelected>>', lambda event: self.apply_project_view())
        self.project_query.trace_add('write', self.schedule_project_search)
        self.canvas = tk.Canvas(self.shelf, bg=BG, highlightthickness=0)
        scroll = ttk.Scrollbar(self.shelf, orient='vertical', command=self.canvas.yview)
        scroll.pack(side='right', fill='y'); self.canvas.pack(side='left', fill='both', expand=True)
        self.canvas.configure(yscrollcommand=scroll.set)
        self.cards = tk.Frame(self.canvas, bg=BG)
        self.cards_window = self.canvas.create_window(0, 0, window=self.cards, anchor='nw')
        self.cards.bind('<Configure>', lambda e: self.canvas.configure(scrollregion=self.canvas.bbox('all')))
        self.resize_job = None
        self.empty_shelf = None
        self.columns = 0
        self.canvas.bind('<Configure>', self.resize_shelf)
        self.root.bind('<MouseWheel>', self.wheel)
        self.detail = ttk.Frame(self.content)
        navigation = ttk.Frame(self.detail); navigation.pack(fill='x', pady=(0, 12))
        self.button(navigation, '‹  返回音频库', self.show_library).pack(side='left')
        self.button(navigation, '↑  上级目录', self.up).pack(side='left', padx=8)
        self.button(navigation, '更换封面', self.pick_cover).pack(side='left', padx=(0,8))
        self.button(navigation,'更换播放图片',self.pick_background).pack(side='left',padx=(0,8))
        self.button(navigation,'图片全屏',self.enter_picture).pack(side='left',padx=(0,8))
        ttk.Checkbutton(navigation,text='播放图片',variable=self.picture_enabled).pack(side='left')
        self.button(navigation, '在资源管理器打开', self.reveal).pack(side='right')
        ttk.Label(navigation, textvariable=self.folder_title, style='Muted.TLabel').pack(side='left', padx=12)
        body = ttk.Frame(self.detail); body.pack(fill='both', expand=True)
        sidebar = ttk.Frame(body, width=310); sidebar.pack(side='left', fill='y', padx=(0, 16)); sidebar.pack_propagate(False)
        ttk.Label(sidebar, text='目录与选集', font=(FONT, 12, 'bold')).pack(anchor='w', pady=(0, 8))
        self.browser = ttk.Treeview(sidebar, show='tree', selectmode='browse')
        bs = ttk.Scrollbar(sidebar, orient='vertical', command=self.browser.yview)
        bs.pack(side='right', fill='y'); self.browser.pack(fill='both', expand=True)
        self.browser.configure(yscrollcommand=bs.set)
        self.browser.bind('<ButtonRelease-1>', self.choose_item)
        self.browser.tag_configure('progress', foreground=MUTED, font=(FONT, 9))
        self.browser.bind('<Return>', self.choose_item)
        ttk.Label(sidebar, text='单击目录进入 · 单击音视频切换选集\nWAV / MP3 / MP4 按文件名顺序连播', style='Muted.TLabel').pack(anchor='w', pady=10)
        stage = tk.Frame(body, bg=FIELD, highlightbackground=BORDER, highlightthickness=1)
        stage.pack(side='left', fill='both', expand=True)
        tk.Label(stage, text='S Y N C H R O N I Z E D   A U D I O', bg=FIELD, fg=MUTED, font=(FONT, 9)).pack(pady=(24, 8))
        self.stage_title = tk.Label(stage, textvariable=self.track_title, bg=FIELD, fg=ACCENT, font=(FONT, 13), wraplength=600)
        self.stage_title.pack(fill='x', padx=20)
        self.caption_label = tk.Label(stage, text=self.locale.tr(self.subtitle_note), localize=False, bg=FIELD, fg=FG, font=(FONT, 24), justify='center', wraplength=600)
        self.caption_label.pack(fill='both', expand=True, padx=35, pady=30)
        stage.bind('<Configure>',self.stage_resize)
        self.video_label = tk.Label(stage,bg='black',borderwidth=0)
        self.video_label.bind('<Configure>',self.video_surface_resize)
        self.video_label.bind('<Button-1>',lambda event:self.toggle())
        self.video_label.bind('<Double-Button-1>',lambda event:self.set_fullscreen())

        tk.Label(stage, text='空格 暂停 / 继续     ← → 快退 / 快进 5 秒     F11 全屏', bg=FIELD, fg=MUTED, font=(FONT, 9)).pack(pady=(0, 20))
        self.audio_picture=AudioPicture(self.root,stage,self.events)
        for surface in (self.audio_picture.normal,self.audio_picture.full):
            surface.bind('<Double-Button-1>',lambda event:self.picture_fullscreen_key())
        picture_bar=tk.Frame(self.audio_picture.full_frame,bg=PANEL)
        picture_bar.place(relx=1,x=-14,y=14,anchor='ne')
        self.button(picture_bar,'暂停 / 继续',self.toggle).pack(side='left')
        self.button(picture_bar,'更换图片',self.pick_background).pack(side='left',padx=5)
        ttk.Checkbutton(picture_bar,text='铺满',variable=self.picture_fill).pack(side='left',padx=5)
        self.button(picture_bar,'退出图片 (Esc)',self.exit_picture,True).pack(side='left')

        controls = ttk.Frame(self.root); controls.pack(side='bottom', fill='x', padx=24, pady=(16, 0), before=self.content)
        ttk.Label(controls, textvariable=self.track_title, font=(FONT, 11, 'bold')).pack(anchor='w')
        timeline = ttk.Frame(controls); timeline.pack(fill='x', pady=7)
        self.seekbar = ttk.Scale(timeline, variable=self.progress, from_=0, to=1)
        self.seekbar.pack(side='left', fill='x', expand=True, padx=(0, 16))
        self.seekbar.bind('<ButtonPress-1>', lambda e: setattr(self, 'dragging', True))
        self.seekbar.bind('<ButtonRelease-1>', self.seek_release)
        self.seekbar.bind('<KeyRelease>', self.seek_release)
        ttk.Label(timeline, textvariable=self.timer, width=22, anchor='e').pack(side='right')
        buttons = ttk.Frame(controls); buttons.pack(fill='x')
        self.button(buttons, '上一集', lambda: self.step(-1)).pack(side='left')
        self.play_button = self.button(buttons, '播放', self.toggle, True); self.play_button.pack(side='left', padx=8)
        self.button(buttons, '下一集', lambda: self.step(1)).pack(side='left')
        ttk.Checkbutton(buttons, text='自动连播', variable=self.auto_next).pack(side='left', padx=(20, 8))
        ttk.Checkbutton(buttons, text='显示字幕', variable=self.subs_enabled).pack(side='left')
        self.button(buttons, '重载字幕', self.reload_subtitles).pack(side='left', padx=8)
        ttk.Label(buttons, text='音量', style='Muted.TLabel').pack(side='right', padx=8)
        ttk.Scale(buttons, variable=self.volume, from_=0, to=100, length=130, command=self.set_volume).pack(side='right')
        footer = ttk.Frame(self.root)
        footer.pack(side='bottom', fill='x', padx=24, pady=(8, 10), before=controls)
        footer_header = ttk.Frame(footer)
        footer_header.pack(fill='x')
        self.status_button = self.button(footer_header, '▸ 进度与状态', self.toggle_status_panel)
        self.status_button.pack(side='left')
        self.import_footer = ttk.Frame(footer_header)
        self.import_active = False
        ttk.Label(self.import_footer, textvariable=self.import_status, style='Muted.TLabel').pack(side='left', padx=(0, 12))
        self.import_bar = ttk.Progressbar(self.import_footer, variable=self.import_percent, maximum=100, style='Import.Horizontal.TProgressbar')
        self.import_bar.pack(side='left', fill='x', expand=True)
        self.status_panel = ttk.Frame(footer)
        batch_footer = ttk.Frame(self.status_panel); batch_footer.pack(fill='x', pady=(5, 0))
        ttk.Checkbutton(batch_footer, text='预翻译【日文版】', variable=self.batch_auto, command=self.batch_option_changed).pack(side='left')
        ttk.Label(batch_footer, textvariable=self.batch_status, style='Muted.TLabel').pack(side='left', padx=10)
        ttk.Progressbar(batch_footer, variable=self.batch_percent, maximum=100, style='Import.Horizontal.TProgressbar').pack(side='left',fill='x',expand=True)
        self.speech_footer = ttk.Frame(self.status_panel)
        ttk.Label(self.speech_footer, textvariable=self.speech_status, style='Muted.TLabel').pack(side='left', padx=(0, 10))
        self.speech_stop_button = self.button(self.speech_footer, '停止字幕任务', self.stop_speech_batch)
        self.speech_stop_button.pack(side='right', padx=(8, 0))
        ttk.Progressbar(self.speech_footer, variable=self.speech_percent, maximum=100,
                        style='Import.Horizontal.TProgressbar').pack(side='left', fill='x', expand=True)
        ttk.Label(self.status_panel, textvariable=self.status, style='Muted.TLabel', wraplength=1250).pack(fill='x', pady=(6, 0))
        self.show_library()

    def toggle_tools_panel(self):
        if self.tools_panel.winfo_manager():
            self.tools_panel.pack_forget()
            self.tools_button.configure(text='▸ 工具设置')
        else:
            self.tools_panel.pack(fill='x', padx=24, before=self.content)
            self.tools_button.configure(text='▾ 工具设置')

    def toggle_status_panel(self):
        if self.status_panel.winfo_manager():
            self.status_panel.pack_forget()
            self.status_button.configure(text='▸ 进度与状态')
        else:
            self.status_panel.pack(fill='x')
            self.status_button.configure(text='▾ 进度与状态')
        self.update_import_visibility()

    def update_import_visibility(self):
        if self.import_active or self.status_panel.winfo_manager():
            self.import_footer.pack(side='left', fill='x', expand=True, padx=(12, 0))
        else:
            self.import_footer.pack_forget()

    def finish_import(self):
        self.import_bar.stop()
        self.import_bar.configure(mode='determinate')
        self.import_active = False
        self.update_import_visibility()

    def wheel(self, event):
        if self.shelf.winfo_ismapped(): self.canvas.yview_scroll(-int(event.delta / 120), 'units')

    def show_language_menu(self):
        try:self.language_menu.tk_popup(self.language_button.winfo_rootx(),self.language_button.winfo_rooty()+self.language_button.winfo_height())
        finally:self.language_menu.grab_release()

    def subtitle_target(self):
        return {'zh_CN':'zh','ja':'ja','en':'en'}[self.locale.language]

    def change_language(self,language):
        previous=self.locale.language
        self.locale.switch(language)
        self.ui_language_label.set(LANGUAGES[self.locale.language]+' ▾')
        self.auto_translation_button.configure(text='自动翻译 → '+LANGUAGES[self.locale.language])
        if previous!=self.locale.language:
            if self.current:self.read_subtitles(self.current)
            if self.batch_auto.get():self.start_batch(self.library_path.get())
        if self.current is None:self.track_title.set(self.locale.tr('尚未播放'))
        if self.project is None:self.folder_title.set(self.locale.tr('选择一个项目'))
        if not self.audio.opened:self.caption_label.configure(text=self.locale.tr(self.subtitle_note))
        self.save()

    def toggle_overlay(self):
        self.overlay_enabled.set(not self.overlay_enabled.get())
        return 'break'

    def overlay_visibility_changed(self,*args):
        enabled=self.overlay_enabled.get()
        self.overlay_toggle_button.configure(text='隐藏悬浮字幕' if enabled else '显示悬浮字幕')
        try:
            text=self.caption.at(self.audio.position()) if enabled and self.audio.opened and not self.audio.is_video and self.subs_enabled.get() else ''
            self.overlay.show(text)
        except AudioError:self.overlay.show('')
        self.save()

    def update_subtitle_font(self, *args):
        try: size = max(12, min(80, int(self.subtitle_size.get())))
        except ValueError: return
        family = self.subtitle_font.get() or FONT
        self.caption_label.configure(font=(family, size))
        self.overlay.update_font(family, size)
        self.settings.update(subtitle_font=family, subtitle_size=size)

    def overlay_moved(self, center_point):
        self.settings['subtitle_center'] = center_point
        self.settings.pop('subtitle_location', None)

    def center_subtitles(self):
        self.overlay.center()
        self.status.set('悬浮字幕已重新居中；可按住字幕拖动到需要的位置。')

    def set_fullscreen(self,value=None):
        self.resize_until=time.monotonic()+.18
        self.root.attributes('-fullscreen',not self.root.attributes('-fullscreen') if value is None else value)

    def window_visibility(self,event):
        if event.widget!=self.root:return
        self.resize_until=time.monotonic()+.18
        self.video_resize=True
        self.audio_picture.schedule()

    def stage_resize(self,event):
        if self.stage_job:self.root.after_cancel(self.stage_job)
        width=event.width
        def apply():
            self.stage_job=None
            if not self.closed:
                self.caption_label.configure(wraplength=max(100,width-80))
                self.stage_title.configure(wraplength=max(100,width-50))
        self.stage_job=self.root.after(120,apply)
        self.resize_until=time.monotonic()+.15

    def video_surface_resize(self,event):
        self.video_resize=True
        self.resize_until=time.monotonic()+.15

    def resize_shelf(self,event):
        if event.width<2:return
        self.canvas.itemconfigure(self.cards_window,width=event.width)
        columns=max(1,event.width//220)
        if columns!=self.columns:
            self.columns=columns
            if self.resize_job:self.root.after_cancel(self.resize_job)
            self.resize_job=self.root.after(120,self.layout_cards)

    def layout_cards(self):
        self.resize_job=None
        if self.closed:return
        columns=max(1,self.columns)
        for column in range(max(self.layout_columns,columns)):
            self.cards.columnconfigure(column,weight=1 if column<columns else 0,uniform='cards' if column<columns else '')
        for index,card in enumerate(self.shelf_cards):
            card.grid(row=index//columns,column=index%columns,padx=7,pady=8,sticky='nsew')
        self.layout_columns=columns
        if self.empty_shelf is not None and not self.shelf_cards:
            self.empty_shelf.grid(row=0, column=0, columnspan=columns, sticky='ew')
        self.canvas.configure(scrollregion=self.canvas.bbox('all'))

    def clear_project_search(self, event=None):
        self.project_query.set('')
        return 'break'

    def schedule_project_search(self, *args):
        if self.search_job is not None:
            self.root.after_cancel(self.search_job)
        self.search_job = self.root.after(120, self.apply_project_view)

    def project_sort_changed(self, event=None):
        self.apply_project_view()
        self.save()

    def apply_project_view(self):
        if self.search_job is not None:
            self.root.after_cancel(self.search_job)
            self.search_job = None
        terms = unicodedata.normalize('NFKC', self.project_query.get()).casefold().split()
        vtt_filter = self.project_vtt_filter.get()
        visible = []
        for project in self.projects:
            if vtt_filter == '有 VTT' and not project.has_vtt:
                continue
            if vtt_filter == '无 VTT' and project.has_vtt:
                continue
            name = unicodedata.normalize('NFKC', project.path.name).casefold()
            if all(term in name for term in terms):
                visible.append(project)
        field = self.project_sort_field.get()
        reverse = self.project_sort_direction.get() == '降序'

        def sort_key(project):
            name = natural_key(project.path.name)
            if field == '项目名称':
                return name
            created, modified = self.project_dates.get(project.path, (0, 0))
            return (created if field == '创建日期' else modified, name)

        visible.sort(key=sort_key, reverse=reverse)
        for card in self.shelf_cards:
            card.grid_remove()
        self.visible_projects = visible
        self.shelf_cards = [self.project_cards[project.path] for project in visible]
        if self.empty_shelf is not None:
            self.empty_shelf.grid_remove()
            if self.projects:
                self.empty_shelf.configure(text='没有匹配的项目')
        self.count_label.configure(text=f'显示 {len(visible)} / {len(self.projects)} 个项目')
        if self.resize_job is not None:
            self.root.after_cancel(self.resize_job)
        self.layout_cards()
        self.canvas.yview_moveto(0)

    def queue_cover_thumbnail(self,key,path):
        if not path:return
        generation=self.shelf_generation
        def load():
            if self.closed:return
            try:image=load_cover_thumbnail(path,self.settings_path.parent/'cover-thumbnails')
            except Exception:image=None
            if not self.closed:self.events.put(('shelf-thumb',generation,(key,path,image)))
        self.cover_futures.append(self.cover_pool.submit(load))

    def cover_thumbnail_event(self,generation,result):
        if generation!=self.shelf_generation:return
        key,path,image=result
        if image is None or self.cover_sources.get(key)!=path:return
        label=self.cover_widgets.get(key)
        if label is not None and label.winfo_exists():
            photo=ImageTk.PhotoImage(image)
            label._cover_photo=photo
            label.configure(image=photo,text='')

    def pick_library(self):
        directory = filedialog.askdirectory(title='选择音频库根目录', parent=self.root)
        if directory:
            self.library_path.set(directory); self.refresh(use_cache=True)

    def refresh(self, use_cache=False):
        directory = Path(self.library_path.get().strip())
        if not self.library_path.get().strip() or not directory.is_dir():
            messagebox.showerror('检查音频库', '请选择有效的音频库根目录。', parent=self.root); return
        directory = directory.resolve()
        self.batch_cancel.set()
        self.batch_generation += 1
        self.batch_running = False
        self.library_path.set(str(directory))
        self.settings['library'] = self.library_path.get()
        self.save()
        self.generation += 1
        generation = self.generation
        self.import_bar.stop()
        self.import_percent.set(0)
        self.import_bar.configure(mode='indeterminate')
        self.import_active = True
        self.update_import_visibility()
        self.import_bar.start(15)
        self.import_status.set('检查本地缓存…' if use_cache else '正在读取一级目录…')
        self.status.set('正在导入项目与 JPG / PNG 封面…')
        self.show_library()
        def publish(kind, projects, warnings):
            dates = {}
            for project in projects:
                if self.closed or generation != self.generation:
                    return
                try:
                    stat = project.path.stat()
                except OSError:
                    continue
                dates[project.path] = (getattr(stat, 'st_birthtime_ns', stat.st_ctime_ns), stat.st_mtime_ns)
            self.events.put((kind, generation, (directory, projects, warnings, dates)))

        def scan():
            try:
                if use_cache:
                    cached = load_index(self.settings_path.parent, directory)
                    if cached is not None:
                        publish('cached', cached, [])
                        return
                def progress(done, total, name):
                    self.events.put(('scan-progress', generation, (done, total, name)))
                projects, warnings = scan_projects(directory, progress,
                    lambda: self.closed or generation != self.generation)
                publish('library', projects, warnings)
            except ScanCancelled:
                pass
            except Exception as exc:
                self.events.put(('error', generation, str(exc)))
        threading.Thread(target=scan, daemon=True).start()

    def start_speech_batch(self):
        if self.speech_cancel is not None:
            return
        projects = [self.project] if self.project and self.detail.winfo_ismapped() else [
            project.path for project in self.visible_projects
        ]
        if not projects:
            messagebox.showinfo('批量生成字幕', '当前没有可处理的项目。', parent=self.root)
            return
        if find_spec('faster_whisper') is None:
            messagebox.showerror(
                '批量生成字幕', '请先运行 setup.ps1 -WithSpeech 安装语音识别组件。', parent=self.root,
            )
            return

        cancel = self.speech_cancel = threading.Event()
        self.speech_outputs.clear()
        self.speech_percent.set(0)
        self.speech_status.set('正在查找缺少字幕的音频…')
        self.speech_button.state(['disabled'])
        self.speech_stop_button.state(['!disabled'])
        self.speech_footer.pack(fill='x', pady=(5, 0))
        if not self.status_panel.winfo_manager():
            self.toggle_status_panel()
        engine = ENGINES.get(self.translation_engine.get(), 'google')

        def work():
            process_speech_batch(
                projects, self.settings_path.parent, self.translator, engine, cancel.is_set,
                lambda progress: self.events.put(('speech-progress', 0, progress)),
                lambda audio: self.events.put(('speech-written', 0, audio)),
            )
        threading.Thread(target=work, daemon=True, name='speech-subtitles').start()

    def stop_speech_batch(self):
        if self.speech_cancel is not None:
            self.speech_cancel.set()
            self.speech_stop_button.state(['disabled'])
            self.speech_status.set('正在停止字幕任务…')

    def speech_progress(self, progress):
        if progress.total:
            self.speech_percent.set(100 * progress.done / progress.total)
        if progress.phase == 'scan':
            return
        if progress.phase == 'pair':
            self.speech_status.set('正在配对有音效和无音效音轨…')
            return
        if progress.phase == 'model':
            self.speech_status.set('正在准备语音模型，首次使用可能需要下载…')
            return
        if progress.phase in ('transcribe', 'translate', 'reuse'):
            if self.speech_cancel is not None and self.speech_cancel.is_set():
                return
            template = {
                'transcribe': '正在识别 {0}/{1} · {2}',
                'translate': '正在翻译为简体中文 {0}/{1} · {2}',
                'reuse': '正在复用无音效版字幕 {0}/{1} · {2}',
            }[progress.phase]
            self.speech_status.set(self.locale.tr(template).format(
                progress.done + 1, progress.total, progress.current,
            ))
            return

        self.speech_cancel = None
        self.speech_button.state(['!disabled'])
        self.speech_stop_button.state(['disabled'])
        if progress.phase == 'cancelled':
            self.speech_status.set('字幕任务已停止，已生成的文件保留。')
        elif progress.phase == 'error':
            self.speech_status.set('字幕任务未完成。')
        elif not progress.total and not progress.failed:
            self.speech_status.set('没有需要生成字幕的音频。')
        else:
            self.speech_status.set(
                f'字幕任务完成 · 中文 {progress.translated} · 复用 {progress.reused} · 无人声 {progress.silent} · 失败 {progress.failed}'
            )
        if progress.error:
            self.status.set(f'字幕任务错误：{progress.error}')
        self.update_speech_projects()

    def update_speech_projects(self):
        if not self.speech_outputs:
            return
        directories = {parent for audio in self.speech_outputs for parent in audio.parents}
        for project in self.projects:
            if project.path in directories:
                project.has_vtt = True
        self.apply_project_view()
        library = Path(self.library_path.get()).resolve()
        if (self.projects and not self.import_active
                and all(project.path.parent == library for project in self.projects)):
            try:
                save_index(self.settings_path.parent, library, self.projects)
            except OSError:
                pass  # The next refresh can rebuild this optional cache.
        if self.current in self.speech_outputs:
            self.read_subtitles(self.current)
        self.speech_outputs.clear()

    def batch_option_changed(self):
        if self.batch_auto.get(): self.start_batch(self.library_path.get())
        else:
            self.batch_cancel.set()
            self.batch_generation += 1
            self.batch_running = False
            self.batch_button.configure(text='继续预翻译')
            self.batch_status.set('预翻译已暂停 · 已完成译文保留')

    def toggle_batch(self):
        if self.batch_running:
            self.batch_auto.set(False)
            self.batch_option_changed()
        else:
            self.batch_auto.set(True)
            self.start_batch(self.library_path.get())

    def start_batch(self, directory):
        if not directory or not Path(directory).is_dir(): return
        self.batch_cancel.set()
        self.batch_cancel = threading.Event()
        cancel = self.batch_cancel
        self.batch_generation += 1
        token = self.batch_generation
        self.batch_running = True
        self.batch_percent.set(0)
        self.batch_status.set('正在扫描【日文版】项目的 VTT…')
        self.batch_button.configure(text='暂停预翻译')
        engine = ENGINES.get(self.translation_engine.get(), 'google')
        self.batch_engine = engine
        target=self.subtitle_target()
        def work():
            def update(state):
                if not self.closed: self.events.put(('batch-progress',token,state))
            try:
                run_japanese_batch(directory,self.settings_path.parent,self.translator,engine,
                    lambda:cancel.is_set() or self.closed,update,lambda:self.foreground_translation_active,target=target)
            except Exception as exc:
                update({'phase':'error','total':0,'done':0,'failed':1,'errors':[{'error':str(exc)}]})
        threading.Thread(target=work,daemon=True).start()

    def batch_event(self, token, state):
        if token != self.batch_generation: return
        phase, total, done = state['phase'],state.get('total',0),state.get('done',0)
        if phase=='scanning':
            self.batch_status.set(f'扫描日文项目 · {state.get("projects",0)} 个项目'); return
        percent = 100 * done / total if total else 0
        if total and done<total and state.get('cues_total') and not state.get('completed_path'):
            percent += 100 * state.get('cues_done',0) / state['cues_total'] / total
        self.batch_percent.set(percent)
        if phase=='completed':
            self.batch_running=False
            self.batch_button.configure(text='重新检查日文项目')
            self.batch_percent.set(100)
            if not total:
                self.batch_status.set(f'{state.get("projects",0)} 个日文项目 · 未找到 VTT')
            else:
                self.batch_status.set(f'预翻译完成 {done}/{total} · 失败 {state.get("failed",0)}')
        elif phase in ('paused','paused-error','error'):
            self.batch_running=False
            self.batch_button.configure(text='继续预翻译')
            self.batch_status.set(f'预翻译暂停 {done}/{total} · 已有缓存保留')
            if state.get('errors'):
                self.status.set('预翻译：'+state['errors'][-1]['error'])
        else:
            self.batch_status.set(f'预翻译 {done}/{total} · 本文件 {state.get("cues_done",0)}/{state.get("cues_total",0)}')
        completed=state.get('completed_path')
        if completed and self.current and not self.foreground_translation_active:
            original=subtitle_for(self.current,prefer_translation=False)
            if original and original.resolve()==Path(completed).resolve():
                self.read_subtitles(self.current)

    def draw_cards(self):
        if self.resize_job:
            try:self.root.after_cancel(self.resize_job)
            except tk.TclError:pass
            self.resize_job=None
        self.shelf_generation+=1
        for future in self.cover_futures:future.cancel()
        self.cover_futures=[]
        self.shelf_cards=[]
        self.cover_sources={}
        for child in self.cards.winfo_children(): child.destroy()
        self.photos.clear()
        self.cover_widgets.clear()
        self.project_cards.clear()
        self.empty_shelf = tk.Label(
            self.cards, text='还没有音频项目\n选择音频库根目录，其下的一级文件夹将显示在这里。',
            bg=BG, fg=MUTED, font=(FONT, 13), pady=90,
        )
        for project in self.projects:
            manual=self.cover_store.get(project.path)
            if manual:project.cover=manual
            card = tk.Frame(self.cards, bg=PANEL, cursor='hand2', highlightbackground=BORDER, highlightthickness=1)
            self.project_cards[project.path] = card
            cover_frame = tk.Frame(card, bg=PANEL, width=185, height=190)
            cover_frame.pack(padx=10, pady=(12, 6)); cover_frame.pack_propagate(False)
            cover = tk.Label(cover_frame, bg=PANEL, fg=ACCENT, text='♪', font=(FONT, 58))
            self.cover_widgets[self.cover_store.key(project.path)]=cover
            key=self.cover_store.key(project.path)
            self.cover_sources[key]=project.cover
            self.queue_cover_thumbnail(key,project.cover)
            cover.pack(fill='both', expand=True)
            def open_project(project_path=project.path):
                self.open_project(project_path)

            ProjectTitle(card, project.path.name, open_project).pack(padx=10)
            hint = tk.Label(card, text='打开项目  →', bg=PANEL, fg=ACCENT, font=(FONT, 9)); hint.pack(pady=(3, 12))
            for widget in (card, cover_frame, cover, hint):
                widget.bind('<Button-1>', lambda event, callback=open_project: callback())
        self.apply_project_view()

    def pick_cover(self):
        if not self.project or not self.project.is_dir():return
        if self.cover_picker and not self.cover_picker.closed:
            if self.cover_picker.project==self.project and self.cover_picker.purpose=='cover':
                self.cover_picker.window.lift();return
            self.cover_picker.close()
        project=self.project.resolve()
        current=self.cover_store.get(project)
        if current is None:
            current=next((p.cover for p in self.projects if p.path.resolve()==project),None)
        self.cover_picker=CoverPicker(self.root,project,
            lambda image:self.set_project_cover(project,image),current)

    def set_project_cover(self,project,image):
        project=Path(project).resolve()
        if image is not None:
            image=Path(image).resolve()
            with Image.open(image) as source:source.verify()
            self.cover_store.set(project,image)
            cover=image
        else:
            self.cover_store.reset(project)
            cover=first_cover(project)
        for item in self.projects:
            if item.path.resolve()==project:item.cover=cover
        self.cover_sources[self.cover_store.key(project)]=cover
        label=self.cover_widgets.get(self.cover_store.key(project))
        if label is not None and label.winfo_exists():
            label.configure(image='',text='♪')
            label._cover_photo=None
            if cover:
                try:
                    with Image.open(cover) as source:
                        source.draft('RGB',(400,400))
                        image=ImageOps.contain(ImageOps.exif_transpose(source).convert('RGBA'),(185,190),Image.Resampling.LANCZOS)
                    photo=ImageTk.PhotoImage(image)
                    label._cover_photo=photo
                    label.configure(image=photo,text='')
                except (OSError,ValueError):pass
        self.status.set(f'已更新项目封面 · {project.name} · '+(str(cover.relative_to(project)) if cover else '无图片'))
        if self.picture_project==project and not self.background_store.get(project):self.update_audio_picture(force=True)

    def audio_project(self):
        if not self.current:return self.project.resolve() if self.project else None
        path=Path(self.current).resolve()
        if self.library_path.get():
            library=Path(self.library_path.get()).resolve()
            try:
                parts=path.relative_to(library).parts
                if len(parts)>1:return library/parts[0]
            except ValueError:pass
        if self.project and path.is_relative_to(self.project.resolve()):return self.project.resolve()
        return path.parent

    def update_audio_picture(self,force=False):
        active=self.audio.opened and not self.audio.is_video and self.picture_enabled.get()
        self.audio_picture.active=active
        self.audio_picture.fill=self.picture_fill.get()
        if not active:
            if self.picture_fullscreen:self.exit_picture()
            self.audio_picture.sync();return
        project=self.audio_project()
        if project is None:return
        self.picture_project=project
        if force or project!=self.picture_context:
            self.picture_context=project
            background=self.background_store.get(project)
            cover=self.cover_store.get(project) or next((p.cover for p in self.projects if p.path.resolve()==project),None)
            self.audio_picture.request(lambda:background or cover or first_cover(project))
        self.audio_picture.sync()

    def picture_options_changed(self,*args):
        self.update_audio_picture()
        self.save()

    def pick_background(self):
        project=self.audio_project()
        if project is None:return
        if self.cover_picker and not self.cover_picker.closed:
            if self.cover_picker.project==project and self.cover_picker.purpose=='background':
                self.cover_picker.window.lift();return
            self.cover_picker.close()
        current=self.background_store.get(project) or self.cover_store.get(project) or self.audio_picture.path
        self.cover_picker=CoverPicker(self.root,project,lambda image:self.set_background(project,image),current,purpose='background')

    def set_background(self,project,image):
        if image is None:self.background_store.reset(project)
        else:
            with Image.open(image) as source:source.verify()
            self.background_store.set(project,image)
        self.picture_enabled.set(True)
        self.update_audio_picture(force=True)
        self.status.set('播放图片已保存 · '+('跟随项目封面' if image is None else Path(image).name))

    def enter_picture(self):
        if not self.audio.opened or self.audio.is_video:
            self.status.set('请先播放音频，再打开图片全屏。');return
        self.picture_enabled.set(True)
        self.update_audio_picture()
        if self.picture_fullscreen:return
        self.picture_previous_fullscreen=bool(self.root.attributes('-fullscreen'))
        self.picture_fullscreen=True
        self.audio_picture.immersive=True
        self.audio_picture.full_frame.place(x=0,y=0,relwidth=1,relheight=1)
        self.audio_picture.full_frame.lift()
        self.set_fullscreen(True)
        self.audio_picture.schedule()

    def exit_picture(self):
        if not self.picture_fullscreen:return
        self.picture_fullscreen=False
        self.audio_picture.immersive=False
        self.audio_picture.full_frame.place_forget()
        self.set_fullscreen(self.picture_previous_fullscreen)
        self.audio_picture.sync()

    def picture_fullscreen_key(self):
        if self.picture_fullscreen:self.exit_picture()
        elif self.audio.opened and not self.audio.is_video:self.enter_picture()
        else:self.set_fullscreen()
        return 'break'

    def show_library(self):
        self.exit_picture()
        self.detail.pack_forget(); self.shelf.pack(fill='both', expand=True)

    def open_project(self, path):
        self.project = Path(path)
        self.shelf.pack_forget(); self.detail.pack(fill='both', expand=True)
        self.enter_folder(path)

    def enter_folder(self, path):
        path = Path(path)
        try:
            children = entries(path)
            tracks = media_files(path)
        except OSError as exc:
            self.status.set(f'无法读取目录：{exc}'); return
        self.folder = path
        self.folder_title.set(f'{self.project.name} / {path.relative_to(self.project)}')
        self.browser.delete(*self.browser.get_children())
        self.items = {}
        self.progress_rows.clear()
        for child in children:
            if child.is_dir() or child in tracks:
                iid = self.browser.insert('', 'end', text=('▸  ' if child.is_dir() else ('▶  ' if child.suffix.lower()=='.mp4' else '♪  ')) + child.name)
                self.items[iid] = child
                if child in tracks:
                    row = self.browser.insert('', 'end', tags=('progress',))
                    self.items[row] = child
                    self.progress_rows[child] = row
                    self.draw_progress(child)
        self.status.set('点击音频或视频开始播放' if tracks else '选择子目录继续浏览。')

    def draw_progress(self, path):
        row = self.progress_rows.get(path)
        if not row:
            return
        stat = self.stats.get(str(path), {})
        percent = stat.get('percent', 0)
        if percent not in self.bar_images:
            bar = tk.PhotoImage(master=self.root, width=140, height=6)
            bar.put(BORDER, to=(0, 0, 140, 6))
            if percent:
                bar.put(ACCENT, to=(0, 0, round(1.4 * percent), 6))
            self.bar_images[percent] = bar
        self.browser.item(row, image=self.bar_images[percent],
                          text=f"  {percent}%   ▶ {stat.get('count', 0)}")

    def record_start(self):
        self.completed = False
        stat = self.stats.setdefault(str(self.current), {})
        stat['count'] = stat.get('count', 0) + 1
        stat.pop('percent', None)
        self.remember()
        self.save()

    def choose_item(self, event=None):
        if event and event.type == tk.EventType.ButtonRelease:
            row = self.browser.identify_row(event.y)
        else:
            row = self.browser.focus()
        path = self.items.get(row)
        if not path:
            return
        if path.is_dir():
            self.enter_folder(path)
        elif path == self.current and self.audio.opened and not self.completed:
            if not self.playing:
                self.toggle()
        else:
            self.tracks = media_files(path.parent)
            self.play_track(self.tracks.index(path))

    def up(self):
        if self.folder and self.project and self.folder != self.project: self.enter_folder(self.folder.parent)
        else: self.show_library()

    def reveal(self):
        path = self.folder or Path(self.library_path.get())
        if path.is_dir(): os.startfile(str(path))

    def play_track(self, index, start=0, failures=0):
        if not 0 <= index < len(self.tracks): return
        self.remember()
        path = self.tracks[index]
        self.playing = False
        self.current = None
        self.caption = Subtitles()
        self.track_index = index
        try:
            self.audio.load(path)
            self.video_pending = None
            self.video_last_frame = None
            self.video_photo = None
            self.video_label.configure(image='')
            if self.audio.is_video:
                self.video_label.place(x=0,y=0,relwidth=1,relheight=1)
                self.video_label.lift()
            else:
                self.video_label.place_forget()
            self.current = path
            self.update_audio_picture()
            self.translation_position = int(start)
            self.read_subtitles(path)
            self.seekbar.configure(to=max(1, self.audio.length))
            self.progress.set(start)
            self.audio.play(min(start, max(0, self.audio.length - 1)) if self.audio.length else start)
            self.playing = True
            self.play_button.configure(text='暂停')
            self.record_start()
            self.track_title.set(f'{index + 1:02} / {len(self.tracks):02}   {path.name}')
            self.status.set(f'正在播放 · {path.parent}  |  {"MP4 视频 · 字幕已关闭" if self.audio.is_video else (self.subtitle_note or "VTT 字幕已载入")}')
        except (AudioError, OSError, ValueError) as exc:
            self.status.set(f'无法播放 {path.name}：{exc}')
            self.play_button.configure(text='播放')
            self.caption_label.configure(text='该文件无法播放')
            if self.auto_next.get() and index + 1 < len(self.tracks):
                self.root.after(1500, lambda: self.skip_failed(path, index, failures))

    def translation_options_changed(self, *args):
        if self.locale.updating:return
        if self.current: self.read_subtitles(self.current)
        if self.batch_running and self.batch_engine != ENGINES.get(self.translation_engine.get(),'google'):
            self.start_batch(self.library_path.get())

    def read_subtitles(self, path):
        self.translation_cancel.set()
        self.translation_cancel = threading.Event()
        self.subtitle_generation += 1
        token, cancel = self.subtitle_generation, self.translation_cancel
        self.subtitle_finished = False
        self.caption = Subtitles()
        self.foreground_translation_active = False
        if Path(path).suffix.lower()=='.mp4':
            self.subtitle_note = ''
            self.caption_label.configure(text='')
            self.overlay.show('')
            self.translation_status.set('视频播放期间字幕已关闭')
            return
        self.subtitle_note = '此音频没有对应 VTT 字幕'
        self.translation_status.set('自动翻译已关闭' if not self.auto_translate_enabled.get() else '正在检查字幕语言…')
        try:
            target=self.subtitle_target()
            subtitle = subtitle_for(path,target=target)
            if not subtitle:
                self.translation_status.set('没有可翻译的字幕'); return
            cues = parse_vtt(subtitle.read_text(encoding='utf-8-sig'))
            self.caption = Subtitles(cues)
            self.subtitle_note = '' if cues else 'VTT 中没有可用字幕'
            if not cues:
                self.translation_status.set('字幕中没有有效内容'); return
            name = subtitle.name.casefold()
            if (target=='zh' and name.startswith('luna_')) or name.endswith('.'+target+'.vtt'):
                self.translation_status.set('已载入所选语言的现有译文'); return
            engine = ENGINES.get(self.translation_engine.get(), 'google')
            marked = is_japanese_project(path,self.library_path.get())
            source = 'ja' if marked else SOURCES.get(self.translation_source.get(), 'auto')
            cached = cached_document(subtitle,cues,self.settings_path.parent,engine,source,target=target)
            if cached is not None:
                self.caption=Subtitles(cached)
                self.translation_status.set('已优先载入日文项目的目标语言缓存' if marked else '已优先载入目标语言缓存')
                return
            if not self.auto_translate_enabled.get(): return
            indexes = foreign_indexes(cues, source,target)
            if not indexes:
                self.translation_status.set('字幕已是所选语言 · 直接显示'); return
            self.foreground_translation_active = True
            self.translation_status.set(f'正在准备字幕翻译 · 0/{len(indexes)}')
            def translate():
                def update(updates, done, total, finished):
                    if not cancel.is_set() and not self.closed:
                        self.events.put(('subtitle-update', token, (updates, done, total, finished)))
                try:
                    translate_document(subtitle, cues, self.settings_path.parent, self.translator,
                        engine, source, lambda: cancel.is_set() or self.closed, update,
                        lambda: self.translation_position,target=target)
                except TranslationCancelled:
                    pass
                except Exception as exc:
                    if not cancel.is_set() and not self.closed:
                        self.events.put(('subtitle-error', token, str(exc)))
            threading.Thread(target=translate, daemon=True).start()
        except (OSError, UnicodeError) as exc:
            self.subtitle_note = f'字幕读取失败：{exc}'
            self.translation_status.set(self.subtitle_note)

    def translation_event(self, kind, token, result):
        if token != self.subtitle_generation: return
        if kind == 'subtitle-error':
            self.foreground_translation_active = False
            self.translation_status.set('翻译未完成 · 保留原文，可切换引擎或重载重试')
            self.status.set(f'字幕自动翻译失败：{result}')
            return
        updates, done, total, finished = result
        if updates and not self.subtitle_finished:
            cues = list(self.caption.cues)
            from .subtitles import Cue
            for index, text in updates:
                if index < len(cues): cues[index] = Cue(cues[index].start, cues[index].end, text)
            self.caption = Subtitles(cues)
        if finished:
            self.foreground_translation_active = False
            self.translation_status.set(f'字幕翻译已就绪 · {total} 条 · 已缓存')
        else:
            self.translation_status.set(f'字幕翻译 {done}/{total} · 未完成处暂显原文')

    def reload_subtitles(self):
        if not self.current:
            self.status.set('请先播放一集音频。'); return
        self.read_subtitles(self.current)
        self.status.set(self.subtitle_note or '已重新载入字幕 · 优先使用所选语言译文')

    def open_translator(self):
        executable = HOME / 'tools/LunaTranslator-Windows/LunaTranslator_x64/LunaTranslator.exe'
        if not executable.is_file():
            messagebox.showerror('VTT 翻译', '未找到 LunaTranslator，请检查 tools 目录。', parent=self.root); return
        try:
            manual=self.settings_path.parent/'luna-manual'
            manual.mkdir(parents=True,exist_ok=True)
            config=manual/'config.json'
            try:options=json.loads(config.read_text(encoding='utf-8'))
            except (OSError,ValueError):
                options=json.loads((executable.parent/'LunaTranslator/defaultconfig/config.json').read_text(encoding='utf-8'))
            options.update(tgtlang4=self.subtitle_target(),languageuse2=self.subtitle_target())
            options.setdefault('load_doc_or_log',[])
            config.write_text(json.dumps(options,ensure_ascii=False),encoding='utf-8')
            subprocess.Popen([str(executable),'--userconfig',str(manual.resolve())], cwd=str(executable.parent))
            self.status.set(f'LunaTranslator：翻译目标 {LANGUAGES[self.locale.language]}；选择文件翻译中的 VTT，完成后点“重载字幕”。')
        except OSError as exc:
            messagebox.showerror('启动翻译工具失败', str(exc), parent=self.root)

    def skip_failed(self, path, index, failures):
        if not self.closed and self.current is None and self.track_index == index and self.tracks[index] == path:
            self.play_track(index + 1, failures=failures + 1)

    def toggle(self):
        if not self.audio.opened: return
        try:
            if self.playing: self.audio.pause(); self.playing = False
            else:
                restart = self.completed or self.audio.position() >= self.audio.length - 50
                self.audio.play(0 if restart else self.audio.position())
                if restart:
                    self.record_start()
                self.playing = True
            self.play_button.configure(text='暂停' if self.playing else '播放')
        except AudioError as exc: self.status.set(str(exc))

    def step(self, delta):
        index = self.track_index + delta
        if 0 <= index < len(self.tracks): self.play_track(index)

    def set_volume(self, value):
        try: self.audio.set_volume(value)
        except AudioError as exc: self.status.set(f'无法调整音量：{exc}')

    def seek_release(self, event=None):
        self.dragging = False
        if self.audio.opened:
            try:
                self.audio.seek(self.progress.get(), self.playing)
                self.completed = False
            except AudioError as exc: self.status.set(str(exc))

    def text_focused(self):
        return isinstance(self.root.focus_get(), (ttk.Entry, tk.Entry, tk.Text))

    def space(self, event):
        if not self.text_focused(): self.toggle(); return 'break'

    def keyboard_seek(self, offset):
        if not self.text_focused() and self.audio.opened:
            try:
                self.audio.seek(self.audio.position() + offset, self.playing)
                self.completed = False
            except AudioError as exc: self.status.set(str(exc))
            return 'break'

    def remember(self):
        if self.current and self.audio.opened:
            try:
                position = self.audio.position()
                self.update_progress(position)
                if self.completed:
                    position = 0
                self.settings['last'] = str(self.current)
                self.settings['history'][str(self.current)] = position
            except AudioError: pass

    def update_progress(self, position):
        stat = self.stats.setdefault(str(self.current), {})
        percent = 100 if self.completed else min(99, max(0, position * 100 // max(1, self.audio.length)))
        if stat.get('percent') != percent:
            stat['percent'] = int(percent)
            self.draw_progress(self.current)

    def offer_resume(self):
        path = Path(self.settings.get('last') or '')
        library = Path(self.library_path.get())
        if self.current or not path.is_file() or not path.is_relative_to(library) or path.parent == library:
            return
        if path not in media_files(path.parent):
            return
        popup = tk.Toplevel(self.root, bg=PANEL)
        popup.transient(self.root)
        popup.title(self.locale.tr('继续上次播放'))
        popup.resizable(False, False)
        prompt = tk.Label(popup, bg=PANEL, fg=ACCENT, font=(FONT, 12, 'bold'))
        prompt.pack(pady=(18, 6))
        position = self.settings['history'].get(str(path), 0)
        tk.Label(popup, text=f'{path.name}  ·  {clock(position)}', wraplength=360,
                 bg=PANEL, fg=FG, font=(FONT, 10)).pack(padx=24)
        actions = tk.Frame(popup, bg=PANEL)
        actions.pack(pady=16)

        def dismiss(resume=False):
            popup.destroy()
            if resume:
                self.resume_last()

        def countdown(seconds):
            if not seconds:
                dismiss()
                return
            prompt.configure(text=f"{self.locale.tr('跳转到上次播放？')}  {seconds}s")
            popup.after(1000, countdown, seconds - 1)

        self.button(actions, '暂不', dismiss).pack(side='left', padx=6)
        self.button(actions, '继续上次播放', lambda: dismiss(True), True).pack(side='left', padx=6)
        popup.bind('<Escape>', lambda e: dismiss())
        countdown(4)
        popup.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - popup.winfo_reqwidth()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - popup.winfo_reqheight()) // 2
        popup.geometry(f'+{x}+{y}')
        popup.grab_set()

    def resume_last(self):
        last = self.settings.get('last')
        if not last or not Path(last).is_file():
            self.status.set('还没有可继续的播放记录，或文件已经移动。'); return
        path = Path(last)
        library = Path(self.library_path.get())
        try:
            relative = path.relative_to(library)
            if len(relative.parts) < 2: raise ValueError()
        except ValueError:
            self.status.set('上次音频不在当前音频库内，请切换回原音频库。'); return
        self.project = library / relative.parts[0]
        self.shelf.pack_forget(); self.detail.pack(fill='both', expand=True)
        self.enter_folder(path.parent)
        self.tracks = media_files(path.parent)
        self.play_track(self.tracks.index(path), self.settings['history'].get(str(path), 0))

    def save(self):
        self.settings['ui_language']=self.locale.language
        self.settings['project_sort_field'] = self.project_sort_field.get()
        self.settings['project_sort_direction'] = self.project_sort_direction.get()
        self.settings.update(volume=self.volume.get(), auto_next=self.auto_next.get(), overlay=self.overlay_enabled.get())
        self.settings.update(audio_picture_enabled=self.picture_enabled.get(),audio_picture_fill=self.picture_fill.get())
        self.settings.update(batch_auto_japanese=self.batch_auto.get(), auto_translate=self.auto_translate_enabled.get(),
            translation_engine=self.translation_engine.get(), translation_source=self.translation_source.get())
        try:
            self.settings_path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.settings_path.with_suffix('.tmp')
            temp.write_text(json.dumps(self.settings, ensure_ascii=False, indent=2), encoding='utf-8')
            temp.replace(self.settings_path)
        except OSError as exc: self.status.set(f'设置未能保存：{exc}')

    def poll(self):
        if self.closed: return
        if not self.hotkey_checked and self.overlay_hotkey.ready.is_set():
            self.hotkey_checked=True
            if not self.overlay_hotkey.registered:
                self.root.bind('<Control-Alt-s>',lambda event:self.toggle_overlay())
                self.status.set('Ctrl+Alt+S 已被占用；可用显隐按钮，快捷键在本窗口内仍可用。')
        event_deadline=time.monotonic()+.012
        try:
            while time.monotonic()<event_deadline:
                kind, generation, result = self.events.get_nowait()
                if kind=='audio-picture':
                    error=self.audio_picture.result(generation,result)
                    if error:self.status.set('播放图片读取失败：'+error)
                    continue
                if kind=='overlay-toggle':
                    self.toggle_overlay()
                    continue
                if kind=='shelf-thumb':
                    self.cover_thumbnail_event(generation,result)
                    continue
                if kind == 'speech-written':
                    self.speech_outputs.add(result)
                    continue
                if kind == 'speech-progress':
                    self.speech_progress(result)
                    continue
                if kind.startswith('batch-'):
                    self.batch_event(generation,result)
                    continue
                if kind.startswith('subtitle-'):
                    self.translation_event(kind, generation, result)
                    continue
                if generation != self.generation: continue
                if kind == 'scan-progress':
                    done, total, name = result
                    self.import_bar.stop(); self.import_bar.configure(mode='determinate')
                    percent = 100 * done / total if total else 100
                    self.import_percent.set(percent)
                    self.import_status.set(f'导入 {done}/{total} · {percent:.0f}%')
                    self.status.set(f'正在扫描：{name}')
                elif kind == 'error':
                    self.import_status.set('导入失败 · 可点击刷新重试')
                    self.status.set(f'扫描失败：{result}')
                    if not self.status_panel.winfo_manager():
                        self.toggle_status_panel()
                    self.finish_import()
                else:
                    directory, self.projects, warnings, self.project_dates = result
                    self.finish_import()
                    self.import_percent.set(100)
                    if kind == 'cached':
                        self.import_status.set(f'已从缓存载入 {len(self.projects)} 个项目')
                    else:
                        try:
                            save_index(self.settings_path.parent, directory, self.projects)
                            self.import_status.set(f'导入完成 · {len(self.projects)} 个项目 · 已缓存')
                        except OSError as exc:
                            self.import_status.set('导入完成 · 缓存保存失败')
                            warnings.append(str(exc))
                    self.draw_cards()
                    hint = '目录有变化时点击“刷新”更新缓存' if kind == 'cached' else '点击封面浏览目录'
                    self.status.set(f'已读取 {len(self.projects)} 个项目 · {hint}' + (' · ' + '; '.join(warnings) if warnings else ''))
                    if self.batch_auto.get(): self.start_batch(directory)
        except queue.Empty: pass
        if self.audio.opened:
            try:
                position = self.audio.position()
                self.update_progress(position)
                self.translation_position = position
                self.seekbar.configure(to=max(1,self.audio.length))
                if not self.dragging: self.progress.set(position)
                self.timer.set(f'{clock(position)} / {clock(self.audio.length)}')
                caption = self.caption.at(position) or self.locale.tr(self.subtitle_note)
                display=caption if self.subs_enabled.get() and not self.audio.is_video else ''
                if self.caption_label.cget('text')!=display:self.caption_label.configure(text=display)
                if self.playing and self.audio.mode() == 'stopped':
                    self.completed = True
                    self.playing = False
                    if self.auto_next.get() and self.track_index + 1 < len(self.tracks):
                        self.play_track(self.track_index + 1)
                    else:
                        self.play_button.configure(text='重新播放')
                        self.status.set('本目录已全部播放完毕。' if self.track_index == len(self.tracks) - 1 else '本集播放完毕，自动连播已关闭。')
                        self.caption_label.configure(text='本目录已播放完毕' if self.track_index == len(self.tracks) - 1 else '本集播放完毕')
                        self.subtitle_note = self.caption_label.cget('text')
                        self.subtitle_finished = True
                        self.caption = Subtitles()
                        self.remember(); self.save()
            except AudioError as exc:
                self.playing = False; self.status.set(f'播放设备错误：{exc}')
        if time.monotonic() - self.last_save > 5:
            self.remember(); self.save(); self.last_save = time.monotonic()
        try:
            self.overlay.show(self.caption.at(self.audio.position()) if self.audio.opened and not self.audio.is_video and self.subs_enabled.get() and self.overlay_enabled.get() else '')
        except AudioError:
            self.overlay.show('')
        self.poll_job = self.root.after(80, self.poll)

    def draw_video_frame(self,image):
        self.video_last_frame=image
        width,height=self.video_label.winfo_width(),self.video_label.winfo_height()
        if width<2 or height<2:return
        picture=ImageOps.contain(image,(width,height),Image.Resampling.BILINEAR)
        if self.video_photo is not None and (self.video_photo.width(),self.video_photo.height())==picture.size:
            self.video_photo.paste(picture)
        else:
            self.video_photo=ImageTk.PhotoImage(picture)
            self.video_label.configure(image=self.video_photo)
        self.video_resize=False

    def render_video(self):
        if self.closed:return
        delay=80
        if self.audio.opened and self.audio.is_video:
            try:
                revision=self.audio.frame_revision
                if revision!=self.video_revision:
                    self.video_revision=revision
                    self.video_pending=None
                    self.video_target_size=None
                now=time.monotonic()
                visible=self.root.state()!='iconic' and self.video_label.winfo_ismapped()
                if not visible or now<self.resize_until:
                    # Drain frames to keep audio and the clock moving, without
                    # copying pixels, scaling images, or creating Tk bitmaps.
                    self.video_pending=None
                    self.audio.frame(show=False)
                    self.video_resize=True
                    delay=30 if not visible else 15
                else:
                    target=(self.video_label.winfo_width(),self.video_label.winfo_height())
                    if target!=self.video_target_size and min(target)>2:
                        if self.audio.set_surface_size(*target):self.video_target_size=target
                    if self.video_resize and self.video_last_frame is not None:
                        self.draw_video_frame(self.video_last_frame)
                    if self.video_pending is not None:
                        if now>=self.video_deadline:
                            self.draw_video_frame(self.video_pending)
                            self.video_pending=None
                            delay=5
                        else:delay=max(1,min(20,int((self.video_deadline-now)*1000)))
                    else:
                        frame,wait=self.audio.frame(force=self.video_last_frame is None)
                        if frame is not None:
                            if wait>.002:
                                self.video_pending=frame
                                self.video_deadline=time.monotonic()+wait
                                delay=max(1,min(20,int(wait*1000)))
                            else:
                                self.draw_video_frame(frame);delay=5
                        else:delay=15
            except Exception as exc:
                self.playing=False
                failed,index=self.current,self.track_index
                self.current=None
                self.status.set(f'视频播放失败：{exc}')
                try:self.audio.close()
                except Exception:pass
                self.play_button.configure(text='播放')
                if failed and self.auto_next.get() and index+1<len(self.tracks):
                    self.root.after(1500,lambda:self.skip_failed(failed,index,0))
        self.video_job=self.root.after(delay,self.render_video)

    def close(self):
        self.remember(); self.save(); self.closed = True
        self.overlay_hotkey.close()
        self.audio_picture.close()
        self.translation_cancel.set()
        self.batch_cancel.set()
        if self.speech_cancel is not None:
            self.speech_cancel.set()
        for future in self.cover_futures:future.cancel()
        self.cover_pool.shutdown(wait=False,cancel_futures=True)
        if self.cover_picker and not self.cover_picker.closed:self.cover_picker.close()
        self.translator.close()
        self.import_bar.stop()
        for job in (self.poll_job,self.resize_job,self.video_job,self.stage_job,self.search_job):
            if job:
                try: self.root.after_cancel(job)
                except tk.TclError: pass
        self.overlay.close()
        self.audio.close(); self.root.destroy()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()
