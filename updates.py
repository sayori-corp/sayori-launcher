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
RELEASES = f'https://github.com/{REPO}/releases'
MAX_SIZE = 256 * 1024**2
TIMEOUT = (10, 15)
SETUP = 'Sayori-Setup.exe'
HEADERS = {'User-Agent': f'SayoriLauncher/{APP_VERSION} (Windows x64)'}


@dataclass(frozen=True)
class Release:
    version: str
    size: int | None
    digest: str

    @property
    def url(self):
        return f'{RELEASES}/download/v{self.version}/{SETUP}'


def newer_version(tag: str) -> str | None:
    if not isinstance(tag, str) or not re.fullmatch(r'v[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}', tag):
        raise ValueError('Не удалось определить версию релиза GitHub.')
    version = tag[1:]
    if tuple(map(int, version.split('.'))) <= tuple(map(int, APP_VERSION.split('.'))):
        return None
    return version


def parse_release(data: dict) -> Release | None:
    if data.get('draft') or data.get('prerelease'):
        return None
    version = newer_version(data.get('tag_name', ''))
    if not version:
        return None
    for asset in data.get('assets', []):
        if asset.get('name') != SETUP or asset.get('state') != 'uploaded':
            continue
        size = asset.get('size')
        digest = asset.get('digest') or ''
        if (type(size) is int and 0 < size <= MAX_SIZE
                and re.fullmatch('sha256:[0-9a-f]{64}', digest)):
            release = Release(version, size, digest[7:])
            if asset.get('browser_download_url') == release.url:
                return release
    raise ValueError('В релизе GitHub пока нет установщика с контрольной суммой.')


def _status(response, allowed):
    if response.status_code in (403, 429):
        raise ValueError('GitHub ограничил запросы. Проверьте обновления позже.')
    if response.status_code not in allowed:
        raise ValueError(f'GitHub вернул HTTP {response.status_code}. Повторите проверку позже.')


def _asset_url(source: str) -> str:
    with requests.get(source, headers=HEADERS, stream=True, timeout=TIMEOUT,
                      allow_redirects=False) as redirect:
        _status(redirect, (302, 307))
        location = redirect.headers.get('Location', '')
        url = urlsplit(location)
        if url.scheme != 'https' or url.netloc != 'release-assets.githubusercontent.com':
            raise ValueError('GitHub не подтвердил адрес загрузки обновления.')
        return location


def _latest_web() -> Release | None:
    # GitHub's stable-release redirect works independently of the REST API quota.
    with requests.get(RELEASES + '/latest', headers=HEADERS, timeout=TIMEOUT, allow_redirects=False) as r:
        _status(r, (302, 307))
        target = r.headers.get('Location', '')
        prefix = RELEASES + '/tag/'
        if not target.startswith(prefix):
            raise ValueError('GitHub не подтвердил адрес релиза Sayori.')
        version = newer_version(target[len(prefix):])
    if not version:
        return None
    url = _asset_url(f'{RELEASES}/download/v{version}/SHA256SUMS.txt')
    with requests.get(url, headers=HEADERS, timeout=TIMEOUT, stream=True, allow_redirects=False) as r:
        _status(r, (200,))
        body = bytearray()
        for block in r.iter_content(1024):
            body.extend(block)
            if len(body) > 4096:
                raise ValueError('Слишком большой файл контрольных сумм GitHub.')
    matches = re.findall(rb'(?m)^([a-f0-9]{64})  Sayori-Setup\.exe\r?$', body)
    if len(matches) != 1:
        raise ValueError('Не удалось проверить контрольную сумму установщика на GitHub.')
    return Release(version, None, matches[0].decode('ascii'))


def latest() -> Release | None:
    try:
        try:
            with requests.get(API, headers=HEADERS, timeout=TIMEOUT, allow_redirects=False) as response:
                _status(response, (200,))
                data = response.json()
                if not isinstance(data, dict) or not data.get('tag_name'):
                    raise ValueError('Неожиданный ответ GitHub.')
        except (requests.RequestException, ValueError):
            return _latest_web()
        # Never bypass a malformed installer or checksum in a valid API release.
        return parse_release(data)
    except requests.exceptions.SSLError:
        raise ValueError('Не удалось проверить сертификат GitHub. Проверьте дату и время Windows.') from None
    except requests.Timeout:
        raise ValueError('GitHub не ответил вовремя. Повторите проверку позже.') from None
    except requests.exceptions.ProxyError:
        raise ValueError('Не удалось подключиться к GitHub через прокси.') from None
    except requests.RequestException:
        raise ValueError('GitHub недоступен. Проверьте подключение и повторите попытку.') from None


def download(folder: Path, release: Release) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    location = _asset_url(release.url)
    digest = hashlib.sha256()
    with requests.get(location, headers=HEADERS, stream=True, timeout=(10, 30),
                      allow_redirects=False) as response:
        if response.status_code != 200:
            raise ValueError('Не удалось скачать обновление с GitHub.')
        size = release.size
        if size is None:
            length = response.headers.get('Content-Length', '')
            if not re.fullmatch('[0-9]{1,10}', length) or not 0 < int(length) <= MAX_SIZE:
                raise ValueError('Не удалось подтвердить размер установщика.')
            size = int(length)
        file = tempfile.NamedTemporaryFile(dir=folder, prefix='Sayori-', suffix='.part', delete=False)
        path = Path(file.name)
        try:
            with file:
                for block in response.iter_content(128 * 1024):
                    if file.tell() + len(block) > size:
                        raise ValueError('Неверный размер обновления.')
                    file.write(block)
                    digest.update(block)
                if file.tell() != size or digest.hexdigest() != release.digest:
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
