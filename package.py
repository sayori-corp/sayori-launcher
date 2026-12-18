"""Build the portable launcher and, with --installer, its per-user Windows setup."""
import argparse
import hashlib
from importlib.metadata import distribution
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from PIL import Image, ImageOps
import PyInstaller.__main__


ROOT = Path(__file__).resolve().parent
BUILD = ROOT / 'build'
VERSION = json.loads((ROOT / 'package.json').read_text('utf-8'))['version']
ICON = ROOT / 'assets' / 'sayori.ico'


def version_info() -> Path:
    numeric = tuple(map(int, VERSION.split('.'))) + (0,)
    info = BUILD / 'version.txt'
    info.write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={numeric}, prodvers={numeric}, mask=63, flags=0, OS=0x40004, fileType=1,
                    subtype=0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904b0', [
    StringStruct('FileDescription', 'Sayori Launcher'),
    StringStruct('FileVersion', '{VERSION}'),
    StringStruct('OriginalFilename', 'Sayori.exe'),
    StringStruct('ProductName', 'Sayori Launcher'),
    StringStruct('ProductVersion', '{VERSION}')
  ])]), VarFileInfo([VarStruct('Translation', [1033, 1200])])])""", 'utf-8')
    return info


def notices() -> Path:
    dest = BUILD / 'licenses.txt'
    with dest.open('w', encoding='utf-8') as file:
        for item in ('LICENSE', 'NOTICE', 'TRADEMARK.md', 'THIRD-PARTY.md'):
            print((ROOT / item).read_text('utf-8'), file=file)
        for package in ('react', 'react-dom', 'scheduler', 'lucide-react', '@fontsource-variable/manrope'):
            print(package, (ROOT / 'node_modules' / package / 'LICENSE').read_text('utf-8'), sep='\n', file=file)
        print((Path(sys.base_prefix) / 'LICENSE.txt').read_text('utf-8'), file=file)
        for name in ('pywebview', 'pythonnet', 'clr_loader', 'cffi', 'requests', 'certifi', 'idna',
                     'urllib3', 'charset-normalizer', 'pillow', 'psutil', 'bottle', 'proxy_tools',
                     'typing_extensions'):
            package = distribution(name)
            print(name, package.version, file=file)
            for entry in package.files or []:
                if entry.name.lower().startswith(('license', 'copying')):
                    print(entry.locate().read_text('utf-8', errors='replace'), file=file)
    return dest


def installer():
    compiler = shutil.which('ISCC.exe')
    if not compiler:
        for parent in ('LOCALAPPDATA', 'ProgramFiles(x86)', 'ProgramFiles'):
            if parent not in os.environ:
                continue
            directory = Path(os.environ[parent])
            if parent == 'LOCALAPPDATA':
                directory /= 'Programs'
            candidate = directory / 'Inno Setup 6' / 'ISCC.exe'
            if candidate.is_file():
                compiler = str(candidate)
                break
    if not compiler:
        raise SystemExit('Install Inno Setup 6.7.3 or later and add ISCC.exe to PATH.')
    with Image.open(ROOT / 'assets' / 'sakura.png') as art:
        # Match Inno's 164:314 side panel, centering the gate in the landscape.
        panel = ImageOps.fit(art, (492, 942), method=Image.Resampling.NEAREST, centering=(.91, .5))
        panel.save(BUILD / 'wizard.png')
    subprocess.run([compiler, '/Q', f'/DAppVersion={VERSION}', str(ROOT / 'installer' / 'Sayori.iss')], check=True)
    with (BUILD / 'SHA256SUMS.txt').open('w', encoding='ascii', newline='\n') as checksums:
        for name in ('Sayori-Setup.exe', 'Sayori.exe'):
            with (ROOT / name).open('rb') as binary:
                print(hashlib.file_digest(binary, 'sha256').hexdigest(), name, sep='  ', file=checksums)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--installer', action='store_true', help='also compile the Inno Setup installer')
    options = parser.parse_args()
    BUILD.mkdir(exist_ok=True)
    page = ROOT / 'dist' / 'index.html'
    if page.stat().st_size >= 2 * 1024 * 1024:
        raise ValueError('The page exceeds the WebView2 NavigateToString limit.')
    args = [
        '--noconfirm', '--onefile', '--windowed', '--name', 'Sayori', '--icon', str(ICON),
        '--version-file', str(version_info()), '--distpath', str(ROOT),
        '--workpath', str(BUILD), '--specpath', str(BUILD), '--log-level', 'WARN',
    ]
    for file in (page, ICON, ROOT / 'defaults.json', ROOT / 'optifine.json', ROOT / 'package.json', notices()):
        args += ['--add-data', f'{file}:{file.relative_to(ROOT).parent}']
    PyInstaller.__main__.run([*args, str(ROOT / 'app.py')])
    if options.installer:
        installer()
