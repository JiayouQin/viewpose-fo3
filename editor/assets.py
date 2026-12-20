"""Read loose Fallout 3 files and the original game archives."""
from functools import lru_cache
import io
import struct
import time
import zlib

# PyFFI 2.2.3 still calls time.clock on modern Python.
if not hasattr(time, 'clock'):
    time.clock = time.perf_counter
from pyffi.formats.nif import NifFormat as N


@lru_cache(None)
def archive_index(path):
    with path.open('rb') as f:
        signature, version, _, flags, nd, _, _, size, _ = struct.unpack('<4s8I', f.read(36))
        if signature != b'BSA\0' or version != 104:
            raise ValueError(f'Expected a Fallout 3 BSA file at {path}')
        counts = [struct.unpack('<QII', f.read(16))[1] for _ in range(nd)]
        files = []
        for count in counts:
            directory = f.read(f.read(1)[0]).rstrip(b'\0').decode('cp1252').lower()
            for _ in range(count):
                files.append((directory, *struct.unpack('<QII', f.read(16))[1:]))
        return {d+'/'+name.decode('cp1252').lower(): (path, flags, n, o)
                for (d,n,o), name in zip(files, f.read(size).split(b'\0'))}


def loose_path(root, key):
    path = root
    for part in key.split('/'):
        if not path.is_dir():
            return None
        path = next((p for p in path.iterdir() if p.name.lower() == part), None)
        if not path:
            return None
    return path if path.is_file() else None


def stream(key, *, archive_only=False, game=None):
    """Use game= for standalone archive reads, without starting the editor."""
    texture_root = None
    if game is None:
        from project import PROFILE
        game = PROFILE['game']
        archive_only = archive_only or PROFILE['archive_only']
        texture_root = PROFILE.get('texture_root')
    data = game / 'Data'
    key = key.lower().replace('\\', '/').strip('/')
    kind, _, _ = key.partition('/')
    if kind not in ('textures', 'meshes') or any(x in ('.', '..', '') or ':' in x for x in key.split('/')):
        raise ValueError(f'Invalid game asset path {key!r}')
    if not archive_only:
        if kind == 'textures' and texture_root:
            file = loose_path(texture_root, key)
            if file:
                return io.BytesIO(file.read_bytes())
        file = loose_path(data, key)
        if file:
            return io.BytesIO(file.read_bytes())
    assets = archive_index(data / f'Fallout - {kind.title()}.bsa')
    folder, name = key.rsplit('/', 1)
    path, flags, n, offset = assets[folder.replace('/', '\\') + '/' + name]
    with path.open('rb') as f:
        f.seek(offset)
        raw = f.read(n & 0x3fffffff)
    if flags & 256:
        raw = raw[raw[0]+1:]
    if bool(flags & 4) != bool(n & 0x40000000):
        raw = zlib.decompress(raw[4:])
    return io.BytesIO(raw)


def read_nif(source):
    obj = N.Data()
    obj.read(source)
    return obj


def nif(key, *, archive_only=False):
    return read_nif(stream('meshes/' + key, archive_only=archive_only))
