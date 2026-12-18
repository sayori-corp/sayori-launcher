"""Modrinth catalog and installation boundaries, without network or user files."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app
import mods


class ModrinthTests(unittest.TestCase):
    def setUp(self):
        data = tempfile.TemporaryDirectory()
        self.addCleanup(data.cleanup)
        self.api = app.Launcher(Path(data.name))
        self.api._state['profiles'] = [
            dict(id='taiga', loader='fabric', version='1.21.1'),
            dict(id='sakura', loader='vanilla', version='1.21.4'),
        ]

    @patch.object(mods, 'get_json')
    def test_filtered_page(self, fetch):
        hit = dict(project_id='Example1', title='Example', author='Author', description='', downloads=100)
        fetch.return_value = {'total_hits': 25, 'hits': [hit]}
        page = self.api.mod_search('taiga', ' Example ', 'utility', 'downloads', 24)
        params = fetch.call_args.kwargs
        self.assertEqual((params['query'], params['index'], params['offset']), ('Example', 'downloads', 24))
        facets = json.loads(params['facets'])
        for facet in ('versions:1.21.1', 'categories:fabric', 'categories:utility',
                      'project_type:mod', 'client_side!=unsupported'):
            self.assertIn([facet], facets)
        self.assertIsNone(page['next'])
        self.assertEqual(page['hits'][0]['icon'], '')
        self.assertEqual(self.api.mod_search('taiga', '')['next'], 1)

    @patch.object(mods, 'get_json', return_value={'total_hits': 0, 'hits': []})
    def test_preview_is_read_only(self, fetch):
        profile = self.api._profile('sakura')
        for loader in ('vanilla', 'optifine'):
            profile['loader'] = loader
            self.api.mod_search('sakura', '')
            self.assertIn(['categories:fabric'], json.loads(fetch.call_args.kwargs['facets']))
            with self.assertRaises(ValueError):
                self.api.mod_install('sakura', 'Example1')
        profile['loader'] = 'quilt'
        self.api.mod_search('sakura', '')
        self.assertIn(['categories:quilt'], json.loads(fetch.call_args.kwargs['facets']))

    @patch.object(app.os, 'startfile')
    def test_only_project_links(self, open_url):
        with self.assertRaises(ValueError):
            self.api.mod_page('../another-path')
        open_url.assert_not_called()
        self.api.mod_page('Example1')
        open_url.assert_called_once_with('https://modrinth.com/mod/Example1')

    @patch.object(mods, 'get_json')
    def test_invalid_filters_do_not_contact_modrinth(self, fetch):
        for filters in [('unknown', 'updated', 0), ('', 'invalid', 0), ('', 'downloads', -1)]:
            with self.assertRaises(ValueError):
                self.api.mod_search('taiga', '', *filters)
        fetch.assert_not_called()
