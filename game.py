"""Windows x64 port of engine/game/mcmeta.rs, pipeline/plan.rs and install.rs.

The shared files and the writable game directory of a profile are separate.
The vanilla client is shared. Each launch adds only the selected loader's classpath.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import threading
import time
import uuid
from zipfile import ZipFile

import requests

from downloads import APP_VERSION, check_cancelled, download, fetch_many, get_json, inside, request, write_json
import optifine


MANIFEST = 'https://piston-meta.mojang.com/mc/game/version_manifest_v2.json'
RUNTIMES = 'https://piston-meta.mojang.com/v1/products/java-runtime/2ec0cc96c44e5a76b9c8b7c39df7210883d12871/all.json'
META = {'fabric': 'https://meta.fabricmc.net/v2/versions', 'quilt': 'https://meta.quiltmc.org/v3/versions'}
LOADERS = ('vanilla', *META, 'optifine')
ASSETS = 'https://resources.download.minecraft.net'
ELY_JAR = Path('libraries/ely/authlib-injector-1.2.8.jar')
ELY_LIBRARY = {
    'url': 'https://authlib-injector.yushi.moe/artifact/56/authlib-injector-1.2.8.jar',
    'sha256': '9c7f4343e6c82034958ffb48c14a2cb0c85928be7283103ce17da00c6d5a7b10',
}
FALLBACK = ['26.4.1', '26.3', '26.2', '26.1.2', '1.21.11', '1.21.8', '1.21.4', '1.21.1',
            '1.20.6', '1.20.4', '1.20.1', '1.19.4', '1.18.2', '1.17.1', '1.16.5']


def supported(version: str) -> bool:
    return bool(re.fullmatch(r'\d{1,3}\.\d{1,3}(?:\.\d{1,3})?', version)
                and tuple(map(int, version.split('.'))) >= (1, 16, 5))


def releases(root: Path, refresh=False) -> dict:
    path = root / 'versions' / 'releases.json'
    if not refresh and path.exists():
        return json.loads(path.read_text('utf-8'))
    versions = {row['id']: row for row in get_json(MANIFEST)['versions']
                if row['type'] == 'release' and supported(row['id'])}
    if not versions:
        raise ValueError('Mojang не вернул список версий.')
    write_json(path, versions)
    return versions


def rules_allow(entry: dict) -> bool:
    if 'rules' not in entry:
        return True
    result = False
    for rule in entry['rules']:
        system = rule.get('os', {})
        if system.get('name', 'windows') != 'windows':
            continue
        if system.get('arch', 'x86_64') not in ('x86_64', 'amd64'):
            continue
        if not re.match(system.get('version', '.*'), '10.0'):
            continue
        if rule.get('features'):
            continue
        result = rule['action'] == 'allow'
    return result


def loader_games(root: Path, loader: str) -> list[str] | None:
    """Keep availability separate from Mojang releases so a metadata outage is non-blocking."""
    cache = root / 'versions' / f'{loader}-games.json'
    try:
        if not cache.exists() or time.time() - cache.stat().st_mtime > 6 * 3600:
            rows = get_json(f'{META[loader]}/game')
            games = [v['version'] for v in rows if v.get('stable', True) and supported(v['version'])]
            if games:
                write_json(cache, games)
                return games
    except (requests.RequestException, OSError, ValueError):
        pass
    return json.loads(cache.read_text('utf-8')) if cache.exists() else None


def loader_profile(root: Path, version: str, loader: str) -> dict:
    cache = root / 'versions' / version / f'{loader}.json'
    if cache.exists():
        return json.loads(cache.read_text('utf-8'))
    endpoint = f'{META[loader]}/loader/{version}'
    choices = [item['loader'] for item in get_json(endpoint)]
    # Quilt v3 lists builds in arbitrary order, without Fabric's "stable" field.
    if loader == 'quilt':
        builds = [v['version'] for v in choices if re.fullmatch(r'\d+\.\d+\.\d+', v['version'])]
        stable = max(builds, key=lambda v: tuple(map(int, v.split('.'))), default=None)
    else:
        stable = next((v['version'] for v in choices if v.get('stable')), None)
    if not stable:
        raise ValueError(f'Нет стабильного {loader.title()} для {version}. Выберите другую версию.')
    data = get_json(f'{endpoint}/{stable}/profile/json')
    if data['inheritsFrom'] != version:
        raise ValueError(f'{loader.title()} вернул профиль другой версии.')
    for lib in data['libraries']:
        group, artifact, build, *suffix = lib['name'].split(':')
        filename = '-'.join([artifact, build, *suffix]) + '.jar'
        rel = f'{group.replace(".", "/")}/{artifact}/{build}/{filename}'
        lib['path'] = rel
        lib['url'] = lib['url'].rstrip('/') + '/' + rel
        if not lib.get('sha1'):
            with request(lib['url'] + '.sha1') as response:
                lib['sha1'] = response.text.split()[0].lower()
    write_json(cache, data)
    return data


def library_plan(root: Path, base: dict, loader: dict):
    libraries = root / 'libraries'
    # Keep classifiers: lwjgl and lwjgl:natives-windows are different artifacts.
    # A loader may replace a vanilla artifact without changing classpath order.
    classpath = {}
    natives = {}
    for entry in base['libraries']:
        if not rules_allow(entry):
            continue
        downloads = entry['downloads']
        if 'artifact' in downloads:
            group, artifact, _, *classifier = entry['name'].split(':')
            classpath[group, artifact, *classifier] = downloads['artifact']
        native = entry.get('natives', {}).get('windows')
        if native:
            file = downloads['classifiers'][native.replace('${arch}', '64')]
            natives[inside(libraries, file['path'])] = file
    for entry in loader.get('libraries', []):
        group, artifact, _, *classifier = entry['name'].split(':')
        classpath[group, artifact, *classifier] = entry
    jars = {inside(libraries, info['path']): info for info in classpath.values()}
    client = root / 'versions' / base['id'] / (base['id'] + '.jar')
    jars[client] = base['downloads']['client']
    return jars, natives


def asset_plan(root: Path, base: dict, cancel: threading.Event) -> dict:
    assets = root / 'assets'
    meta = base['assetIndex']
    index = download(inside(assets / 'indexes', meta['id'] + '.json'), meta, cancel)
    files = {}
    for info in json.loads(index.read_text('utf-8'))['objects'].values():
        digest = info['hash']
        if not re.fullmatch('[a-f0-9]{40}', digest):
            raise ValueError('Повреждён индекс ресурсов.')
        rel = digest[:2] + '/' + digest
        files[assets / 'objects' / rel] = {'sha1': digest, 'size': info['size'], 'url': f'{ASSETS}/{rel}'}
    return files


def system_java(major: int) -> Path | None:
    java = shutil.which('java.exe', path=os.environ.get('PATH', ''))
    if java:
        executable = Path(java).resolve()
        release = executable.parent.parent / 'release'
        if release.is_file():
            contents = release.read_text('utf-8', errors='replace')
            if re.search(fr'JAVA_VERSION="(?:1\.)?{major}(?:[."]|_)', contents) and '64' in contents:
                return executable
    return None


def ensure_java(root: Path, version: dict, cancel: threading.Event, progress, workers=10) -> Path:
    java = system_java(version['majorVersion'])
    if java:
        return java
    component = version['component']
    runtime = inside(root / 'runtime', component)
    manifest = runtime / 'manifest.json'
    if not manifest.exists():
        releases = get_json(RUNTIMES)['windows-x64'].get(component)
        if not releases:
            raise ValueError(f'Не найдена Java {version["majorVersion"]} для Windows x64.')
        download(manifest, releases[0]['manifest'], cancel)
    files = {}
    for rel, item in json.loads(manifest.read_text('utf-8'))['files'].items():
        if item['type'] == 'file':
            files[inside(runtime, rel)] = item['downloads']['raw']
    fetch_many(files, cancel, progress, workers)
    return runtime / 'bin' / 'java.exe'


def arguments(rows: list, values: dict) -> list[str]:
    result = []
    for row in rows:
        if isinstance(row, dict):
            if not rules_allow(row):
                continue
            row = row['value']
        for arg in row if isinstance(row, list) else [row]:
            if not arg.startswith(('-Xmx', '-Xms')):
                result.append(re.sub(r'\$\{([^}]+)}', lambda m: str(values[m[1]]), arg))
    return result


def apply_options(folder: Path, settings: dict):
    """Only override explicitly managed options; keep all other game and mod settings."""
    changes = {}
    if settings.get('mode', 'auto') != 'auto':
        changes['fullscreen'] = str(settings['mode'] == 'fullscreen').lower()
    if settings.get('vsync', 'auto') != 'auto':
        changes['enableVsync'] = str(settings['vsync'] == 'on').lower()
    for key in ('maxFps', 'renderDistance'):
        if settings.get(key):
            changes[key] = str(settings[key])
    if not changes:
        return
    path = folder / 'options.txt'
    previous = path.read_text('utf-8') if path.exists() else ''
    lines = []
    for line in previous.splitlines():
        key = line.partition(':')[0]
        if key in changes:
            line = f'{key}:{changes.pop(key)}'
        lines.append(line)
    lines.extend(f'{key}:{value}' for key, value in changes.items())
    updated = '\n'.join(lines) + '\n'
    if previous != updated:
        with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=folder, delete=False) as f:
            f.write(updated)
        try:
            os.replace(f.name, path)
        finally:
            Path(f.name).unlink(missing_ok=True)


def launch_args(root: Path, folder: Path, base: dict, loader: dict, jars: list[Path],
                nick: str, ram: int, resolution: str, mode='auto', session=None) -> list[str]:
    digest = hashlib.md5(f'OfflinePlayer:{nick}'.encode()).digest()
    values = {
        'launcher_name': 'Sayori', 'launcher_version': APP_VERSION,
        'classpath': ';'.join(map(str, jars)), 'classpath_separator': ';',
        'natives_directory': root / 'versions' / base['id'] / 'natives',
        'library_directory': root / 'libraries', 'game_directory': folder,
        'assets_root': root / 'assets', 'assets_index_name': base['assetIndex']['id'],
        'version_name': base['id'], 'version_type': base['type'], 'auth_player_name': nick,
        'auth_uuid': uuid.UUID(bytes=digest, version=3), 'auth_access_token': '0',
        'clientid': 'sayori', 'auth_xuid': '0', 'user_type': 'legacy', 'user_properties': '{}',
    }
    if session:
        microsoft = session['provider'] == 'microsoft'
        values.update(auth_player_name=session['name'], auth_uuid=uuid.UUID(session['uuid']),
                      auth_access_token=session['token'], user_type='msa' if microsoft else 'mojang',
                      clientid=session['client'] if microsoft else 'sayori', auth_xuid=session.get('xuid', '0'))
    args = [f'-Xmx{ram * 1024}M', '-Dlog4j2.formatMsgNoLookups=true']
    if session and session['provider'] == 'ely':
        args.append(f'-javaagent:{root / ELY_JAR}=ely.by')
    for part in (base, loader):
        args.extend(arguments(part.get('arguments', {}).get('jvm', []), values))
    args.append(loader.get('mainClass', base['mainClass']))
    for part in (base, loader):
        args.extend(arguments(part.get('arguments', {}).get('game', []), values))
    if mode == 'fullscreen':
        args.append('--fullscreen')
    elif resolution != 'auto':
        width, height = resolution.split('x')
        args.extend(['--width', width, '--height', height])
    return args


def prepare(root: Path, folder: Path, profile: dict, settings: dict, cancel: threading.Event, progress, session=None):
    """Plan → prepare → command. Reuses all checked files on subsequent offline launches."""
    version = profile['version']
    kind = profile['loader']
    if not supported(version) or kind not in LOADERS:
        raise ValueError('Неподдерживаемая версия или загрузчик.')
    if kind == 'optifine' and version not in optifine.BUILDS:
        raise ValueError(f'Нет OptiFine для Minecraft {version}.')
    workers = settings.get('downloads', 10)
    progress('Проверка версии', 0)
    catalog = releases(root)
    if version not in catalog:
        catalog = releases(root, refresh=True)
    if version not in catalog:
        raise ValueError(f'Версия {version} не найдена у Mojang.')
    version_dir = root / 'versions' / version
    manifest = download(version_dir / (version + '.json'), catalog[version], cancel)
    base = json.loads(manifest.read_text('utf-8'))
    if base['id'] != version:
        raise ValueError('Неверное описание версии.')
    loader = {}
    if kind in META:
        progress(f'Подготовка {kind.title()}', 2)
        loader = loader_profile(root, version, kind)

    def stage(label: str, start: int, end: int):
        def update(done, total):
            progress(label, start + (end - start) * done / max(1, total), f'{done}/{total}')
        return update

    check_cancelled(cancel)
    java_label = f'Java {base["javaVersion"]["majorVersion"]}'
    progress(java_label, 4)
    java = ensure_java(root, base['javaVersion'], cancel, stage(java_label, 4, 25), workers)
    jars, natives = library_plan(root, base, loader)
    if session and session['provider'] == 'ely':
        progress('Подготовка Ely.by', 25)
        download(root / ELY_JAR, ELY_LIBRARY, cancel)
    fetch_many(jars | natives, cancel, stage('Клиент и библиотеки', 25, 55), workers)
    classpath = list(jars)
    if kind == 'optifine':
        progress('Установка OptiFine', 55)
        extra = optifine.prepare(version_dir, base, java, cancel)
        classpath = extra + classpath
        loader = {'mainClass': 'net.minecraft.launchwrapper.Launch',
                  'arguments': {'game': ['--tweakClass', 'optifine.OptiFineTweaker']}}
    native_dir = version_dir / 'natives'
    native_dir.mkdir(exist_ok=True)
    for archive in natives:
        with ZipFile(archive) as zip_file:
            for item in zip_file.namelist():
                if item.lower().endswith('.dll'):
                    inside(native_dir, Path(item).name).write_bytes(zip_file.read(item))
    progress('Индекс ресурсов', 55)
    files = asset_plan(root, base, cancel)
    fetch_many(files, cancel, stage('Ресурсы игры', 55, 99), workers)
    check_cancelled(cancel)
    folder.mkdir(parents=True, exist_ok=True)
    options = profile.get('game') or settings
    apply_options(folder, options)
    return [str(java), *launch_args(root, folder, base, loader, classpath,
                                    settings['nick'], profile['ram'], options['resolution'],
                                    options.get('mode', 'auto'), session)]
