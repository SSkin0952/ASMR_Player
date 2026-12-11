"""Asynchronous still-image surfaces for normal and immersive audio playback."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from .i18n import tk
from PIL import Image,ImageOps,ImageTk


class AudioPicture:
    def __init__(self,root,stage,events):
        self.root,self.events=root,events
        self.normal=tk.Label(stage,bg='black',borderwidth=0)
        self.full_frame=tk.Frame(root,bg='black')
        self.full=tk.Label(self.full_frame,bg='black',borderwidth=0)
        self.full.place(x=0,y=0,relwidth=1,relheight=1)
        self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix='audio-picture')
        self.futures=[];self.token=0;self.closed=False
        self.image=None;self.path=None;self.photo=None;self.active=False;self.immersive=False
        self.fill=False;self.job=None;self.visible_surface=None
        for widget in (self.normal,self.full):widget.bind('<Configure>',lambda event:self.schedule())

    def request(self,resolver):
        self.token+=1;token=self.token
        for future in self.futures:future.cancel()
        self.futures=[]
        self.image=None;self.path=None;self.photo=None
        self.normal.configure(image='');self.full.configure(image='')
        self.normal.place_forget()
        def load():
            try:
                path=resolver()
                image=None
                if path:
                    with Image.open(path) as source:
                        source.draft('RGB',(2560,2560))
                        image=ImageOps.exif_transpose(source)
                        image.thumbnail((2560,2560),Image.Resampling.LANCZOS)
                        image=image.convert('RGBA').copy()
                result=(path,image,None)
            except Exception as exc:result=(None,None,str(exc))
            if not self.closed:self.events.put(('audio-picture',token,result))
        self.futures.append(self.pool.submit(load))

    def result(self,token,result):
        if token!=self.token:return
        self.path,self.image,error=result
        self.sync()
        return error

    def sync(self):
        if self.active and self.image is not None:
            if not self.immersive:
                self.normal.place(x=0,y=0,relwidth=1,relheight=1);self.normal.lift()
            self.schedule()
        else:self.normal.place_forget()

    def schedule(self):
        if self.closed:return
        if self.job:self.root.after_cancel(self.job)
        self.job=self.root.after(140,self.render)

    def render(self):
        self.job=None
        if self.closed or not self.active or self.image is None or self.root.state()=='iconic':return
        surface=self.full if self.immersive else self.normal
        if not surface.winfo_ismapped():return
        size=(surface.winfo_width(),surface.winfo_height())
        if min(size)<2:return
        operation=ImageOps.fit if self.fill else ImageOps.contain
        image=operation(self.image,size,Image.Resampling.BILINEAR)
        self.photo=ImageTk.PhotoImage(image)
        surface.configure(image=self.photo)
        self.visible_surface=surface

    def close(self):
        self.closed=True
        if self.job:
            try:self.root.after_cancel(self.job)
            except tk.TclError:pass
        for future in self.futures:future.cancel()
        self.pool.shutdown(wait=False,cancel_futures=True)
