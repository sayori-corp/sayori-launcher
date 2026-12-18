"""Windows integration checks with simulated provider responses and isolated launcher data."""
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
from http.client import HTTPConnection
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit
import uuid

import accounts
import app
import game


class AccountTests(unittest.TestCase):
    def setUp(self):
        data = tempfile.TemporaryDirectory()
        self.addCleanup(data.cleanup)
        self.root = Path(data.name)
        self.launcher = app.Launcher(self.root)
        self.player = {'id': uuid.uuid4().hex, 'name': 'TestPlayer'}
        self.cancel = threading.Event()
        http = patch.object(accounts, '_request')
        self.request = http.start()
        self.addCleanup(http.stop)

    def ely_responses(self, expires=86400, renewal=False):
        body = {'access_token': 'test-renewed-session' if renewal else 'test-first-session', 'expires_in': expires}
        if not renewal:
            body['refresh_token'] = 'test-ely-renewal'
        return [(200, body), (200, {'uuid': str(uuid.UUID(self.player['id'])), 'username': self.player['name']})]

    def microsoft_responses(self, items, expires=86400):
        return [
            (200, {'access_token': 'test-login', 'refresh_token': 'test-renewal-value'}),
            (200, {'Token': 'test-xbox'}),
            (200, {'Token': 'test-xsts', 'DisplayClaims': {'xui': [{'uhs': '1', 'xid': '234'}]}}),
            (200, {'access_token': 'test-minecraft-session', 'expires_in': expires}),
            (200, {'items': [{'name': item} for item in items]}),
            (200, self.player),
        ]

    @patch.object(accounts, '_browser_code', return_value={'grant_type': 'authorization_code', 'code': 'example'})
    def test_ely_refresh_and_log_privacy(self, _):
        self.request.side_effect = self.ely_responses(expires=1) + self.ely_responses(renewal=True)
        self.launcher.login_ely('test-app')
        self.launcher.save_profile(dict(name='Test', version='1.21.4', loader='vanilla', ram=1, theme='sakura'))
        restored = app.Launcher(self.root)

        def fake_game(root, folder, profile, settings, cancel, progress, session):
            return [sys.executable, '-c', 'import sys; print(sys.argv[1])', session['token']]

        with patch.object(game, 'prepare', fake_game):
            restored._run(restored._profile(), restored.state()['settings'])
        renewal = self.request.call_args_list[2]
        self.assertEqual(renewal.args[0], 'https://account.ely.by/api/oauth2/v1/token')
        self.assertEqual(renewal.kwargs['data']['refresh_token'], 'test-ely-renewal')
        self.assertEqual(renewal.kwargs['data']['grant_type'], 'refresh_token')
        self.assertEqual(self.request.call_args.kwargs['headers']['Authorization'], 'Bearer test-renewed-session')
        self.assertEqual(restored._accounts.session(self.cancel)['token'], 'test-renewed-session')
        self.assertEqual(self.request.call_count, 4)
        self.assertEqual(restored.status()['phase'], 'idle')
        log = restored.log(restored.state()['selected'])
        self.assertIn('[hidden]', log)
        display = json.dumps(restored.state())
        self.assertNotIn('protected', display)
        stored = (self.root / 'accounts.json').read_text('utf-8')
        for value in ('test-ely-renewal', 'test-first-session', 'test-renewed-session'):
            self.assertNotIn(value, log + display + stored)

    @patch.object(accounts, '_browser_code', return_value={'grant_type': 'authorization_code', 'code': 'example'})
    def test_license_check_refresh_and_profile_selection(self, _):
        self.launcher.select_account('local', 'LocalUser')
        client = str(uuid.uuid4())
        self.request.side_effect = self.microsoft_responses(['game_minecraft_bedrock'])
        with self.assertRaisesRegex(ValueError, 'Java Edition'):
            self.launcher.login_microsoft(client)
        self.assertEqual(self.launcher.state()['activeAccount'], 'local')
        self.request.side_effect = self.microsoft_responses(['game_minecraft'], expires=1)
        state = self.launcher.login_microsoft(client)
        key = state['activeAccount']
        self.assertNotIn('test-renewal-value', json.dumps(state) + (self.root / 'accounts.json').read_text('utf-8'))
        self.request.side_effect = self.microsoft_responses(['product_game_pass_pc'])
        other = app.Launcher(self.root)
        session = other._accounts.session(self.cancel)
        self.assertNotIn('refresh', session)
        self.assertEqual(session['xuid'], '234')
        other.select_account('local', None)
        self.assertIsNone(other._accounts.session(self.cancel))
        other.select_account(key, None)
        self.assertEqual(other._accounts.session(self.cancel), session)
        other.forget_account(key)
        restored = app.Launcher(self.root).state()
        self.assertEqual((restored['activeAccount'], restored['accounts'], restored['settings']['nick']),
                         ('local', [], 'LocalUser'))

    @patch.object(accounts, '_browser_code', return_value={'grant_type': 'authorization_code', 'code': 'example'})
    def test_refresh_cannot_switch_player(self, _):
        self.request.side_effect = self.ely_responses(expires=1)
        state = self.launcher.login_ely('test-app')
        self.player = {'id': uuid.uuid4().hex, 'name': 'DifferentPlayer'}
        self.request.side_effect = self.ely_responses(renewal=True)
        with self.assertRaises(accounts.AuthError):
            self.launcher._accounts.session(self.cancel)
        self.assertEqual(app.Launcher(self.root).state()['accounts'], state['accounts'])

    def test_pre_oauth_ely_profile_still_works(self):
        old = accounts._player(self.player) | {'provider': 'ely', 'client': 'legacy', 'token': 'old'}
        self.launcher._accounts.add(old, renewed=True)
        self.request.return_value = (200, {'accessToken': 'new', 'clientToken': 'legacy', 'selectedProfile': self.player})
        session = app.Launcher(self.root)._accounts.session(self.cancel)
        self.assertEqual(session['token'], 'new')
        self.assertEqual(self.request.call_args.args[0], 'https://authserver.ely.by/auth/refresh')
        self.assertNotEqual(self.launcher.state()['elyClientId'], 'legacy')

    def test_default_ely_client_is_configured(self):
        state = self.launcher.state()
        self.assertEqual(state['elyClientId'], 'sayori-launcher')
        self.assertEqual(self.launcher._accounts.public()['elyClientId'], 'sayori-launcher')

    def test_default_microsoft_client_is_configured(self):
        state = self.launcher.state()
        self.assertEqual(state['microsoftClientId'], 'f2c00697-9787-4924-a1d9-7f8d27578dfc')

    def test_loopback_selects_profile_and_verifies_pkce(self):
        for provider in ('ely', 'microsoft'):
            ely = provider == 'ely'
            client = 'test-app' if ely else str(uuid.uuid4())
            self.request.reset_mock()
            self.request.side_effect = self.ely_responses() if ely else self.microsoft_responses(['game_minecraft'])
            with self.subTest(provider=provider), ThreadPoolExecutor(1) as pool:
                opened = threading.Event()
                with patch.object(accounts.os, 'startfile', side_effect=lambda url: opened.set()) as browser:
                    future = pool.submit(getattr(self.launcher, 'login_' + provider), client)
                    try:
                        self.assertTrue(opened.wait(5))
                        url = browser.call_args.args[0]
                        self.assertEqual(url.split('?')[0], 'https://account.ely.by/oauth2/v1' if ely
                                         else 'https://login.microsoftonline.com/consumers/oauth2/v2.0/authorize')
                        params = parse_qs(urlsplit(url).query)
                        self.assertEqual(params['client_id'], [client])
                        self.assertEqual(params['code_challenge_method'], ['S256'])
                        self.assertNotIn('code_verifier', params)
                        if ely:
                            self.assertEqual(set(params['scope'][0].split()),
                                             {'account_info', 'offline_access', 'minecraft_server_session'})
                        redirect = urlsplit(params['redirect_uri'][0])
                        self.assertEqual(redirect.hostname, '127.0.0.1' if ely else 'localhost')

                        def callback(**query):
                            conn = HTTPConnection('127.0.0.1', redirect.port, timeout=3)
                            try:
                                conn.request('GET', redirect.path + '?' + urlencode(query), headers={'Host': redirect.netloc})
                                response = conn.getresponse()
                                self.assertNotIn(b'test-code', response.read())
                                return response.status
                            finally:
                                conn.close()

                        args = {'code': 'test-code', 'state': params['state'][0]}
                        if ely:
                            self.assertEqual(callback(**args, iss='https://other.invalid'), 400)
                            args['iss'] = accounts.ELY_ACCOUNT
                        self.assertEqual(callback(**(args | {'state': 'wrong'})), 400)
                        self.assertEqual(callback(**args), 200)
                        state = future.result(timeout=5)
                    finally:
                        self.launcher.cancel_login()
                grant = self.request.call_args_list[0].kwargs['data']
                self.assertEqual(grant['redirect_uri'], params['redirect_uri'][0])
                self.assertEqual(grant['code'], 'test-code')
                self.assertNotIn('client_secret', grant)
                digest = hashlib.sha256(grant['code_verifier'].encode()).digest()
                self.assertEqual(base64.urlsafe_b64encode(digest).decode().rstrip('='), params['code_challenge'][0])
                self.assertEqual(state['activeAccount'], f"{provider}:{self.player['id']}")
                self.assertEqual(state[provider + 'ClientId'], client)
                self.assertEqual(app.Launcher(self.root).state()['activeAccount'], state['activeAccount'])

    def test_cancel_during_browser_sign_in_keeps_current_profile(self):
        with patch.object(accounts.os, 'startfile', side_effect=lambda url: self.launcher.cancel_login()):
            state = self.launcher.login_microsoft(str(uuid.uuid4()))
            self.assertEqual(self.launcher.login_ely('test-app'), state)
        self.request.assert_not_called()
        self.assertEqual(state['activeAccount'], 'local')
        self.launcher.select_account('local', 'AfterCancel')
