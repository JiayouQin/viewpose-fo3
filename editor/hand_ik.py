"""Analytic arm IK in a common rigid frame. No scene or editor dependencies."""
import numpy as np
from scipy.spatial.transform import Rotation


# Axial component of inverse(ForeTwist) @ Hand in the first-person bind pose.
# ForeTwist carries the cuff and wrist vertices. Forearm carries the elbow.
LEFT_WRIST_ROLL = -99.64036
RIGHT_WRIST_ROLL = 99.64036
_EPS = 1e-9


def _unit(v, fallback):
    length = np.linalg.norm(v)
    return v / length if length > _EPS else fallback


def _turn(axis, radians):
    return Rotation.from_rotvec(axis * radians).as_matrix()


def _swing(start, end, pole):
    """Shortest rotation between unit vectors, with a defined half-turn."""
    axis = np.cross(start, end)
    sine = np.linalg.norm(axis)
    if sine < _EPS:
        return np.eye(3) if start @ end > 0 else _turn(pole, np.pi)
    return _turn(axis / sine, np.arctan2(sine, start @ end))


def _roll(relative, fallback=0.0):
    """Extract local X twist independently of the two wrist swing axes."""
    x, _, _, w = Rotation.from_matrix(relative).as_quat()
    # When X points exactly backwards the split is ambiguous.
    if np.hypot(x, w) < _EPS:
        return fallback
    return np.arctan2(2 * x * w, w * w - x * x)


def _frame(direction, normal):
    # Both link directions lie in the elbow plane, including at full reach.
    return np.column_stack((direction, np.cross(normal, direction), normal))


def _aligned(bone, direction):
    """Point local X along a link without adding any axial rotation."""
    return _swing(bone[:3, 0], direction, bone[:3, 1]) @ bone[:3, :3]


def parameters(arm):
    """Return ((upper length, forearm length), wrist roll in degrees)."""
    hand, fore, upper, _, cuff = np.asarray(arm, dtype=float)
    u = fore[:3, 3] - upper[:3, 3]
    f = hand[:3, 3] - fore[:3, 3]
    distal = _aligned(cuff, _unit(f, fore[:3, 0]))
    return (np.linalg.norm(u), np.linalg.norm(f)), np.rad2deg(_roll(distal.T @ hand[:3, :3]))


def interpolate(arm, lengths, wrist_roll):
    """Repair an independently interpolated pose using the sampled elbow as pole.

    The caller supplies the desired link lengths and axial wrist offset
    (degrees) for this sample. The hand remains the target, even if the
    sampled elbow or the sleeve's orientation has drifted.
    """
    pose = np.array(arm, dtype=float, copy=True)
    wrist, elbow, shoulder = pose[:3, :3, 3]
    reach = _unit(wrist - shoulder, pose[2, :3, 0])
    upper = _unit(elbow - shoulder, reach)
    fore = _unit(wrist - elbow, reach)
    for i, axis in ((2, upper), (1, fore), (4, fore)):
        pose[i, :3, :3] = _aligned(pose[i], axis)
    pose[4, :3, 3] = elbow
    return solve(pose, pose[0], lengths=lengths, wrist_roll=wrist_roll)


def solve(arm, goal, swivel=0.0, *, wrist_roll=None, previous=None, lengths=None):
    """Return new Hand, Forearm, UpperArm, Clavicle, ForeTwist matrices.

    arm is (5, 4, 4) in that order. goal is the hand's (4, 4) target in
    the same coordinates. Swivel rotates the elbow about shoulder-to-hand
    in degrees. lengths optionally overrides (upper arm, forearm) lengths.

    Leave wrist_roll unset to retain the source hand's axial offset. To fix
    an already twisted wrist, pass the neutral offset in degrees, e.g.
    LEFT_WRIST_ROLL. For a drag, reuse the original arm and supply the last
    result as previous to track turns through +/-180 degrees.
    """
    arm = np.asarray(arm, dtype=float)
    goal = np.asarray(goal, dtype=float)
    hand, fore, upper, _, cuff = arm
    wrist, elbow, shoulder = arm[:3, :3, 3]
    old_upper, old_fore = elbow - shoulder, wrist - elbow
    if lengths is None:
        lengths = np.linalg.norm(old_upper), np.linalg.norm(old_fore)
    a, b = lengths
    if min(a, b) <= _EPS or not np.isfinite(lengths).all():
        raise ValueError("Arm lengths must be finite and positive")

    # Transport the entire bend plane as the hand moves. Projecting a fixed
    # elbow point onto each new plane would flip it when the hand passes it.
    u = _unit(old_upper, upper[:3, 0])
    f = _unit(old_fore, fore[:3, 0])
    # At a fully folded equal-length pose the reach axis is undefined.
    # Pick one perpendicular to the upper arm so the elbow stays put.
    reach = _unit(wrist - shoulder, -upper[:3, 1])
    normal = np.cross(reach, u)
    if np.linalg.norm(normal) < _EPS:
        # A straight arm still has a hinge orientation. Both sides bend
        # towards local +Y in this skeleton.
        normal = upper[:3, 2] - reach * (reach @ upper[:3, 2])
        if np.linalg.norm(normal) < _EPS:
            normal = np.cross(reach, upper[:3, 1])
    normal /= np.linalg.norm(normal)
    pole = np.cross(normal, reach)
    delta = goal[:3, 3] - shoulder
    axis = _unit(delta, reach)
    plane = _turn(axis, np.deg2rad(swivel)) @ _swing(reach, axis, pole)
    side, hinge = plane @ pole, plane @ normal
    if previous is not None and np.linalg.norm(axis + reach) < _EPS:
        # At exactly opposite reaches the shortest rotation is ambiguous.
        # Keep the incoming hinge through this one sample of a hand drag.
        last_hinge = previous[2, :3, :3] @ upper[:3, :3].T @ normal
        side = _unit(np.cross(last_hinge, axis), side)
        hinge = np.cross(axis, side)

    # Reuse an already solved elbow. Reconstructing a straight arm from
    # rounded distances can introduce a small bend at a keyed endpoint.
    if (not swivel and np.array_equal(goal[:3, 3], wrist)
            and abs(np.linalg.norm(old_upper) - a) < _EPS
            and abs(np.linalg.norm(old_fore) - b) < _EPS):
        new_elbow, new_wrist = elbow, wrist
    else:
        # Intersection of two spheres, including the folded equal-length case.
        distance = np.clip(np.linalg.norm(delta), abs(a - b), a + b)
        if distance == a + b:
            along = a
        elif distance == abs(a - b):
            along = np.sign(a - b) * a
        else:
            along = .5 * (distance + (a - b) * (a + b) / distance)
            along = np.clip(along, -a, a)
        height = np.sqrt(max(0., (a - along) * (a + along)))
        new_elbow = shoulder + axis * along + side * height
        new_wrist = shoulder + axis * distance
    new_u = _unit(new_elbow - shoulder, u)
    new_f = _unit(new_wrist - new_elbow, f)
    upper_change = _frame(new_u, hinge) @ _frame(u, normal).T
    fore_change = _frame(new_f, hinge) @ _frame(f, normal).T

    # Measure hand roll in the distal sleeve frame. This leaves the two
    # components of wrist bend free, even when rotating a bent hand.
    # Use the geometric axis even if an imported pose has off-axis bones.
    start = _aligned(cuff, f)
    neutral = (_roll(start.T @ hand[:3, :3]) if wrist_roll is None
               else np.deg2rad(wrist_roll))
    aligned = fore_change @ start
    proximal = fore_change @ fore[:3, :3]
    reference = 0.
    if previous is not None:
        # The proximal bone gets one third of the roll. Its last orientation
        # distinguishes successive turns of the hand, including at +/-pi.
        reference = 3 * _roll(proximal.T @ previous[1, :3, :3])
    roll = _roll(aligned.T @ goal[:3, :3], neutral + reference) - neutral
    roll += 2 * np.pi * np.round((reference - roll) / (2 * np.pi))

    out = arm.copy()
    out[0] = goal
    out[0, :3, 3] = new_wrist
    out[2, :3, :3] = upper_change @ upper[:3, :3]
    out[1, :3, 3] = new_elbow
    out[1, :3, :3] = _turn(new_f, roll / 3) @ proximal
    twist_change = _turn(new_f, roll) @ fore_change
    out[4, :3, :3] = twist_change @ cuff[:3, :3]
    out[4, :3, 3] = new_elbow + twist_change @ (cuff[:3, 3] - elbow)
    return out
