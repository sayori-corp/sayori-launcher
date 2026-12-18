"""Verify that setup and the default game reuse the same runtime directory."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app
import game


class SetupTests(unittest.TestCase):
    def setUp(self):
        data = tempfile.TemporaryDirectory()
        self.addCleanup(data.cleanup)
        override = patch.object(app, 'DATA', Path(data.name))
        override.start()
        self.addCleanup(override.stop)

    @patch.object(game, 'get_json')
    @patch.object(game, 'system_java')
    def test_existing_java_needs_no_download(self, system, fetch):
        system.return_value = app.DATA / 'java.exe'
        system.return_value.touch()
        self.assertEqual(app.prepare_java(), 0)
        system.assert_called_once_with(21)
        fetch.assert_not_called()

    @patch.object(game, 'system_java', return_value=None)
    @patch.object(game, 'get_json', side_effect=ConnectionError)
    def test_missing_java_network_failure_stops_setup(self, fetch, system):
        self.assertEqual(app.prepare_java(), 1)
        fetch.assert_called_once_with(game.RUNTIMES)

    @patch.object(game, 'system_java', return_value=None)
    @patch.object(game, 'get_json')
    def test_cached_java_reused_offline(self, fetch, system):
        runtime = app.DATA / 'minecraft' / 'runtime' / 'java-runtime-delta'
        (runtime / 'bin').mkdir(parents=True)
        (runtime / 'bin' / 'java.exe').touch()
        (runtime / 'manifest.json').write_text('{"files":{"bin/java.exe":{"type":"file",'
            '"downloads":{"raw":{"size":0,"sha1":"da39a3ee5e6b4b0d3255bfef95601890afd80709"}}}}}')
        self.assertEqual(app.prepare_java(), 0)
        fetch.assert_not_called()
