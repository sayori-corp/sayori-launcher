from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app


class FirstLaunchTests(unittest.TestCase):
    def setUp(self):
        data = tempfile.TemporaryDirectory()
        self.addCleanup(data.cleanup)
        self.root = Path(data.name)
        self.api = app.Launcher(self.root)

    @patch.object(app.os, 'startfile')
    def test_empty_install_can_open_game_folder(self, open_folder):
        self.assertEqual(self.api.state()['profiles'], [])
        self.assertEqual(self.api.state()['selected'], '')
        self.api.open_folder('root', '')
        open_folder.assert_called_once_with(self.root / 'minecraft')
        with self.assertRaises(ValueError):
            self.api.launch()
        self.assertEqual(self.api.status()['phase'], 'idle')

    def test_save_settings_then_create_first_build(self):
        self.api.settings(self.api.state()['settings'])
        restored = app.Launcher(self.root)
        self.assertEqual(restored.state()['profiles'], [])
        state = restored.save_profile(dict(name='First', loader='vanilla', version='1.21.4',
                                           theme='taiga', ram=1))
        self.assertEqual(len(state['profiles']), 1)
        self.assertEqual(state['selected'], state['profiles'][0]['id'])
        self.assertEqual(app.Launcher(self.root)._profile(), state['profiles'][0])
