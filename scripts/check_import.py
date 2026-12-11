from pathlib import Path
import sys
import tempfile
import time
import tkinter as tk
from unittest.mock import patch
HOME = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HOME), str(HOME / '_runtime')]
from asmr_player.app import App
from asmr_player.cache import load_index


def wait(root, app):
    end = time.monotonic() + 8
    while time.monotonic() < end:
        root.update()
        if app.import_percent.get() == 100 and '完成' in app.import_status.get() or '已从缓存' in app.import_status.get():
            return
        time.sleep(0.02)
    raise AssertionError(app.import_status.get() + ' / ' + app.status.get())


with tempfile.TemporaryDirectory() as temp:
    base = Path(temp)
    library = base / 'library'
    (library / '项目③').mkdir(parents=True)
    (library / '项目⑩').mkdir()
    root = tk.Tk()
    app = App(root, base / 'data/settings.json')
    app.library_path.set(str(library))
    app.refresh(); wait(root, app)
    assert len(app.projects) == 2
    assert app.import_percent.get() == 100
    assert len(load_index(base / 'data', library)) == 2
    with patch('asmr_player.app.scan_projects', side_effect=AssertionError('Cache must bypass scanning')):
        app.refresh(use_cache=True); wait(root, app)
        assert len(app.projects) == 2
        assert '已从缓存' in app.import_status.get()
    (library / '新项目').mkdir()
    app.refresh(); wait(root, app)
    assert len(app.projects) == 3
    app.close()
    # Reopen the saved library and verify automatic use of its saved index.
    root = tk.Tk()
    with patch('asmr_player.app.scan_projects', side_effect=AssertionError('Reopen must use cache')):
        app = App(root, base / 'data/settings.json')
        wait(root, app)
        assert len(app.projects) == 3
        assert '已从缓存' in app.import_status.get()
    app.close()
print('PASS: actual GUI import progress, cache hit without scanning, manual refresh, automatic cache on reopen')
