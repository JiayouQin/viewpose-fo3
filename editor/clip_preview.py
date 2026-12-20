"""Read camera-space animation clips and keep edits in distinct ViewPose projects."""
from pathlib import Path
import hashlib
import math
import struct
import tempfile

import numpy as np
from scipy.spatial.transform import Rotation


def mix(a, b, u):
    delta = Rotation.from_matrix(b[..., :3, :3] @ a[..., :3, :3].swapaxes(-1, -2))
    c = a * (1-u) + b * u
    c[..., :3, :3] = Rotation.from_rotvec(delta.as_rotvec()*u).as_matrix() @ a[..., :3, :3]
    return c


class Clip:
    """The sampled animation is the immutable base, never a set of user keys."""

    def __init__(self, raw):
        if len(raw) < 20 or raw[:4] != b'VPC3':
            raise ValueError('Preview requires a camera-space VPC3 file.')
        n, count, events, self.ms = struct.unpack_from('<4I', raw, 4)
        offset = 20 + 192*n + 12*events
        if not (1 <= n <= 128 and 2 <= count <= 1024 and events <= 128
                and self.ms > 0 and len(raw) == offset + count*(1+7*n)*4):
            raise ValueError('Invalid or incomplete preview.')
        self.digest = hashlib.sha256(raw).hexdigest()
        self.names = tuple(raw[i:i+96].split(b'\0')[0] for i in range(20,20+192*n,192))
        if b'' in self.names or len(set(self.names)) != n:
            raise ValueError('Missing or duplicate animation node.')
        self.parents = {name:raw[116+192*i:212+192*i].split(b'\0')[0]
                        for i, name in enumerate(self.names)}
        self.events = {}
        for time, i, show in struct.iter_unpack('<fII', raw[20+192*n:offset]):
            if i >= n or not 0 <= time <= 1 or show not in (0,1):
                raise ValueError('Invalid visibility event.')
            self.events.setdefault(self.names[i], {})[time] = bool(show)
        self.events = {name: sorted(rows.items()) for name, rows in self.events.items()}
        samples = np.frombuffer(raw, '<f4', offset=offset).reshape(count,-1).astype(float)
        self.times = samples[:,0]
        if (not np.isfinite(samples).all() or self.times[0] != 0 or self.times[-1] != 1
                or not np.all(np.diff(self.times)>0)):
            raise ValueError('Invalid preview samples or time range.')
        q = samples[:,1:].reshape(count,n,7)
        self.frames = np.tile(np.eye(4), (count,n,1,1))
        self.frames[:,:,:3,3] = q[:,:,:3]
        self.frames[:,:,:3,:3] = Rotation.from_quat(
            q[:,:,3:].reshape(-1,4)).as_matrix().reshape(count,n,3,3)

    def sample(self, t, camera):
        j = max(1, min(len(self.times)-1, int(np.searchsorted(self.times,t))))
        a, b = self.times[j-1:j+1]
        frame = mix(self.frames[j-1], self.frames[j], float(np.clip((t-a)/(b-a),0,1)))
        return dict(zip(self.names, camera @ frame))

    def visible(self, name, t):
        return next((shown for at,shown in reversed(self.events.get(name,()))
                     if at <= t+1e-7), True)


def import_kf(asset):
    """Sample a first-person NiControllerSequence in camera coordinates."""
    from assets import N
    from export_clip import encode
    from parts import names
    from viewport import layout, mesh, sample_sequence
    if not asset.roots or not isinstance(asset.roots[0], N.NiControllerSequence):
        raise ValueError('Expected a Fallout 3 NiControllerSequence in the KF.')
    sequence = asset.roots[0]
    duration = sequence.stop_time - sequence.start_time
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError('The animation has no playable time range.')
    count = min(1024, max(2, round(duration * 60) + 1))
    skeleton = mesh('characters/_1stperson/skeleton.nif')
    frames = sample_sequence(sequence, skeleton, samples=count)
    parents = layout().copy()
    parents[b'Weapon'] = b'Bip01 R Hand'
    animated = [name for name in names[1:] if name in frames]
    events = []
    matched = False
    for block in sequence.controlled_blocks:
        name = block.get_node_name()
        if name not in frames:
            continue
        matched = True
        interp = block.interpolator
        if name in animated and isinstance(interp, N.NiBoolInterpolator):
            keys = interp.data.data.keys if interp.data else ()
            # Some KFs repeat a visibility flag on every frame.
            index = animated.index(name)
            last = bool(keys[0].value if keys else interp.bool_value)
            events.append((0., index, last))
            for key in keys:
                t = (key.time - sequence.start_time) / duration
                value = bool(key.value)
                if 0 <= t <= 1 and value != last:
                    events.append((t, index, value))
                    last = value
    if not matched:
        raise ValueError('No first-person bones or weapon nodes match the KF.')
    local = np.linalg.inv(frames[b'Camera1st'])[:,None] @ np.stack([frames[n] for n in animated],axis=1)
    return encode(animated, parents, sorted(events), np.linspace(0,1,count), local, round(duration*1000))


def stage(workspace, mesh, raw, clip, at_ms, profile):
    """Keep the source, timeline and edits outside the game and the repository."""
    digest = hashlib.sha256(mesh.read_bytes() + raw).hexdigest()
    folder = workspace / digest[:20]
    if not folder.exists():
        workspace.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=workspace) as tmp:
            path = Path(tmp)/'project'
            path.mkdir()
            (path/'Source.vpc').write_bytes(raw)
            (path/'Single.track').write_text(
                f'Railway1 {clip.ms} 300 2\n0 0 0 0 0 0 0\n1 0 0 0 0 0 0\n')
            try:
                path.rename(folder)
            except OSError:
                if not folder.is_dir():
                    raise
    if (folder/'Source.vpc').read_bytes() != raw:
        raise ValueError('The existing preview source changed. Keeping edits untouched.')
    track = (folder/'Single.track').read_text().splitlines()[0].split()
    if len(track) != 4 or track[0] != 'Railway1' or not 0 < int(track[1]) <= 0xffffffff:
        raise ValueError('Invalid working track duration.')
    clip.ms = int(track[1])
    if at_ms is None:
        at_ms = 0.
    if not math.isfinite(at_ms) or not 0 <= at_ms <= clip.ms:
        raise ValueError('Starting time is outside the clip.')
    profile.update(preview_clip=clip, preview_start=at_ms/clip.ms, source_ms=struct.unpack_from('<I',raw,16)[0])
    return folder
