"""Resumable pretranslation of original VTTs in tagged Japanese projects."""
from pathlib import Path
import hashlib
import json
import time
import uuid
from .library import entries, is_japanese_project
from .auto_translate import translate_document, TranslationCancelled
from .subtitles import parse_vtt


def translated_sidecar(path,target='zh'):
    names = {(path.stem + '.'+target+'.vtt').casefold()}
    if target=='zh':names.add(('luna_' + path.name).casefold())
    return next((p for p in entries(path.parent) if p.is_file() and p.name.casefold() in names), None)


def find_japanese_vtts(library, cancelled=lambda:False, on_scan=lambda *args:None):
    root = Path(library).resolve()
    projects = [p for p in entries(root) if p.is_dir() and p.name.startswith('【日文版】')]
    files, errors = [], []
    for number, project in enumerate(projects):
        stack = [project]
        while stack:
            if cancelled(): raise TranslationCancelled()
            directory = stack.pop()
            on_scan(number + 1, len(projects), directory)
            try: children = entries(directory)
            except OSError as exc:
                errors.append({'path':str(directory), 'error':str(exc)}); continue
            folders=[]
            for p in children:
                if p.is_dir(): folders.append(p)
                elif p.is_file() and p.suffix.lower()=='.vtt' and not p.name.lower().endswith(('.zh.vtt','.ja.vtt','.en.vtt')) and not p.name.lower().startswith('luna_'):
                    files.append(p)
            stack.extend(reversed(folders))
    return projects, files, errors


class BackgroundClient:
    def __init__(self, client, busy, cancelled):
        self.client, self.busy, self.cancelled = client, busy, cancelled

    def translate(self, text, engine, source, cancelled, target='zh'):
        while self.busy():
            if cancelled() or self.cancelled(): raise TranslationCancelled()
            time.sleep(0.1)
        if cancelled() or self.cancelled(): raise TranslationCancelled()
        return self.client.translate(text,engine,source,cancelled,target=target)


def run_japanese_batch(library, data_home, client, engine='google', cancelled=lambda:False,
                       on_event=lambda state:None, foreground_busy=lambda:False, target='zh'):
    root = Path(library).resolve()
    state = {'library':str(root), 'engine':engine, 'target':target, 'phase':'scanning', 'projects':0,
             'total':0,'done':0,'failed':0,'skipped':0,'cues_done':0,'cues_total':0,'current':'','errors':[]}
    report = Path(data_home)/'japanese-batches'/(hashlib.sha256((str(root).casefold()+'|'+target).encode()).hexdigest()+'.json')
    def emit(): on_event(dict(state))
    def save():
        report.parent.mkdir(parents=True,exist_ok=True)
        temp=report.with_suffix('.'+uuid.uuid4().hex+'.tmp')
        temp.write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding='utf-8')
        temp.replace(report)
    def scanning(done,total,directory):
        state.update(projects=total,current=str(directory.relative_to(root)))
        emit()
    proxy=BackgroundClient(client,foreground_busy,cancelled)
    try:
        projects, files, errors = find_japanese_vtts(root,cancelled,scanning)
        state.update(projects=len(projects),total=len(files),phase='translating',errors=errors)
        emit()
        consecutive_errors=0
        for path in files:
            if cancelled(): raise TranslationCancelled()
            state.update(current=str(path.relative_to(root)),cues_done=0,cues_total=0)
            try:
                if translated_sidecar(path,target):
                    state['skipped']+=1
                else:
                    cues=parse_vtt(path.read_text(encoding='utf-8-sig'))
                    if not cues: raise ValueError('VTT 中没有有效字幕')
                    def update(updates,done,total,finished):
                        state.update(cues_done=done,cues_total=total)
                        emit()
                    translate_document(path,cues,data_home,proxy,engine,'ja',cancelled,update,target=target)
                consecutive_errors=0
            except TranslationCancelled:
                raise
            except Exception as exc:
                state['failed']+=1
                state['errors'].append({'path':str(path),'error':str(exc)})
                consecutive_errors+=1
            state['done']+=1
            state['completed_path']=str(path)
            save();emit()
            state.pop('completed_path',None)
            if consecutive_errors>=3:
                state['phase']='paused-error';save();emit();return state
        state['phase']='completed'
        save();emit();return state
    except TranslationCancelled:
        state['phase']='paused';save();emit();return state
    except Exception as exc:
        state['phase']='error';state['errors'].append({'path':str(root),'error':str(exc)})
        save();emit();return state
