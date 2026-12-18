import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import app
import presence


class PresenceTests(unittest.TestCase):
    def test_activity_and_privacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            launcher = app.Launcher(Path(tmp))
            idle = launcher._activity()
            self.assertEqual(idle['details'], 'В лаунчере')
            self.assertEqual(idle['buttons'][0]['url'], presence.DOWNLOAD)
            launcher.save_profile(dict(name='PrivateBuild', version='1.21.4', theme='taiga', loader='vanilla', ram=1))
            launcher._status = {'phase': 'running', 'started': 123}
            game = launcher._activity()
            self.assertEqual(game['timestamps']['start'], 123)
            self.assertEqual(game['details'], 'Minecraft 1.21.4')
            self.assertNotIn('PrivateBuild', str(game))
            self.assertNotIn(launcher.state()['settings']['nick'], str(game))
            launcher.settings(launcher.state()['settings'] | {'discordPresence': False})
            self.assertIsNone(launcher._activity())
            self.assertIsNone(app.Launcher(Path(tmp))._activity())

    @patch.object(presence, 'available', return_value=1)
    def test_frame_encoding(self, _):
        pipe = io.BytesIO()
        data = presence.activity('preparing', '', 123)
        presence.send(pipe, 1, data)
        pipe.seek(0)
        self.assertEqual(presence.receive(pipe), data)

    @patch.object(presence, 'connect')
    def test_disable_clears_activity(self, connect):
        value = presence.activity('idle', '', 123)
        worker = presence.Presence(lambda: value)
        with patch.object(presence, 'wait_for'), patch.object(presence, 'send'), \
                patch.object(worker.stop, 'wait', side_effect=lambda _: worker.stop.set()), \
                patch.object(presence, 'publish') as publish:
            worker.run()
        self.assertEqual([call.args[1] for call in publish.call_args_list], [value, None])
