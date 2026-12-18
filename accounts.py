"""Sayori accounts. Only display names, provider names and public IDs cross back to the UI."""
import base64
import ctypes
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import threading
import time
from urllib.parse import parse_qs, urlencode, urlsplit
import uuid

import requests

from downloads import APP_INFO, APP_VERSION, check_cancelled, write_json


MS = 'https://login.microsoftonline.com/consumers/oauth2/v2.0'
SCOPE = 'XboxLive.signin offline_access'
MC = 'https://api.minecraftservices.com'
ELY = 'https://authserver.ely.by/auth'
ELY_ACCOUNT = 'https://account.ely.by'
ELY_SCOPE = 'account_info minecraft_server_session offline_access'


class AuthError(ValueError):
    """Only these public messages should be displayed for failed sign-ins."""


def _request(url, *, method='POST', cancel=None, **kwargs):
    if cancel is not None:
        check_cancelled(cancel)
    headers = {'User-Agent': f'SayoriLauncher/{APP_VERSION} (Windows x64)', 'Accept': 'application/json'}
    headers.update(kwargs.pop('headers', {}))
    try:
        with requests.request(method, url, headers=headers, timeout=(6, 20), allow_redirects=False, **kwargs) as r:
            if r.status_code == 429:
                raise AuthError('Слишком много запросов. Попробуйте войти позже.')
            if 300 <= r.status_code < 400 or r.status_code >= 500:
                raise AuthError('Сервис авторизации временно недоступен.')
            try:
                body = r.json() if r.content else {}
            except requests.exceptions.JSONDecodeError:
                if r.status_code >= 400:
                    return r.status_code, {}
                raise AuthError('Сервис авторизации вернул неожиданный ответ.') from None
            if not isinstance(body, dict):
                raise AuthError('Сервис авторизации вернул неожиданный ответ.')
            return r.status_code, body
    except requests.RequestException:
        raise AuthError('Нет связи с сервисом авторизации. Проверьте подключение.') from None


def _field(data, key):
    value = data.get(key) if isinstance(data, dict) else None
    if not isinstance(value, str) or not value:
        raise AuthError('Сервис не вернул полные данные профиля.')
    return value


def _player(profile):
    name = _field(profile, 'name')
    try:
        player_id = uuid.UUID(_field(profile, 'id')).hex
    except ValueError:
        raise AuthError('Сервис вернул неверный идентификатор игрока.') from None
    if not name.isprintable() or len(name) > 32:
        raise AuthError('Сервис вернул неверное имя игрока.')
    return {'uuid': player_id, 'name': name}


def _ely_session(client: str, grant: dict, cancel: threading.Event) -> dict:
    status, data = _request(ELY_ACCOUNT + '/api/oauth2/v1/token', cancel=cancel,
                            data={'client_id': client, **grant})
    if status != 200:
        if data.get('error') == 'invalid_client':
            raise AuthError('Проверьте Client ID настольного приложения Ely.by.')
        raise AuthError('Сессия Ely.by истекла или вход не подтверждён. Войдите ещё раз.')
    token = _field(data, 'access_token')
    refresh = _field(data if 'refresh_token' in data else grant, 'refresh_token')
    status, info = _request(ELY_ACCOUNT + '/api/account/v1/info', method='GET', cancel=cancel,
                            headers={'Authorization': 'Bearer ' + token})
    if status != 200:
        raise AuthError('Не удалось получить игровой профиль Ely.by. Проверьте разрешения приложения.')
    player = _player({'id': info.get('uuid'), 'name': info.get('username')})
    return player | {'provider': 'ely', 'client': client, 'token': token, 'refresh': refresh,
                     'expires': time.time() + int(data.get('expires_in', 0))}


def ely_login(client: str, cancel: threading.Event) -> dict:
    client = client.strip()
    if not re.fullmatch(r'[A-Za-z0-9._~-]{1,128}', client):
        raise AuthError('Введите Client ID настольного приложения Ely.by.')
    return _ely_session(client, _browser_code('ely', client, cancel), cancel)


def _legacy_ely_refresh(account: dict, cancel: threading.Event) -> dict:
    # Keep profiles saved before OAuth support usable until their next sign-in.
    client = account['client']
    status, data = _request(ELY + '/refresh', cancel=cancel, json={
        'accessToken': account['token'], 'clientToken': client,
    })
    if status != 200:
        raise AuthError('Сессия Ely.by истекла. Войдите в аккаунт ещё раз.')
    if _field(data, 'clientToken') != client:
        raise AuthError('Ely.by не подтвердил запрос этого лаунчера.')
    return _player(data.get('selectedProfile')) | {
        'provider': 'ely', 'client': client, 'token': _field(data, 'accessToken'),
    }


def _browser_code(provider: str, client: str, cancel: threading.Event) -> dict:
    # Native OAuth with PKCE. Use a single ephemeral loopback port and never log callback URLs.
    if provider == 'ely':
        name, endpoint, scope = 'Ely.by', ELY_ACCOUNT + '/oauth2/v1', ELY_SCOPE
        hostname, path = '127.0.0.1', '/callback'
    else:
        name, endpoint, scope = 'Microsoft', MS + '/authorize', SCOPE
        hostname, path = 'localhost', '/'
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    result = {}

    class Callback(BaseHTTPRequestHandler):
        timeout = 2

        def log_message(self, *args):
            pass

        def do_GET(self):
            url = urlsplit(self.path)
            query = parse_qs(url.query)
            if (self.headers.get('Host') != host or url.path != path or query.get('state') != [state]
                    or (provider == 'ely' and query.get('iss') != [ELY_ACCOUNT])
                    or len(query.get('code', [])) + len(query.get('error', [])) != 1):
                self.send_error(400)
                return
            result.update(query)
            message = 'Вход отменён' if 'error' in query else 'Ответ получен'
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('Content-Security-Policy', "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(f"""<!doctype html><html lang="ru"><meta charset="utf-8"><title>Sayori Launcher</title>
                <style>body{{background:#14131c;color:#eeeaf6;display:grid;place-items:center;min-height:90vh;
                font:16px 'Segoe UI',sans-serif;text-align:center}}b{{color:#ff94b5}}p{{color:#c3bfd1}}</style>
                <main><b>Sayori Launcher · {name}</b><h1>{message}</h1>
                <p>Вернитесь в Sayori, чтобы увидеть результат входа.<br>Эту вкладку можно закрыть.</p></main></html>""".encode())

    check_cancelled(cancel)
    with HTTPServer(('127.0.0.1', 0), Callback) as server:
        host = f'{hostname}:{server.server_port}'
        redirect = f'http://{host}{path}'
        params = {'client_id': client, 'redirect_uri': redirect, 'scope': scope, 'response_type': 'code',
                  'state': state, 'code_challenge': challenge, 'code_challenge_method': 'S256',
                  'prompt': 'select_account'}
        try:
            os.startfile(endpoint + '?' + urlencode(params))
        except OSError:
            raise AuthError('Не удалось открыть браузер. Проверьте браузер по умолчанию в Windows.') from None
        server.timeout = .5
        deadline = time.monotonic() + 300
        while not result:
            check_cancelled(cancel)
            if time.monotonic() >= deadline:
                raise AuthError('Время ожидания входа истекло. Попробуйте ещё раз.')
            server.handle_request()
    check_cancelled(cancel)
    if 'error' in result:
        raise AuthError(f'{name} не подтвердил вход. Проверьте разрешения приложения и повторите вход.')
    return {'grant_type': 'authorization_code', 'redirect_uri': redirect,
            'code_verifier': verifier, 'code': result['code'][0]}


def _minecraft_player(token: str, cancel) -> dict:
    headers = {'Authorization': 'Bearer ' + token}
    status, owned = _request(MC + '/entitlements/mcstore', method='GET', headers=headers, cancel=cancel)
    if status != 200 or not isinstance(owned.get('items'), list):
        raise AuthError('Не удалось проверить лицензию Minecraft. Попробуйте ещё раз.')
    java = {'game_minecraft', 'product_minecraft', 'product_game_pass_pc', 'product_game_pass_ultimate'}
    if not any(item.get('name') in java for item in owned['items']):
        raise AuthError('Для этого аккаунта не найдена лицензия Minecraft: Java Edition или подписка Game Pass для ПК.')
    status, profile = _request(MC + '/minecraft/profile', method='GET', headers=headers, cancel=cancel)
    if status == 404:
        raise AuthError('Создайте игровой профиль Java Edition в официальном лаунчере Minecraft и повторите вход.')
    if status != 200:
        raise AuthError('Не удалось получить профиль Minecraft: Java Edition.')
    return _player(profile)


def _ms_session(client: str, grant: dict, cancel=None) -> dict:
    status, oauth = _request(MS + '/token', cancel=cancel, data={'client_id': client, 'scope': SCOPE, **grant})
    if status != 200:
        if oauth.get('error') in ('invalid_client', 'unauthorized_client'):
            raise AuthError('Проверьте Client ID и настройку приложения Microsoft для настольных устройств.')
        raise AuthError('Войдите в Microsoft ещё раз: авторизация не подтверждена или устарела.')
    refresh = oauth.get('refresh_token') or _field(grant, 'refresh_token')
    status, xbl = _request('https://user.auth.xboxlive.com/user/authenticate', cancel=cancel, json={
        'Properties': {'AuthMethod': 'RPS', 'SiteName': 'user.auth.xboxlive.com',
                       'RpsTicket': 'd=' + _field(oauth, 'access_token')},
        'RelyingParty': 'http://auth.xboxlive.com', 'TokenType': 'JWT',
    })
    if status != 200:
        raise AuthError('Не удалось войти в Xbox Live. Проверьте, что у вас есть профиль Xbox.')
    status, xsts = _request('https://xsts.auth.xboxlive.com/xsts/authorize', cancel=cancel, json={
        'Properties': {'SandboxId': 'RETAIL', 'UserTokens': [_field(xbl, 'Token')]},
        'RelyingParty': 'rp://api.minecraftservices.com/', 'TokenType': 'JWT',
    })
    if status != 200:
        messages = {2148916233: 'Сначала создайте профиль Xbox для этого аккаунта Microsoft.',
                    2148916235: 'Xbox Live недоступен в регионе аккаунта.',
                    2148916238: 'Для входа нужен доступ Xbox в настройках семейной группы Microsoft.'}
        raise AuthError(messages.get(xsts.get('XErr'), 'Xbox Live не подтвердил доступ к Minecraft.'))
    try:
        claim = xsts['DisplayClaims']['xui'][0]
        identity = f"XBL3.0 x={_field(claim, 'uhs')};{_field(xsts, 'Token')}"
    except (KeyError, IndexError, TypeError):
        raise AuthError('Xbox Live не вернул данные игрока.') from None
    status, minecraft = _request(MC + '/authentication/login_with_xbox', cancel=cancel, json={'identityToken': identity})
    if status == 403:
        raise AuthError('Minecraft Services отклонил вход. Проверьте одобрение Client ID для Minecraft Java.')
    if status != 200:
        raise AuthError('Minecraft Services не подтвердил вход через Xbox Live.')
    token = _field(minecraft, 'access_token')
    return _minecraft_player(token, cancel) | {
        'provider': 'microsoft', 'client': client, 'xuid': str(claim.get('xid') or '0'),
        'token': token, 'refresh': refresh, 'expires': time.time() + int(minecraft.get('expires_in', 0)),
    }


def microsoft_login(client: str, cancel: threading.Event) -> dict:
    try:
        client = str(uuid.UUID(client.strip()))
    except ValueError:
        raise AuthError('Введите идентификатор приложения Microsoft (Client ID) в формате UUID.') from None
    return _ms_session(client, _browser_code('microsoft', client, cancel), cancel)


class _Blob(ctypes.Structure):
    _fields_ = [('size', ctypes.c_ulong), ('data', ctypes.c_void_p)]


def _dpapi(data: bytes, decrypt=False) -> bytes:
    """DPAPI is scoped to the current Windows user. No keys are stored in the application."""
    buffer = ctypes.create_string_buffer(data)
    source = _Blob(len(data), ctypes.addressof(buffer))
    output = _Blob()
    crypt = ctypes.windll.crypt32
    fn = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    if not fn(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(output)):
        raise AuthError('Windows не удалось открыть или сохранить защищённый профиль.')
    try:
        return ctypes.string_at(output.data, output.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(output.data))


class Accounts:
    def __init__(self, path: Path):
        self.path = path
        self.active = 'local'
        self.records = {}
        self.client = os.environ.get('SAYORI_MICROSOFT_CLIENT_ID', '').strip() or APP_INFO['microsoftClientId']
        self.ely_client = os.environ.get('SAYORI_ELY_CLIENT_ID', '').strip() or APP_INFO['elyClientId']
        if path.exists():
            saved = json.loads(path.read_text('utf-8'))
            self.records = saved['records']
            self.active = saved['active']
            self.client = self.client or saved.get('client', '')
            self.ely_client = self.ely_client or saved.get('elyClient', '')

    def public(self):
        return {'activeAccount': self.active, 'microsoftClientId': self.client, 'elyClientId': self.ely_client,
                'accounts': [{'id': key, 'name': row['name'], 'provider': row['provider']}
                             for key, row in self.records.items()]}

    def _save(self, active, records, *, client=None, ely_client=None):
        client = client or self.client
        ely_client = ely_client or self.ely_client
        write_json(self.path, {'active': active, 'records': records, 'client': client, 'elyClient': ely_client})
        self.active, self.records, self.client, self.ely_client = active, records, client, ely_client

    def _decode(self, key: str) -> dict:
        row = self.records[key]
        record = json.loads(_dpapi(base64.b64decode(row['protected']), decrypt=True))
        if f"{record['provider']}:{record['uuid']}" != key:
            raise AuthError('Войдите в аккаунт заново.')
        return record

    def add(self, account: dict, *, renewed=False):
        key = f"{account['provider']}:{account['uuid']}"
        protected = base64.b64encode(_dpapi(json.dumps(account).encode())).decode()
        row = {'name': account['name'], 'provider': account['provider'], 'protected': protected}
        self._save(key, {**self.records, key: row},
                   client=account['client'] if not renewed and account['provider'] == 'microsoft' else None,
                   ely_client=account['client'] if not renewed and account['provider'] == 'ely' else None)

    def select(self, key: str):
        if key != 'local' and key not in self.records:
            raise AuthError('Профиль не найден.')
        self._save(key, self.records)

    def remove(self, key: str):
        if key not in self.records:
            raise AuthError('Профиль не найден.')
        records = self.records.copy()
        records.pop(key)
        self._save('local' if key == self.active else self.active, records)

    def session(self, cancel: threading.Event) -> dict | None:
        if self.active == 'local':
            return None
        account = self._decode(self.active)
        updated = None
        if account['provider'] == 'ely' and 'refresh' not in account:
            updated = _legacy_ely_refresh(account, cancel)
        elif account['expires'] <= time.time() + 300:
            grant = {'grant_type': 'refresh_token', 'refresh_token': account['refresh']}
            if account['provider'] == 'ely':
                updated = _ely_session(account['client'], grant, cancel)
            else:
                updated = _ms_session(account['client'], grant, cancel)
        if updated:
            if updated['uuid'] != account['uuid']:
                raise AuthError('Сервис вернул другой профиль. Войдите заново.')
            self.add(updated, renewed=True)
            account = updated
        # The game only needs its own access token. Keep renewal credentials in the account store.
        session = {key: account[key] for key in ('name', 'uuid', 'provider', 'token')}
        if account['provider'] == 'microsoft':
            session.update(client=account['client'], xuid=account['xuid'])
        return session
