from pathlib import Path
import traceback
import ctypes
import sys

HOME = Path(__file__).resolve().parent
from asmr_player.bootstrap import configure_runtime
configure_runtime(HOME)
try:
    from asmr_player.app import main
    main()
except Exception:
    (HOME / 'startup-error.log').write_text(traceback.format_exc(), encoding='utf-8')
    ctypes.windll.user32.MessageBoxW(None, '启动失败，请查看程序目录下 startup-error.log。', 'ASMR Player', 16)
