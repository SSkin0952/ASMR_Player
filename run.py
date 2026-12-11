from pathlib import Path
import sys

from asmr_player.bootstrap import configure_runtime
configure_runtime(Path(__file__).resolve().parent)

if __name__ == '__main__':
    from asmr_player.app import main
    main()
