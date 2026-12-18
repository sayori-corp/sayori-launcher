import io
import unittest
from unittest.mock import patch

from PIL import Image

import skins


def png(image):
    buffer = io.BytesIO()
    image.save(buffer, 'PNG')
    return buffer.getvalue()


class SkinTests(unittest.TestCase):
    def test_face_with_overlay(self):
        skin = Image.new('RGBA', (64, 64))
        skin.paste('blue', (8, 8, 16, 16))
        skin.putpixel((40, 8), (255, 0, 0, 255))
        with Image.open(io.BytesIO(skins.face_png(png(skin)))) as face:
            self.assertEqual(face.size, (8, 8))
            self.assertEqual(face.getpixel((0, 0)), (255, 0, 0, 255))
            self.assertEqual(face.getpixel((7, 7)), (0, 0, 255, 255))

    def test_legacy_skin(self):
        skin = Image.new('RGB', (64, 32))
        skin.paste('white', (8, 8, 16, 16))
        with Image.open(io.BytesIO(skins.face_png(png(skin)))) as face:
            self.assertEqual(face.getpixel((0, 0)), (255, 255, 255, 255))

    @patch.object(skins.requests, 'get')
    def test_reject_untrusted_skin_location(self, get):
        get.return_value.__enter__.return_value.headers = {'Location': 'https://example.org/skin.png'}
        self.assertIsNone(skins.ely_head('Player'))
        get.assert_called_once()
