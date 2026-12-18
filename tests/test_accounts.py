"""Windows integration checks with simulated provider responses and isolated launcher data."""
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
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

    def ely_response(self, url, *, json, **kwargs):
        if url.endswith('/authenticate'):
            if json['password'] != 'test-password:012345':
                return 401, {'errorMessage': 'Account protected with two factor auth.'}
            token = 'test-first-session'
        else:
            self.assertEqual(json['accessToken'], 'test-first-session')
            token = 'test-renewed-session'
        return 200, {'accessToken': token, 'clientToken': json['clientToken'], 'selectedProfile': self.player}

    def microsoft_responses(self, items, expires=86400):
        return [
            (200, {'access_token': 'test-login', 'refresh_token': 'test-renewal-value'}),
            (200, {'Token': 'test-xbox'}),
            (200, {'Token': 'test-xsts', 'DisplayClaims': {'xui': [{'uhs': '1', 'xid': '234'}]}}),
            (200, {'access_token': 'test-minecraft-session', 'expires_in': expires}),
            (200, {'items': [{'name': item} for item in items]}),
            (200, self.player),
        ]

    def test_ely_two_factor_refresh_and_log_privacy(self):
        self.request.side_effect = self.ely_response
        with self.assertRaisesRegex(ValueError, 'код'):
            self.launcher.login_ely('test@example.invalid', 'test-password', '')
        self.assertEqual(self.launcher.state()['accounts'], [])
        self.launcher.login_ely('test@example.invalid', 'test-password', '012345')
        restored = app.Launcher(self.root)

        def fake_game(root, folder, profile, settings, cancel, progress, session):
            return [sys.executable, '-c', 'import sys; print(sys.argv[1])', session['token']]

        with patch.object(game, 'prepare', fake_game):
            restored._run(restored._profile(), restored.state()['settings'])
        self.assertEqual(restored.status()['phase'], 'idle')
        log = restored.log(restored.state()['selected'])
        self.assertIn('[hidden]', log)
        display = json.dumps(restored.state())
        self.assertNotIn('protected', display)
        stored = (self.root / 'accounts.json').read_text('utf-8')
        for value in ('test@example.invalid', 'test-password', 'test-first-session', 'test-renewed-session'):
            self.assertNotIn(value, log + display + stored)

    @patch.object(accounts, '_ms_code', return_value={'grant_type': 'authorization_code', 'code': 'example'})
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

    def test_refresh_cannot_switch_player(self):
        self.request.side_effect = self.ely_response
        state = self.launcher.login_ely('TestPlayer', 'test-password', '012345')
        self.player = {'id': uuid.uuid4().hex, 'name': 'DifferentPlayer'}
        with self.assertRaises(accounts.AuthError):
            self.launcher._accounts.session(self.cancel)
        self.assertEqual(app.Launcher(self.root).state()['accounts'], state['accounts'])

    def test_cancel_during_browser_sign_in_keeps_current_profile(self):
        with patch.object(accounts.os, 'startfile', side_effect=lambda url: self.launcher.cancel_login()):
            state = self.launcher.login_microsoft(str(uuid.uuid4()))
        self.request.assert_not_called()
        self.assertEqual(state['activeAccount'], 'local')
        self.launcher.select_account('local', 'AfterCancel')
