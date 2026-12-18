import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import app
import updates


class UpdateTests(unittest.TestCase):
    def setUp(self):
        data = tempfile.TemporaryDirectory()
        self.addCleanup(data.cleanup)
        self.root = Path(data.name)
        self.api = app.Launcher(self.root)
        self.api._window = MagicMock()
        self.release = updates.Release('0.10.0', 4, hashlib.sha256(b'test').hexdigest())
        self.asset = dict(name=updates.SETUP, browser_download_url=self.release.url, state='uploaded',
                          size=4, digest='sha256:' + self.release.digest)
        self.data = dict(tag_name='v0.10.0', assets=[self.asset])

    @patch.object(updates, 'APP_VERSION', '0.9.9')
    def test_numeric_stable_upgrade_only(self):
        self.assertEqual(updates.parse_release(self.data), self.release)
        for changes in (dict(tag_name='v0.9.9'), dict(tag_name='v0.9.8'), dict(draft=True), dict(prerelease=True)):
            self.assertIsNone(updates.parse_release(self.data | changes))
        for changes in (dict(browser_download_url='https://example.org/Sayori-Setup.exe'), dict(name='Sayori.exe'),
                        dict(size=0), dict(digest=None), dict(state='open')):
            with self.assertRaises(ValueError):
                updates.parse_release(self.data | dict(assets=[self.asset | changes]))

    @patch.object(updates.requests, 'get')
    def test_verify_before_saving_installer(self, get):
        redirect = MagicMock(status_code=302, headers={'Location': 'https://release-assets.githubusercontent.com/file'})
        response = MagicMock(status_code=200)
        for obj in (redirect, response):
            obj.__enter__.return_value = obj
        get.side_effect = [redirect, response] * 4
        for body in [b'fail', b'tes', b'test!']:
            response.iter_content.return_value = [body]
            with self.assertRaises(ValueError):
                updates.download(self.root, self.release)
            self.assertFalse(list(self.root.iterdir()))
        response.iter_content.return_value = [b'te', b'st']
        setup = updates.download(self.root, self.release)
        self.assertEqual(setup.read_bytes(), b'test')
        updates.cleanup(self.root)
        self.assertFalse(setup.exists())

    @patch.object(updates.requests, 'get')
    def test_reject_external_redirect(self, get):
        get.return_value.__enter__.return_value = MagicMock(status_code=302, headers={'Location': 'https://example.org/'})
        with self.assertRaises(ValueError):
            updates.download(self.root, self.release)
        get.assert_called_once()

    @patch.object(updates, 'download')
    @patch.object(updates, 'latest')
    def test_busy_or_changed_release_cannot_close_launcher(self, latest, download):
        latest.return_value = self.release
        for phase in ('running', 'preparing'):
            self.api._status['phase'] = phase
            with self.assertRaises(ValueError):
                self.api.install_update(self.release.version)
        latest.assert_not_called()
        self.api._status['phase'] = 'idle'
        with self.assertRaises(ValueError):
            self.api.install_update('0.8.0')
        download.assert_not_called()
        download.side_effect = updates.requests.ConnectionError()
        with self.assertRaises(ValueError):
            self.api.install_update(self.api.check_update())
        self.api._window.destroy.assert_not_called()
        self.api._require_idle()
        download.side_effect = None
        download.return_value = self.root / 'checked.exe'
        self.api.install_update(self.release.version)
        self.api._window.destroy.assert_called_once()
        self.assertEqual(self.api._update_setup, download.return_value)
