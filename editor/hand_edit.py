"""Rig-space hand gestures and their sparse, editable arm constraints."""
import numpy as np
from scipy.spatial.transform import Rotation

import hand_ik
from parts import names

_BONES = ('Hand', 'Forearm', 'UpperArm', 'Clavicle', 'ForeTwist')
CHAINS = {}
NEUTRAL = {}
for side, roll in (('L', hand_ik.LEFT_WRIST_ROLL), ('R', hand_ik.RIGHT_WRIST_ROLL)):
    chain = tuple(names.index(f'Bip01 {side} {bone}'.encode()) for bone in _BONES)
    CHAINS[chain[0]] = chain
    NEUTRAL[chain[0]] = roll


def members(hand, pin=False):
    wrist, elbow, shoulder, _, cuff = CHAINS[hand]
    return {wrist, elbow, shoulder, cuff} | ({1} if pin else set())


class Targets(dict):
    """Only explicit IK keys own their arm support nodes. Old poses stay ordinary."""
    def __init__(self, data, arms):
        super().__init__(data)
        self.arms = {h: pin for h, pin in arms.items() if members(h, pin) <= self.keys()}


def groups(data):
    return getattr(data, 'arms', {})


def subset(data, ids):
    return Targets({i: m for i, m in data.items() if i in ids}, groups(data))


def merged(existing, data):
    # Editing a support node directly takes it out of the IK group, while
    # keying an unchanged whole pose should preserve the existing constraint.
    arms = dict(groups(existing))
    for h, pin in groups(existing).items():
        if any(not np.allclose(existing[i], data[i], rtol=0, atol=1e-9)
               for i in members(h, pin) & data.keys()):
            del arms[h]
    return Targets({**existing, **data}, {**arms, **groups(data)})


class Gesture:
    """Every drag event starts from the same skeleton, including both-hand edits."""
    def __init__(self, hands, base, children, pin=False):
        self.pivot = hands[0]
        self.base = base
        self.children = children
        self.arms = {h: pin and names[h] == b'Bip01 R Hand' for h in hands}
        self.previous = {}
        self.limited = False

    def edit(self, goal, swivel=0, fit=False):
        delta = goal @ np.linalg.inv(self.base[self.pivot])
        return self.place({h: delta @ self.base[h] for h in self.arms}, swivel, fit)

    def place(self, goals, swivel=0, fit=False):
        out = {}
        self.limited = False
        for h, pin in self.arms.items():
            ids = CHAINS[h]
            arm = np.array([self.base[i] for i in ids])
            target = goals[h]
            if fit:
                # Align imported off-axis sleeve frames, retaining the existing arm size.
                arm = hand_ik.interpolate(arm, hand_ik.parameters(arm)[0], NEUTRAL[h])
            solved = hand_ik.solve(arm, target, swivel, previous=self.previous.get(h))
            self.previous[h] = solved
            self.limited |= np.linalg.norm(solved[0, :3, 3] - target[:3, 3]) > 1e-6
            for i, m in zip(ids, solved):
                if i != ids[3]:
                    out[i] = m
            # Local fingers already inherit this motion. Only move absolute pins.
            shift = solved[0] @ np.linalg.inv(self.base[h])
            for i in self.children[h]:
                out[i] = shift @ self.base[i]
            if pin:
                out[1] = self.base[1]
        return Targets(out, self.arms)


class Spans(dict):
    """IK parameters are compiled on commit and never create timeline keys."""
    def __init__(self):
        super().__init__()
        self.intervals = {}

    def prepare(self, stamps, source):
        for h in CHAINS:
            ids = members(h)
            keys = {x for x, (_, data) in stamps.items() if h in groups(data)}
            if not keys:
                continue
            # A separately authored elbow or sleeve key splits the solve. Never
            # override a manual channel, even when it lies between hand keys.
            segments = [{(row[0][0], row[1][0]) for _, row in self[i]} |
                        {(row[1][0], row[2][0]) for _, row in self[i]} for i in ids]
            common = set.intersection(*segments)
            cache = {}
            def params(x):
                if x not in cache:
                    pose = stamps.get(x, (None, {}))[1]
                    # The clavicle stays in the source hierarchy.
                    arm = np.array([np.eye(4) if i == CHAINS[h][3] else
                                    pose[i] if i in pose else source(x)[i]
                                    for i in CHAINS[h]])
                    lengths, roll = hand_ik.parameters(arm)
                    if min(lengths) <= 1e-9:
                        return None
                    # Some imported poses have non-axial sleeve binds. Keep
                    # their small residuals continuous through the exact key.
                    aligned = hand_ik.interpolate(arm, lengths, roll)
                    residual = np.linalg.solve(aligned, arm)
                    rot = Rotation.from_matrix(residual[:, :3, :3]).as_rotvec()
                    cache[x] = np.r_[lengths, roll, rot.ravel(), residual[4, :3, 3]]
                return cache[x]
            intervals = []
            for a, b in sorted(common):
                if a >= b or (a not in keys and b not in keys):
                    continue
                first, last = params(a), params(b)
                if first is None or last is None:
                    continue
                change = last - first
                change[2] = (change[2] + 180) % 360 - 180
                intervals.append((a, b, first, change))
            self.intervals[h] = intervals

    def constrain(self, t, out):
        for h, intervals in self.intervals.items():
            for a, b, start, change in intervals:
                if not a < t < b:
                    continue
                chain = CHAINS[h]
                if not all(names[i] in out for i in members(h)):
                    break
                p = start + (t-a)/(b-a) * change
                arm = [out[names[i]] if i != chain[3] else np.eye(4) for i in chain]
                solved = hand_ik.interpolate(arm, p[:2], p[2])
                if np.max(np.abs(p[3:])) > 1e-9:
                    shift = solved[4, :3, :3] @ p[-3:]
                    solved[4, :3, 3] += shift
                    residual = Rotation.from_rotvec(p[3:-3].reshape(5, 3)).as_matrix()
                    solved[:, :3, :3] = solved[:, :3, :3] @ residual
                for i, m in zip(chain, solved):
                    if i != chain[3]:
                        out[names[i]] = m
                break
