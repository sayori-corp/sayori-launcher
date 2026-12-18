"""Public Ely.by skin previews for the account picker."""
import base64
import io
import re
from urllib.parse import quote

from PIL import Image
import requests


def face_png(data: bytes) -> bytes:
    with Image.open(io.BytesIO(data), formats=('PNG',)) as skin:
        width, height = skin.size
        if width % 64 or width > 1024 or height not in (width, width // 2):
            raise ValueError('Invalid skin dimensions')
        unit = width // 8
        face = skin.crop((unit, unit, 2 * unit, 2 * unit)).convert('RGBA')
        face.putalpha(255)
        hat = skin.crop((5 * unit, unit, 6 * unit, 2 * unit)).convert('RGBA')
        # Older skins sometimes fill the entire unused hat area with opaque black.
        if hat.getextrema()[3][0] < 255 or height == width:
            face.alpha_composite(hat)
        out = io.BytesIO()
        face.save(out, format='PNG')
        return out.getvalue()


def ely_head(name: str) -> str | None:
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,32}', name):
        return None
    try:
        url = f'https://skinsystem.ely.by/skins/{quote(name)}.png'
        with requests.get(url, allow_redirects=False, timeout=(5, 10), stream=True) as response:
            location = response.headers.get('Location', '')
            # Ely.by returns an HTTP redirect; fetch the same resource over HTTPS.
            if not re.fullmatch(r'https?://ely\.by/storage/skins/[0-9a-f]{32,64}\.png', location):
                return None
        with requests.get(location.replace('http:', 'https:', 1), allow_redirects=False,
                          timeout=(5, 10), stream=True) as response:
            if response.status_code != 200:
                return None
            data = bytearray()
            for block in response.iter_content(65536):
                data.extend(block)
                if len(data) > 4 * 1024**2:
                    return None
        return 'data:image/png;base64,' + base64.b64encode(face_png(data)).decode('ascii')
    except (OSError, ValueError, Image.DecompressionBombError):
        return None
