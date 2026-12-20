"""Bake camera-space editor poses back into a Fallout 3 controller sequence."""
import io
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from assets import N, read_nif
from export_clip import sample_editor


def _retime(seq, milliseconds):
    """Retain the sequence name, start, frequency, cycle type and event strings."""
    start = seq.start_time
    span = seq.stop_time - start
    if not np.isfinite(span) or span <= 0 or milliseconds <= 0:
        raise ValueError('The source and edited animations need a positive duration.')
    if round(span * 1000) == milliseconds:
        return
    factor = milliseconds / (span * 1000)

    def rescale(t):
        return start + (t - start) * factor

    # Controller links may share interpolators or data. Scale each only once.
    seen = set()
    for obj in seq.tree():
        if id(obj) in seen:
            continue
        seen.add(id(obj))
        if isinstance(obj, N.NiTextKeyExtraData):
            for key in obj.text_keys:
                key.time = rescale(key.time)
        elif isinstance(obj, N.NiBSplineInterpolator):
            obj.start_time = rescale(obj.start_time)
            obj.stop_time = rescale(obj.stop_time)
        elif isinstance(obj, N.NiKeyframeData):
            for key in obj.quaternion_keys:
                key.time = rescale(key.time)
            for group in (obj.translations, obj.scales, *obj.xyz_rotations):
                for key in group.keys:
                    key.time = rescale(key.time)
        elif hasattr(getattr(obj, 'data', None), 'keys'):
            for key in obj.data.keys:
                key.time = rescale(key.time)
    seq.stop_time = rescale(seq.stop_time)


def _link(seq, name, kind):
    existing = [b for b in seq.controlled_blocks
                if b.get_node_name() == name and b.controller_type == kind]
    if existing:
        return max(existing, key=lambda b: b.priority)
    block = seq.add_controlled_block()
    block.node_name = name
    block.controller_type = kind
    block.priority = next((b.priority for b in seq.controlled_blocks
                           if b.get_node_name() == b'Weapon'), 90)
    return block


def _transform(block, times, local):
    """Linear translation and shortest-arc quaternion keys in native parent space."""
    old = block.interpolator
    interp = N.NiTransformInterpolator()
    data = N.NiTransformData()
    interp.data = data
    block.interpolator = interp
    unset = float(np.finfo('f4').min)
    interp.scale = getattr(old, 'scale', unset)
    if isinstance(old, N.NiTransformInterpolator) and old.data and old.data.scales.num_keys:
        data.scales = old.data.scales
    elif isinstance(old, N.NiBSplineTransformInterpolator) and list(old.get_scales()):
        raise ValueError('Animated spline scale needs a native scale track before export.')

    positions = local[:, :3, 3]
    if np.max(np.abs(positions - positions[0])) < 1e-5:
        interp.translation.x, interp.translation.y, interp.translation.z = map(float, positions[0])
    else:
        interp.translation.x = interp.translation.y = interp.translation.z = unset
        track = data.translations
        track.interpolation = N.KeyType.LINEARKEY
        track.num_keys = len(times)
        track.keys.update_size()
        for key, time, pos in zip(track.keys, times, positions):
            key.time = float(time)
            key.value.x, key.value.y, key.value.z = map(float, pos)

    rotations = Rotation.from_matrix(local[:, :3, :3]).as_quat()
    flip = np.sum(rotations[:-1]*rotations[1:], axis=1) < 0
    rotations[1:] *= np.cumprod(np.where(flip, -1, 1))[:, None]
    q = interp.rotation
    if np.max(np.abs(rotations - rotations[0])) < 1e-6:
        q.x, q.y, q.z, q.w = map(float, rotations[0])
    else:
        q.x = q.y = q.z = q.w = unset
        data.rotation_type = N.KeyType.LINEARKEY
        data.num_rotation_keys = len(times)
        data.quaternion_keys.update_size()
        for key, time, quat in zip(data.quaternion_keys, times, rotations):
            key.time = float(time)
            q = key.value
            q.x, q.y, q.z, q.w = map(float, quat)
    if not (data.num_rotation_keys or data.translations.num_keys or data.scales.num_keys):
        interp.data = None


def _visibility(seq, names, events):
    from viewport import model_visibility

    tracks = {}
    for phase, index, visible in events:
        t = float(np.float32(seq.start_time + phase*(seq.stop_time-seq.start_time)))
        tracks.setdefault(names[index], {})[t] = visible
    for name, values in tracks.items():
        values.setdefault(float(np.float32(seq.start_time)), model_visibility().get(name, True))
        values.setdefault(float(np.float32(seq.stop_time)), values[max(values)])
        interp = N.NiBoolInterpolator()
        interp.bool_value = bool(values[min(values)])
        interp.data = N.NiBoolData()
        group = interp.data.data
        group.num_keys = len(values)
        group.interpolation = N.KeyType.CONSTKEY
        group.keys.update_size()
        for key, (t, state) in zip(group.keys, sorted(values.items())):
            key.time = t
            key.value = int(state)
        _link(seq, name, b'NiVisController').interpolator = interp


def bake(editor, template=None):
    """Return standalone KF bytes using the input KF or a matching game template."""
    from viewport import layout, mesh, sample_sequence

    profile = editor.PROFILE
    if template is None:
        template = profile.get('kf_template', profile['animation_path'])
    raw = template if isinstance(template, bytes) else Path(template).read_bytes()
    asset = read_nif(io.BytesIO(raw))
    if (len(asset.roots) != 1 or not isinstance(asset.roots[0], N.NiControllerSequence)
            or asset.version != 0x14020007 or asset.user_version != 11):
        raise ValueError('Choose a Fallout 3 KF with one controller sequence.')
    seq = asset.roots[0]
    if not seq.name or not seq.controlled_blocks:
        raise ValueError('Missing animation group or controllers in KF template.')
    phases, frames, events = sample_editor(editor)
    if not np.isfinite(frames).all():
        raise ValueError('Cannot export non-finite animation samples.')
    _retime(seq, editor.dur[0])
    # Two nearly coincident editor keys may address one native float timestamp.
    times = (seq.start_time + phases*(seq.stop_time-seq.start_time)).astype('<f4')
    keep = np.r_[np.diff(times) > 0, True]
    phases, frames, times = phases[keep], frames[keep], times[keep]
    if len(times) < 2:
        raise ValueError('The KF play range is too short.')
    skeleton = mesh('characters/_1stperson/skeleton.nif')
    base = sample_sequence(seq, skeleton, times=phases)
    names = profile['preview_clip'].names
    desired = dict(zip(names, frames.swapaxes(0, 1)))
    # Editing can detach Weapon from the right hand or attach parts to another
    # hand. Bake those constraints through the native hierarchy, including
    # intermediate mesh nodes without animation tracks.
    parents = layout().copy()
    parents[b'Weapon'] = b'Bip01 R Hand'
    world = {}
    for name, parent in parents.items():
        if parent is None:
            world[name] = base[name]
            continue
        original = np.linalg.solve(base[parent], base[name])
        if name not in desired:
            world[name] = world[parent] @ original
            continue
        target = base[b'Camera1st'] @ desired[name]
        world[name] = target
        local = np.linalg.solve(world[parent], target)
        # Leave native spline channels untouched where the motion still agrees.
        if not np.allclose(local, original, rtol=1e-6, atol=1e-5):
            _transform(_link(seq, name, b'NiTransformController'), times, local)
    _visibility(seq, names, events)
    output = io.BytesIO()
    asset.write(output)
    return output.getvalue()
