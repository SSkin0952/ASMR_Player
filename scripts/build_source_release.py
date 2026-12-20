"""Build a source-only ZIP from Git-tracked files, excluding local runtime data."""
import argparse
import hashlib
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import zipfile

ROOT=Path(__file__).resolve().parents[1]
VERSION=runpy.run_path(str(ROOT/'asmr_player/__init__.py'))['__version__']
BANNED={'data','tools','_runtime','artifacts','.venv','.git','release','dist','.validation'}
BINARY={'.exe','.dll','.pyd','.lnk','.wav','.mp3','.mp4','.vtt','.sqlite','.sqlite3','.db','.zip'}


def git_files(root):
    git=shutil.which('git')
    if not git:
        candidate=Path('C:/Program Files/Git/cmd/git.exe')
        if candidate.is_file():git=str(candidate)
    if not git:raise RuntimeError('Git is required')
    result=subprocess.run([git,'-c',f'safe.directory={Path(root).resolve().as_posix()}','ls-files','-z'],cwd=root,check=True,capture_output=True)
    return [p for p in result.stdout.decode('utf-8').split(chr(0)) if p]


def validate_file(root,name):
    path=Path(name)
    if path.is_absolute() or '..' in path.parts or path.parts[0] in BANNED:raise ValueError('Private/generated path: '+name)
    if path.suffix.lower() in BINARY:raise ValueError('Runtime or media file: '+name)
    target=Path(root)/path
    if target.stat().st_size>5*1024*1024:raise ValueError('Unexpectedly large source file: '+name)
    if target.suffix.lower() in {'.py','.pyw','.md','.json','.toml','.yml','.yaml','.ps1','.cmd','.txt'}:
        text=target.read_text(encoding='utf-8-sig')
        if re.search(r'[A-Za-z]:[\\/]Users[\\/]',text):raise ValueError('Personal absolute path: '+name)
    return target


def build(root=ROOT,version=VERSION):
    root=Path(root).resolve();names=git_files(root)
    if not names:raise RuntimeError('Stage the source files before building a release')
    output=root/'dist';output.mkdir(exist_ok=True)
    archive=output/f'ASMR-Player-{version}-source.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as package:
        for name in names:
            target=validate_file(root,name)
            package.write(target,arcname='ASMR-Player/'+name)
    digest=hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_suffix('.zip.sha256').write_text(digest+'  '+archive.name+'\n',encoding='ascii')
    print(f'Source files: {len(names)}; archive bytes: {archive.stat().st_size}')
    print(archive)
    return archive


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--version',default=VERSION)
    build(version=parser.parse_args().version)
