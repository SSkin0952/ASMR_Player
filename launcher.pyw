from pathlib import Path
import traceback
import ctypes
import sys
import subprocess

HOME = Path(__file__).resolve().parent
try:
    venv_python = HOME / '.venv/Scripts/pythonw.exe'
    if sys.prefix == sys.base_prefix and venv_python.is_file():
        subprocess.Popen([str(venv_python), str(Path(__file__).resolve())], cwd=HOME)
    else:
        from asmr_player.bootstrap import configure_runtime
        configure_runtime(HOME)
        from asmr_player.app import main
        main()
except Exception:
    (HOME / 'startup-error.log').write_text(traceback.format_exc(), encoding='utf-8')
    ctypes.windll.user32.MessageBoxW(None, '启动失败，请查看程序目录下 startup-error.log。', 'ASMR Player', 16)
