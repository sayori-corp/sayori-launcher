"""Install standalone OptiFine from its official mirror, without modifying the Mojang client."""
import hashlib
import html
import json
from pathlib import Path
import re
import subprocess
import tempfile
import threading
from zipfile import ZipFile

from downloads import check_cancelled, download, matches, request, write_json


BUILDS = json.loads(Path(__file__).with_name('optifine.json').read_text('utf-8'))
SITE = 'https://optifine.net/'


def installer_url(name: str) -> str:
    with request(SITE + 'adloadx', params={'f': name}) as response:
        link = re.search(r'downloadx\?f=' + re.escape(name) + r'&x=[a-fA-F0-9]+', html.unescape(response.text))
    if not link:
        raise ValueError(f'На optifine.net не найдена ссылка на {name}.')
    return SITE + link.group()


def prepare(version_dir: Path, base: dict, java: Path, cancel: threading.Event) -> list[Path]:
    version = base['id']
    entry = BUILDS[version]
    build = entry['build']
    prefix = 'preview_' if '_pre' in build else ''
    folder = version_dir / 'optifine' / build
    installer = folder / f'{prefix}OptiFine_{version}_HD_U_{build}.jar'
    client = version_dir / f'{version}.jar'
    patched = folder / f'OptiFine-{version}_HD_U_{build}.jar'
    wrapper = folder / 'launchwrapper-of.jar'
    manifest = folder / 'install.json'
    inputs = {'client': base['downloads']['client']['sha1'], 'installer': entry['sha1']}
    check_cancelled(cancel)
    if manifest.exists():
        cache = json.loads(manifest.read_text('utf-8'))
        if (cache.get('inputs') == inputs and matches(patched, cache.get('patched'))
                and matches(wrapper, cache.get('wrapper'))):
            return [patched, wrapper]

    if not matches(installer, entry['sha1']):
        download(installer, {'url': installer_url(installer.name), 'sha1': entry['sha1']}, cancel)
    check_cancelled(cancel)
    # OptiFine ships its own LaunchWrapper and a command-line patcher inside the installer.
    with ZipFile(installer) as archive:
        number = archive.read('launchwrapper-of.txt').decode('ascii').strip()
        launcher = archive.read(f'launchwrapper-of-{number}.jar')
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        output = Path(temp) / patched.name
        result = subprocess.run([java, '-cp', installer, 'optifine.Patcher', client, installer, output],
                                cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW, timeout=120)
        check_cancelled(cancel)
        if result.returncode or not output.is_file():
            raise ValueError(f'Не удалось установить OptiFine {build} для Minecraft {version}.')
        with ZipFile(output) as archive:
            if 'optifine/OptiFineTweaker.class' not in archive.namelist() or archive.testzip():
                raise ValueError('Установщик OptiFine создал неполный файл.')
        output.replace(patched)
        wrapper.write_bytes(launcher)
    write_json(manifest, {'inputs': inputs, 'patched': hashlib.sha1(patched.read_bytes()).hexdigest(),
                          'wrapper': hashlib.sha1(launcher).hexdigest()})
    return [patched, wrapper]
