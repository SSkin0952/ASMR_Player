"""Small nonblocking image gallery with drag scrolling and a zoomable preview."""
from pathlib import Path
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
import math
import queue
import threading
from .i18n import tk,ttk,messagebox
from PIL import Image,ImageOps,ImageTk
from .covers import project_images

BG,PANEL,FIELD,FG,MUTED,ACCENT='#11151d','#1b222e','#111923','#edf1f5','#93a2b7','#f5b39b'
FONT='Microsoft YaHei UI'


def decode_image(path,size):
    with Image.open(path) as image:
        image.draft('RGB',size)
        image=ImageOps.exif_transpose(image)
        image.thumbnail(size,Image.Resampling.LANCZOS)
        return image.convert('RGBA').copy()


class CoverPicker:
    TILE_W,TILE_H,COLUMNS=112,133,3

    def __init__(self,root,project,on_select,current=None,purpose='cover'):
        self.project=Path(project);self.on_select=on_select;self.purpose=purpose
        self.current=Path(current) if current else None
        self.closed=False;self.cancel=threading.Event()
        self.events=queue.Queue();self.pool=ThreadPoolExecutor(max_workers=2,thread_name_prefix='cover-preview')
        self.paths=[];self.selected=None;self.thumbs=OrderedDict();self.pending={}
        self.preview_image=None;self.preview_photo=None
        self.zoom=1.;self.pan=(0,0);self.drag=None;self.preview_drag=None
        self.paint_job=None;self.preview_job=None;self.poll_job=None
        self.window=tk.Toplevel(root);self.window.title('更换播放图片' if purpose=='background' else '更换项目封面')
        self.window.geometry('860x580');self.window.minsize(730,470);self.window.configure(bg=BG)
        self.window.transient(root);self.window.protocol('WM_DELETE_WINDOW',self.close)
        header=tk.Frame(self.window,bg=BG);header.pack(fill='x',padx=16,pady=(12,8))
        tk.Label(header,text='选择播放图片' if purpose=='background' else '选择项目封面',bg=BG,fg=FG,font=(FONT,15,'bold')).pack(side='left')
        self.count=tk.Label(header,text='正在扫描图片…',bg=BG,fg=MUTED,font=(FONT,9));self.count.pack(side='right')
        body=tk.Frame(self.window,bg=BG);body.pack(fill='both',expand=True,padx=16)
        left=tk.Frame(body,bg=BG,width=354);left.pack(side='left',fill='y',padx=(0,12));left.pack_propagate(False)
        scrollbar=ttk.Scrollbar(left,orient='vertical');scrollbar.pack(side='right',fill='y')
        self.gallery=tk.Canvas(left,bg=FIELD,highlightthickness=0,width=336)
        self.gallery.pack(side='left',fill='both',expand=True)
        self.gallery.configure(yscrollcommand=lambda *args:(scrollbar.set(*args),self.schedule_paint()))
        scrollbar.configure(command=self.gallery.yview)
        self.gallery.bind('<Configure>',lambda event:self.schedule_paint())
        self.gallery.bind('<ButtonPress-1>',self.gallery_press)
        self.gallery.bind('<B1-Motion>',self.gallery_drag)
        self.gallery.bind('<ButtonRelease-1>',self.gallery_release)
        right=tk.Frame(body,bg=FIELD);right.pack(side='left',fill='both',expand=True)
        self.preview=tk.Canvas(right,bg=FIELD,highlightthickness=0)
        self.preview.pack(fill='both',expand=True)
        self.preview.create_text(160,130,text='选择左侧图片预览',fill=MUTED,font=(FONT,11),tags='placeholder')
        self.preview.bind('<Configure>',lambda event:self.schedule_preview())
        self.preview.bind('<ButtonPress-1>',self.preview_press)
        self.preview.bind('<B1-Motion>',self.preview_move)
        hint=tk.Frame(self.window,bg=BG);hint.pack(fill='x',padx=16,pady=(7,0))
        tk.Label(hint,text='左侧：滚轮 / 按住拖动浏览　右侧：拖动查看 / 滚轮缩放',bg=BG,fg=MUTED,font=(FONT,9)).pack(anchor='w')
        self.filename=tk.Label(self.window,text=self.project.name,localize=False,bg=BG,fg=FG,font=(FONT,9),anchor='w',wraplength=800,justify='left')
        self.filename.pack(fill='x',padx=16,pady=7)
        buttons=ttk.Frame(self.window);buttons.pack(fill='x',padx=16,pady=(0,12))
        ttk.Button(buttons,text='上一张',command=lambda:self.step(-1)).pack(side='left')
        ttk.Button(buttons,text='下一张',command=lambda:self.step(1)).pack(side='left',padx=6)
        ttk.Button(buttons,text='适合窗口',command=self.fit).pack(side='left')
        self.apply_button=ttk.Button(buttons,text='用作播放图片' if purpose=='background' else '设为封面',style='Accent.TButton',command=self.apply,state='disabled')
        self.apply_button.pack(side='right')
        ttk.Button(buttons,text='跟随项目封面' if purpose=='background' else '恢复自动封面',command=self.reset).pack(side='right',padx=8)
        self.window.bind('<MouseWheel>',self.wheel)
        self.window.bind('<Left>',lambda event:self.step(-1))
        self.window.bind('<Right>',lambda event:self.step(1))
        self.window.bind('<Escape>',lambda event:self.close())
        threading.Thread(target=self.scan,daemon=True).start()
        self.poll_job=self.window.after(40,self.poll)

    def scan(self):
        try:
            paths=list(project_images(self.project,self.cancel.is_set))
            if not self.cancel.is_set(): self.events.put(('scan',None,paths))
        except Exception as exc:
            self.events.put(('scan-error',None,str(exc)))

    def height(self): return max(1,math.ceil(len(self.paths)/self.COLUMNS)*self.TILE_H)

    def schedule_paint(self):
        if not self.closed and self.paint_job is None:
            self.paint_job=self.window.after_idle(self.paint_gallery)

    def paint_gallery(self):
        self.paint_job=None
        if self.closed:return
        top=self.gallery.canvasy(0)
        start=max(0,int(top//self.TILE_H))
        end=min(math.ceil(len(self.paths)/self.COLUMNS),int((top+self.gallery.winfo_height())//self.TILE_H)+2)
        visible=set(range(start*self.COLUMNS,min(len(self.paths),end*self.COLUMNS)))
        for index,future in list(self.pending.items()):
            if index not in visible and future.cancel():self.pending.pop(index,None)
        self.gallery.delete('all')
        for index in sorted(visible):
            x=index%self.COLUMNS*self.TILE_W;y=index//self.COLUMNS*self.TILE_H
            selected=index==self.selected
            self.gallery.create_rectangle(x+3,y+3,x+109,y+129,fill=PANEL,outline=ACCENT if selected else '#303b4c',width=2 if selected else 1)
            if index in self.thumbs:
                self.thumbs.move_to_end(index)
                photo=self.thumbs[index]
                if photo:self.gallery.create_image(x+56,y+54,image=photo)
                else:self.gallery.create_text(x+56,y+54,text='无法预览',fill=MUTED,font=(FONT,8))
            else:
                self.gallery.create_text(x+56,y+54,text='…',fill=MUTED,font=(FONT,13))
                if index not in self.pending:
                    future=self.pool.submit(decode_image,self.paths[index],(98,94))
                    self.pending[index]=future
                    future.add_done_callback(lambda f,i=index:self.finished('thumb',i,f))
            name=self.paths[index].name
            self.gallery.create_text(x+56,y+112,text=name if len(name)<=13 else name[:11]+'…',localize=False,fill=FG,font=(FONT,8),width=102)
        while len(self.thumbs)>120:
            key=next((i for i in self.thumbs if i not in visible),None)
            if key is None:break
            self.thumbs.pop(key)

    def finished(self,kind,index,future):
        if self.closed or future.cancelled():return
        try:value=future.result()
        except Exception:value=None
        self.events.put((kind,index,value))

    def select(self,index,scroll=False):
        if not 0<=index<len(self.paths):return
        self.selected=index;self.preview_image=None;self.preview_photo=None
        self.zoom=1.;self.pan=(0,0);self.apply_button.state(['disabled'])
        self.filename.configure(text=str(self.paths[index].relative_to(self.project)))
        self.preview.delete('all')
        self.preview.create_text(160,130,text='正在加载预览…',fill=MUTED,font=(FONT,10))
        future=self.pool.submit(decode_image,self.paths[index],(2200,2200))
        future.add_done_callback(lambda f,i=index:self.finished('preview',i,f))
        if scroll:self.gallery.yview_moveto((index//self.COLUMNS*self.TILE_H)/self.height())
        self.schedule_paint()

    def step(self,direction):
        if self.paths:self.select(max(0,min(len(self.paths)-1,(self.selected or 0)+direction)),True)

    def fit(self):self.zoom=1.;self.pan=(0,0);self.schedule_preview()

    def schedule_preview(self):
        if not self.closed and self.preview_job is None:
            self.preview_job=self.window.after(15,self.draw_preview)

    def draw_preview(self):
        self.preview_job=None
        if self.closed or self.preview_image is None:return
        width,height=self.preview.winfo_width(),self.preview.winfo_height()
        image=self.preview_image
        scale=min(max(1,width-12)/image.width,max(1,height-12)/image.height)*self.zoom
        size=(max(1,round(image.width*scale)),max(1,round(image.height*scale)))
        # Clip before creating a Tk bitmap, keeping large zoom levels responsive.
        x=(width-size[0])//2+int(self.pan[0]);y=(height-size[1])//2+int(self.pan[1])
        left=max(0,-x);top=max(0,-y);right=min(size[0],width-x);bottom=min(size[1],height-y)
        self.preview.delete('all')
        if right>left and bottom>top:
            visible=image.transform((right-left,bottom-top),Image.Transform.EXTENT,(left/scale,top/scale,right/scale,bottom/scale),Image.Resampling.BILINEAR)
            self.preview_photo=ImageTk.PhotoImage(visible)
            self.preview.create_image(x+left,y+top,image=self.preview_photo,anchor='nw')

    def wheel(self,event):
        if event.widget==self.preview:
            self.zoom=max(.25,min(5.,self.zoom*(1.15 if event.delta>0 else 1/1.15)))
            self.schedule_preview()
        else:
            self.gallery.yview_scroll(-int(event.delta/120) or (-1 if event.delta>0 else 1),'units')
        return 'break'

    def gallery_press(self,event):
        self.drag=(event.x_root,event.y_root,self.gallery.canvasy(0),event.x,event.y,False)

    def gallery_drag(self,event):
        if not self.drag:return
        x,y,top,px,py,moved=self.drag
        if abs(event.y_root-y)+abs(event.x_root-x)>5:moved=True
        self.drag=(x,y,top,px,py,moved)
        if moved:self.gallery.yview_moveto((top-(event.y_root-y))/self.height())

    def gallery_release(self,event):
        if not self.drag:return
        _,_,_,x,y,moved=self.drag;self.drag=None
        if not moved:
            column=min(self.COLUMNS-1,max(0,int(x//self.TILE_W)))
            index=int(self.gallery.canvasy(y)//self.TILE_H)*self.COLUMNS+column
            self.select(index)

    def preview_press(self,event):self.preview_drag=(event.x_root,event.y_root,self.pan)

    def preview_move(self,event):
        if self.preview_drag:
            x,y,pan=self.preview_drag
            self.pan=(pan[0]+event.x_root-x,pan[1]+event.y_root-y)
            self.schedule_preview()

    def apply(self):
        if self.selected is None or self.preview_image is None:return
        try:self.on_select(self.paths[self.selected])
        except Exception as exc:messagebox.showerror('封面未保存',str(exc),parent=self.window);return
        self.close()

    def reset(self):
        try:self.on_select(None)
        except Exception as exc:messagebox.showerror('封面未恢复',str(exc),parent=self.window);return
        self.close()

    def poll(self):
        self.poll_job=None
        if self.closed:return
        try:
            while True:
                kind,index,value=self.events.get_nowait()
                if kind=='scan':
                    self.paths=value
                    self.count.configure(text=f'{len(value)} 张图片')
                    self.gallery.configure(scrollregion=(0,0,336,self.height()),yscrollincrement=32)
                    if value:
                        index=self.paths.index(self.current) if self.current in self.paths else 0
                        self.select(index,True)
                    else:self.filename.configure(text='项目内没有可读取的图片')
                    self.schedule_paint()
                elif kind=='scan-error':self.filename.configure(text='图片扫描失败：'+value)
                elif kind=='thumb':
                    self.pending.pop(index,None)
                    self.thumbs[index]=ImageTk.PhotoImage(value) if value is not None else None
                    self.schedule_paint()
                elif kind=='preview' and index==self.selected:
                    self.preview_image=value
                    if value is not None:
                        self.apply_button.state(['!disabled']);self.schedule_preview()
                    else:
                        self.preview.delete('all')
                        self.preview.create_text(160,130,text='此图片无法预览，请选择其他图片',fill=MUTED,font=(FONT,10))
        except queue.Empty:pass
        self.poll_job=self.window.after(40,self.poll)

    def close(self):
        if self.closed:return
        self.closed=True;self.cancel.set()
        for job in (self.poll_job,self.paint_job,self.preview_job):
            if job:
                try:self.window.after_cancel(job)
                except tk.TclError:pass
        self.pool.shutdown(wait=False,cancel_futures=True)
        self.window.destroy()
        self.thumbs.clear();self.preview_image=None;self.preview_photo=None
