"""HTTP and checked downloads, adapted from engine/core/{http,safepath}.rs."""
from concurrent.futures import ThreadPoolExecutor, as_completed, CancelledError
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import threading
from urllib.parse import urlsplit

import requests


APP_INFO = json.loads(Path(__file__).with_name('package.json').read_text('utf-8'))
APP_VERSION = APP_INFO['version']
HOSTS = {
    'piston-meta.mojang.com', 'piston-data.mojang.com', 'launchermeta.mojang.com',
    'launcher.mojang.com', 'libraries.minecraft.net', 'resources.download.minecraft.net',
    'meta.fabricmc.net', 'maven.fabricmc.net', 'api.modrinth.com', 'cdn.modrinth.com',
    'meta.quiltmc.org', 'maven.quiltmc.org', 'optifine.net',
    'authlib-injector.yushi.moe',
}
_local = threading.local()


def inside(root: Path, relative: str) -> Path:
    parts = relative.replace('\\', '/').split('/')
    if any(not p or p.endswith(('.', ' ')) or ':' in p or Path(p).is_reserved() for p in parts):
        raise ValueError('Недопустимый путь к файлу.')
    path = root.joinpath(*parts)
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError('Файл вне папки игры.')
    return path


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    try:
        os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)


def request(url: str, **kwargs) -> requests.Response:
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or parsed.netloc not in HOSTS:
        raise ValueError('Неизвестный источник загрузки.')
    if not hasattr(_local, 'session'):
        _local.session = requests.Session()
        _local.session.headers['User-Agent'] = f'SayoriLauncher/{APP_VERSION} (Windows x64)'
    response = _local.session.get(url, timeout=(6, 25), allow_redirects=False, **kwargs)
    if response.status_code != 200:
        response.close()
        raise requests.HTTPError(f'{parsed.hostname}: HTTP {response.status_code}')
    return response


def get_json(url: str, **params):
    with request(url, params=params) as response:
        return response.json()


def check_cancelled(event: threading.Event) -> None:
    if event.is_set():
        raise CancelledError()


def matches(path: Path, digest: str, algorithm='sha1', size=None) -> bool:
    if not path.is_file() or (size is not None and path.stat().st_size != size):
        return False
    with path.open('rb') as f:
        return hashlib.file_digest(f, algorithm).hexdigest() == digest


def download(path: Path, meta: dict, cancel: threading.Event) -> Path:
    """Files become visible under their final name only after the checksum passes."""
    check_cancelled(cancel)
    algorithm = next((name for name in ('sha512', 'sha256') if meta.get(name)), 'sha1')
    expected = meta.get(algorithm, '').lower()
    if not re.fullmatch('[a-f0-9]{%d}' % (hashlib.new(algorithm).digest_size * 2), expected):
        raise ValueError(f'Нет контрольной суммы для {path.name}.')
    size = meta.get('size')
    if matches(path, expected, algorithm, size):
        return path

    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(path.suffix + '.part')
    for attempt in range(3):
        check_cancelled(cancel)
        digest = hashlib.new(algorithm)
        try:
            with request(meta['url'], stream=True) as response, part.open('wb') as f:
                for block in response.iter_content(128 * 1024):
                    check_cancelled(cancel)
                    f.write(block)
                    digest.update(block)
                    if size is not None and f.tell() > size:
                        raise ValueError(f'Неверный размер: {path.name}')
            if digest.hexdigest() != expected or (size is not None and part.stat().st_size != size):
                raise ValueError(f'Проверка файла не пройдена: {path.name}')
            part.replace(path)
            return path
        except (requests.RequestException, ValueError):
            if attempt == 2:
                raise
            cancel.wait(0.5 * (attempt + 1))
        finally:
            part.unlink(missing_ok=True)


def fetch_many(files: dict[Path, dict], cancel: threading.Event, progress, workers=10) -> None:
    check_cancelled(cancel)
    progress(0, len(files))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending = [pool.submit(download, path, meta, cancel) for path, meta in files.items()]
        try:
            for done, task in enumerate(as_completed(pending), 1):
                task.result()
                progress(done, len(files))
        finally:
            for task in pending:
                task.cancel()
