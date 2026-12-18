"""Sayori: profiles, game process lifecycle and the desktop WebView2 bridge."""
import base64
from concurrent.futures import CancelledError
from contextlib import suppress
import ctypes
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import uuid

from PIL import Image
import psutil
import requests
import webview

from downloads import check_cancelled, inside, write_json
import accounts
import game
import mods
import optifine
import presence
import skins
import updates


RESOURCES = Path(__file__).resolve().parent
DATA = Path(os.environ['APPDATA']) / 'Sayori'
THEMES = ('sakura', 'taiga', 'dusk')
RESOLUTIONS = ('auto', '854x480', '1280x720', '1366x768', '1600x900', '1920x1080', '2560x1440', '3840x2160')
PAGES = ('Главная', 'Сборки', 'Моды', 'Галерея', 'Журнал')
DEFAULTS = json.loads((RESOURCES / 'defaults.json').read_text('utf-8'))
RAM_MB = psutil.virtual_memory().total // (1024 ** 2)
TOTAL_GB = round(RAM_MB / 1024)
MAX_RAM = max(1, min(32, int(TOTAL_GB - max(2, TOTAL_GB / 4))))


def nickname(value: str) -> str:
    nick = value.strip()
    if not re.fullmatch(r'[A-Za-z0-9_]{3,16}', nick):
        raise ValueError('Ник: 3–16 латинских букв, цифр или знаков _.')
    return nick


def video_settings(values: dict) -> dict:
    if (values['resolution'] not in RESOLUTIONS or values['mode'] not in ('auto', 'windowed', 'fullscreen')
            or values['vsync'] not in ('auto', 'on', 'off')
            or values['maxFps'] not in (0, 30, 60, 90, 120, 144, 165, 240, 260)
            or values['renderDistance'] not in (0, 4, 6, 8, 10, 12, 16, 20, 24, 32)):
        raise ValueError('Проверьте параметры экрана и графики.')
    return {key: values[key] for key in ('mode', 'resolution', 'maxFps', 'renderDistance', 'vsync')}


def describe(error: Exception) -> str:
    if isinstance(error, requests.RequestException):
        return 'Не удалось скачать файлы. Проверьте подключение и повторите попытку.'
    if isinstance(error, PermissionError):
        return 'Файл занят или нет прав на запись. Закройте игру и попробуйте ещё раз.'
    return str(error) or 'Не удалось выполнить операцию.'


class Launcher:
    def __init__(self, data: Path):
        self._data = data
        self._root = data / 'minecraft'
        self._path = data / 'profiles.json'
        self._lock = threading.RLock()
        self._cancel = threading.Event()
        self._login_cancel = None
        self._accounts = accounts.Accounts(data / 'accounts.json')
        self._status = {'phase': 'idle'}
        self._opened = int(time.time())
        self._process = None
        self._installing = False
        self._update_setup = None
        self._loader_games = {}
        self._window = None
        self._maximized = False
        self._error = ''
        try:
            path = self._path if self._path.is_file() else RESOURCES / 'defaults.json'
            self._state = json.loads(path.read_text('utf-8'))
            settings = DEFAULTS['settings'] | self._state['settings']
            settings['defaultRam'] = max(1, min(MAX_RAM, settings['defaultRam']))
            self._state['settings'] = settings
            for profile in self._state['profiles']:
                profile['ram'] = max(1, min(MAX_RAM, profile['ram']))
                if not re.fullmatch('[a-z0-9]{1,32}', profile['id']):
                    raise ValueError('Недопустимый идентификатор сборки.')
            if self._state['profiles'] or self._state['selected']:
                self._profile()
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise RuntimeError(f'Не удалось прочитать {self._path}: {error}') from error

    def _profile(self, pid=None):
        requested = pid if pid is not None else self._state['selected']
        for profile in self._state['profiles']:
            if profile['id'] == requested:
                return profile
        raise ValueError('Сборка не найдена.')

    def _folder(self, pid):
        return inside(self._root / 'profiles', self._profile(pid)['id'])

    def _require_idle(self):
        if self._login_cancel is not None:
            raise ValueError('Сначала завершите вход в профиль.')
        if self._status['phase'] in ('preparing', 'running') or self._installing:
            raise ValueError('Дождитесь завершения установки или закройте игру.')

    def _save(self, **changes):
        state = self._state | changes
        write_json(self._path, state)
        self._state = state
        return self.state()

    def state(self):
        with self._lock:
            return self._state | self._accounts.public() | {'totalRamMb': RAM_MB, 'path': str(self._root)}

    def _sign_in(self, authenticate):
        with self._lock:
            self._require_idle()
            self._login_cancel = cancel = threading.Event()
        try:
            account = authenticate(cancel)
            with self._lock:
                check_cancelled(cancel)
                self._accounts.add(account)
                return self.state()
        except Exception as error:
            if cancel.is_set():
                return self.state()
            if isinstance(error, accounts.AuthError):
                raise ValueError(str(error)) from None
            raise ValueError('Не удалось завершить вход. Проверьте подключение и повторите попытку.') from None
        finally:
            with self._lock:
                self._login_cancel = None
            if self._window and not cancel.is_set():
                # The window may have been closed while the browser was active.
                with suppress(Exception):
                    self._window.show()

    def login_microsoft(self, client):
        return self._sign_in(lambda cancel: accounts.microsoft_login(client, cancel))

    def login_ely(self, client):
        return self._sign_in(lambda cancel: accounts.ely_login(client, cancel))

    def cancel_login(self):
        with self._lock:
            if self._login_cancel is not None:
                self._login_cancel.set()

    def account_head(self, key):
        row = self._accounts.records.get(key)
        if row and row['provider'] == 'ely':
            return skins.ely_head(row['name'])

    def select_account(self, key, nick):
        with self._lock:
            self._require_idle()
            if key == 'local' and nick is not None:
                self._save(settings=self._state['settings'] | {'nick': nickname(nick)})
            self._accounts.select(key)
            return self.state()

    def forget_account(self, key):
        with self._lock:
            self._require_idle()
            self._accounts.remove(key)
            return self.state()

    def account_link(self, page):
        links = {
            'register': 'https://portal.azure.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade',
            'review': 'https://aka.ms/mce-reviewappid',
            'ely': 'https://account.ely.by/dev/applications/new',
        }
        os.startfile(links[page])

    def settings(self, settings):
        settings = self._state['settings'] | settings
        nick = nickname(settings['nick'])
        if settings['startPage'] not in PAGES or settings['downloads'] not in (4, 8, 10, 16):
            raise ValueError('Проверьте настройки лаунчера.')
        if settings['defaultTheme'] not in THEMES or not 1 <= int(settings['defaultRam']) <= MAX_RAM:
            raise ValueError('Проверьте параметры новых сборок.')
        self._validate_loader(settings['defaultVersion'], settings['defaultLoader'])
        clean = video_settings(settings) | {
            'nick': nick, 'minimize': bool(settings['minimize']), 'openLog': bool(settings['openLog']),
            'reduceMotion': bool(settings['reduceMotion']), 'startPage': settings['startPage'],
            'discordPresence': bool(settings['discordPresence']),
            'downloads': int(settings['downloads']), 'defaultRam': int(settings['defaultRam']),
            'defaultTheme': settings['defaultTheme'], 'defaultVersion': settings['defaultVersion'],
            'defaultLoader': settings['defaultLoader'],
        }
        with self._lock:
            return self._save(settings=clean)

    def loader_versions(self):
        self._loader_games = {loader: game.loader_games(self._root, loader) for loader in game.META}
        return self._loader_games

    def _validate_loader(self, version, loader):
        if not game.supported(version) or loader not in game.LOADERS:
            raise ValueError('Неверная версия или загрузчик.')
        if loader == 'optifine' and version not in optifine.BUILDS:
            raise ValueError(f'Нет OptiFine для Minecraft {version}.')
        if loader in game.META and loader not in self._loader_games:
            self._loader_games[loader] = game.loader_games(self._root, loader)
        games = self._loader_games.get(loader)
        if games and version not in games:
            raise ValueError(f'Нет {loader.title()} для Minecraft {version}.')

    def versions(self):
        try:
            return {'versions': list(game.releases(self._root, refresh=True)), 'cached': False}
        except (requests.RequestException, OSError, ValueError):
            path = self._root / 'versions' / 'releases.json'
            cached = list(json.loads(path.read_text('utf-8'))) if path.exists() else game.FALLBACK
            return {'versions': cached, 'cached': True}

    def select(self, pid):
        with self._lock:
            self._require_idle()
            return self._save(selected=self._profile(pid)['id'])

    def save_profile(self, item):
        with self._lock:
            self._require_idle()
            profiles = self._state['profiles']
            pid = item.get('id')
            old = self._profile(pid) if pid else None
            name = item['name'].strip()
            if not name or len(name) > 32 or not name.isprintable():
                raise ValueError('Введите название длиной до 32 символов.')
            if any(p['name'].casefold() == name.casefold() and p['id'] != pid for p in profiles):
                raise ValueError('Сборка с таким названием уже есть.')
            version, loader = item['version'], item['loader']
            if not old:
                self._validate_loader(version, loader)
            if old and (old['version'] != version or old['loader'] != loader):
                raise ValueError('Для другой версии создайте новую сборку.')
            if item['theme'] not in THEMES or not 1 <= int(item['ram']) <= MAX_RAM:
                raise ValueError('Проверьте оформление и память.')
            options = item.get('game')
            edited = {'id': pid or uuid.uuid4().hex, 'name': name, 'version': version,
                      'loader': loader, 'ram': int(item['ram']), 'theme': item['theme'],
                      'game': video_settings(options) if options is not None else None}
            new = [edited if p['id'] == pid else p for p in profiles] if old else [edited, *profiles]
            return self._save(profiles=new, selected=edited['id'])

    def remove(self, pid):
        with self._lock:
            self._require_idle()
            self._profile(pid)
            remaining = [p for p in self._state['profiles'] if p['id'] != pid]
            if not remaining:
                raise ValueError('Нужна хотя бы одна сборка.')
            selected = self._state['selected']
            # Removing an entry must never erase the player's saves.
            return self._save(profiles=remaining, selected=remaining[0]['id'] if pid == selected else selected)

    def open_folder(self, kind, pid):
        folder = self._root if kind == 'root' else self._folder(pid)
        path = {'root': self._root, 'profile': folder, 'mods': folder / 'mods',
                'screenshots': folder / 'screenshots', 'logs': folder / 'logs',
                'shaderpacks': folder / 'shaderpacks'}[kind]
        path.mkdir(parents=True, exist_ok=True)
        os.startfile(path)

    def mod_list(self, pid):
        return mods.installed(self._folder(pid))

    def mod_toggle(self, pid, filename):
        with self._lock:
            self._require_idle()
            mods.toggle(self._folder(pid), filename)
            return self.mod_list(pid)

    def mod_search(self, pid, query, category='', sort='relevance', offset=0):
        profile = self._profile(pid)
        loader = profile['loader'] if profile['loader'] in game.META else 'fabric'
        try:
            return mods.search(profile['version'], query, loader, category, sort, offset)
        except requests.RequestException as error:
            raise ValueError('Modrinth недоступен. Проверьте подключение.') from error

    def mod_page(self, project):
        os.startfile('https://modrinth.com/mod/' + mods.mod_id(project))

    def mod_install(self, pid, project):
        with self._lock:
            self._require_idle()
            profile = self._profile(pid)
            if profile['loader'] not in game.META:
                raise ValueError('Для модов нужна сборка Fabric или Quilt.')
            self._installing = True
        try:
            return mods.install(self._folder(pid), profile['version'], project, profile['loader'])
        except requests.RequestException as error:
            raise ValueError(describe(error)) from error
        finally:
            self._installing = False

    def screenshots(self):
        images = []
        for p in self._state['profiles']:
            for image in (self._folder(p['id']) / 'screenshots').glob('*.png'):
                if image.is_file():
                    images.append({'name': image.name, 'profile': p['name'], 'pid': p['id'],
                                   'time': image.stat().st_mtime})
        return sorted(images, key=lambda row: -row['time'])

    def picture(self, pid, name, full):
        if Path(name).name != name or not name.lower().endswith('.png'):
            raise ValueError('Некорректный снимок.')
        path = inside(self._folder(pid) / 'screenshots', name)
        with Image.open(path, formats=('PNG',)) as image:
            image.thumbnail((1920, 1080) if full else (480, 270))
            buf = io.BytesIO()
            image.convert('RGB').save(buf, 'JPEG', quality=90)
        return 'data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode('ascii')

    def log(self, pid):
        path = self._folder(pid) / 'logs' / 'sayori.log'
        if not path.is_file():
            return ''
        with path.open('rb') as f:
            f.seek(max(0, path.stat().st_size - 100_000))
            return f.read().decode('utf-8', errors='replace')

    def _activity(self):
        with self._lock:
            if not self._state['settings']['discordPresence']:
                return None
            phase = self._status['phase']
            version = self._profile()['version'] if phase == 'running' else ''
            return presence.activity(phase, version, self._status.get('started', self._opened))

    def status(self):
        return self._status

    def launch(self):
        with self._lock:
            self._require_idle()
            profile = self._profile()
            self._cancel.clear()
            self._status = {'phase': 'preparing', 'pct': 0, 'label': 'Подготовка'}
            threading.Thread(target=self._run, args=(profile, self._state['settings']), daemon=True).start()
            return self._status

    def _run(self, profile, settings):
        def progress(label, pct, msg=''):
            self._status = {'phase': 'preparing', 'label': label, 'pct': pct, 'msg': msg}

        log_path = None
        final = {'phase': 'idle'}
        minimized = False
        session = None
        try:
            folder = self._folder(profile['id'])
            (folder / 'logs').mkdir(parents=True, exist_ok=True)
            log_path = folder / 'logs' / 'sayori.log'
            log_path.write_text(f'Sayori {game.APP_VERSION} | {profile["name"]} | {profile["version"]} '
                                f'{profile["loader"]}\n', 'utf-8')
            if self._accounts.active != 'local':
                progress('Проверка игрового профиля', 0)
                session = self._accounts.session(self._cancel)
                check_cancelled(self._cancel)
            cmd = game.prepare(self._root, folder, profile, settings, self._cancel, progress, session)
            progress('Запуск игры', 100)
            with self._lock, log_path.open('ab') as out:
                check_cancelled(self._cancel)
                self._process = subprocess.Popen(cmd, cwd=folder, stdin=subprocess.DEVNULL,
                                                 stdout=subprocess.PIPE if session else out, stderr=subprocess.STDOUT,
                                                 creationflags=subprocess.CREATE_NO_WINDOW)
                self._status = {'phase': 'running', 'started': int(time.time())}
            if settings['minimize'] and self._window:
                self._window.minimize()
                minimized = True
            if session:
                token = session['token'].encode()
                with self._process.stdout as output, log_path.open('ab', buffering=0) as log:
                    for line in output:
                        log.write(line.replace(token, b'[hidden]'))
            code = self._process.wait()
            if code and not self._cancel.is_set():
                final = {'phase': 'error', 'msg': f'Игра завершилась с кодом {code}. Подробности в журнале.'}
        except CancelledError:
            pass
        except Exception as error:
            final = {'phase': 'error', 'msg': describe(error)}
            if session:
                final['msg'] = final['msg'].replace(session['token'], '[hidden]')
            if log_path:
                try:
                    with log_path.open('a', encoding='utf-8') as out:
                        out.write(f'ERROR: {final["msg"]}\n')
                except OSError:
                    pass
        finally:
            with self._lock:
                self._process = None
                self._status = final
            if minimized:
                self._window.restore()

    def stop(self):
        with self._lock:
            self._cancel.set()
            if self._process and self._process.poll() is None:
                self._process.terminate()

    def check_update(self):
        release = updates.latest()
        return release.version if release else None

    def install_update(self, version):
        with self._lock:
            self._require_idle()
            self._installing = True
        try:
            release = updates.latest()
            if not release or version != release.version:
                raise ValueError('Релиз изменился. Проверьте обновления ещё раз.')
            self._update_setup = updates.download(self._data / 'updates', release)
            self._window.destroy()
        except Exception as error:
            with self._lock:
                self._installing = False
                self._update_setup = None
            if isinstance(error, requests.RequestException):
                raise ValueError('Не удалось скачать обновление. Проверьте подключение.') from None
            if isinstance(error, OSError):
                raise ValueError('Не удалось сохранить обновление. Проверьте место на диске.') from None
            raise

    def window_action(self, action):
        if action == 'minimize':
            self._window.minimize()
        elif action == 'maximize':
            if self._maximized:
                self._window.restore()
            else:
                self._window.maximize()
            self._maximized = not self._maximized
        elif action == 'close':
            self._window.destroy()


def main():
    kernel = ctypes.windll.kernel32
    kernel.CreateMutexW.restype = ctypes.c_void_p
    mutex = kernel.CreateMutexW(None, False, 'Local\\SayoriLauncher')
    if kernel.GetLastError() == 183:
        ctypes.windll.user32.MessageBoxW(None, 'Sayori уже запущен.', 'Sayori', 64)
        return
    updates.cleanup(DATA / 'updates')
    api = Launcher(DATA)
    html = (RESOURCES / 'dist' / 'index.html').read_text('utf-8')
    window = webview.create_window('Sayori Launcher', html=html, js_api=api,
                                   width=1180, height=754, min_size=(900, 600),
                                   frameless=True, easy_drag=False, background_color='#14131C')
    api._window = window
    window.events.closing += api.cancel_login
    discord = presence.Presence(api._activity)
    discord.thread.start()
    try:
        webview.start(gui='edgechromium', icon=str(RESOURCES / 'assets' / 'sayori.ico'))
    finally:
        discord.close()
    kernel.CloseHandle(ctypes.c_void_p(mutex))
    if api._update_setup:
        # Release the launcher mutex before Inno checks for running instances.
        if getattr(sys, 'frozen', False):
            kernel.SetDllDirectoryW(None)
        subprocess.Popen([str(api._update_setup), '/SILENT', '/NORESTART', '/NOCLOSEAPPLICATIONS',
                          '/SAYORIUPDATE=1'], cwd=api._update_setup.parent,
                         env={**os.environ, 'PYINSTALLER_RESET_ENVIRONMENT': '1'})


def prepare_java():
    """Installer prerequisite for the bundled Vanilla 1.21.4 profile."""
    runtime = {'majorVersion': 21, 'component': 'java-runtime-delta'}
    try:
        java = game.ensure_java(DATA / 'minecraft', runtime, threading.Event(), lambda done, total: None)
        return 0 if java.is_file() else 1
    except (OSError, ValueError, KeyError, TypeError):
        return 1


if __name__ == '__main__':
    if sys.argv[1:] == ['--check-update']:
        # Exercise the packaged HTTPS client without opening a window or installing anything.
        try:
            sys.exit(2 if updates.latest() else 0)
        except ValueError:
            sys.exit(1)
    if sys.argv[1:] == ['--prepare-java']:
        sys.exit(prepare_java())
    try:
        main()
    except Exception as exc:
        ctypes.windll.user32.MessageBoxW(None, str(exc), 'Sayori Launcher', 16)
