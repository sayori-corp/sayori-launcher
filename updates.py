"""Stable Sayori releases from GitHub. The UI only supplies the version it displayed."""
from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit

import requests

from downloads import APP_VERSION


REPO = 'sayori-corp/sayori-launcher'
API = f'https://api.github.com/repos/{REPO}/releases/latest'
SETUP = 'Sayori-Setup.exe'
HEADERS = {'User-Agent': f'SayoriLauncher/{APP_VERSION} (Windows x64)'}


@dataclass(frozen=True)
class Release:
    version: str
    size: int
    digest: str

    @property
    def url(self):
        return f'https://github.com/{REPO}/releases/download/v{self.version}/{SETUP}'


def parse_release(data: dict) -> Release | None:
    if data.get('draft') or data.get('prerelease'):
        return None
    tag = data.get('tag_name', '')
    if not re.fullmatch(r'v[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}', tag):
        raise ValueError('Не удалось определить версию релиза GitHub.')
    version = tag[1:]
    if tuple(map(int, version.split('.'))) <= tuple(map(int, APP_VERSION.split('.'))):
        return None
    for asset in data.get('assets', []):
        if asset.get('name') != SETUP or asset.get('state') != 'uploaded':
            continue
        size = asset.get('size')
        digest = asset.get('digest') or ''
        if (type(size) is int and 0 < size <= 256 * 1024**2
                and re.fullmatch('sha256:[0-9a-f]{64}', digest)):
            release = Release(version, size, digest[7:])
            if asset.get('browser_download_url') == release.url:
                return release
    raise ValueError('В релизе GitHub пока нет установщика с контрольной суммой.')


def latest() -> Release | None:
    try:
        with requests.get(API, headers=HEADERS, timeout=(5, 12), allow_redirects=False) as response:
            if response.status_code in (403, 429):
                raise ValueError('GitHub ограничил запросы. Проверьте обновления позже.')
            if response.status_code != 200:
                raise ValueError('Не удалось проверить обновления на GitHub.')
            data = response.json()
    except requests.RequestException:
        raise ValueError('Нет связи с GitHub. Проверьте подключение к интернету.') from None
    return parse_release(data)


def download(folder: Path, release: Release) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    with requests.get(release.url, headers=HEADERS, stream=True, timeout=(6, 30),
                      allow_redirects=False) as redirect:
        location = redirect.headers.get('Location', '')
        url = urlsplit(location)
        if (redirect.status_code not in (302, 307) or url.scheme != 'https'
                or url.netloc != 'release-assets.githubusercontent.com'):
            raise ValueError('GitHub не подтвердил адрес загрузки обновления.')
    digest = hashlib.sha256()
    with requests.get(location, headers=HEADERS, stream=True, timeout=(6, 30),
                      allow_redirects=False) as response:
        if response.status_code != 200:
            raise ValueError('Не удалось скачать обновление с GitHub.')
        file = tempfile.NamedTemporaryFile(dir=folder, prefix='Sayori-', suffix='.part', delete=False)
        path = Path(file.name)
        try:
            with file:
                for block in response.iter_content(128 * 1024):
                    if file.tell() + len(block) > release.size:
                        raise ValueError('Неверный размер обновления.')
                    file.write(block)
                    digest.update(block)
                if file.tell() != release.size or digest.hexdigest() != release.digest:
                    raise ValueError('Проверка SHA-256 не пройдена. Установка отменена.')
            return path.rename(path.with_suffix('.exe'))
        finally:
            path.unlink(missing_ok=True)


def cleanup(folder: Path):
    for path in folder.glob('Sayori-*'):
        if re.fullmatch(r'Sayori-[a-z0-9_]{8}\.(exe|part)', path.name):
            try:
                path.unlink()
            except OSError:
                pass  # The installer can still be running during the first restart.
