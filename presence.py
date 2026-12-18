"""Discord desktop Rich Presence over local Windows IPC."""
import json
import _winapi
import msvcrt
import os
import struct
import threading
import time
import uuid

from downloads import APP_INFO


DOWNLOAD = 'https://github.com/sayori-corp/sayori-launcher/releases/latest/download/Sayori-Setup.exe'
ICON = 'https://raw.githubusercontent.com/sayori-corp/sayori-launcher/main/assets/discord.png'


def activity(phase, version, started):
    details = {'running': f'Minecraft {version}', 'preparing': 'Запускает Minecraft'}.get(phase, 'В лаунчере')
    return {
        'details': details,
        'timestamps': {'start': started},
        'assets': {'large_image': ICON, 'large_text': 'Sayori Launcher'},
        'buttons': [{'label': 'Скачать Sayori', 'url': DOWNLOAD}],
    }


def send(pipe, op, data):
    body = json.dumps(data, ensure_ascii=False).encode()
    packet = struct.pack('<II', op, len(body)) + body
    if pipe.write(packet) != len(packet):
        raise OSError('Incomplete Discord IPC write')


def available(pipe):
    return _winapi.PeekNamedPipe(msvcrt.get_osfhandle(pipe.fileno()), 0)[0]


def read_exact(pipe, size):
    data = bytearray()
    deadline = time.monotonic() + 15
    while len(data) < size:
        if time.monotonic() >= deadline:
            raise TimeoutError('Discord IPC timeout')
        if not available(pipe):
            time.sleep(.05)
            continue
        block = pipe.read(size - len(data))
        if not block:
            raise EOFError
        data.extend(block)
    return data


def receive(pipe):
    op, size = struct.unpack('<II', read_exact(pipe, 8))
    if size > 1024 * 1024 or op not in (1, 3):
        raise OSError('Discord IPC closed')
    data = json.loads(read_exact(pipe, size))
    if op == 3:
        send(pipe, 4, data)
        return {}
    if not isinstance(data, dict) or data.get('evt') == 'ERROR':
        raise ValueError('Discord rejected presence')
    return data


def wait_for(pipe, key, value):
    while receive(pipe).get(key) != value:
        pass


def connect():
    for index in range(10):
        try:
            return open(rf'\\.\pipe\discord-ipc-{index}', 'r+b', buffering=0)
        except OSError:
            continue
    raise OSError('Discord is not running')


def publish(pipe, value):
    nonce = uuid.uuid4().hex
    send(pipe, 1, {'cmd': 'SET_ACTIVITY', 'args': {'pid': os.getpid(), 'activity': value}, 'nonce': nonce})
    wait_for(pipe, 'nonce', nonce)


class Presence:
    def __init__(self, snapshot):
        self.snapshot = snapshot
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, name='Discord', daemon=True)

    def close(self):
        self.stop.set()
        self.thread.join(timeout=1)

    def run(self):
        while not self.stop.is_set():
            if self.snapshot() is None:
                self.stop.wait(2)
                continue
            try:
                with connect() as pipe:
                    send(pipe, 0, {'v': 1, 'client_id': APP_INFO['discordAppId']})
                    wait_for(pipe, 'evt', 'READY')
                    previous = None
                    while not self.stop.is_set():
                        current = self.snapshot()
                        if current is None:
                            break
                        if current != previous:
                            publish(pipe, current)
                            previous = current
                        elif available(pipe):
                            receive(pipe)
                        self.stop.wait(2)
                    publish(pipe, None)
            except (OSError, EOFError, ValueError):
                self.stop.wait(10)
