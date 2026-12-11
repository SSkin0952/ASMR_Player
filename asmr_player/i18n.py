"""Live localization for UI chrome; paths and subtitle content stay untouched."""
from pathlib import Path
import json
import re
import weakref
import tkinter as native_tk
from tkinter import ttk as native_ttk, messagebox as native_messagebox, filedialog as native_filedialog

LANGUAGES={'zh_CN':'中文','ja':'日本語','en':'English'}


def manager_for(widget):
    while widget is not None:
        if hasattr(widget,'_asmr_locale'):return widget._asmr_locale
        widget=getattr(widget,'master',None)
    return None


class LocaleManager:
    def __init__(self,root,language='zh_CN'):
        self.root=root;self.language=language if language in LANGUAGES else 'zh_CN'
        home=Path(__file__).parent/'locales'
        self.catalogs={lang:json.loads((home/f'{lang}.json').read_text(encoding='utf-8')) for lang in LANGUAGES}
        self.widgets=weakref.WeakSet();self.variables=[];self.updating=False
        self.title_source=None
        self.reverse={lang:{value:key for key,value in catalog.items()} for lang,catalog in self.catalogs.items()}
        self.patterns=[]
        for key in self.catalogs['zh_CN']:
            if not re.search(r'\{\d+\}',key):continue
            for lang,catalog in self.catalogs.items():
                template=catalog[key];pieces=re.split(r'(\{\d+\})',template)
                groups=[];pattern=''
                for piece in pieces:
                    if re.fullmatch(r'\{\d+\}',piece):groups.append(int(piece[1:-1]));pattern+='(.*?)'
                    else:pattern+=re.escape(piece)
                self.patterns.append((re.compile('^'+pattern+'$',re.S),key,groups))
        root._asmr_locale=self

    def canonical(self,text,language=None):
        if language:return self.reverse.get(language,{}).get(text,text)
        for lang in (self.language,*[x for x in LANGUAGES if x!=self.language]):
            if text in self.reverse[lang]:return self.reverse[lang][text]
        return text

    def tr(self,text,depth=0):
        if not isinstance(text,str):return text
        key=text if text in self.catalogs['zh_CN'] else self.canonical(text)
        if key in self.catalogs[self.language]:return self.catalogs[self.language][key]
        if depth<2:
            for pattern,key,groups in self.patterns:
                match=pattern.fullmatch(text)
                if match:
                    values={i:self.tr(v,depth+1) for i,v in zip(groups,match.groups())}
                    return self.catalogs[self.language][key].format(*[values.get(i,'') for i in range(max(groups)+1)])
        return text

    def set_title(self,text):
        self.title_source=text;self.root.title(self.tr(text))

    def switch(self,language):
        if language not in LANGUAGES:return
        self.updating=True
        try:
            self.language=language
            for widget in list(self.widgets):
                try:
                    if widget.winfo_exists():widget._refresh_locale()
                except native_tk.TclError:pass
            for reference in self.variables:
                variable=reference()
                if variable is not None:variable._refresh_locale()
            if self.title_source:self.root.title(self.tr(self.title_source))
        finally:self.updating=False


class UIStringVar(native_tk.StringVar):
    def __init__(self,master=None,value='',**kwargs):
        self.locale=manager_for(master);self.source=value
        super().__init__(master,value=self.locale.tr(value) if self.locale else value,**kwargs)
        self.source=value
        if self.locale:self.locale.variables.append(weakref.ref(self))
    def set(self,value):
        self.source=value
        super().set(self.locale.tr(value) if self.locale else value)
    def _refresh_locale(self):native_tk.StringVar.set(self,self.locale.tr(self.source))


class ChoiceVar(UIStringVar):
    def __init__(self,master=None,value='',**kwargs):
        locale=manager_for(master);self.render_language=locale.language if locale else 'zh_CN'
        super().__init__(master,value,**kwargs)
    def get(self):
        value=native_tk.StringVar.get(self)
        return self.locale.canonical(value,self.render_language) if self.locale else value
    def set(self,value):
        self.render_language=self.locale.language if self.locale else 'zh_CN'
        super().set(value)
    def _refresh_locale(self):
        value=self.get();self.source=value;self.render_language=self.locale.language
        native_tk.StringVar.set(self,self.locale.tr(value))


class LocalizedMixin:
    def __init__(self,master=None,*args,**kwargs):
        self._localized=kwargs.pop('localize',True)
        self._locale=manager_for(master);self._sources={}
        if self._localized:
            for key in ('text','values'):
                if key in kwargs:self._sources[key]=kwargs[key];kwargs[key]=self._translate_value(key,kwargs[key])
        super().__init__(master,*args,**kwargs)
        if self._locale and self._localized:self._locale.widgets.add(self)
    def _translate_value(self,key,value):
        if not self._locale:return value
        if key=='values':return tuple(self._locale.tr(item) for item in value)
        return self._locale.tr(value)
    def configure(self,cnf=None,**kwargs):
        if isinstance(cnf,dict):kwargs={**cnf,**kwargs};cnf=None
        if getattr(self,'_localized',False):
            for key in ('text','values'):
                if key in kwargs:self._sources[key]=kwargs[key];kwargs[key]=self._translate_value(key,kwargs[key])
        return super().configure(cnf,**kwargs)
    config=configure
    def _refresh_locale(self):
        if self._sources:super().configure(**{key:self._translate_value(key,value) for key,value in self._sources.items()})


def localized(base):return type('Localized'+base.__name__,(LocalizedMixin,base),{})


class LocalizedToplevel(LocalizedMixin,native_tk.Toplevel):
    def title(self,text=None):
        if text is None:return native_tk.Toplevel.title(self)
        self._title_source=text
        return native_tk.Toplevel.title(self,self._locale.tr(text) if self._locale else text)
    def _refresh_locale(self):
        super()._refresh_locale()
        if hasattr(self,'_title_source'):native_tk.Toplevel.title(self,self._locale.tr(self._title_source))


class LocalizedCanvas(LocalizedMixin,native_tk.Canvas):
    def __init__(self,*args,**kwargs):self._text_items={};super().__init__(*args,**kwargs)
    def create_text(self,*args,**kwargs):
        localize=kwargs.pop('localize',True);source=kwargs.get('text')
        if localize and self._locale and source is not None:kwargs['text']=self._locale.tr(source)
        item=super().create_text(*args,**kwargs)
        if localize and source is not None:self._text_items[item]=source
        return item
    def delete(self,*args):
        if 'all' in args:self._text_items.clear()
        else:
            for item in args:self._text_items.pop(item,None)
        return super().delete(*args)
    def _refresh_locale(self):
        super()._refresh_locale()
        for item,text in self._text_items.items():super().itemconfigure(item,text=self._locale.tr(text))


class LocalizedMenu(LocalizedMixin,native_tk.Menu):
    def __init__(self,*args,**kwargs):self._menu_sources={};super().__init__(*args,**kwargs)
    def add_command(self,cnf=None,**kwargs):
        if isinstance(cnf,dict):kwargs={**cnf,**kwargs}
        label=kwargs.get('label')
        if label and self._localized and self._locale:kwargs['label']=self._locale.tr(label)
        super().add_command(**kwargs)
        if label and self._localized:self._menu_sources[self.index('end')]=label
    def _refresh_locale(self):
        super()._refresh_locale()
        for index,label in self._menu_sources.items():super().entryconfigure(index,label=self._locale.tr(label))


class Namespace:
    def __init__(self,base,overrides):self.base=base;self.overrides=overrides
    def __getattr__(self,name):return self.overrides.get(name,getattr(self.base,name))


tk=Namespace(native_tk,{name:localized(getattr(native_tk,name)) for name in ('Label','Button','Checkbutton')})
tk.overrides.update(Toplevel=LocalizedToplevel,Canvas=LocalizedCanvas,Menu=LocalizedMenu)
ttk=Namespace(native_ttk,{name:localized(getattr(native_ttk,name)) for name in ('Label','Button','Checkbutton','Combobox')})


class DialogNamespace:
    def __init__(self,base):self.base=base
    def __getattr__(self,name):
        function=getattr(self.base,name)
        def call(*args,**kwargs):
            locale=manager_for(kwargs.get('parent',native_tk._default_root))
            if locale:
                args=tuple(locale.tr(v) if isinstance(v,str) else v for v in args)
                for key in ('title','message'):
                    if key in kwargs:kwargs[key]=locale.tr(kwargs[key])
            return function(*args,**kwargs)
        return call


messagebox=DialogNamespace(native_messagebox)
filedialog=DialogNamespace(native_filedialog)
