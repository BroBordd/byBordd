# Copyright 2026 - Solely by BrotherBoard
# Intended for personal use only
# Bug? Feedback? Discord >> @BrotherBoard

"""
Flashback v0.5.0

Pause menu -> "Flashback" opens a window: pick how many seconds behind the
tail of __lastReplay.brp you want, then either play it in a scene viewer
(locked to the recorded scene steps, kept honest by the recorded dynamics
corrections, everything before the cut fast-forwarded) or Export BRP: a
standalone replay of just that stretch (only the scene state alive at the
cut plus the tail) written to the replays folder.

Known limits: python cannot set body velocity/rotation, so corrections are
approximated with spaz stands; the viewer steps at a fixed rate, so slow
motion (epic mode) is reported in the status line but not slowed down.
"""

plugman = dict(
    plugin_name="flashback",
    description=(
        "Pause menu -> Flashback: play or export the last seconds of the "
        "last replay."
    ),
    external_url="https://BroBordd.github.io/byBordd",
    authors=[
        {
            "name": "BrotherBoard",
            "email": "brobordd@gmail.com",
            "discord": "BrotherBoard",
            "github": "BroBordd",
        },
    ],
    version='0.5.0',
)

from bisect import bisect_left
from collections import Counter
from logging import exception
from math import asin, atan2, cos, degrees, radians, sin, sqrt, tan
from os import remove
from os.path import basename, exists, getsize, join
from random import random
from struct import pack as spack, unpack_from
from time import monotonic, strftime
from threading import Event, Thread

from _babase import get_asset_package_bucket_paths
from _bascenev1 import (
    apcollisionmeshget, apmeshget, apsoundget, aptextureget,
)
from babase import AppTimer, Plugin, app, apptimer, get_replays_dir, pushcall
from bacommon.depiction import (
    CharacterViewerDepiction, Depiction, DepictionTypeID,
)
from bascenev1 import (
    Material, SceneViewer, SpazDef, Timer, getcollisionmesh, getmesh,
    newnode, time,
)
from bascenev1 import getsound as ssound, gettexture as stex
from bauiv1 import (
    CallPartial, SpecialChar, Viewer as Base, buttonwidget,
    columnwidget, containerwidget, get_special_widget, get_string_width,
    get_virtual_screen_size, getsound,
    gettexture, imagewidget, screenmessage, textwidget,
)
from bauiv1lib.ingamemenu import InGameMenuWindow
from efro.dataclassio import dataclass_from_json, dataclass_to_json

MAXB = 96 << 20
MARK = '__brp_recap__'
KEY = 'brp_recap'


NT = {
    0: ('null', ()),
    1: ('globals', ('real_time', 'time', 'step', 'debris_friction', 'floor_reflection', 'debris_kill_height', 'camera_mode', 'happy_thoughts_mode', 'shadow_scale', 'area_of_interest_bounds', 'shadow_range', 'shadow_offset', 'shadow_ortho', 'tint', 'vr_overlay_center', 'vr_overlay_center_enabled', 'ambient_color', 'vignette_outer', 'vignette_inner', 'allow_kick_idle_players', 'slow_motion', 'paused', 'vr_camera_offset', 'use_fixed_vr_overlay', 'vr_near_clip', 'music_continuous', 'music', 'music_count', 'gravity', 'legacy_spaz_limbs')),
    2: ('sessionglobals', ('real_time', 'time', 'step')),
    3: ('prop', ('is_area_of_interest', 'reflection_scale', 'reflection', 'color_texture', 'mesh', 'light_mesh', 'sticky', 'shadow_size', 'stick_to_owner', 'mesh_scale', 'flashing', 'owner', 'materials', 'velocity', 'position', 'density', 'damping', 'body_scale', 'max_speed', 'extra_acceleration', 'gravity_scale', 'body', 'rotate', 'stickiness', 'opacity')),
    4: ('flag', ('is_area_of_interest', 'position', 'color_texture', 'lightWeight', 'color', 'materials')),
    5: ('bomb', ('is_area_of_interest', 'reflection_scale', 'reflection', 'color_texture', 'mesh', 'light_mesh', 'sticky', 'shadow_size', 'stick_to_owner', 'mesh_scale', 'flashing', 'owner', 'materials', 'velocity', 'position', 'density', 'damping', 'body_scale', 'max_speed', 'extra_acceleration', 'gravity_scale', 'body', 'fuse_length', 'rotate', 'stickiness', 'opacity')),
    6: ('explosion', ('position', 'velocity', 'radius', 'color', 'big')),
    7: ('shield', ('position', 'radius', 'hurt', 'color', 'always_show_health_bar', 'health_bar_display')),
    8: ('light', ('position', 'intensity', 'volume_intensity_scale', 'color', 'radius', 'lights_volumes', 'height_attenuated')),
    9: ('text', ('opacity', 'trail_opacity', 'project_scale', 'scale', 'position', 'text', 'big', 'trail', 'color', 'trailcolor', 'trail_project_scale', 'opacity_scales_shadow', 'h_align', 'v_align', 'h_attach', 'v_attach', 'in_world', 'tilt_translate', 'maxwidth', 'shadow', 'flatness', 'client_only', 'host_only', 'vr_depth', 'rotate', 'front')),
    10: ('animcurve', ('in', 'loop', 'times', 'values', 'offset', 'out')),
    11: ('image', ('scale', 'position', 'opacity', 'color', 'tint_color', 'tint2_color', 'fill_screen', 'has_alpha_channel', 'absolute_scale', 'tilt_translate', 'rotate', 'premultiplied', 'attach', 'texture', 'tint_texture', 'mask_texture', 'mesh_opaque', 'mesh_transparent', 'vr_depth', 'host_only', 'front', 'in_world', 'flash', 'tint3_color')),
    12: ('terrain', ('visible_in_reflections', 'affect_bg_dynamics', 'bumper', 'background', 'overlay', 'opacity', 'opacity_in_low_or_medium_quality', 'reflection', 'reflection_scale', 'lighting', 'color', 'mesh', 'color_texture', 'collision_mesh', 'materials', 'vr_only', 'position', 'rotate')),
    13: ('math', ('output', 'input1', 'input2', 'operation')),
    14: ('locator', ('position', 'visibility', 'size', 'color', 'opacity', 'draw_beauty', 'drawShadow', 'shape', 'additive')),
    15: ('player', ('position', 'playerID')),
    16: ('combine', ('input0', 'input1', 'input2', 'input3', 'output', 'size')),
    17: ('sound', ('position', 'volume', 'positional', 'music', 'loop', 'sound', 'play_group', 'play_group_cap', 'priority')),
    18: ('spaz', ('fly', 'hockey', 'roller_materials', 'extras_material', 'punch_materials', 'pickup_materials', 'materials', 'area_of_interest_radius', 'name', 'counter_text', 'mini_billboard_1_texture', 'mini_billboard_2_texture', 'mini_billboard_3_texture', 'mini_billboard_1_start_time', 'mini_billboard_1_end_time', 'mini_billboard_2_start_time', 'mini_billboard_2_end_time', 'mini_billboard_3_start_time', 'mini_billboard_3_end_time', 'billboard_texture', 'billboard_opacity', 'counter_texture', 'invincible', 'name_color', 'highlight', 'color', 'hurt', 'boxing_gloves_flashing', 'source_player', 'frozen', 'boxing_gloves', 'curse_death_time', 'shattered', 'dead', 'style', 'knockout', 'punch_power', 'punch_momentum_angular', 'punch_momentum_linear', 'damage', 'damage_smoothed', 'punch_velocity', 'is_area_of_interest', 'velocity', 'position_forward', 'position_center', 'punch_position', 'torso_position', 'position', 'hold_body', 'hold_node', 'jump_sounds', 'attack_sounds', 'impact_sounds', 'death_sounds', 'pickup_sounds', 'fall_sounds', 'color_texture', 'color_mask_texture', 'head_mesh', 'torso_mesh', 'pelvis_mesh', 'upper_arm_mesh', 'forearm_mesh', 'hand_mesh', 'upper_leg_mesh', 'lower_leg_mesh', 'toes_mesh', 'billboard_cross_out', 'jump_pressed', 'punch_pressed', 'bomb_pressed', 'run', 'fly_pressed', 'pickup_pressed', 'hold_position_pressed', 'move_left_right', 'move_up_down', 'demo_mode', 'behavior_version', 'pickup_before_hitbox', 'pickup_release_time_ms', 'spaz_def', 'use_spaz_def_color', 'use_spaz_def_highlight', 'boxing_gloves_mesh', 'boxing_gloves_color_texture', 'boxing_gloves_color', 'boxing_gloves_scale', 'team_coloring')),
    19: ('region', ('position', 'scale', 'materials', 'type')),
    20: ('scorch', ('position', 'presence', 'size', 'big', 'color')),
    21: ('flash', ('position', 'size', 'color')),
    22: ('texture_sequence', ('rate', 'input_textures', 'output_texture')),
    23: ('timedisplay', ('output', 'time2', 'time1', 'timemin', 'timemax', 'showsubseconds')),
    24: ('localdisplay', ('config', 'visible')),
    25: ('depictiondisplay', ('depiction', 'position', 'scale', 'opacity', 'attach', 'h_align', 'v_align', 'vr_depth', 'host_only', 'front', 'color_override', 'use_color_override', 'brightness', 'suffix', 'team_coloring', 'color_multiply')),
}


TIMED = {
    ('animcurve', 'offset'),
    ('spaz', 'curse_death_time'),
    ('spaz', 'mini_billboard_1_start_time'),
    ('spaz', 'mini_billboard_1_end_time'),
    ('spaz', 'mini_billboard_2_start_time'),
    ('spaz', 'mini_billboard_2_end_time'),
    ('spaz', 'mini_billboard_3_start_time'),
    ('spaz', 'mini_billboard_3_end_time'),
}


SKT = {'null', 'sessionglobals', 'localdisplay', 'depictiondisplay', 'player'}
SKIP = object()


HOV = False

BTNK = 0.925


def bfit(x, w):
    return x + w * (1 - BTNK) / 2, w * BTNK
OVT = {'image', 'text'}


def tree():
    table = {
        0: 101342, 1: 9667, 2: 3497, 3: 1072, 5: 3793, 8: 2815, 9: 5235,
        13: 3570, 17: 1383, 21: 2970, 24: 2857, 33: 1199, 63: 1494, 64: 1974,
        77: 1351, 191: 1475,
    }
    fq = [0] * 511
    pr = [0] * 511
    lf = [-1] * 511
    rt = [-1] * 511
    for i, v in table.items():
        fq[i] = v
    n = 256
    while n < 511:
        i = 0
        while pr[i] != 0:
            i += 1
        a = i
        i += 1
        while pr[i] != 0:
            i += 1
        b = i
        i += 1
        while i < n:
            if pr[i] == 0:
                if fq[a] > fq[b]:
                    if fq[i] < fq[a]:
                        a = i
                elif fq[i] < fq[b]:
                    b = i
            i += 1
        fq[n] = fq[a] + fq[b]
        pr[a] = pr[b] = n - 255
        rt[n] = a
        lf[n] = b
        n += 1
    return lf, rt


L, R = tree()


def decode(s):
    if not s:
        return b''
    if not s[0] >> 7:
        return bytes(s)
    nb = (len(s) - 1) * 8 - (s[0] & 0x0F)
    if nb < 0:
        raise ValueError('invalid huffman data')
    p = s[1:] + b'\0\0'
    o = bytearray()
    t = 0
    try:
        while t < nb:
            fl = (p[t >> 3] >> (t & 7)) & 1
            t += 1
            if fl:
                n = 510
                while True:
                    if not (p[t >> 3] >> (t & 7)) & 1:
                        if L[n] == -1:
                            break
                        n = L[n]
                    else:
                        if R[n] == -1:
                            break
                        n = R[n]
                    t += 1
                    if L[n] == -1 and R[n] == -1:
                        break
                    if t > nb:
                        raise ValueError('huffman bit overrun')
                o.append(n)
            else:
                lo = t & 7
                b = p[t >> 3]
                if lo:
                    b = (b >> lo) | (p[(t >> 3) + 1] << (8 - lo))
                o.append(b & 255)
                t += 8
    except IndexError as e:
        raise ValueError('truncated huffman data') from e
    return bytes(o)


def varint(v):
    o = bytearray()
    while v >= 0x80:
        o.append((v & 0x7F) | 0x80)
        v >>= 7
    o.append(v)
    return bytes(o)


def unvarint(b, p):
    v = sh = 0
    while True:
        x = b[p]
        p += 1
        v |= (x & 0x7F) << sh
        if not x & 0x80:
            return v, p
        sh += 7


def zz(v):
    return varint(((v << 1) ^ (v >> 31)) & 0xFFFFFFFF)


def unzz(b, p):
    v, p = unvarint(b, p)
    return (v >> 1) ^ -(v & 1), p


def header(d):
    if len(d) < 6 or unpack_from('<I', d, 0)[0] != 83749:
        raise ValueError('not a brp file')
    v = unpack_from('<H', d, 4)[0]
    if v < 44:
        raise ValueError(f'replay protocol {v} is too old (need 44+)')
    p = 6
    pk = []
    (c,) = unpack_from('<I', d, p)
    p += 4
    for _ in range(c):
        (n,) = unpack_from('<I', d, p)
        pk.append(bytes(d[p + 4 : p + 4 + n]).decode('utf-8', 'replace'))
        p += 4 + n
    if p > len(d):
        raise ValueError('truncated brp header')
    return v, True, p, pk


def records(d, p, mark=None):
    n = len(d)
    while p < n:
        l = d[p]
        q = p + 1
        if l == 254:
            if q + 2 > n:
                return
            l = unpack_from('<H', d, q)[0]
            q += 2
        elif l == 255:
            if q + 4 > n:
                return
            l = unpack_from('<I', d, q)[0]
            q += 4
        if q + l > n:
            return
        if mark is not None:
            mark[0] = q + l
        yield d[q : q + l]
        p = q + l


def cmds(raw):
    o = 1
    n = len(raw)
    while o < n:
        sz, o = unvarint(raw, o)
        if sz == 0 or o + sz > n:
            return
        yield bytes(raw[o : o + sz])
        o += sz


class Cur:
    __slots__ = ('b', 'p')

    def __init__(s, b, p=0):
        s.b = b
        s.p = p

    def i(s):
        v, s.p = unzz(s.b, s.p)
        return v

    def f(s):
        v = unpack_from('<f', s.b, s.p)[0]
        s.p += 4
        return v

    def fs(s, n):
        v = unpack_from(f'<{n}f', s.b, s.p)
        s.p += 4 * n
        return v

    def s(s):
        n = s.i()
        if n < 0 or s.p + n > len(s.b):
            raise ValueError('bad string')
        v = bytes(s.b[s.p : s.p + n]).decode('utf-8', 'replace')
        s.p += n
        return v


ATTR = {
    21: ('f', None), 22: ('i', 'int'), 23: ('i', 'bool'), 24: ('fs', None),
    25: ('is', None), 26: ('s', None), 27: ('i', 'node'), 28: ('null', 'node'),
    29: ('ids', 'node'), 32: ('ids', 'mat'), 33: ('i', 'tex'),
    34: ('null', 'tex'), 35: ('ids', 'tex'), 36: ('i', 'snd'),
    37: ('null', 'snd'), 38: ('ids', 'snd'), 39: ('i', 'mesh'),
    40: ('null', 'mesh'), 41: ('ids', 'mesh'), 42: ('i', 'cm'),
    43: ('null', 'cm'), 44: ('ids', 'cm'), 63: ('i', 'spaz'),
    64: ('null', 'spaz'), 71: ('i', 'dep'), 72: ('null', 'dep'),
}

INTS = {
    0: 1, 1: 1, 2: 2, 3: 1, 4: 3, 5: 1, 6: 1, 7: 1, 8: 2, 9: 1, 12: 1,
    14: 1, 16: 1, 18: 1, 19: 4, 56: 4, 57: 4, 58: 4, 59: 4, 62: 1, 65: 2, 70: 1,
}


def parse(c):
    op = c[0]
    r = Cur(c, 1)
    k = ATTR.get(op)
    if k:
        node = r.i()
        at = r.i()
        shape, ref = k
        if shape == 'f':
            v = r.f()
        elif shape == 'i':
            v = r.i()
        elif shape == 'fs':
            v = r.fs(r.i())
        elif shape in ('is', 'ids'):
            v = tuple(r.i() for _ in range(r.i()))
        elif shape == 's':
            v = r.s()
        else:
            v = None
        return op, (node, at, shape, ref, v)
    if op in INTS:
        return op, tuple(r.i() for _ in range(INTS[op]))
    if op == 49:
        if len(c) < 2:
            raise ValueError('short correction')
        return op, (c[1], bytes(c[2:]))
    if op in (10, 20):
        a = r.i()
        n = r.i()
        if n < 1 or n > 10000 or r.p + n > len(c):
            raise ValueError('bad blob')
        return op, (a, bytes(c[r.p : r.p + n]))
    if op in (11, 13, 15, 17, 55, 61, 69):
        a = r.i()
        b = r.i()
        return op, (a, b, r.s())
    if op == 66:
        h = [r.i() for _ in range(12)]
        n = h[11]
        if n < 0 or n > 10000:
            raise ValueError('bad curve')
        times = [r.i() for _ in range(n)]
        return op, (h, times, list(r.fs(n)))
    return op, None


def skipv(cmd, r):
    r.i()
    shape = ATTR[cmd][0]
    if shape == 'f':
        r.p += 4
    elif shape in ('i',):
        r.i()
    elif shape == 'fs':
        n = r.i()
        r.p += 4 * n
    elif shape in ('is', 'ids'):
        for _ in range(r.i()):
            r.i()
    elif shape == 's':
        n = r.i()
        r.p += n


def expand(c):
    r = Cur(c, 1)
    if c[0] == 67:
        pre, sc, post = r.i(), r.i(), r.i()
        yield b'\x00' + zz(pre)
        yield b'\x41' + zz(sc) + zz(post)
        return
    sc, ty, i, cnt = r.i(), r.i(), r.i(), r.i()
    if cnt < 0 or cnt > 1000:
        raise ValueError('corrupt packed command')
    yield b'\x04' + zz(sc) + zz(ty) + zz(i)
    for _ in range(cnt):
        cmd = c[r.p]
        r.p += 1
        st = r.p
        skipv(cmd, r)
        yield bytes([cmd]) + zz(i) + c[st : r.p]
    if r.p != len(c):
        raise ValueError('corrupt packed command')
    yield b'\x05' + zz(i)


CAR = {
    0: 0, 1: 0, 8: 0, 9: 0, 10: 0, 11: 0, 16: 0, 17: 0, 18: 0, 19: 0,
    2: 1, 3: 1, 12: 1, 13: 1, 14: 1, 15: 1,
    4: 1, 5: 1, 6: 2, 7: 2,
}

CNM = {
    2: 'they_have_material', 3: 'they_dont_have_material',
    10: 'they_are_same_node_as_us', 11: 'they_are_different_node_than_us',
    12: 'we_are_younger_than', 13: 'we_are_older_than',
    14: 'they_are_younger_than', 15: 'they_are_older_than',
    18: 'eval_colliding', 19: 'eval_not_colliding',
}
OPMODE = {1: 'and', 2: 'or', 3: 'xor'}
PAT = {
    0: 'collide', 1: 'use_node_collide', 2: 'physical', 3: 'friction',
    4: 'stiffness', 5: 'damping', 6: 'bounce',
}


MSG = {
    0: ('flash', ''), 1: ('celebrate', 'i'), 2: ('celebrate_l', 'i'),
    3: ('celebrate_r', 'i'), 4: ('impulse', 'fffffffffifff'),
    5: ('kick_back', 'fffffff'), 6: ('knockout', 'f'),
    7: ('hurt_sound', ''), 8: ('picked_up', ''), 9: ('jump_sound', ''),
    10: ('attack_sound', ''), 11: ('scream_sound', ''),
    12: ('stand', 'ffff'), 13: ('footing', 'c'),
}


def cnd(b, p, mat):
    om = unpack_from('b', b, p)[0]
    p += 1
    if om == 0:
        cd = unpack_from('b', b, p)[0]
        p += 1
        argc = CAR.get(cd)
        if argc is None:
            raise ValueError(f'unknown condition {cd}')
        vals = []
        for _ in range(argc):
            vals.append(unpack_from('>i', b, p)[0])
            p += 4
        nm = CNM.get(cd)
        if nm is None:
            raise ValueError(f'condition {cd} has no python form')
        if cd in (2, 3):
            m = mat(vals[0])
            if m is None:
                raise KeyError(f'material {vals[0]}')
            return (nm, m), p
        return (nm, *vals), p
    if om not in OPMODE:
        raise ValueError(f'bad condition opmode {om}')
    left, p = cnd(b, p, mat)
    right, p = cnd(b, p, mat)
    return (left, OPMODE[om], right), p


def dmsg(b, p=0):
    t = unpack_from('B', b, p)[0]
    p += 1
    if t not in MSG:
        raise ValueError(f'unknown node message {t}')
    name, fmt = MSG[t]
    args = []
    for f in fmt:
        if f == 'I':
            args.append(unpack_from('>i', b, p)[0])
            p += 4
        elif f == 'i':
            args.append(unpack_from('>h', b, p)[0])
            p += 2
        elif f in 'cb':
            args.append(unpack_from('b', b, p)[0])
            p += 1
        elif f == 'F':
            args.append(unpack_from('<f', b, p)[0])
            p += 4
        elif f == 'f':
            args.append(unpack_from('>e', b, p)[0])
            p += 2
        else:
            raise ValueError(f'bad message format {f}')
    return name, tuple(args), p


def dcomp(b, mat):
    p = 0
    cond = None
    if b[p]:
        cond, p = cnd(b, p + 1, mat)
    else:
        p += 1
    n = unpack_from('>i', b, p)[0]
    p += 4
    if n < 0 or n > 1000:
        raise ValueError('bad action count')
    acts = []
    for _ in range(n):
        t = unpack_from('b', b, p)[0]
        p += 1
        if t == 0:
            flags = b[p]
            p += 1
            size = unpack_from('>i', b, p)[0]
            p += 4
            if size < 1 or p + size > len(b):
                raise ValueError('bad message action')
            name, args, ex = dmsg(bytes(b[p:p + size]))
            p += size
            acts.append((
                'message',
                'their_node' if flags & 1 else 'our_node',
                'at_disconnect' if flags & 2 else 'at_connect',
                name, *args,
            ))
        elif t == 3:
            p += 4 + 2
        elif t == 4:
            c = b[p]
            p += 1 + 4 * c + 2 + 2
        elif t in (5, 6):
            p += 4 + 2 + 2
        elif t == 7:
            a = unpack_from('b', b, p)[0]
            v = unpack_from('<f', b, p + 1)[0]
            p += 5
            if a != 0:
                raise ValueError(f'bad node attr {a}')
            acts.append(('modify_node_collision', 'collide', v))
        elif t == 8:
            a = unpack_from('b', b, p)[0]
            v = unpack_from('<f', b, p + 1)[0]
            p += 5
            if a not in PAT:
                raise ValueError(f'bad part attr {a}')
            acts.append(('modify_part_collision', PAT[a], v))
        else:
            raise ValueError(f'unknown action type {t}')
    if p > len(b):
        raise ValueError('component overrun')
    return cond, acts


TORSO = 1
STAND = 1.8
DROP = 0.7
NEAR = 0.25
FAR = 3.0
LEAD = 0.06
UPMIN = 0.6


def vint(b, p):
    v = sh = 0
    while True:
        x = b[p]
        p += 1
        v |= (x & 0x7F) << sh
        if not x & 0x80:
            return v, p
        sh += 7


def u24(b, p):
    u = b[p] | (b[p + 1] << 8) | (b[p + 2] << 16)
    return u - 0x1000000 if u & 0x800000 else u


def quat(packed):
    big = packed & 3
    q = [0.0] * 4
    sh = 2
    ss = 0.0
    for i in range(4):
        if i == big:
            continue
        bits = (packed >> sh) & 0x3FF
        v = (bits / 1023.0 * 2.0 - 1.0) * 0.70710678
        q[i] = v
        ss += v * v
        sh += 10
    q[big] = sqrt(max(0.0, 1.0 - ss))
    return q


def dcorr(b):
    out = []
    p = 0
    count, p = vint(b, p)
    for _ in range(count):
        nid, p = vint(b, p)
        nb = b[p]
        p += 1
        bodies = {}
        for _ in range(nb):
            bid = b[p]
            p += 1
            flags = b[p]
            p += 1
            pos = []
            for _ in range(3):
                pos.append(u24(b, p) / 1000.0)
                p += 3
            packed = unpack_from('<I', b, p)[0]
            p += 4
            lv = [0.0, 0.0, 0.0]
            for i in range(3):
                if flags & (1 << i):
                    lv[i] = unpack_from('<e', b, p)[0]
                    p += 2
                if flags & (1 << (3 + i)):
                    p += 2
            bodies[bid] = (pos, quat(packed), lv, bool(flags & 64))
        ln, p = vint(b, p)
        p += ln
        out.append((nid, bodies))
    if p != len(b):
        raise ValueError('bad correction length')
    return out


class Clip:
    def __init__(s):
        s.ver = 0
        s.frames = []
        s.ts = []
        s.ms = 0
        s.scene = None
        s.hpk = []
        s.seen = Counter()
        s.bad = 0
        s.partial = True
        s.size = 0


def rd(path, cap=MAXB, prog=None):
    with open(path, 'rb') as f:
        d = f.read(cap)
    clip = Clip()
    clip.size = len(d)
    clip.ver, _, p, clip.hpk = header(d)
    cur = []
    t = 0
    lad = None
    mark = [p]
    total = max(1, len(d))
    for s in records(d, p, mark):
        if prog is not None:
            prog[0] = mark[0] / total
        try:
            raw = decode(s)
        except ValueError:
            break
        if raw and raw[0] == 2:
            if len(raw) >= 2:
                clip.seen[49] += 1
                cur.append((49, (raw[1], bytes(raw[2:]))))
            continue
        if not raw or raw[0] != 1:
            continue
        for c in cmds(raw):
            try:
                cl = list(expand(c)) if c[0] in (67, 68) else [c]
            except Exception:
                clip.bad += 1
                continue
            for cc in cl:
                clip.seen[cc[0]] += 1
                try:
                    op, a = parse(cc)
                except Exception:
                    clip.bad += 1
                    continue
                if a is None:
                    continue
                if op == 6:
                    clip.scene = a[0]
                elif op == 2:
                    lad = a[0]
                cur.append((op, a))
                if op in (0, 65):
                    clip.frames.append((t, cur))
                    clip.ts.append(t)
                    cur = []
                    t += a[0] if op == 0 else a[1]
    if cur:
        clip.frames.append((t, cur))
        clip.ts.append(t)
    clip.ms = t
    clip.partial = len(d) >= cap
    if clip.scene is None:
        clip.scene = lad
    if prog is not None:
        prog[0] = 1.0
    return clip


PKK = {'tex': 'textures', 'mesh': 'meshes', 'snd': 'audio', 'cm': 'constant'}
APG = {
    'tex': aptextureget, 'mesh': apmeshget,
    'snd': apsoundget, 'cm': apcollisionmeshget,
}
NMG = {
    'tex': stex, 'mesh': getmesh,
    'snd': ssound, 'cm': getcollisionmesh,
}


def cut(clip, secs):
    fi = bisect_left(clip.ts, max(0, clip.ms - int(secs * 1000)))
    return fi, (clip.ts[fi] if fi < len(clip.ts) else clip.ms)


def frame(b):
    n = len(b)
    if n < 254:
        return bytes([n]) + b
    if n < 65536:
        return b'\xfe' + spack('<H', n) + b
    return b'\xff' + spack('<I', n) + b


KEEP = {2, 3, 6, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 55, 56, 57, 58, 59, 61, 62, 69, 70}


RADD = {8: 8, 61: 61, 69: 69, 11: 11, 56: 11, 13: 13, 57: 13, 15: 15,
        58: 15, 17: 17, 59: 17}
RREM = {9: 8, 62: 61, 70: 69, 12: 11, 14: 13, 16: 15, 18: 17}


def refs(a):
    if a[3] != 'node':
        return ()
    return (a[4],) if a[2] == 'i' else (a[4] if a[2] == 'ids' else ())


def xport(src, out, ms, size=None, cancel=None):
    with open(src, 'rb') as f:
        d = f.read(size) if size else f.read()
    p = header(d)[2]
    its = []
    t = 0
    for r in records(d, p):
        if cancel is not None and cancel.is_set():
            raise InterruptedError
        try:
            raw = decode(r)
        except ValueError:
            break
        if not raw:
            continue
        if raw[0] == 1:
            for c in cmds(raw):
                for cc in expand(c) if c[0] in (67, 68) else (c,):
                    try:
                        op, a = parse(cc)
                    except Exception:
                        op, a = cc[0], None
                    its.append((1, bytes(cc), op, a, t < ms))
                    if op in (0, 65):
                        t += a[0] if op == 0 else a[1]
        else:
            its.append((2, bytes(r), raw, None, t < ms))
    cut = next((i for i, x in enumerate(its) if not x[4]), len(its))
    cur = {}
    scur = {}
    nscene = {}
    rscene = {k: {} for k in RADD.values()}
    cnt = 0
    need = [None] * cut
    last = {}
    for i in range(cut):
        k, rc, op, a, _ = its[i]
        if k == 1:
            if op == 2:
                cnt += 1
                scur[a[0]] = cnt
                need[i] = (cnt,)
            elif op == 3:
                scur.pop(a[0], None)
            elif op in (1, 65, 6):
                need[i] = (scur.get(a[0]),)
            elif op in RADD:
                rscene[RADD[op]][a[1]] = scur.get(a[0])
                need[i] = (scur.get(a[0]),)
            elif op in RREM:
                need[i] = (rscene[RREM[op]].pop(a[0], None),)
            elif op == 10:
                need[i] = (rscene[8].get(a[0]),)
            elif op == 4:
                cnt += 1
                cur[a[2]] = cnt
                nscene[cnt] = scur.get(a[0])
                need[i] = (cnt,)
            elif op == 66:
                cnt += 1
                cur[a[0][2]] = cnt
                nscene[cnt] = scur.get(a[0][0])
                need[i] = (cnt, cur.get(a[0][3]), cur.get(a[0][7]))
            elif op == 7:
                cur.pop(a[0], None)
            elif op == 5:
                need[i] = (cur.get(a[0]),)
            elif op in ATTR:
                need[i] = (cur.get(a[0]),) + tuple(
                    cur.get(x) for x in refs(a)
                )
            elif op == 19:
                need[i] = (cur.get(a[0]), cur.get(a[2]))
            elif op == 20:
                need[i] = (cur.get(a[0]),)
        elif op[0] == 2:
            try:
                for n, _ in dcorr(op[2:]):
                    last[n] = i
            except Exception:
                pass
    alive_sc = set(scur.values())
    liveset = set(alive_sc)
    liveset.update(n for n in cur.values() if nscene.get(n) in alive_sc)
    live = {i for i, n in cur.items() if n in liveset}
    cur0 = {i: n for i, n in cur.items() if n in liveset}

    def alive(i):
        nd = need[i]
        return nd is not None and all(x in liveset for x in nd)

    keep = {last[n] for n in live if n in last}
    base, upd, conn, steps, corr, head, ctor, made = [], {}, [], [], [], [], {}, set()
    for i in range(cut):
        k, rc, op, a, _ = its[i]
        if k == 2:
            if op[0] == 2:
                if i in keep:
                    corr.append(rc)
            else:
                head.append(rc)
        elif op == 0:
            continue
        elif op in (1, 65):
            if alive(i):
                steps.append(b'\x01' + zz(a[0]))
        elif op == 3:
            continue
        elif op in (2, 6, 10) or op in RADD or op in RREM:
            if alive(i):
                base.append(rc)
        elif op == 4:
            if alive(i):
                base.append(rc)
        elif op == 5:
            if alive(i):
                n = need[i][0]
                base.extend(ctor.pop(n, {}).values())
                base.append(rc)
                made.add(n)
        elif op in ATTR:
            if alive(i):
                n = need[i][0]
                if n in made:
                    upd.pop((n, a[1]), 0)
                    upd[(n, a[1])] = rc
                else:
                    ctor.setdefault(n, {})[a[1]] = rc
        elif op == 19:
            if alive(i):
                conn.append(rc)
        elif op == 20:
            if alive(i) and a[1][0] == 13:
                conn.append(rc)
        elif op == 66:
            if alive(i):
                base.append(rc)
        elif op in KEEP:
            base.append(rc)
    o = bytearray(d[:p])

    def put(cs):
        w = bytearray(b'\x01')
        for c in cs:
            e = varint(len(c)) + c
            if len(w) + len(e) > 24000 and len(w) > 1:
                o.extend(frame(bytes(w)))
                w = bytearray(b'\x01')
            w += e
        if len(w) > 1:
            o.extend(frame(bytes(w)))

    for r in head:
        o += frame(r)
    put(base + list(upd.values()) + conn)
    put(steps)
    for r in corr:
        o += frame(r)
    w = []
    for x in its[cut:]:
        if x[0] == 1:
            if x[2] == 5 and cur0.get(x[3][0]) in ctor:
                w.extend(ctor.pop(cur0[x[3][0]]).values())
            w.append(x[1])
        else:
            put(w)
            w = []
            o += frame(x[1])
    put(w)
    if cancel is not None and cancel.is_set():
        raise InterruptedError
    with open(out, 'wb') as f:
        f.write(o)
    return t


class Player:

    TICK = 8

    def __init__(s, viewer, clip, secs=10):
        s.v = viewer
        s.clip = clip
        s.S = clip.scene
        s.nodes = {}
        s.pend = {}
        s.types = {}
        s.skip = set()
        s.mats = {}
        s.spaz = {}
        s.assets = {'tex': {}, 'mesh': {}, 'snd': {}, 'cm': {}}
        s.pkgs = list(clip.hpk)
        s.pk = False
        s.paths = {}
        s.errs = Counter()
        s.ok = 0
        s.secs = secs
        fi, s.cutms = cut(clip, secs)
        s.pre = [o for _, fr in clip.frames[:fi] for o in fr]
        s.ops = [o for _, fr in clip.frames[fi:] for o in fr]
        s.nff = sum(1 for o, a in s.pre if o in (1, 65) and a[0] == s.S)
        npl = sum(1 for o, a in s.ops if o in (1, 65) and a[0] == s.S)
        s.speed = min(1.0, 8.0 * npl / max(1, clip.ms - s.cutms))
        s.np = npl
        s.sd = 0
        s.ffwd = False
        s.fc = {}
        s.cq = []
        s.fq = []
        s.pos = 0
        s.clock = 0
        s.dn = 0
        s.dsum = 0.0
        s.dmax = 0.0
        s.shift = 0
        s.done = False
        s.timer = None
        s.H = {
            2: s.h2, 4: s.h4, 5: s.h5, 7: s.h7, 8: s.h8, 9: s.h9, 19: s.h19,
            11: s.hnamed('tex'), 13: s.hnamed('mesh'),
            15: s.hnamed('snd'), 17: s.hnamed('cm'),
            12: s.hdrop('tex'), 14: s.hdrop('mesh'),
            16: s.hdrop('snd'), 18: s.hdrop('cm'),
            56: s.hidx('tex'), 57: s.hidx('mesh'),
            58: s.hidx('snd'), 59: s.hidx('cm'),
            55: s.h55, 61: s.h61, 62: s.h62, 66: s.h66,
            10: s.h10, 20: s.h20, 49: s.h49,
        }
        s.placed = set()
        s.resyncs = 0
        s.terr = Counter()
        s.cam = None
        s.man = False
        s.auto = None
        s.ctimer = None
        s.cp = s.ct = s.gp = s.gt = None
        s.pr = None
        s.camera(None)


    def start(s):
        with s.v.context:
            s.ffwd = True
            for op, a in s.pre:
                if op == 0:
                    s.clock += a[0]
                elif op in (1, 65):
                    if op == 65:
                        s.clock += a[1]
                elif op == 20:
                    if a[1][0] == 13:
                        s.fq.append(a)
                else:
                    s.run(op, a)
            s.ffwd = False
            for i in list(s.pend):
                s.make(i)
            for c in s.cq:
                if c[0] in s.nodes and c[2] in s.nodes:
                    s.h19(*c)
            s.cq.clear()
            for a in s.fq:
                if a[0] in s.nodes:
                    s.run(20, a)
            s.fq.clear()
            for i in sorted(s.fc):
                s.corr(i, s.fc[i], True)
            s.fc.clear()
            s.timer = Timer(s.TICK / 1000.0, s.tick, repeat=True)
            s.tick()

    def stop(s):
        s.timer = None
        s.ctimer = None
        s.done = True

    def calm(s):
        with s.v.context:
            for i, n in list(s.nodes.items()):
                try:
                    if NT[s.types[i]][0] != 'spaz' or not n.exists():
                        continue
                    n.move_left_right = 0.0
                    n.move_up_down = 0.0
                    n.run = 0.0
                    for a in ('jump_pressed', 'punch_pressed', 'bomb_pressed',
                              'pickup_pressed', 'fly_pressed',
                              'hold_position_pressed'):
                        setattr(n, a, False)
                except Exception as e:
                    s.err('calm', e)

    def tick(s):
        if s.done:
            return
        ops = s.ops
        n = len(ops)
        while s.pos < n:
            op, a = ops[s.pos]
            s.pos += 1
            if op == 0:
                s.clock += a[0]
            elif op in (1, 65):
                if op == 65:
                    s.clock += a[1]
                if a[0] == s.S:
                    s.sd += 1
                    break
            else:
                s.run(op, a)
        if s.pos >= n:
            s.done = True
            s.timer = None

    def status(s):
        bad = sum(s.errs.values())
        a = f'{"Finished" if s.done else "Playing"} {s.sd * 0.008:.1f}s of {s.np * 0.008:.1f}s'
        if s.speed < 0.95:
            a += f'  (recorded in slow motion, {s.speed:.2f}x)'
        return a + f'\ndrift {s.davg():.2f}/{s.dmax:.2f} | {s.resyncs} resyncs | {bad} failed'

    def davg(s):
        return s.dsum / s.dn if s.dn else 0.0

    def tope(s, n=4):
        return [f'{k} x{v}' for k, v in s.errs.most_common(n)]

    def err(s, what, e=None):
        s.errs[f'{what}: {type(e).__name__}' if e else what] += 1


    def run(s, op, a):
        try:
            if op in ATTR:
                s.attr(a)
            else:
                h = s.H.get(op)
                if h:
                    h(*a)
        except Exception as e:
            s.err(f'op{op}', e)


    def h2(s, sc, start):
        if sc != s.S:
            return
        with s.v.context:
            now = int(round(time() * 1000.0))
        s.shift = now - int(start) - 8 * s.nff

    def retime(s, tname, name, v):
        if not s.shift or (tname, name) not in TIMED:
            return v
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return v
        if tname == 'animcurve':


            return float(v) + s.shift
        if isinstance(v, int) and v != 0:
            return v + s.shift
        return v


    def h4(s, sc, ty, i):
        if (
            sc != s.S
            or not 0 <= ty < len(NT)
            or NT[ty][0] in SKT
            or (HOV and NT[ty][0] in OVT)
        ):
            s.skip.add(i)
            return
        s.types[i] = ty
        s.pend[i] = {}

    def h5(s, i):
        if not s.ffwd:
            s.make(i)

    def make(s, i):
        if i in s.nodes:
            return s.nodes[i]
        at = s.pend.pop(i, None)
        if at is None:
            return None
        name = NT[s.types[i]][0]
        attrs = {}
        for k, (shape, ref, val) in at.items():
            v = s.conv(shape, ref, val)
            if v is not SKIP:
                attrs[k] = s.retime(name, k, v)
        with s.v.context:
            try:
                n = newnode(name, attrs=attrs)
            except Exception as e:
                s.err(f'newnode {name} w/ attrs', e)
                try:
                    n = newnode(name)
                except Exception as e2:
                    s.err(f'newnode {name}', e2)
                    s.skip.add(i)
                    return None
                for k, v in attrs.items():
                    s.setat(n, name, k, v)
        s.nodes[i] = n
        s.ok += 1
        if name == 'terrain':
            if attrs.get('collision_mesh') is not None:
                s.terr['with collision'] += 1
            else:
                s.terr['NO collision mesh'] += 1
        if name == 'globals' and 'area_of_interest_bounds' in attrs:
            s.camera(attrs['area_of_interest_bounds'])
        return n

    def getn(s, i):
        return s.nodes.get(i) or s.make(i)

    def h7(s, i):
        n = s.nodes.pop(i, None)
        s.pend.pop(i, None)
        s.fc.pop(i, None)
        s.skip.discard(i)
        s.types.pop(i, None)
        if s.cq:
            s.cq = [c for c in s.cq if c[0] != i and c[2] != i]
        if s.fq:
            s.fq = [c for c in s.fq if c[0] != i]
        if n is not None:
            with s.v.context:
                n.delete(ignore_missing=True)

    def setat(s, node, tname, name, v):
        try:
            setattr(node, name, v)
            s.ok += 1
        except Exception as e:
            s.err(f'set {tname}.{name}', e)
            return
        if tname == 'globals' and name == 'area_of_interest_bounds':
            s.camera(v)

    def attr(s, a):
        i, at, shape, ref, val = a
        if i in s.skip:
            return
        ty = s.types.get(i)
        if ty is None:
            return
        try:
            name = NT[ty][1][at]
        except IndexError:
            s.err(f'attr index {NT[ty][0]}[{at}]')
            return
        if i in s.pend:
            s.pend[i][name] = (shape, ref, val)
            return
        n = s.nodes.get(i)
        if n is None:
            return
        v = s.conv(shape, ref, val)
        if v is SKIP:
            return
        v = s.retime(NT[ty][0], name, v)
        with s.v.context:
            s.setat(n, NT[ty][0], name, v)

    def conv(s, shape, ref, val):
        if shape == 'null':
            return None
        if shape in ('f', 'fs', 'is'):
            return val
        if shape == 's':
            if val[:1] in ('\x01', '\x02', '\x03'):
                return val[1:] if val[0] == '\x01' else SKIP
            return val
        if shape == 'i':
            if ref == 'int':
                return int(val)
            if ref == 'bool':
                return bool(val)
            o = s.look(ref, val)
            if o is None:
                s.err(f'unresolved {ref}')
                return SKIP
            return o
        objs = [s.look(ref, x) for x in val]
        if any(o is None for o in objs):
            s.err(f'unresolved {ref} in list')
        return [o for o in objs if o is not None]

    def look(s, ref, i):
        if ref == 'node':
            return s.getn(i)
        if ref == 'mat':
            return s.mats.get(i)
        if ref == 'spaz':
            return s.spaz.get(i)
        if ref in s.assets:
            return s.assets[ref].get(i)
        return None

    def h19(s, a, aa, b, bb):
        if s.ffwd:
            s.cq.append((a, aa, b, bb))
            return
        src = s.getn(a)
        dst = s.getn(b)
        if src is None or dst is None:
            return
        try:
            sn = NT[s.types[a]][1][aa]
            dn = NT[s.types[b]][1][bb]
            with s.v.context:
                src.connectattr(sn, dst, dn)
        except Exception as e:
            s.err(f'connect {a}.{aa} -> {b}.{bb}', e)
            return
        s.ok += 1

    def h66(s, h, times, vals):
        sc, ty, cid, gn, ga, ci, co, tn, ta, off, loop, _ = h
        if sc != s.S:
            s.skip.add(cid)
            return
        g = s.getn(gn)
        t = s.getn(tn)
        if g is None or t is None:
            if gn not in s.skip and tn not in s.skip:
                s.err('animcurve target missing')
            return
        with s.v.context:
            c = newnode(
                'animcurve',
                attrs={
                    'times': list(times),
                    'offset': off + s.shift,
                    'values': list(vals),
                    'loop': bool(loop),
                },
            )
            s.nodes[cid] = c
            s.types[cid] = ty
            g.connectattr(NT[s.types[gn]][1][ga], c, NT[ty][1][ci])
            c.connectattr(NT[ty][1][co], t, NT[s.types[tn]][1][ta])
        s.ok += 1


    def h8(s, sc, i):
        if sc == s.S:
            with s.v.context:
                s.mats[i] = Material()

    def h9(s, i):
        s.mats.pop(i, None)

    def h10(s, mid, blob):
        m = s.mats.get(mid)
        if m is None:

            return
        cond, acts = dcomp(blob, s.mats.get)
        if not acts:
            return
        with s.v.context:
            acts = acts[0] if len(acts) == 1 else tuple(acts)
            if cond is None:
                m.add_actions(actions=acts)
            else:
                m.add_actions(actions=acts, conditions=cond)
        s.ok += 1

    def busy(s, n, up):
        if up < UPMIN:
            return True
        try:
            with s.v.context:
                if n.dead:
                    return True
                hn = n.hold_node
                if hn is not None and hn.exists():
                    return True
        except Exception:
            pass
        return False

    def h49(s, blend, blob):
        for nid, bodies in dcorr(blob):
            if nid in s.skip or nid not in s.types:
                continue
            if s.ffwd:
                s.fc[nid] = bodies
            else:
                s.corr(nid, bodies, False)

    def corr(s, nid, bodies, force):
        ty = NT[s.types[nid]][0]
        if ty == 'spaz':
            t = bodies.get(TORSO)
            if t is None:
                return
            n = s.getn(nid)
            if n is None:
                return
            (x, y, z), (w, qx, qy, qz), lv = t[0], t[1], t[2]
            up = 1.0 - 2.0 * (qx * qx + qz * qz)
            if not force and nid in s.placed:
                try:
                    with s.v.context:
                        c = n.torso_position
                    e2 = (c[0] - x) ** 2 + (c[1] - y) ** 2 + (c[2] - z) ** 2
                except Exception:
                    return
                d = sqrt(e2)
                s.dn += 1
                s.dsum += d
                if d > s.dmax:
                    s.dmax = d
                if e2 <= NEAR ** 2:
                    return
                if e2 <= FAR ** 2 and s.busy(n, up):
                    return
            yaw = degrees(atan2(2 * (w * qy + qx * qz),
                                1 - 2 * (qy * qy + qx * qx)))
            lead = 0.0 if force else LEAD
            with s.v.context:
                n.handlemessage(
                    'stand',
                    x + lv[0] * lead,
                    y - STAND + DROP,
                    z + lv[2] * lead,
                    yaw,
                )
            s.placed.add(nid)
            s.resyncs += 1
            s.ok += 1
        elif ty in ('prop', 'bomb', 'flag'):
            b0 = bodies.get(0)
            if b0 is None:
                return
            n = s.getn(nid)
            if n is None:
                return
            with s.v.context:
                n.position = tuple(b0[0])
                if ty != 'flag':
                    n.velocity = tuple(b0[2])
            s.ok += 1

    def h20(s, i, blob):
        if i in s.skip:
            return
        n = s.getn(i)
        if n is None:
            return
        name, args, ex = dmsg(blob)
        with s.v.context:
            n.handlemessage(name, *args)
        s.ok += 1

    def h61(s, sc, i, js):
        if sc == s.S:
            with s.v.context:
                s.spaz[i] = SpazDef(js)

    def h62(s, i):
        s.spaz.pop(i, None)


    def hnamed(s, kind):
        def f(sc, i, name):
            if sc != s.S:
                return
            with s.v.context:
                try:
                    s.assets[kind][i] = NMG[kind](name)
                except Exception as e:
                    s.err(f'load {kind} {name}', e)

        return f

    def hdrop(s, kind):
        def f(i):
            s.assets[kind].pop(i, None)

        return f

    def h55(s, index, total, apv):
        if index == 0:
            s.pkgs = []
        s.pkgs.append(apv)

    def hidx(s, kind):
        def f(sc, i, pkg, idx):
            if sc != s.S:
                return
            try:
                apv = int(s.pkgs[pkg])
                key = (apv, kind)
                if key not in s.paths:
                    s.paths[key] = get_asset_package_bucket_paths(
                        apv, PKK[kind]
                    )
                name = s.paths[key][idx]
                with s.v.context:
                    s.assets[kind][i] = APG[kind](apv, name)
            except Exception as e:
                s.err(f'load {kind}[{pkg}:{idx}]', e)

        return f


    FOV = 40.0
    ASP = 528.0 / 297.0

    def camera(s, b):
        if b is None or len(b) != 6:
            b = (-6.0, -3.0, -6.0, 6.0, 10.0, 6.0)
        s.cam = tuple(b)
        cx = (b[0] + b[3]) / 2
        cy = (b[1] + b[4]) / 2
        cz = (b[2] + b[5]) / 2
        span = max(b[3] - b[0], b[5] - b[2], 6.0)
        s.auto = ((cx, cy + span * 0.8, cz + span * 1.1), (cx, cy * 0.4, cz))
        if not s.man:
            s.put(*s.auto)

    def put(s, pos, tgt):
        try:
            s.v.set_camera(
                position=tuple(pos),
                target=tuple(tgt),
                field_of_view=s.FOV,
                near_clip=0.5,
                far_clip=400.0,
                min_horizontal_field_of_view=20.0,
            )
        except Exception as e:
            s.err('set_camera', e)


    def cstart(s):
        if s.man or s.auto is None:
            return
        s.man = True
        s.cp, s.ct = list(s.auto[0]), list(s.auto[1])
        s.gp, s.gt = list(s.cp), list(s.ct)
        s.ctimer = AppTimer(1 / 60, s.cstep, repeat=True)

    def creset(s):
        s.man = False
        s.ctimer = None
        if s.auto:
            s.put(*s.auto)

    LONG = 0.5

    on_long = None

    def hold_check(s):
        pr = s.pr
        if not pr or pr['drag'] or pr['lp']:
            return
        if monotonic() - pr['t'] <= s.LONG:
            return
        pr['lp'] = True
        s.fly(pr, True)
        cb = s.on_long
        if cb is not None:
            try:
                cb()
            except Exception as e:
                s.err('on_long', e)

    def cstep(s):
        if not s.man:
            return
        s.hold_check()
        k = 0.18
        moved = False
        for cur, goal in ((s.cp, s.gp), (s.ct, s.gt)):
            for i in range(3):
                d = goal[i] - cur[i]
                if abs(d) > 1e-4:
                    cur[i] += d * k
                    moved = True
        if moved:
            s.put(s.cp, s.ct)

    @staticmethod
    def _n(v):
        l = sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]) or 1.0
        return [v[0] / l, v[1] / l, v[2] / l]

    def ray(s, x, y):
        p, t = s.cp, s.ct
        f = s._n([t[0] - p[0], t[1] - p[1], t[2] - p[2]])
        r = s._n([-f[2], 0.0, f[0]])
        u = [r[1] * f[2] - r[2] * f[1], r[2] * f[0] - r[0] * f[2],
             r[0] * f[1] - r[1] * f[0]]
        th = tan(radians(s.FOV) / 2)
        nx = (x - 0.5) * 2 * th * s.ASP
        ny = (y - 0.5) * 2 * th
        return s._n([f[i] + r[i] * nx + u[i] * ny for i in range(3)])

    def press(s, x, y):
        s.cstart()
        if not s.man:
            return
        d = [s.gt[i] - s.gp[i] for i in range(3)]
        dist = sqrt(sum(c * c for c in d)) or 1.0
        s.pr = {
            'x': x, 'y': y, 't': monotonic(), 'drag': False, 'lp': False,
            'dist': dist,
            'yaw': atan2(d[0], d[2]), 'pitch': asin(max(-1.0, min(1.0, d[1] / dist))),
        }

    def drag(s, x, y):
        pr = s.pr
        if not pr or pr['lp']:
            return
        dx, dy = x - pr['x'], y - pr['y']
        if not pr['drag']:
            if dx * dx + dy * dy < 0.0004:
                return
            pr['drag'] = True
        hf = 2 * atan2(tan(radians(s.FOV) / 2) * s.ASP, 1.0)
        vf = radians(s.FOV)
        yaw = pr['yaw'] + dx * hf
        pitch = max(-1.4, min(1.4, pr['pitch'] - dy * vf))
        d = pr['dist']
        s.gt = [
            s.gp[0] + d * sin(yaw) * cos(pitch),
            s.gp[1] + d * sin(pitch),
            s.gp[2] + d * cos(yaw) * cos(pitch),
        ]

    def release(s):
        pr, s.pr = s.pr, None
        if not pr or pr['drag'] or pr['lp']:
            return
        s.fly(pr, False)

    def fly(s, pr, back):
        d = s.ray(pr['x'], pr['y'])
        p = s.cp
        gy = s.ct[1]
        if d[1] < -1e-3 and p[1] > gy:
            k = (gy - p[1]) / d[1]
        else:
            k = sqrt(sum((s.ct[i] - p[i]) ** 2 for i in range(3)))
        b = s.cam or (-6.0, -3.0, -6.0, 6.0, 10.0, 6.0)
        c = ((b[0] + b[3]) / 2, (b[1] + b[4]) / 2, (b[2] + b[5]) / 2)
        span = max(b[3] - b[0], b[5] - b[2], 6.0)
        dc = sqrt(sum((p[i] - c[i]) ** 2 for i in range(3)))
        f = min(1.0, max(0.05, dc / (span * 1.36)))
        mv = [d[i] * k * 0.175 * f * (-1 if back else 1) for i in range(3)]
        s.gp = [s.gp[i] + mv[i] for i in range(3)]
        s.gt = [s.gt[i] + mv[i] for i in range(3)]


class Widget:

    def __init__(self):
        self.going = False
        self.fx = []

    def fimg(self, **kw):
        w = imagewidget(parent=self.root, **kw)
        self.fx.append([w, 'i', kw.get('opacity', 1.0)])
        return w

    def ftxt(self, **kw):
        w = textwidget(parent=self.root, **kw)
        self.fx.append([w, 't', kw.get('color', (1.0, 1.0, 1.0, 1.0))])
        return w

    def fbtn(self, **kw):
        w = buttonwidget(parent=self.root, **kw)
        self.fx.append([w, 'b', kw.get('textcolor', (1.0, 1.0, 1.0, 1.0))])
        return w

    def rebase(self, w, color):
        for e in self.fx:
            if e[0] is w:
                e[2] = color

    def fade(self, f):
        for w, k, b in self.fx:
            if not w.exists():
                continue
            if k == 'i':
                imagewidget(edit=w, opacity=b * f)
            elif k == 'b':
                a = b[3] if len(b) > 3 else 1.0
                buttonwidget(edit=w, opacity=f, textcolor=(b[0], b[1], b[2], a * f))
            else:
                a = b[3] if len(b) > 3 else 1.0
                textwidget(edit=w, color=(b[0], b[1], b[2], a * f))

    def __bool__(self):
        return self.root.exists() and (not getattr(self.parent, 'going', False))

    def exists(self):
        return bool(self)

    @staticmethod
    def lerp(a, b, t):
        return a + (b - a) * t

    @staticmethod
    def ease(t):
        return 1 - (1 - t) ** 3

class Stepper(Widget):

    class Style:
        NUMERIC = 1
        LIST = 2

    def __init__(self, parent, position=(0, 0), size=(190, 44), style=Style.NUMERIC, value=1, lo=0, hi=99, step=1, choices=None, sel=0, onv=None):
        super().__init__()
        self.parent = parent
        self.size = size
        self.style = Stepper.Style.LIST if choices or style == Stepper.Style.LIST else Stepper.Style.NUMERIC
        self.value = value
        self.lo = lo
        self.hi = hi
        self.step = step
        self.choices = choices or ['']
        self.index = max(0, min(sel, len(self.choices) - 1))
        self.onv = onv
        self.root = containerwidget(parent=parent, size=size, background=False, position=position)
        pize = self.size
        cr = 12.0
        bth = 1.5
        self.fimg(texture=gettexture('circle'), position=(0, pize[1] - cr * 2), size=(cr * 2, cr * 2), color=(0, 0, 0))
        self.fimg(texture=gettexture('circle'), position=(pize[0] - cr * 2, pize[1] - cr * 2), size=(cr * 2, cr * 2), color=(0, 0, 0))
        self.fimg(texture=gettexture('circle'), position=(0, 0), size=(cr * 2, cr * 2), color=(0, 0, 0))
        self.fimg(texture=gettexture('circle'), position=(pize[0] - cr * 2, 0), size=(cr * 2, cr * 2), color=(0, 0, 0))
        self.fimg(texture=gettexture('white'), position=(cr, 0), size=(pize[0] - cr * 2, pize[1]), color=(0, 0, 0))
        self.fimg(texture=gettexture('white'), position=(0, cr), size=(pize[0], pize[1] - cr * 2), color=(0, 0, 0))
        icr = cr - bth
        self.fimg(texture=gettexture('circle'), position=(bth, pize[1] - bth - icr * 2), size=(icr * 2, icr * 2), color=(1, 1, 1))
        self.fimg(texture=gettexture('circle'), position=(pize[0] - bth - icr * 2, pize[1] - bth - icr * 2), size=(icr * 2, icr * 2), color=(1, 1, 1))
        self.fimg(texture=gettexture('circle'), position=(bth, bth), size=(icr * 2, icr * 2), color=(1, 1, 1))
        self.fimg(texture=gettexture('circle'), position=(pize[0] - bth - icr * 2, bth), size=(icr * 2, icr * 2), color=(1, 1, 1))
        self.fimg(texture=gettexture('white'), position=(bth + icr, bth), size=(pize[0] - (bth + icr) * 2, pize[1] - bth * 2), color=(1, 1, 1))
        self.fimg(texture=gettexture('white'), position=(bth, bth + icr), size=(pize[0] - bth * 2, pize[1] - (bth + icr) * 2), color=(1, 1, 1))
        btw = pize[1] * 1.05
        mw = pize[0] - btw * 2
        self.fimg(texture=gettexture('white'), position=(btw, bth), size=(1.2, pize[1] - bth * 2), color=(0.82, 0.82, 0.84))
        self.fimg(texture=gettexture('white'), position=(pize[0] - btw, bth), size=(1.2, pize[1] - bth * 2), color=(0.82, 0.82, 0.84))
        lst = self.style == Stepper.Style.LIST
        mtxt = SpecialChar.DOWN_ARROW.value if lst else '-'
        ptxt = SpecialChar.UP_ARROW.value if lst else '+'
        sym = 0.85 if lst else 1.35
        ctxt = self.choices[self.index] if lst else str(self.value)
        self.mlbl = self.ftxt(position=(0, 0), size=(btw, pize[1]), text=mtxt, scale=sym, v_align='center', h_align='center', color=(0.1, 0.1, 0.1))
        self.plbl = self.ftxt(position=(pize[0] - btw, 0), size=(btw, pize[1]), text=ptxt, scale=sym, v_align='center', h_align='center', color=(0.1, 0.1, 0.1))
        self.vlbl = self.ftxt(position=(btw, 0), size=(mw, pize[1]), text=ctxt, scale=0.9 if lst else 1.05, v_align='center', h_align='center', color=(0.1, 0.1, 0.1), maxwidth=mw - 6.0)
        buttonwidget(parent=self.root, texture=gettexture('empty'), enable_sound=False, label='', size=(btw, pize[1]), position=(0, 0), on_activate_call=self.dec, repeat=True)
        buttonwidget(parent=self.root, texture=gettexture('empty'), enable_sound=False, label='', size=(btw, pize[1]), position=(pize[0] - btw, 0), on_activate_call=self.inc, repeat=True)
        self.upd()

    def upd(self):
        if self.style == Stepper.Style.LIST:
            textwidget(self.vlbl, text=self.choices[self.index])
            amin = self.index <= 0
            amax = self.index >= len(self.choices) - 1
        else:
            textwidget(self.vlbl, text=str(self.value))
            amin = self.value <= self.lo
            amax = self.value >= self.hi
        mnc = (0.6, 0.6, 0.6) if amin else (0.1, 0.1, 0.1)
        pc = (0.6, 0.6, 0.6) if amax else (0.1, 0.1, 0.1)
        textwidget(self.mlbl, color=mnc)
        textwidget(self.plbl, color=pc)
        self.rebase(self.mlbl, mnc)
        self.rebase(self.plbl, pc)

    def dec(self):
        if self.going:
            return
        if self.style == Stepper.Style.LIST:
            if self.index <= 0:
                return
            getsound('deek').play()
            self.index -= 1
            self.upd()
            if self.onv:
                self.onv(self.choices[self.index])
        else:
            if self.value <= self.lo:
                return
            getsound('deek').play()
            self.value = max(self.lo, self.value - self.step)
            self.upd()
            if self.onv:
                self.onv(self.value)

    def inc(self):
        if self.going:
            return
        if self.style == Stepper.Style.LIST:
            if self.index >= len(self.choices) - 1:
                return
            getsound('deek').play()
            self.index += 1
            self.upd()
            if self.onv:
                self.onv(self.choices[self.index])
        else:
            if self.value >= self.hi:
                return
            getsound('deek').play()
            self.value = min(self.hi, self.value + self.step)
            self.upd()
            if self.onv:
                self.onv(self.value)

    def setval(self, val):
        self.value = max(self.lo, min(self.hi, val))
        self.upd()

    def setidx(self, indx):
        self.index = max(0, min(len(self.choices) - 1, indx))
        self.upd()

    def delete(self):
        self.root.delete()

class TextBox(Widget):
    """Editable text input with a blinking selector (from bauiv1x)."""

    def __init__(self, parent, text='', hint='Write Something...', position=(0, 0), size=(300, 40), scale=1.0, on_text_change=None):
        super().__init__()
        self.parent = parent
        self.text = text
        self.hint = hint
        self.size = size
        self.scale = scale
        self.on_text_change = on_text_change
        self.fv = 1.0
        self.focused = False
        self.blink_state = False
        self.border_thick = 1.2
        self.pad_left = 14.0
        clear_sz = size[1] - 12.0
        clear_x = size[0] - clear_sz - 6.0
        clear_y = 6.0
        self.max_text_w = clear_x - self.pad_left - 8.0
        self.text_x = self.pad_left + (self.scale - 1.0) * (self.max_text_w / 2.0) if self.scale != 1.0 else self.pad_left
        self.cursor_h = size[1] * 0.52
        self.cursor_y = (size[1] - self.cursor_h) / 2.0
        self.root = containerwidget(parent=parent, size=size, background=False, position=position)
        self.border = imagewidget(parent=self.root, texture=gettexture('white'), size=size, position=(0, 0), color=(0.0, 0.0, 0.0))
        self.bg = imagewidget(parent=self.root, texture=gettexture('white'), size=(size[0] - self.border_thick * 2.0, size[1] - self.border_thick * 2.0), position=(self.border_thick, self.border_thick), color=(1.0, 1.0, 1.0))
        self.button = buttonwidget(parent=self.root, texture=gettexture('empty'), enable_sound=False, label='', size=size, position=(0, 0), on_activate_call=self.press, on_select_call=self.focus)
        self.engine = textwidget(parent=self.root, size=(0, 0), position=(-999, -999), text=self.text, editable=True)
        self.hint_widget = textwidget(parent=self.root, position=(self.text_x, 0), size=(self.max_text_w, size[1]), text=self.hint, v_align='center', h_align='left', scale=self.scale, color=(0.55, 0.55, 0.55, 0.5), maxwidth=self.max_text_w)
        self.label_widget = textwidget(parent=self.root, position=(self.text_x, 0), size=(self.max_text_w, size[1]), text=self.text, v_align='center', h_align='left', scale=self.scale, color=(0.1, 0.1, 0.1, 1.0), maxwidth=self.max_text_w)
        self.blinker = imagewidget(parent=self.root, texture=gettexture('white'), size=(1.8, self.cursor_h), position=(self.pad_left, self.cursor_y), color=(0.1, 0.1, 0.1), opacity=0.0)
        self.clear_btn = buttonwidget(parent=self.root, texture=gettexture('white'), enable_sound=False, size=(clear_sz, clear_sz), position=(clear_x, clear_y), color=(0.88, 0.88, 0.88), textcolor=(0.45, 0.45, 0.45, 1.0), label=SpecialChar.CLOSE.value, on_activate_call=self.clear)
        self.blink_timer = None
        self.update_blinker_pos()
        self.paint()
        self.poll_timer = AppTimer(1 / 60, self.poll, repeat=True)

    def paint(self):
        f = self.fv
        imagewidget(edit=self.border, opacity=f)
        imagewidget(edit=self.bg, opacity=f)
        ha = 0.0 if (self.focused or self.text) else 0.5
        textwidget(edit=self.hint_widget, color=(0.55, 0.55, 0.55, ha * f))
        textwidget(edit=self.label_widget, color=(0.1, 0.1, 0.1, f))
        imagewidget(edit=self.blinker, opacity=(1.0 if self.blink_state else 0.0) * f)
        buttonwidget(edit=self.clear_btn, opacity=f, textcolor=(0.45, 0.45, 0.45, f))

    def fade(self, f):
        self.fv = f
        if self.root.exists():
            self.paint()

    def focus(self):
        if self.focused:
            return
        self.focused = True
        self.update_blinker_pos()
        self.reset_blink()

    def unfocus(self):
        if not self.focused:
            return
        self.focused = False
        self.stop_blink()

    def press(self):
        getsound('deek').play()
        self.engine.activate()
        self.focus()

    def clear(self):
        getsound('deek').play()
        self.text = ''
        textwidget(edit=self.engine, text='')
        textwidget(edit=self.label_widget, text='')
        self.update_blinker_pos()
        if self.focused:
            self.reset_blink()
        else:
            self.stop_blink()
        if self.on_text_change:
            self.on_text_change('')

    def value(self):
        return textwidget(query=self.engine) if self.root.exists() else self.text

    def update_blinker_pos(self):
        text_w = get_string_width(self.text, suppress_warning=True) * self.scale if self.text else 0.0
        max_visual_w = self.max_text_w * self.scale
        cx = min(self.pad_left + text_w + 1.5, self.pad_left + max_visual_w)
        imagewidget(edit=self.blinker, position=(cx, self.cursor_y))

    def reset_blink(self):
        self.blink_state = True
        self.paint()
        self.blink_timer = AppTimer(0.45, self.toggle_blink, repeat=True)

    def stop_blink(self):
        self.blink_timer = None
        self.blink_state = False
        if self.root.exists():
            self.paint()

    def toggle_blink(self):
        if not self.root.exists() or self.going or not self.focused:
            self.stop_blink()
            return
        self.blink_state = not self.blink_state
        self.paint()

    def poll(self):
        if not self.root.exists() or self.going:
            self.poll_timer = None
            self.blink_timer = None
            return
        if self.focused and self.parent.get_selected_child() != self.root:
            self.unfocus()
        current = textwidget(query=self.engine)
        if current != self.text:
            self.text = current
            textwidget(edit=self.label_widget, text=self.text)
            self.update_blinker_pos()
            if self.focused:
                self.reset_blink()
            else:
                self.stop_blink()
            self.paint()
            if self.on_text_change:
                self.on_text_change(self.text)

    def delete(self):
        self.poll_timer = None
        self.blink_timer = None
        if self.root.exists():
            self.root.delete()


class Dialog(Widget):
    BMN = 0.85
    BMX = 1.0

    def __init__(self, parent=None, title='Dialog', text='', alab='OK', acall=None, clab='Cancel', ccall=None, color=(0.94, 0.94, 0.94), size=(420, 240), keep=False, rect=None, tscale=1.0, zoom=1.0, onx=None, elab=None, ecall=None):
        pize = size
        margin = 16
        tbh = 36
        bgap = 16
        nb = bool(alab) + bool(clab) + bool(elab)
        bsz = ((pize[0] - margin * 2 - bgap * (nb - 1)) / nb, 32)
        isz = tbh * 0.7
        super().__init__()
        self.parent = parent or get_special_widget('overlay_stack')
        self.size = pize
        self.color = color
        self.keep = keep
        self.onx = onx
        self.root = containerwidget(parent=self.parent, transition='none', size=pize, scale=zoom, background=False)
        self.bgp = pize
        self.bgwid = imagewidget(parent=self.root, texture=gettexture('white'), size=pize, position=(0, 0), color=self.color, opacity=0.0)
        self.bord = imagewidget(parent=self.root, texture=gettexture('white'), size=(pize[0] + 2, pize[1] + 2), position=(-1, -1), color=(0.6, 0.6, 0.6), opacity=0.0)
        self.bfill = imagewidget(parent=self.root, texture=gettexture('white'), size=pize, position=(0, 0), color=self.color, opacity=0.0)
        tby = pize[1] - tbh
        self.tbw = imagewidget(parent=self.root, texture=gettexture('white'), size=(pize[0], tbh), position=(0, tby), color=(0.88, 0.88, 0.88), opacity=0.0)
        ihx = margin * 0.5
        ihy = tby + (tbh - isz) / 2
        self.ihd = imagewidget(parent=self.root, texture=gettexture('white'), size=(isz, isz), position=(ihx, ihy), color=(0.5, 0.5, 0.5), opacity=0.0)
        esz = isz * 0.16
        ey = ihy + isz * 0.58
        elx = ihx + isz * 0.22
        erx = ihx + isz * 0.62
        self.iel = imagewidget(parent=self.root, texture=gettexture('white'), size=(esz, esz), position=(elx, ey), color=self.color, opacity=0.0)
        self.ier = imagewidget(parent=self.root, texture=gettexture('white'), size=(esz, esz), position=(erx, ey), color=self.color, opacity=0.0)
        mow = isz * 0.55
        moh = isz * 0.09
        mox = ihx + (isz - mow) / 2
        moy = ihy + isz * 0.2
        self.imw = imagewidget(parent=self.root, texture=gettexture('white'), size=(mow, moh), position=(mox, moy), color=self.color, opacity=0.0)
        tx = ihx + isz + 10
        tw = pize[0] - tx - margin - tbh
        self.tcol = (0.1, 0.1, 0.1)
        self.twid = textwidget(parent=self.root, position=(tx, tby + tbh / 2), size=(0, 0), text=title, h_align='left', v_align='center', maxwidth=tw - 8, scale=0.85, color=(*self.tcol, 0.0))
        xsz = tbh * 0.9
        xins = (tbh - xsz) / 2
        self.xtc = (0.1, 0.1, 0.1)
        self.xbtn = buttonwidget(parent=self.root, texture=gettexture('white'), color=(0.88, 0.88, 0.88), textcolor=(*self.xtc, 0.0), enable_sound=False, size=(xsz, xsz), position=(pize[0] - xsz - xins, tby + xins), label=SpecialChar.CLOSE.value, on_activate_call=self.dismiss, opacity=0.0)
        btop = tby
        bbot = bsz[1] + margin * 2
        brect = rect or (margin, bbot, pize[0] - margin * 2, btop - bbot)
        self.bcol = (0.15, 0.15, 0.15)
        self.bodyw = textwidget(parent=self.root, position=(brect[0] + brect[2] / 2, brect[1] + brect[3] / 2), size=(0, 0), text=text, scale=tscale, h_align='center', v_align='center', maxwidth=brect[2], color=(*self.bcol, 0.0))
        self.margin = margin
        self.bgap = bgap
        self.fval = 0.0
        self.cbtn = self.act = self.ebtn = None
        self.mkbtns(alab, acall, clab, ccall, elab, ecall)
        containerwidget(edit=self.root, cancel_button=self.xbtn)
        self.kids = []
        self.life = AppTimer(0.01, lambda: not self and self.delete(), repeat=True)
        self.atimer = None
        self.ain()

    def mkbtns(self, alab, acall, clab, ccall, elab, ecall):
        for b in (self.cbtn, self.act, self.ebtn):
            if b is not None and b.exists():
                b.delete()
        pize = self.size
        margin = self.margin
        bgap = self.bgap
        fv = self.fval
        nb = bool(alab) + bool(clab) + bool(elab)
        bsz = ((pize[0] - margin * 2 - bgap * (max(1, nb) - 1)) / max(1, nb), 32)
        bty = margin
        rip = pize[0] - margin
        self.cbtn = None
        if clab:
            cx = rip - bsz[0]
            self.ctc = (1, 1, 1)
            fx_, fw_ = bfit(cx, bsz[0])
            self.cbtn = buttonwidget(parent=self.root, texture=gettexture('white'), color=(0.45, 0.45, 0.45), textcolor=(*self.ctc, fv), enable_sound=False, size=(fw_, bsz[1]), position=(fx_, bty), label=clab, text_scale=0.8, on_activate_call=CallPartial(self.press, ccall), opacity=fv)
            ax = cx - bgap - bsz[0]
        else:
            ax = rip - bsz[0]
        self.atc = (1, 1, 1)
        self.act = None
        if alab:
            fx_, fw_ = bfit(ax, bsz[0])
            self.act = buttonwidget(parent=self.root, texture=gettexture('white'), color=(0.0, 0.0, 0.0), textcolor=(*self.atc, fv), enable_sound=False, size=(fw_, bsz[1]), position=(fx_, bty), label=alab, text_scale=0.8, on_activate_call=CallPartial(self.press, acall, self.keep), opacity=fv)
        else:
            ax += bsz[0] + bgap
        self.ebtn = None
        if elab:
            self.etc = (1, 1, 1)
            fx_, fw_ = bfit(ax - bgap - bsz[0], bsz[0])
            self.ebtn = buttonwidget(parent=self.root, texture=gettexture('white'), color=(0.3, 0.3, 0.3), textcolor=(*self.etc, fv), enable_sound=False, size=(fw_, bsz[1]), position=(fx_, bty), label=elab, text_scale=0.8, on_activate_call=CallPartial(self.press, ecall, True), opacity=fv)

    def ain(self):
        self.astart = self.BMN
        self.aend = self.BMX
        self.aply(self.astart)
        self.afire()

    def aout(self):
        self.astart = self.BMX
        self.aend = self.BMN
        self.afire()

    def afire(self):
        self.adur = 10
        self.aidx = 0
        self.atimer = AppTimer(1 / 60, self.astep, repeat=True)

    def astep(self):
        if not self.root.exists():
            self.atimer = None
            return
        self.aidx += 1
        if self.aidx > self.adur:
            self.atimer = None
            self.aply(self.aend)
            if self.going:
                self.delete()
            return
        t = self.aidx / self.adur
        et = self.ease(t)
        value = self.lerp(self.astart, self.aend, et)
        self.aply(value)

    def aply(self, t):
        span = self.BMX - self.BMN
        fade = (t - self.BMN) / span if span else 1.0
        fade = max(0.0, min(1.0, fade))
        self.fval = fade
        bgw = self.bgp[0] * t
        bgh = self.bgp[1] * t
        exx = self.bgp[0] - bgw
        exy = self.bgp[1] - bgh
        imagewidget(self.bgwid, size=(bgw, bgh), position=(exx / 2, exy / 2), opacity=fade)
        imagewidget(self.bord, opacity=fade)
        imagewidget(self.bfill, opacity=fade)
        imagewidget(self.tbw, opacity=fade)
        imagewidget(self.ihd, opacity=fade)
        imagewidget(self.iel, opacity=fade)
        imagewidget(self.ier, opacity=fade)
        imagewidget(self.imw, opacity=fade)
        textwidget(self.twid, color=(*self.tcol, fade))
        textwidget(self.bodyw, color=(*self.bcol, fade))
        buttonwidget(self.xbtn, opacity=fade, textcolor=(*self.xtc, fade))
        if self.cbtn:
            buttonwidget(self.cbtn, opacity=fade, textcolor=(*self.ctc, fade))
        if self.act:
            buttonwidget(self.act, opacity=fade, textcolor=(*self.atc, fade))
        if self.ebtn:
            buttonwidget(self.ebtn, opacity=fade, textcolor=(*self.etc, fade))
        self.fade(fade)
        for k in self.kids:
            k.fade(fade)

    def press(self, callback, stay=False):
        getsound('deek').play()
        if callback:
            callback()
        if not stay:
            self.dismiss()

    def dismiss(self):
        if self.going:
            return
        getsound('deek').play()
        self.going = True
        for k in self.kids:
            k.going = True
        if self.onx:
            self.onx()
        self.aout()

    def delete(self):
        self.atimer = None
        self.life = None
        self.root.delete()

class Bar(Widget):

    def __init__(self, parent, size=(400, 20), position=(0, 0), value=0.0, color=(1, 1, 1)):
        super().__init__()
        self.parent = parent
        self.size = size
        self.value = value
        self.color = color
        self.root = containerwidget(parent=parent, size=size, background=False, position=position)
        pize = self.size
        bcol = (0.05, 0.05, 0.05)
        self.fimg(texture=gettexture('circle'), position=(0, 0), size=(pize[1], pize[1]), color=bcol)
        self.fimg(texture=gettexture('circle'), position=(pize[0] - pize[1], 0), size=(pize[1], pize[1]), color=bcol)
        self.fimg(texture=gettexture('white'), color=bcol, position=(pize[1] / 2, 0), size=(pize[0] - pize[1], pize[1]))
        rim = pize[1] * 0.12
        chunk = (pize[0] - rim * 2, pize[1] - rim * 2)
        ecol = (0.55, 0.55, 0.55)
        self.fimg(texture=gettexture('circle'), position=(rim, rim), size=(chunk[1], chunk[1]), color=ecol)
        self.fimg(texture=gettexture('circle'), position=(rim + chunk[0] - chunk[1], rim), size=(chunk[1], chunk[1]), color=ecol)
        self.fimg(texture=gettexture('white'), color=ecol, position=(rim + chunk[1] / 2, rim), size=(chunk[0] - chunk[1], chunk[1]))
        self.chunk = chunk
        self.rim = rim
        self.buf = self.layer((0.8, 0.8, 0.8))
        self.fill = self.layer(self.color)
        self.setbuf(0.0)
        self.setval(value)

    def layer(self, color):
        return [
            self.fimg(texture=gettexture('circle'), position=(0, 0), size=(0, 0), color=color),
            self.fimg(texture=gettexture('white'), position=(0, 0), size=(0, 0), color=color),
            self.fimg(texture=gettexture('circle'), position=(0, 0), size=(0, 0), color=color),
        ]

    def draw(self, lay, value):
        h = self.chunk[1]
        if value <= 0.0:
            for w in lay:
                imagewidget(edit=w, size=(0, 0))
            return
        w = max(h, self.chunk[0] * min(1.0, value))
        imagewidget(edit=lay[0], position=(self.rim, self.rim), size=(h, h))
        imagewidget(edit=lay[1], position=(self.rim + h / 2, self.rim), size=(max(0.0, w - h), h))
        imagewidget(edit=lay[2], position=(self.rim + w - h, self.rim), size=(h, h))

    def setval(self, value):
        self.value = value
        self.draw(self.fill, value)

    def setbuf(self, value):
        self.bufval = value
        self.draw(self.buf, value)


WW, HH = 560, 533
VX, VY, VW, VH = 16, 134, 528, 297


class Vwr(Base):
    def __init__(s, clip, secs):
        s.sv = SceneViewer(256, 256)
        s.player = Player(s.sv, clip, secs)
        s.player.on_long = s.ring_up
        s.player.start()

    @property
    def source(s):
        return s.sv.source

    def shutdown(s):
        s.ring_kill()
        s.player.stop()
        s.sv.shutdown()

    RING = 44.0
    RT = 0.18

    rg = None
    rt = None

    def ring_down(s, x, y):
        c = (VX + min(max(x, 0.0), 1.0) * VW, VY + min(max(y, 0.0), 1.0) * VH)
        r = s.rg
        if r is None:
            s.rg = {'c': list(c), 'g': c, 'a': 0.0, 'd': 1, 'w': None}
        else:
            r['g'] = c
            r['d'] = 1
        if s.rt is None:
            s.rt = AppTimer(1 / 60, s.ring_step, repeat=True)

    def ring_move(s, x, y):
        r = s.rg
        if r is not None and r['d'] > 0:
            r['g'] = (VX + min(max(x, 0.0), 1.0) * VW,
                      VY + min(max(y, 0.0), 1.0) * VH)

    def ring_up(s):
        if s.rg is not None:
            s.rg['d'] = -1

    def ring_kill(s):
        s.rt = None
        r, s.rg = s.rg, None
        w = r and r['w']
        if w is not None and w.exists():
            w.delete()

    def ring_step(s):
        r = s.rg
        if r is None or flashing():
            s.ring_kill()
            return
        r['a'] = min(1.0, max(0.0, r['a'] + r['d'] / 60.0 / s.RT))
        if r['d'] < 0 and r['a'] <= 0.0:
            s.ring_kill()
            return
        c, g = r['c'], r['g']
        c[0] += (g[0] - c[0]) * 0.35
        c[1] += (g[1] - c[1]) * 0.35
        e = 1.0 - (1.0 - r['a']) ** 3
        sz = s.RING * (1.3 - 0.3 * e)
        pos = (c[0] - sz / 2, c[1] - sz / 2)
        w = r['w']
        if w is not None and w.exists():
            imagewidget(edit=w, position=pos, size=(sz, sz), opacity=0.9 * e)
        elif St.root is not None and St.root.exists():
            r['w'] = imagewidget(
                parent=St.root,
                texture=gettexture('circleOutline'),
                position=pos,
                size=(sz, sz),
                color=(1.0, 1.0, 1.0),
                opacity=0.9 * e,
            )

    def wants_presses(s):
        return True

    def handle_press(s, x, y):
        if flashing():
            return
        try:
            s.ring_down(x, y)
        except Exception:
            exception('ring')
        s.player.press(x, y)

    def handle_drag(s, x, y):
        if flashing():
            return
        s.ring_move(x, y)
        s.player.drag(x, y)

    def handle_release(s):
        if flashing():
            return
        s.ring_up()
        s.player.release()


def flashing():
    return St.pic is None or not St.pic.exists() or St.over


class St:
    closing = False
    dlg = None
    root = None
    token = 0
    status = None
    timer = None
    vid = None
    clip = None
    player = None
    pic = None
    step = None
    secs = 10
    path = None
    note = ''
    bar = None
    tlab = None
    sq = []
    snow = None
    over = False
    wait = 0
    prog = None
    scant = None
    xdlg = None
    xev = None
    xrun = False
    zoom = 1.0
    btn = None
    stopic = None
    playing = False
    fin = False


def tyid():
    return DepictionTypeID.CHARACTER_VIEWER.value


def hook():
    ui = app.ui_v1
    tid = tyid()
    cur = ui.live_depictions.get(tid)
    if cur is None or getattr(cur, 'rcp', False):
        return
    def maker(key, js):
        try:
            d = dataclass_from_json(Depiction, js)
            if isinstance(d, CharacterViewerDepiction) and d.spaz == MARK:
                v = ui.viewers.get(key, Vwr)
                if v is None and St.clip is not None and St.root is not None:
                    v = Vwr(St.clip, St.secs)
                    St.player = v.player
                    ui.viewers.add(key, v)
                return v
        except Exception:
            exception('x')
        return cur(key, js)

    maker.rcp = True
    ui.live_depictions[tid] = maker


def clk(ms):
    return f'{int(ms // 60000)}:{int(ms // 1000 % 60):02d}'


def drop():
    St.timer = None
    if St.player is not None:
        St.player.stop()
        St.player = None
    if St.vid:
        St.closing = True
        try:
            app.ui_v1.viewers.remove(St.vid)
        except Exception:
            pass
        St.closing = False
        St.vid = None
    if St.pic is not None and St.pic.exists():
        St.pic.delete()
    St.pic = None
    St.over = False
    St.fin = False
    St.playing = False
    St.wait = 0
    if St.bar is not None and St.bar.exists():
        St.bar.setval(0.0)
    if St.tlab is not None and St.tlab.exists():
        textwidget(edit=St.tlab, text='0:00 / 0:00')


def shut(*_):
    St.token += 1
    x = St.xdlg
    if x is not None and not x.going:
        x.dismiss()
    if St.pic is not None and St.pic.exists():
        St.pic.delete()
    St.pic = None
    drop()
    d, St.dlg = St.dlg, None
    St.snow = None
    St.scant = None
    St.root = St.status = St.step = St.bar = St.tlab = None
    St.btn = St.stopic = None
    St.playing = St.fin = False
    if d is not None and not d.going:
        d.dismiss()


HINT = 'Drag to look around, tap to fly toward a spot, long press to fly back.'


def say(text):
    if St.status is not None and St.status.exists():
        textwidget(edit=St.status, text=text)


def setbtn(on):
    b = St.btn
    if b is not None and b.exists():
        buttonwidget(edit=b, label='' if on else SpecialChar.PLAY_BUTTON.value)
    q = St.stopic
    if q is not None and q.exists():
        imagewidget(edit=q, opacity=1.0 if on else 0.0)
        if St.dlg is not None:
            St.dlg.rebase(q, 1.0 if on else 0.0)


def over(msg='Finished. Press play to watch it again.'):
    St.over = True
    St.playing = False
    setbtn(False)
    if St.pic is not None and St.pic.exists():
        imagewidget(edit=St.pic, opacity=0.0)
    St.bar.setval(1.0)
    St.snow = AppTimer(1 / 30, snow, repeat=True)
    say(msg)


def halt():
    if St.player is not None:
        St.player.stop()
    St.bar.setval(min(1.0, (St.player.sd / max(1, St.player.np)) if St.player else 0.0))
    over('Stopped. Press play to watch it again.')


def toggle():
    if St.playing:
        halt()
    else:
        go()


def poll():
    if St.root is None or not St.root.exists():
        St.timer = None
        return
    p = St.player
    if p is None or St.over or St.fin:
        return
    a, b = p.status().split('\n')
    e = p.tope(1)
    say(f'{St.note or HINT}\n{e[0] if e else b}')
    St.bar.setval(min(1.0, p.sd / max(1, p.np)))
    textwidget(edit=St.tlab, text=f'{clk(p.sd * 8)} / {clk(p.np * 8)}')
    if p.done:
        if St.wait == 0:
            p.calm()
        St.wait += 1
        if St.wait > 5:
            St.fin = True
            St.bar.setval(1.0)
            textwidget(edit=St.tlab, text=f'{clk(p.np * 8)} / {clk(p.np * 8)}')
            say('Playback finished.')


def scanpoll():
    if St.root is None or not St.root.exists() or St.bar is None:
        St.scant = None
        return
    St.bar.setbuf(St.prog[0])


def pick(v):
    St.secs = int(v)


def go():
    if St.root is None or not St.root.exists():
        return
    if St.clip is None:
        say('Still reading the replay ...')
        return
    say('Getting the scene ready ...')
    apptimer(0.1, CallPartial(show, St.clip, St.secs, St.token))


def fname(raw, default):
    n = ''.join(c for c in (raw or '') if c not in '\\/:*?"<>|' and ord(c) >= 32).strip().rstrip('.').strip()
    if n.lower().endswith('.brp'):
        n = n[:-4].rstrip()
    n = n or default
    out = f'{n}.brp'
    i = 2
    while exists(join(get_replays_dir(), out)):
        out = f'{n} ({i}).brp'
        i += 1
    return out


def exp():
    if St.root is None or not St.root.exists() or St.xdlg is not None:
        return
    if St.clip is None:
        say('still reading the replay ...')
        return
    secs = St.secs
    default = f'Flashback {secs}s {strftime("%m-%d %H.%M.%S")}'
    xd = Dialog(
        title='Export',
        text='',
        alab='Export',
        acall=CallPartial(xgo, secs, default),
        clab='Cancel',
        size=(400, 210),
        keep=True,
        tscale=0.7,
        zoom=St.zoom,
        onx=xgone,
    )
    St.xdlg = xd
    ink = (0.15, 0.15, 0.15)
    xd.s1 = [
        xd.ftxt(position=(16, 160), size=(0, 0), text='File name', h_align='left', v_align='center', maxwidth=200, scale=0.8, color=ink),
        xd.ftxt(position=(16, 90), size=(0, 0), text='.brp is added automatically', h_align='left', v_align='center', maxwidth=368, scale=0.5, color=(0.4, 0.4, 0.4)),
    ]
    xd.tb = TextBox(xd.root, text=default, hint='File name', position=(16, 104), size=(368, 40), scale=0.9)
    xd.kids.append(xd.tb)
    xd.tb.fade(xd.fval)


def xgo(secs, default):
    xd = St.xdlg
    if xd is None or St.xrun or not xd.root.exists():
        return
    name = fname(xd.tb.value(), default)
    out = join(get_replays_dir(), name)
    xd.kids.remove(xd.tb)
    xd.tb.delete()
    for w in xd.s1:
        if w.exists():
            w.delete()
    textwidget(edit=xd.bodyw, text=f'Exporting the last {secs}s ...\n{name}')
    xd.mkbtns(None, None, 'Cancel', None, None, None)
    ev = Event()
    St.xev = ev
    St.xrun = True
    Thread(target=xwork, args=(St.path, out, cut(St.clip, secs)[1], St.clip.size, ev, St.token), daemon=True).start()


def xgone():
    if St.xrun and St.xev is not None:
        St.xev.set()
        say('export cancelled')
    St.xrun = False
    St.xdlg = None
    St.xev = None


def xwork(src, out, ms, size, ev, tok):
    try:
        xport(src, out, ms, size, ev)
        if ev.is_set():
            try:
                remove(out)
            except OSError:
                pass
            return
        r = ('ok', basename(out), getsize(out) // 1024 + 1)
    except InterruptedError:
        return
    except Exception as e:
        r = ('err', f'{type(e).__name__}: {e}')
    pushcall(lambda: xfin(tok, ev, r), from_other_thread=True)


def xfin(tok, ev, r):
    xd = St.xdlg
    if tok != St.token or ev.is_set() or xd is None or St.xev is not ev:
        return
    St.xrun = False
    if r[0] == 'ok':
        name = r[1]
        St.note = f'saved {name} ({r[2]} KB)'
        textwidget(edit=xd.bodyw, text=f'Saved\n{name}\n({r[2]} KB)')
        xd.mkbtns('Show', CallPartial(watch, name), 'OK', None, None, None)
    else:
        St.note = f'export failed: {r[1]}'
        textwidget(edit=xd.bodyw, text=f'Export failed:\n{r[1]}')
        xd.mkbtns(None, None, 'OK', None, None, None)
    say(St.note)


def watch(name):
    xd = St.xdlg

    def fail(msg):
        say(msg)
        if xd is not None and xd.root.exists():
            textwidget(edit=xd.bodyw, text=msg)

    try:
        from bauiv1lib.watch import WatchWindow
        ui = app.ui_v1
        mw = ui.get_main_window()
        if mw is not None:
            win = mw.main_window_replace(lambda: WatchWindow())
        else:
            win = WatchWindow(transition='in_scale')
            ui.set_main_window(
                win,
                is_top_level=True,
                back_state=None,
                suppress_warning=True,
                restore_shared_state=False,
            )
        if win is None:
            fail('Could not open the Watch window from here.')
            return
        shut()
        pickrep(win, name)
        apptimer(0.1, CallPartial(pickrep, win, name))
    except Exception as e:
        exception('x')
        fail(f'Could not open Watch: {type(e).__name__}')


def pickrep(win, name):
    try:
        from bauiv1lib.watch import WatchWindow
        if not win._root_widget.exists():
            return
        tab = WatchWindow.TabID.MY_REPLAYS
        if win._current_tab != tab:
            win._set_tab(tab)
        col = win._columnwidget
        disp = name[:-4] if name.endswith('.brp') else name
        for ch in col.get_children():
            if textwidget(query=ch) == disp:
                win._my_replay_selected = name
                containerwidget(edit=win._root_widget, selected_child=win._tab_container)
                containerwidget(edit=win._tab_container, selected_child=win._scrollwidget)
                columnwidget(edit=col, selected_child=ch, visible_child=ch)
                break
    except Exception:
        exception('x')


def snow():
    if St.root is None or not St.root.exists():
        St.snow = None
        return
    for w in St.sq:
        g = random()
        imagewidget(edit=w, color=(g, g, g))


def tv(dlg):
    St.sq = []
    cw = VW / 22
    ch = VH / 12
    for r in range(12):
        for c in range(22):
            g = random()
            St.sq.append(dlg.fimg(texture=gettexture('white'), position=(VX + c * cw, VY + r * ch), size=(cw - 1, ch - 1), color=(g, g, g)))
    cx = VX + VW / 2
    cy = VY + VH / 2
    dlg.fimg(texture=gettexture('white'), position=(cx - 220, cy - 56), size=(440, 112), color=(0, 0, 0), opacity=0.75)
    dlg.fimg(texture=gettexture('tv'), position=(cx - 200, cy - 36), size=(72, 72))
    dlg.ftxt(position=(cx - 112, cy), size=(0, 0), text='FLASHBACK', big=True, h_align='left', v_align='center', maxwidth=312, scale=4.0, color=(1, 1, 1))


def opn(*_):
    try:
        shut()
        hook()
        St.token += 1
        vw, vh = get_virtual_screen_size()
        St.zoom = max(0.4, min(1.6, vw * 0.92 / WW, vh * 0.9 / HH))
        dlg = Dialog(
            title='Flashback',
            text='Reading __lastReplay.brp ...',
            alab=None,
            elab='Export BRP',
            ecall=exp,
            clab='Close',
            size=(WW, HH),
            keep=True,
            rect=(16, 94, WW - 32, 34),
            tscale=0.6,
            zoom=max(0.4, min(1.6, vw * 0.92 / WW, vh * 0.9 / HH)),
            onx=shut,
        )
        St.dlg = dlg
        St.root = dlg.root
        St.status = dlg.bodyw
        y = HH - 36 - 12 - 44
        ink = (0.15, 0.15, 0.15)
        dlg.ftxt(position=(16, y + 22), size=(0, 0), text='Replay the last', h_align='left', v_align='center', maxwidth=150, scale=0.9, color=ink)
        St.step = Stepper(parent=dlg.root, position=(170, y), size=(190, 44), value=St.secs, lo=1, hi=300, onv=pick)
        dlg.kids.append(St.step)
        dlg.ftxt(position=(372, y + 22), size=(0, 0), text='seconds', h_align='left', v_align='center', maxwidth=120, scale=0.9, color=ink)
        tv(dlg)
        St.snow = AppTimer(1 / 30, snow, repeat=True)
        St.btn = dlg.fbtn(texture=gettexture('white'), color=(0.0, 0.0, 0.0), textcolor=(1, 1, 1, 1), enable_sound=False, size=(28, 28), position=(16, 60), label=SpecialChar.PLAY_BUTTON.value, text_scale=0.8, on_activate_call=toggle)
        St.stopic = dlg.fimg(texture=gettexture('white'), position=(25, 69), size=(10, 10), color=(1, 1, 1), opacity=0.0)
        St.bar = Bar(parent=dlg.root, position=(52, 64), size=(WW - 160, 20), color=(0.0, 0.47, 0.84))
        dlg.kids.append(St.bar)
        St.tlab = dlg.ftxt(position=(WW - 16, 74), size=(0, 0), text='0:00 / 0:00', h_align='right', v_align='center', maxwidth=84, scale=0.7, color=ink)
        St.over = False
        St.path = join(get_replays_dir(), '__lastReplay.brp')
        St.note = ''
        St.prog = [0.0]
        St.scant = AppTimer(1 / 20, scanpoll, repeat=True)
        Thread(target=work, args=(St.path, St.token, St.prog), daemon=True).start()
    except Exception:
        exception('x')
        screenmessage('Flashback failed (see log)', color=(1, 0.3, 0.3))


def work(path, tok, prog):
    try:
        res = ('ok', rd(path, prog=prog))
    except Exception as e:
        res = ('err', f'{type(e).__name__}: {e}')
    pushcall(lambda: fin(tok, res), from_other_thread=True)


def fin(tok, res):
    if tok != St.token or St.root is None or not St.root.exists():
        return
    St.scant = None
    if res[0] == 'err':
        say(f'Could not read replay: {res[1]}')
        return
    St.bar.setbuf(1.0)
    clip = res[1]
    if not clip.frames or clip.scene is None:
        say('Nothing to show yet: the last replay has no action in it.')
        return
    St.clip = clip
    top = max(1, int(clip.ms / 1000))
    St.step.hi = top
    St.secs = min(St.secs, top)
    St.step.setval(St.secs)
    say(f'{top}s of replay found. Press play to watch it.')


def show(clip, secs, tok):
    if tok != St.token or St.root is None or not St.root.exists():
        return
    try:
        drop()
        St.snow = None
        viewer = Vwr(clip, secs)
        St.player = viewer.player
        St.vid = f'{KEY}|{tyid()}'
        app.ui_v1.viewers.add(St.vid, viewer)
        St.pic = imagewidget(
            parent=St.root,
            position=(VX, VY),
            size=(VW, VH),
            depiction_key=KEY,
            depiction_take_input=True,
            depiction_small_placeholder=True,
            depiction_overlay=True,
            depiction_backing_color=(0.04, 0.04, 0.06, 1.0),
            depiction=dataclass_to_json(
                CharacterViewerDepiction(spaz=MARK)
            ),
        )
        St.timer = AppTimer(0.1, poll, repeat=True)
        St.playing = True
        St.fin = False
        setbtn(True)
    except Exception as e:
        exception('x')
        say(f'Failed: {type(e).__name__}: {e}')


def patch():
    cls = InGameMenuWindow
    o = cls._get_custom_menu_entries
    if getattr(o, 'rcp', False):
        return

    def entries(self):
        r = list(o(self))
        r.append({'label': 'Flashback', 'call': opn})
        return r

    entries.rcp = True
    cls._get_custom_menu_entries = entries

# ba_meta require api 9
# ba_meta export babase.Plugin
class byBordd(Plugin):
    def on_app_running(s):
        patch()
