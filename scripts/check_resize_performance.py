"""Check that resizing keeps cards/bitmaps and performs no main-thread image reads."""
from pathlib import Path
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import patch
import sys,tempfile,time,threading,json
import tkinter as tk
HOME=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(HOME),str(HOME/'_runtime')]
from PIL import Image
from asmr_player.app import App
from asmr_player.library import Project


def pump(root,seconds):
    end=time.monotonic()+seconds
    while time.monotonic()<end:root.update();time.sleep(.005)


with tempfile.TemporaryDirectory() as temp,ExitStack() as cleanup:
    base=Path(temp);projects=[]
    for index in range(60):
        folder=base/f'项目{index+1}';folder.mkdir()
        cover=folder/'cover.jpg'
        Image.new('RGB',(3200,2400),(30+index*2,60,100)).save(cover,quality=90)
        projects.append(Project(folder,cover))
    root=tk.Tk();app=App(root,base/'data/settings.json')
    cleanup.callback(lambda:app.cover_pool.shutdown(wait=True,cancel_futures=True))
    cleanup.callback(lambda:app.close() if not app.closed else None)
    app.projects=projects
    reads=[];gaps=[];last=[time.monotonic()];active=[True]
    def heartbeat():
        if not active[0]:return
        now=time.monotonic();gaps.append(now-last[0]);last[0]=now
        root.after(10,heartbeat)
    def tracked_open(*args,**kwargs):
        if threading.current_thread() is threading.main_thread():reads.append(str(args[0]))
        return original_open(*args,**kwargs)
    original_open=Image.open
    with patch('PIL.Image.open',side_effect=tracked_open),patch('asmr_player.app.load_cover_thumbnail',wraps=__import__('asmr_player.app',fromlist=['load_cover_thumbnail']).load_cover_thumbnail) as loader:
        start=time.monotonic();app.draw_cards();build=time.monotonic()-start
        ids=[str(card) for card in app.shelf_cards]
        root.after(10,heartbeat)
        end=time.monotonic()+10
        while time.monotonic()<end:
            root.update();time.sleep(.01)
            if all(f.done() for f in app.cover_futures) and app.events.empty():break
        assert all(f.done() for f in app.cover_futures)
        loaded=loader.call_count
        assert loaded==60,loaded
        gaps.clear();last[0]=time.monotonic()
        for width in [900,1600,1100,1800]:
            app.resize_shelf(SimpleNamespace(width=width));pump(root,.2)
        for _ in range(2):
            app.set_fullscreen(True);pump(root,.25)
            app.set_fullscreen(False);pump(root,.25)
            root.iconify();pump(root,.15)
            root.deiconify();pump(root,.25)
        assert [str(card) for card in app.shelf_cards]==ids,'Resize must reuse existing cards'
        assert loader.call_count==loaded,'Resize must not reload cover images'
        assert not reads,reads
        assert max(gaps)<1.5,max(gaps)
        report={'projects':60,'source_image_size':[3200,2400],'card_build_ms':round(build*1000,1),
                'max_event_loop_gap_ms':round(max(gaps)*1000,1),'main_thread_image_reads':len(reads),'extra_cover_loads_during_resize':loader.call_count-loaded}
        print(json.dumps(report,ensure_ascii=True))
        output=HOME/'artifacts';output.mkdir(exist_ok=True)
        (output/'resize-performance.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    active[0]=False
    app.close()
print('PASS: 60 large covers, background-only decoding, persistent widgets, fullscreen/minimize cycles without image reloads')
