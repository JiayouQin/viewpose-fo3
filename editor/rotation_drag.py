"""Viewport rotation controls, independent of numeric key entry and playback."""
import warnings

import numpy as np
from scipy.spatial.transform import Rotation

from interpolation import nearest_zxy


class LocalRotation:
    def __init__(self, values, axis):
        self.position = list(values[:3])
        self.previous = np.asarray(values[3:], dtype=float)
        self.start = Rotation.from_euler("ZXY", self.previous, degrees=True)
        self.axis = "xyz"[axis]

    def at(self, degrees):
        # Post-multiply in the joint's frame. Only Euler winding depends on
        # earlier samples. The angle is always measured from the drag start.
        target = self.start * Rotation.from_euler(self.axis, degrees, degrees=True)
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="Gimbal lock detected.*")
            angles = target.as_euler("ZXY", degrees=True)
        self.previous = nearest_zxy(angles, self.previous)
        return self.position + self.previous.tolist()


def draw_pivot(canvas, view, bone, label, handles, color, bg):
    """Distinguish the actual joint from the movable screen-space controls."""
    x, y, z = view.project(view.bones[bone][None, :3, 3])[0]
    left, top, width, height = view.rect
    right, bottom = left + width, top + height
    if not (-1 < z < 1 and left <= x < right and top <= y < bottom):
        canvas.create_text(left+10, top+10, text=f"{label} pivot off screen",
                           anchor="nw", fill=color, tags="gizmo")
        return
    hx, hy = handles[0][:2]
    if np.hypot(x-hx, y-hy) > 28:
        canvas.create_line(hx, hy, x, y, fill=color, dash=(3, 5), tags="gizmo")
    for ink, stroke in ((bg, 5), (color, 2)):
        canvas.create_oval(x-9, y-9, x+9, y+9, outline=ink, width=stroke, tags="gizmo")
    canvas.create_oval(x-2, y-2, x+2, y+2, fill=color, outline=bg, tags="gizmo")
    # Put the caption on the less crowded side of the joint.
    shift = 20 if y < top+32 or (y < bottom-32 and hy <= y) else -20
    side = 1 if x < left+width/2 else -1
    anchor = "w" if side == 1 else "e"
    for offset, ink in ((1, bg), (0, color)):
        canvas.create_text(x+side*12+offset, y+shift+offset, text=f"{label} pivot",
                           anchor=anchor, fill=ink, tags="gizmo")
