"""Bake the working timeline as a camera-space ViewPose clip."""
from pathlib import Path
import os
import struct
import tempfile

import numpy as np
from scipy.spatial.transform import Rotation


def encode(names, parents, events, times, local, duration_ms, camera_space=True):
    """Write VPC3. Names and their original runtime parents are byte strings."""
    times = np.asarray(times, dtype='<f4')
    if not camera_space or not 0 < duration_ms <= 0xffffffff:
        raise ValueError('VPC3 needs camera-space motion and a positive duration.')
    if not 1 <= len(names) <= 128 or len(set(names)) != len(names):
        raise ValueError('Expected 1–128 unique animated nodes.')
    if (not 2 <= len(times) <= 1024 or times[0] != 0 or times[-1] != 1
            or not np.all(np.diff(times) > 0)):
        raise ValueError('Expected 2–1024 increasing sample times from 0 to 1.')
    if len(events) > 128:
        raise ValueError('A clip can contain at most 128 visibility keys.')
    data = bytearray(struct.pack('<4s4I', b'VPC3', len(names), len(times), len(events), duration_ms))
    for name in names:
        parent = parents[name]
        if any(not field or len(field) >= 96 or b'\0' in field for field in (name, parent)):
            raise ValueError(f'Invalid name or parent for {name!r}.')
        data.extend(struct.pack('<96s96s', name, parent))
    for t, node, show in events:
        if not 0 <= t <= 1 or not 0 <= node < len(names) or show not in (0, 1):
            raise ValueError('Invalid visibility key.')
        data.extend(struct.pack('<fII', t, node, int(show)))

    frames = np.asarray(local)
    if frames.shape != (len(times), len(names), 4, 4):
        raise ValueError('Each sample must contain a transform for every node.')
    rows = np.empty((len(times), 1 + 7*len(names)), dtype='<f4')
    rows[:, 0] = times
    values = rows[:, 1:].reshape(len(times), len(names), 7)
    values[:, :, :3] = frames[:, :, :3, 3]
    q = Rotation.from_matrix(frames[:, :, :3, :3].reshape(-1, 3, 3)).as_quat()
    values[:, :, 3:] = q.reshape(len(times), len(names), 4)
    if not np.isfinite(rows).all():
        raise ValueError('Non-finite animation sample.')
    data.extend(rows.tobytes())
    return bytes(data)


def _events(editor, clip):
    """Resolve Show, Hide and Follow source, including imported hidden parts."""
    from visibility import at
    from viewport import model_visibility

    edits = {editor.names[i]: flags for i, flags in editor.visibility_tracks().items() if flags}
    result = []
    for index, name in enumerate(clip.names):
        source = clip.events.get(name, ())
        flags = edits.get(name)
        if not flags:
            result.extend((t, index, show) for t, show in source)
            continue
        for t in sorted(set(flags) | {t for t, _ in source}):
            mode = at(flags, t)
            if mode and t not in flags:
                continue  # The explicit override masks this source event.
            visible = clip.visible(name, t) if source else model_visibility().get(name, True)
            result.append((t, index, mode == 1 if mode else visible))
    return sorted(result, key=lambda event: event[0])


def _times(editor, clip):
    # Keep exact edit instants even between source samples. Deduplicate on the
    # float32 clock used by the player, but evaluate at the authored precision.
    keys = {np.float32(t): t for t in clip.times}
    for rows in editor.tracks.values():
        keys.update((np.float32(row[0]), row[0]) for row in rows)
    for segments in editor.stampcurves.values():
        for _, rows in segments:
            keys.update((np.float32(row[0]), row[0]) for row in rows[:3])
    for links in editor.links.values():
        keys.update((np.float32(t), t) for t in links)
    if len(keys) > 1024:
        raise ValueError('Source and edits exceed the VPC3 limit of 1024 samples.')
    # Preserve short hand movements even for sparsely sampled imports.
    if len(clip.times) < min(1024, editor.dur[0] * .06):
        count = min(1024 - len(keys), round(editor.dur[0] * .06))
        for t in np.linspace(0, 1, count + 2)[1:-1]:
            keys.setdefault(np.float32(t), t)
    return sorted(keys.values())


def bake(editor):
    """Use the same pose, arm IK and attachment evaluation as the viewport."""
    import attachment
    from multiselect import matrix
    from viewport import animation, frame_pose

    clip = editor.PROFILE['preview_clip']
    times = _times(editor, clip)
    origin = animation('Reload')[0][b'Bip01 Looking'][0]
    inverse = np.linalg.inv(origin)
    frames = np.empty((len(times), len(clip.names), 4, 4))
    for j, t in enumerate(times):
        pins, positions, rotations = editor.frame_inputs(t)
        rig = origin @ matrix(editor.sample(t, editor.tracks[0])) @ inverse
        to_scene = np.linalg.solve(rig, origin)
        locks = {name: to_scene @ pose for name, pose in pins.items()}
        bones, _ = frame_pose('Reload', t * 90, 0, rotations, positions, locks,
                              links=attachment.active(editor.links, t))
        view = np.linalg.solve(bones[b'Camera1st'], rig)
        frames[j] = view @ np.stack([bones[name] for name in clip.names])
    return encode(clip.names, clip.parents, _events(editor, clip), times, frames, editor.dur[0])


def export_dialog(editor):
    from tkinter import filedialog, messagebox

    if editor.renderer is None:
        messagebox.showerror('Export VPC', 'Load a working 3D preview first.', parent=editor.root)
        return
    source = Path(editor.PROFILE['animation_path']).resolve()
    target = filedialog.asksaveasfilename(
        parent=editor.root, title='Export animation', initialfile=source.stem + '.vpc',
        defaultextension='.vpc', filetypes=[('ViewPose clip', '*.vpc')])
    if not target:
        return
    try:
        path = Path(target).resolve()
        if path.suffix.lower() != '.vpc':
            raise ValueError('Choose a filename ending in .vpc.')
        if path in (source, (editor.plugins / 'Source.vpc').resolve()):
            raise ValueError('Choose a different filename to keep your source intact.')
        if path.is_relative_to(editor.game_data.resolve()):
            raise ValueError('Export outside the game Data folder before installing a clip.')
        if not editor.save():
            return
        editor.status.config(text='Exporting animation…', fg=editor.mint)
        editor.root.update_idletasks()
        payload = bake(editor)
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            staged = Path(tmp) / 'export.vpc'
            staged.write_bytes(payload)
            os.replace(staged, path)
        editor.status.config(text=f'Exported {path.name}', fg=editor.mint)
    except (OSError, ValueError, KeyError, np.linalg.LinAlgError) as error:
        editor.status.config(text='Export failed', fg=editor.gold)
        messagebox.showerror('Export VPC', str(error), parent=editor.root)
