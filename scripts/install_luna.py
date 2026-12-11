"""Install the optional official Luna binary separately from this source project."""
import argparse
import hashlib
import json
from pathlib import Path,PurePosixPath
import shutil
import tempfile
import urllib.request
import zipfile

ROOT=Path(__file__).resolve().parents[1]
DOWNLOAD='https://lunatranslator.org/Resource/DownloadLuna/x64_win10?doc=1'


def validate_archive(package,destination):
    root=Path(destination).resolve()
    for item in package.infolist():
        name=PurePosixPath(item.filename.replace(chr(92),'/'))
        if name.is_absolute() or '..' in name.parts or any(':' in part for part in name.parts):
            raise ValueError('Unsafe archive member')
        if not (root/Path(*name.parts)).resolve().is_relative_to(root):
            raise ValueError('Archive member escapes destination')
        if (item.external_attr>>16)&0o170000==0o120000:
            raise ValueError('Archive symlinks are not accepted')


def install(app_dir=ROOT,archive=None,expected_sha256=None):
    app_dir=Path(app_dir).resolve();tools=app_dir/'tools'
    destination=tools/'LunaTranslator-Windows'
    executable=destination/'LunaTranslator_x64/LunaTranslator.exe'
    if executable.is_file():
        print('LunaTranslator is already installed. Existing files and settings retained.')
        return executable
    if destination.exists():raise RuntimeError('Incomplete target exists; inspect tools/LunaTranslator-Windows before retrying.')
    tools.mkdir(parents=True,exist_ok=True)
    staging=Path(tempfile.mkdtemp(prefix='.luna-install-',dir=tools)).resolve()
    try:
        archive_path=Path(archive).resolve() if archive else staging/'download.zip'
        if archive is None:
            request=urllib.request.Request(DOWNLOAD,headers={'User-Agent':'ASMR-Player-Setup/0.1.0'})
            with urllib.request.urlopen(request,timeout=60) as response,archive_path.open('wb') as output:
                total=0
                while True:
                    chunk=response.read(1024*1024)
                    if not chunk:break
                    total+=len(chunk)
                    if total>512*1024*1024:raise RuntimeError('Unexpectedly large download')
                    output.write(chunk)
            print('Official Luna archive downloaded.')
        checksum=hashlib.sha256()
        with archive_path.open('rb') as stream:
            for chunk in iter(lambda:stream.read(1024*1024),b''):
                checksum.update(chunk)
        digest=checksum.hexdigest()
        if expected_sha256 and digest.lower()!=expected_sha256.lower():raise ValueError('SHA-256 mismatch')
        extracted=staging/'extracted';extracted.mkdir()
        with zipfile.ZipFile(archive_path) as package:
            validate_archive(package,extracted)
            package.extractall(extracted)
        candidates=list(extracted.rglob('LunaTranslator.exe'))
        if len(candidates)!=1 or candidates[0].parent.name!='LunaTranslator_x64':raise ValueError('Unexpected Luna archive layout')
        runtime=candidates[0].parent
        config=runtime/'userconfig/config.json';config.parent.mkdir(exist_ok=True)
        config.write_text(json.dumps({'load_doc_or_log':[]}),encoding='utf-8')
        destination.mkdir()
        runtime.replace(destination/'LunaTranslator_x64')
        record={'source':'https://github.com/HIllya51/LunaTranslator','official_download':DOWNLOAD,
                'archive_sha256':digest,'executable':str(executable.relative_to(app_dir))}
        (tools/'LunaTranslator-install.json').write_text(json.dumps(record,indent=2),encoding='utf-8')
        print('Installed optional LunaTranslator. SHA-256: '+digest)
        return executable
    finally:
        if staging.parent!=tools.resolve() or not staging.name.startswith('.luna-install-'):
            raise RuntimeError('Refusing unexpected cleanup path')
        shutil.rmtree(staging)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app-dir',type=Path,default=ROOT)
    parser.add_argument('--archive',type=Path,help='Use an already downloaded official ZIP')
    parser.add_argument('--sha256',help='Expected archive SHA-256, when known')
    args=parser.parse_args()
    install(args.app_dir,args.archive,args.sha256)


if __name__=='__main__':main()
