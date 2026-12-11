"""Project image discovery and persistent manual cover choices."""
from pathlib import Path
import json
import hashlib
import os
import uuid
from PIL import Image,ImageOps
from .library import natural_key


def image_extensions():
    Image.init()
    return {ext.lower() for ext,fmt in Image.registered_extensions().items() if fmt in Image.OPEN}


def project_images(project, cancelled=lambda:False):
    extensions=image_extensions()
    stack=[Path(project)]
    while stack:
        if cancelled(): return
        directory=stack.pop()
        try: children=sorted(directory.iterdir(),key=lambda p:natural_key(p.name))
        except OSError: continue
        folders=[]
        for path in children:
            if cancelled(): return
            try:
                if path.is_symlink() or getattr(path.stat(),'st_file_attributes',0)&0x400:continue
                if path.is_dir(): folders.append(path)
                elif path.is_file() and path.suffix.lower() in extensions: yield path
            except OSError:continue
        stack.extend(reversed(folders))


class CoverStore:
    def __init__(self,path):
        self.path=Path(path)
        try:
            data=json.loads(self.path.read_text(encoding='utf-8'))
            self.records=data if isinstance(data,dict) else {}
        except (OSError,ValueError): self.records={}

    def key(self,project): return os.path.normcase(str(Path(project).resolve()))

    def identity(self,project):
        stat=Path(project).stat()
        return f'{stat.st_dev}:{stat.st_ino}' if stat.st_ino else self.key(project)

    def get(self,project):
        if not self.records:return None
        try:
            root=Path(project).resolve()
            identity=self.identity(root)
            records=[self.records.get(self.key(root))]+list(self.records.values())
            for record in records:
                if not isinstance(record,dict) or record.get('identity')!=identity: continue
                relative=Path(record['image'])
                if relative.is_absolute() or '..' in relative.parts: continue
                path=(root/relative).resolve()
                if path.is_relative_to(root) and path.is_file(): return path
        except (OSError,ValueError,KeyError,TypeError): pass
        return None

    def commit(self,records):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        temp=self.path.with_suffix('.'+uuid.uuid4().hex+'.tmp')
        temp.write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')
        temp.replace(self.path)
        self.records=records

    def set(self,project,image):
        root=Path(project).resolve();image=Path(image).resolve()
        if not image.is_relative_to(root) or not image.is_file():
            raise ValueError('封面必须是当前项目内的图片')
        identity=self.identity(root)
        records={k:v for k,v in self.records.items() if not isinstance(v,dict) or v.get('identity')!=identity}
        records[self.key(root)]={'identity':identity,'image':str(image.relative_to(root))}
        self.commit(records)

    def reset(self,project):
        identity=self.identity(project);key=self.key(project)
        self.commit({k:v for k,v in self.records.items() if k!=key and (not isinstance(v,dict) or v.get('identity')!=identity)})


def load_cover_thumbnail(path,cache_home,size=(185,190)):
    path=Path(path)
    stat=path.stat()
    key=hashlib.sha256(f'{path.resolve()}|{stat.st_size}|{stat.st_mtime_ns}|{size}|v1'.encode('utf-8')).hexdigest()
    cached=Path(cache_home)/(key+'.png')
    try:
        with Image.open(cached) as image:return image.convert('RGBA').copy()
    except (OSError,ValueError):pass
    with Image.open(path) as source:
        source.draft('RGB',(size[0]*2,size[1]*2))
        image=ImageOps.contain(ImageOps.exif_transpose(source).convert('RGBA'),size,Image.Resampling.LANCZOS)
    try:
        cached.parent.mkdir(parents=True,exist_ok=True)
        temp=cached.with_suffix('.'+uuid.uuid4().hex+'.tmp')
        image.save(temp,format='PNG')
        temp.replace(cached)
    except OSError:pass
    return image
