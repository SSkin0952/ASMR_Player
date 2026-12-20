"""Rebuildable library indexes, stored separately from playback settings."""
from pathlib import Path
import hashlib
import json
import os
import time
from .library import Project,entries

MAX_AGE = 7 * 24 * 60 * 60
VERSION = 6


def cache_file(home, directory):
    key = os.path.normcase(str(Path(directory).resolve()))
    name = hashlib.sha256(key.encode('utf-8')).hexdigest()
    return Path(home) / 'library-cache' / (name + '.json')


def save_index(home, directory, projects):
    root = Path(directory).resolve()
    records = [{'path': str(p.path.resolve().relative_to(root)),
                'cover': str(p.cover.resolve().relative_to(root)) if p.cover else None,
                'has_vtt': p.has_vtt}
               for p in projects]
    target = cache_file(home, root)
    target.parent.mkdir(parents=True, exist_ok=True)
    data = {'version': VERSION, 'saved_at': time.time(), 'root_mtime_ns': root.stat().st_mtime_ns, 'projects': records}
    temp = target.with_suffix('.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    temp.replace(target)


def load_index(home, directory, now=None):
    root = Path(directory).resolve()
    try:
        data = json.loads(cache_file(home, root).read_text(encoding='utf-8'))
        age = (time.time() if now is None else now) - float(data['saved_at'])
        if data['version'] != VERSION or not 0 <= age < MAX_AGE or data.get('root_mtime_ns') != root.stat().st_mtime_ns:
            return None
        result = []
        for item in data['projects']:
            relative = Path(item['path'])
            if relative.is_absolute() or len(relative.parts) != 1 or relative.name in ('.', '..'):
                return None
            project = root / relative
            cover = None
            if item['cover'] is not None:
                cover_relative = Path(item['cover'])
                if cover_relative.is_absolute() or '..' in cover_relative.parts:
                    return None
                cover = root / cover_relative
                cover.relative_to(project)
            has_vtt = item['has_vtt']
            if not isinstance(has_vtt, bool):
                return None
            result.append(Project(project, cover, has_vtt))
        # A rename can preserve a directory timestamp (especially on external
        # drives), so validate the actual project names as well as mtime.
        live={p.name.casefold() for p in entries(root) if p.is_dir()}
        if live!={p.path.name.casefold() for p in result}:return None
        return result
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None
