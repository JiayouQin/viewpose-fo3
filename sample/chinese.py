"""Prepare the Chinese Assault Rifle example from the player's Fallout 3 archives."""
import argparse
from hashlib import sha256
import io
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
if __name__ == '__main__':
    sys.path.insert(0, str(HERE.parent / 'editor'))

from assets import N, read_nif, stream
from clip_preview import Clip

RIFLE = Path('Meshes/Weapons/2HandAutomatic/AssaultRifle.NIF')
SKELETON = Path('Meshes/Characters/_1stperson/skeleton.nif')
PLUGINS = Path('FOSE/Plugins')
CLIPS = PLUGINS / 'ViewPoseClips/Fallout3.esm/00080B'
STOCK = {
    RIFLE: 'cadc0541b1f46e01ca977fbd59cdd3f7b96d4c9d7f64cefb6eb570d673a30d58',
    SKELETON: '3fe5a3ef9718c8bff773b328c93bf6e522e85b16afd0de1b9af33cfba550b121',
}


def original(game, path):
    raw = stream(path.as_posix(), archive_only=True, game=game).getvalue()
    if sha256(raw).hexdigest() != STOCK[path]:
        raise ValueError(f'Unexpected version of {path} in Fallout - Meshes.bsa')
    return raw, read_nif(io.BytesIO(raw))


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


def skeleton(game):
    raw, data = original(game, SKELETON)
    parent, = (n for n in data.blocks if getattr(n, 'name', None) == b'Bip01 Looking')
    child, = (n for n in parent.children if n and n.name == b'Bip01 Translate')
    node = N.NiNode()
    node.name = b'FWEViewPose'
    node.flags = child.flags
    node.rotation.set_identity()
    node.scale = 1
    parent.children[list(parent.children).index(child)] = node
    node.add_child(child)
    return append_node(data, raw, parent, [node])


def inset(geometry):
    """Keep the spare magazine just inside the original when no clip is active."""
    points = np.array([vertex.as_list() for vertex in geometry.vertices])
    vertices, indices = np.unique(points.round(5), axis=0, return_inverse=True)
    indices = indices.ravel()
    triangles = indices[np.array(geometry.get_triangles())]
    a, b, c = vertices[triangles].transpose(1, 0, 2)
    normals = np.cross(b - a, c - a)
    normals /= np.linalg.norm(normals, axis=1, keepdims=True)
    offset = np.empty_like(vertices)
    for i in range(len(vertices)):
        faces = normals[(triangles == i).any(axis=1)]
        offset[i] = np.linalg.lstsq(faces, np.full(len(faces), -0.005), rcond=0.08)[0]
    for v, xyz in zip(geometry.vertices, points + offset[indices]):
        v.x, v.y, v.z = map(float, xyz)
    geometry.update_center_radius()


def rifle(game):
    raw, data = original(game, RIFLE)
    root = data.roots[0]
    # Parse a separate copy so the spare has independent shader and geometry.
    copy = read_nif(io.BytesIO(raw))
    magazine, = (n for n in copy.roots[0].children if n and n.name == b'##Magazine')
    drop = N.NiNode()
    drop.name = b'##VPDrop'
    drop.flags = magazine.flags & ~1
    drop.set_transform(magazine.get_transform())
    shape = magazine.children[0]
    shape.name = drop.name + b':0'
    inset(shape.data)
    drop.add_child(shape)
    root.add_child(drop)
    return append_node(data, raw, root, list(drop.tree()))


def prepare_sample(game: Path, workspace: Path, *, empty=False) -> tuple[Path, Path]:
    """Open the read-only example in a workspace, without installing anything."""
    raw = rifle(game)
    mesh = workspace / 'sample' / sha256(raw).hexdigest()[:16] / RIFLE.name
    mesh.parent.mkdir(parents=True, exist_ok=True)
    if not mesh.exists():
        with mesh.open('xb') as out:
            out.write(raw)
    elif mesh.read_bytes() != raw:
        raise ValueError(f'Generated file has been modified. Move it first: {mesh}')
    return HERE / ('ReloadEmpty.vpc' if empty else 'Reload.vpc'), mesh


def payload(game, clips, plugin):
    files = {RIFLE: rifle(game), SKELETON: skeleton(game)}
    for name in ('Reload.vpc', 'ReloadEmpty.vpc'):
        expected = Clip((HERE / name).read_bytes())
        raw = (clips / name).read_bytes()
        clip = Clip(raw)
        if clip.ms != expected.ms or clip.names != expected.names or clip.parents != expected.parents:
            raise ValueError(f'{name} must keep the sample duration, nodes and parents')
        files[CLIPS / name] = raw
    if plugin:
        files[PLUGINS / 'ViewPose.dll'] = plugin.read_bytes()
    return files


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
            raise ValueError(f'Refusing to install through a link at {path}')
    return path


def write_files(root, files):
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game', required=True, type=Path, help='Fallout 3 folder containing Data')
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument('--stage', type=Path, help='Create a Data folder outside the game')
    target.add_argument('--install', action='store_true', help='Write directly to the game without overwriting files')
    parser.add_argument('--plugin', type=Path, help='Include a locally built ViewPose.dll')
    parser.add_argument('--clips', default=HERE, type=Path, help='Folder with Reload.vpc and ReloadEmpty.vpc')
    args = parser.parse_args()
    game = args.game.expanduser().resolve()
    if game.name.casefold() == 'data':
        game = game.parent
    root = game if args.install else args.stage.expanduser().resolve()
    if not args.install and root.is_relative_to(game):
        parser.error('Stage outside the game folder or explicitly use --install.')
    try:
        plugin = args.plugin.expanduser() if args.plugin else None
        write_files(root, payload(game, args.clips.expanduser(), plugin))
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))
    print(f'Chinese Assault Rifle sample ready in {root / "Data"}')


if __name__ == '__main__':
    main()
