"""Fabric and Quilt content. Modrinth search → required dependencies → checked jars."""
import json
from pathlib import Path
import re
import threading

from downloads import get_json, inside, download, write_json


API = 'https://api.modrinth.com/v2'


def mod_id(value: str) -> str:
    if not re.fullmatch('[a-zA-Z0-9]{1,32}', value):
        raise ValueError('Некорректный идентификатор мода.')
    return value


def search(version: str, query: str, loader: str) -> list:
    facets = [['project_type:mod'], ['categories:' + loader], ['client_side!=unsupported'], ['versions:' + version]]
    results = get_json(f'{API}/search', facets=json.dumps(facets), query=query[:100], limit=24)
    return [{'id': m['project_id'], 'name': m['title'], 'author': m['author'],
             'icon': m['icon_url'], 'description': m['description']} for m in results['hits']]


def records(folder: Path) -> dict:
    path = folder / 'sayori-mods.json'
    return json.loads(path.read_text('utf-8')) if path.exists() else {}


def installed(folder: Path) -> list:
    known = records(folder)
    result = []
    for path in (folder / 'mods').glob('*'):
        if not path.is_file() or not path.name.lower().endswith(('.jar', '.jar.disabled')):
            continue
        name = path.name.removesuffix('.disabled')
        result.append({'file': path.name, 'enabled': path.name == name,
                       'bytes': path.stat().st_size, 'id': known.get(name, '')})
    return sorted(result, key=lambda row: row['file'].lower())


def toggle(folder: Path, filename: str) -> None:
    if not any(item['file'] == filename for item in installed(folder)):
        raise ValueError('Файл мода не найден.')
    path = inside(folder / 'mods', filename)
    new = path.with_suffix('') if path.suffix == '.disabled' else path.with_name(filename + '.disabled')
    if new.exists():
        raise ValueError('В папке уже есть вторая копия мода.')
    path.rename(new)


def install(folder: Path, version: str, project: str, loader: str) -> list:
    """Resolve the whole tree first. Never overwrite jars the user put there."""
    known = records(folder)
    present = {item['id']: item['enabled'] for item in installed(folder) if item['id']}
    plan = {}
    seen = set()

    def resolve(pid, pin=None):
        if pid in seen or present.get(pid):
            return
        if pid in present:
            raise ValueError('Нужный мод отключён. Включите его в списке установленных.')
        if len(seen) >= 48:
            raise ValueError('Слишком много зависимостей мода.')
        if pin:
            build = get_json(f'{API}/version/{mod_id(pin)}')
            pid = pid or build['project_id']
        else:
            choices = get_json(f'{API}/project/{mod_id(pid)}/version',
                               loaders=json.dumps([loader]), game_versions=json.dumps([version]))
            build = next((v for v in choices if v['version_type'] == 'release'), choices[0] if choices else None)
        if (not build or build['project_id'] != pid or version not in build['game_versions']
                or loader not in build['loaders']):
            raise ValueError(f'Нет совместимой версии {pid} для {loader.title()} {version}.')
        seen.add(pid)
        for dep in build['dependencies']:
            if dep['dependency_type'] == 'required':
                resolve(dep.get('project_id'), dep.get('version_id'))
        jars = [f for f in build['files'] if f['filename'].endswith('.jar')]
        if not jars:
            raise ValueError('Проект не содержит JAR для установки.')
        file = next((f for f in jars if f['primary']), jars[0])
        name = file['filename']
        if Path(name).name != name or not file['url'].startswith('https://cdn.modrinth.com/data/'):
            raise ValueError('Неизвестный источник файла мода.')
        path = inside(folder / 'mods', name)
        if path in plan or path.exists() or path.with_suffix('.jar.disabled').exists():
            raise ValueError(f'Уже есть файл {name}.')
        plan[path] = (pid, {'url': file['url'], 'size': file['size'], 'sha512': file['hashes']['sha512']})

    resolve(mod_id(project))
    for path, (pid, meta) in plan.items():
        download(path, meta, threading.Event())
        known[path.name] = pid
        write_json(folder / 'sayori-mods.json', known)
    return [path.name for path in plan]
