"""Load the local Fallout 3 rifle and animation template for the sample."""
from hashlib import sha256
import io
from pathlib import Path

from assets import N, read_nif, stream

HERE = Path(__file__).resolve().parent
RIFLE = Path('Meshes/Weapons/2HandAutomatic/AssaultRifle.NIF')
KF = Path('Meshes/Characters/_1stperson/2haReloadE.kf')
STOCK = 'cadc0541b1f46e01ca977fbd59cdd3f7b96d4c9d7f64cefb6eb570d673a30d58'


def kf_template(game: Path) -> bytes:
    """Both reload variants occupy the same first-person ReloadE group."""
    return stream(KF.as_posix(), archive_only=True, game=game).getvalue()


def append_node(data, raw, parent, added):
    """Retain vanilla block indices, texture swaps and visibility controller bytes."""
    header = data.header
    source = io.BytesIO(raw)
    source.seek(header.get_size(data=data))
    blocks = [source.read(size) for size in header.block_size]
    types = {type(b): i for b, i in zip(data.blocks, header.block_type_index)}
    data._block_index_dct = {b: i for i, b in enumerate([*data.blocks, *added])}
    data._string_list = list(header.strings)
    for block in added:
        name = getattr(block, 'name', b'')
        if name and name not in data._string_list:
            data._string_list.append(name)
    header.num_strings = len(data._string_list)
    header.max_string_length = max(map(len, data._string_list))
    header.strings.update_size()
    for i, name in enumerate(data._string_list):
        header.strings[i] = name
    header.num_blocks += len(added)
    header.block_size.update_size()
    header.block_type_index.update_size()
    blocks.extend([None] * len(added))
    for block in [parent, *added]:
        i = data._block_index_dct[block]
        out = io.BytesIO()
        block.write(out, data)
        blocks[i] = out.getvalue()
        header.block_type_index[i] = types[type(block)]
        header.block_size[i] = len(blocks[i])
    out = io.BytesIO()
    header.write(out, data)
    return out.getvalue() + b''.join(blocks) + source.read()


def rifle(game: Path, empty: bool) -> bytes:
    raw = stream(RIFLE.as_posix(), archive_only=True, game=game).getvalue()
    if sha256(raw).hexdigest() != STOCK:
        raise ValueError(f'Unexpected version of {RIFLE} in Fallout - Meshes.bsa')
    if not empty:
        return raw

    # Clone the complete magazine branch, including its own transform and
    # visibility controllers. Only the empty reload needs a second magazine.
    data = read_nif(io.BytesIO(raw))
    root = data.roots[0]
    copy = read_nif(io.BytesIO(raw))
    drop, = (n for n in copy.roots[0].children if n and n.name == b'##Magazine')
    drop.name = b'##VPDrop'
    drop.children[0].name = b'##VPDrop:0'
    drop.flags |= 1
    visibility, = (c for c in drop.get_controllers() if isinstance(c, N.NiVisController))
    visibility.interpolator.bool_value = False
    for key in visibility.interpolator.data.data.keys:
        key.value = 0
    root.add_child(drop)
    return append_node(data, raw, root, list(drop.tree()))


def prepare_sample(game: Path, workspace: Path, *, empty=False) -> tuple[Path, Path]:
    """Open the read-only example in a workspace, without installing anything."""
    raw = rifle(game, empty)
    mesh = workspace / 'sample' / sha256(raw).hexdigest()[:16] / RIFLE.name
    mesh.parent.mkdir(parents=True, exist_ok=True)
    if not mesh.exists():
        with mesh.open('xb') as out:
            out.write(raw)
    elif mesh.read_bytes() != raw:
        raise ValueError(f'Generated file has been modified. Move it first: {mesh}')
    return HERE / ('ReloadEmpty.vpc' if empty else 'Reload.vpc'), mesh


def destination(root, relative):
    """Match the existing path spelling on a case-sensitive host."""
    path = root
    for part in relative.parts:
        if path.exists() and not path.is_dir():
            raise FileExistsError(f'Expected a directory at {path}')
        entries = path.iterdir() if path.is_dir() else ()
        matches = [p for p in entries if p.name.casefold() == part.casefold()]
        if len(matches) > 1:
            raise ValueError(f'Ambiguous path for {path / part}')
        path = matches[0] if matches else path / part
        if path.is_symlink():
            raise ValueError(f'Refusing to export through a link at {path}')
    return path


def write_export(root: Path, kf: bytes, mesh: Path):
    """Create native game paths in an export directory without overwriting files."""
    if root.is_symlink():
        raise ValueError(f'Refusing to export through a link at {root}')
    files = {KF: kf}
    raw = mesh.read_bytes()
    if sha256(raw).hexdigest() != STOCK:
        files[RIFLE] = raw
    pending = {}
    for relative, raw in files.items():
        path = destination(root, Path('Data') / relative)
        if path.exists():
            if not path.is_file() or path.read_bytes() != raw:
                raise FileExistsError(f'Existing file differs, use a clean staging folder: {path}')
        else:
            pending[path] = raw
    created = []
    try:
        for path, raw in pending.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('xb') as out:
                created.append(path)
                out.write(raw)
    except BaseException:
        for path in reversed(created):
            path.unlink(missing_ok=True)
        raise
