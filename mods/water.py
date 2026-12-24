# ba_meta require api 9
# Pool tile texture from evanw/webgl-water, Copyright 2011 Evan Wallace, MIT License.
from __future__ import annotations

import base64
import logging
import math
import os
import random
import struct
import threading
import time
import zlib
from types import SimpleNamespace
from typing import Any, override

import babase
import bascenev1 as bs
from bascenev1lib.gameutils import SharedObjects

N = 16
SIZE = 8.8
TILE = SIZE / N
DEPTH = 0.5
STEP = 0.05
K = 6
HZ = 30.0
G = 9.8
AUTO = False
HALF_X, HALF_Z = 10.0, 14.0
MAX_PROPS = 20  # oldest machine prop goes when there are more
# Pool map: the deck is at y=0, everything else is below it.
WATER_Y = -0.12
SHALLOW_Y = -0.62
DEEP_Y = -1.27
RAMP_X = 1.1  # the ramp runs from -RAMP_X (deep) to +RAMP_X (shallow)
EXIT_LENGTH, EXIT_WIDTH = 2.2, 2.0  # way out, near right corner
# Third level: the pool extends west into a deeper pit.
WEST_EXT = 4.4  # 8 ripple blocks
PIT_Y = -2.0
PIT_RAMP = 1.8  # length of the slope from the pit up to the deep floor
GAIN = 2.2
SHADE = 1.0
COLOR = (0.55, 0.85, 1.1)

SPLASH_OGG = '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'


POOL_TILES = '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'


class Sim:

    def __init__(self, n: int, dx: float, depth: float):
        self.w = w = n + 1
        self.n, self.dx, self.rest = n, dx, depth
        self.d = [depth] * (w * w)
        edges = [(y * w + x, y * w + x + 1)
                 for y in range(w) for x in range(w - 1)]
        edges += [(y * w + x, (y + 1) * w + x)
                  for y in range(w - 1) for x in range(w)]
        self.edges = edges
        self.f = [0.0] * len(edges)

    def step(self, dt: float) -> None:
        d, f, edges = self.d, self.f, self.edges
        area = self.dx * self.dx
        damp = 1.0 - 0.25 * dt
        gdt = G * dt
        out = [0.0] * len(d)
        for e, (a, b) in enumerate(edges):
            da, db = d[a], d[b]
            q = f[e] * damp + gdt * (da + db) * 0.5 * (da - db)
            f[e] = q
            if q > 0.0:
                out[a] += q
            else:
                out[b] -= q
        scale = [1.0 if o * dt <= v * area else v * area / (o * dt)
                 for o, v in zip(out, d)]
        k = dt / area
        for e, (a, b) in enumerate(edges):
            q = f[e]
            q *= scale[a] if q > 0.0 else scale[b]
            f[e] = q
            d[a] -= q * k
            d[b] += q * k

    def point(self, gx: float, gz: float) -> int:
        w = self.w
        x = min(w - 1, max(0, int(gx + 0.5)))
        z = min(w - 1, max(0, int(gz + 0.5)))
        return z * w + x

    def move(self, a: int, b: int, amount: float) -> None:
        amount = min(amount, self.d[a])
        self.d[a] -= amount
        self.d[b] += amount

    def crater(self, gx: float, gz: float, amount: float,
               radius: float = 2.0) -> None:
        w = self.w
        reach = int(radius * 2) + 1
        cx, cz = int(gx + 0.5), int(gz + 0.5)
        cells = []
        for z in range(max(0, cz - reach), min(w, cz + reach + 1)):
            for x in range(max(0, cx - reach), min(w, cx + reach + 1)):
                r2 = ((x - gx) ** 2 + (z - gz) ** 2) / (radius * radius)
                cells.append((z * w + x, (1.0 - r2) * math.exp(-r2)))
        if not cells:
            return
        mean = sum(v for _i, v in cells) / len(cells)
        d = self.d
        for i, v in cells:
            if v > mean:
                amount = min(amount, d[i] / (v - mean))
        for i, v in cells:
            d[i] -= amount * (v - mean)

    def height(self, gx: float, gz: float) -> float:
        w, d = self.w, self.d
        x = min(w - 2, max(0, int(gx)))
        z = min(w - 2, max(0, int(gz)))
        u, v = min(1.0, max(0.0, gx - x)), min(1.0, max(0.0, gz - z))
        i = z * w + x
        return ((d[i] * (1 - u) + d[i + 1] * u) * (1 - v)
                + (d[i + w] * (1 - u) + d[i + w + 1] * u) * v)

    def tiles(self) -> list[tuple[int, int, int] | None]:
        w, n, rest = self.w, self.n, self.rest
        h = [max(0.0, rest + (v - rest) * GAIN) if v > 0.01 else 0.0
             for v in self.d]
        q = [int(v / STEP + 0.5) for v in h]
        res: list[tuple[int, int, int] | None] = []
        for z in range(n):
            for x in range(n):
                i = z * w + x
                c = (q[i], q[i + 1], q[i + w], q[i + w + 1])
                base = min(c)
                if max(c) == 0:
                    res.append(None)
                    continue
                code = 0
                for j in (3, 2, 1, 0):
                    code = code * K + min(K - 1, c[j] - base)
                a, b, e, f = h[i], h[i + 1], h[i + w], h[i + w + 1]
                lift = (a + b + e + f) / 4 - rest
                slope = (b - a + f - e + e - a + f - b) / (2 * self.dx)
                light = SHADE * (1.6 * lift + 0.5 * slope)
                shade = int(min(0.6, max(-0.45, light)) * 16 + 100.5) - 100
                res.append((base, code, shade))
        return res


def _path(rel: str) -> str:
    return os.path.join(babase.app.env.python_directory_user, rel)


def _write(rel: str, data: bytes) -> None:
    path = _path(rel)
    if os.path.isfile(path) and os.path.getsize(path) == len(data):
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp = f'{path}.{threading.get_ident()}.tmp'
    with open(temp, 'wb') as f:
        f.write(data)
    os.replace(temp, path)


def mesh_name(code: int) -> str:
    return f'water2_{N}_{int(STEP * 1000)}_{code}'


def patch_bob(corners: list[float]) -> bytes:
    h00, h10, h01, h11 = corners
    verts, idx = bytearray(), []
    for j in range(3):
        v = j / 2
        for i in range(3):
            u = i / 2
            y = ((h00 * (1 - u) + h10 * u) * (1 - v)
                 + (h01 * (1 - u) + h11 * u) * v)
            sx = ((h10 - h00) * (1 - v) + (h11 - h01) * v) / TILE
            sz = ((h01 - h00) * (1 - u) + (h11 - h10) * u) / TILE
            ln = math.sqrt(sx * sx + 1 + sz * sz)
            verts += struct.pack(
                '<3f2H3h2x', (u - 0.5) * TILE, y, (v - 0.5) * TILE,
                int(u * 65535), int(v * 65535),
                int(-sx / ln * 32767), int(32767 / ln), int(-sz / ln * 32767))
    for j in range(2):
        for i in range(2):
            a = j * 3 + i
            idx += [a, a + 3, a + 4, a, a + 4, a + 1]
    return (struct.pack('<4I', 45623, 1, 9, len(idx) // 3) + bytes(verts)
            + struct.pack(f'<{len(idx)}H', *idx))


def water_texture() -> tuple[bytes, bytes]:
    ktx = bytearray(b'\xabKTX 11\xbb\r\n\x1a\n')
    ktx += struct.pack('<13I', 0x04030201, 0, 1, 0, 0x8D64, 0x1907,
                       64, 64, 0, 0, 1, 7, 0)
    dds = bytearray(b'DDS ')
    dds += struct.pack('<7I44x', 124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x20000,
                       64, 64, 2048, 0, 7)
    dds += struct.pack('<2I4s5I', 32, 4, b'DXT1', 0, 0, 0, 0, 0)
    dds += struct.pack('<5I', 0x401008, 0, 0, 0, 0)
    for size in (64, 32, 16, 8, 4, 2, 1):
        blocks = max(1, size // 4)
        etc, dxt = bytearray(), bytearray()
        for y in range(blocks):
            for x in range(blocks):
                a, b = x / blocks * math.tau, y / blocks * math.tau
                s = 0.0 if blocks < 4 else (
                    math.sin(a + 2 * b) + math.sin(2 * a - b)) / 2
                r, g, bl = (int(c + s * 22) for c in (150, 205, 232))
                etc += bytes((r & 0xF8, g & 0xF8, bl & 0xF8, 2, 0, 0, 0, 0))
                c565 = (r >> 3) << 11 | (g >> 2) << 5 | bl >> 3
                dxt += struct.pack('<2HI', c565, c565, 0)
        ktx += struct.pack('<I', len(etc)) + etc
        dds += dxt
    return bytes(ktx), bytes(dds)


def bake() -> None:
    for code in range(K ** 4):
        levels = [code // K ** j % K for j in range(4)]
        if min(levels) == 0:
            _write(f'meshes/{mesh_name(code)}.bob',
                   patch_bob([v * STEP for v in levels]))
    ktx, dds = water_texture()
    _write('textures/water_surface.ktx', ktx)
    _write('textures/water_surface.dds', dds)
    _write('audio/water_splash.ogg', base64.b64decode(SPLASH_OGG))
    bake_toys()


def _has_clients() -> bool:
    return any(c['client_id'] != -1 for c in bs.get_game_roster())

# Pool toys. 'radius' is the collision size, 'float' is the fraction under
# water at rest (above 1.0 sinks), 'bob'/'glide' are vertical/sideways water
# drag (higher stops sooner), 'splash' scales how big an entry splash is.
TOYS = {
    'ball': dict(body='sphere', body_scale=1.5, density=0.2, radius=0.45,
                 float=0.3, bob=6.0, glide=1.1, splash=0.8, max_speed=12.0,
                 spot=-2.5),
    'iron': dict(body='crate', body_scale=0.9, density=1.8, radius=0.315,
                 float=2.5, bob=5.0, glide=4.0, splash=2.5, max_speed=20.0,
                 spot=0.0),
    'duck': dict(body='sphere', body_scale=0.9, density=0.25, radius=0.27,
                 float=0.35, bob=5.0, glide=0.9, splash=0.6, max_speed=9.0,
                 upright=True, spot=2.5),
}

# Beach set: kind: (body, scale, density, float, spot x, z from pool edge,
# splash, stays upright)
for _k, (_body, _sc, _den, _fl, _x, _row, _spl, _up) in {
        'ring': ('sphere', 1.2, 0.12, 0.2, -4.0, 2.0, 0.7, True),
        'melon': ('sphere', 1.1, 0.6, 0.8, -2.2, 2.0, 1.3, False),
        'coconut': ('sphere', 0.7, 0.7, 0.7, -1.2, 2.0, 0.9, False),
        'flamingo': ('sphere', 1.3, 0.12, 0.25, 4.0, 2.0, 0.8, True),
        'star': ('sphere', 0.7, 1.6, 1.8, 1.4, 2.0, 0.7, True),
        'surf': ('crate', 0.8, 0.3, 0.25, -4.0, -9.8, 1.2, True),
        'bucket': ('crate', 0.8, 0.35, 0.4, -2.0, -9.8, 0.8, True),
        'cooler': ('crate', 1.1, 0.5, 0.45, 0.0, -9.8, 1.4, True),
        'chest': ('crate', 1.1, 1.8, 1.8, 2.0, -9.8, 1.8, True),
        'anchor': ('crate', 0.9, 3.0, 3.0, 4.0, -9.8, 2.2, True),
        'umbrella': ('crate', 1.0, 0.35, 0.4, -6.0, 3.0, 1.2, True),
        'chair': ('crate', 1.0, 0.4, 0.5, -3.2, 3.0, 1.2, True),
        'castle': ('crate', 1.1, 1.4, 1.5, -0.5, 3.0, 1.5, True),
        'crab': ('sphere', 0.9, 0.7, 0.8, 2.4, 3.0, 0.9, True),
        'turtle': ('sphere', 1.1, 0.5, 0.6, 5.4, 3.0, 1.1, True),
        'shark': ('sphere', 1.2, 0.2, 0.3, -6.0, -11.2, 1.2, True),
        'pineapple': ('sphere', 0.9, 0.6, 0.7, -3.2, -11.2, 1.0, False),
        'icecream': ('sphere', 0.9, 0.3, 0.4, -0.5, -11.2, 0.7, True),
        'radio': ('crate', 0.9, 1.3, 1.3, 2.4, -11.2, 1.3, True),
        'barrel': ('crate', 1.0, 0.45, 0.5, 5.4, -11.2, 1.5, False),
}.items():
    TOYS[_k] = dict(
        body=_body, body_scale=_sc, density=_den, float=_fl, spot=_x,
        row=_row, splash=_spl, upright=_up, texture='toy2_palette',
        radius=round((0.3 if _body == 'sphere' else 0.35) * _sc, 3),
        bob=5.0, glide=4.0 if _fl > 1 else 1.0,
        max_speed=20.0 if _fl > 1 else 11.0)
OTHER = dict(radius=0.25, float=0.6, bob=3.0, glide=2.0, splash=1.0)


def _mesh_data(verts: list, idx: list) -> bytes:
    data = bytearray()
    for x, y, z, u, v, nx, ny, nz in verts:
        data += struct.pack('<3f2H3h2x', x, y, z, int(u * 65535),
                            int(v * 65535), int(nx * 32767),
                            int(ny * 32767), int(nz * 32767))
    return (struct.pack('<4I', 45623, 1, len(verts), len(idx) // 3)
            + bytes(data) + struct.pack(f'<{len(idx)}H', *idx))


def _blob(verts: list, idx: list, center, size, u=None) -> None:
    """Append an ellipsoid. With u=None the texture wraps around it."""
    cols, rows = 24, 12
    base = len(verts)
    for j in range(rows + 1):
        lat = math.pi * (j / rows - 0.5)
        for i in range(cols + 1):
            lon = math.tau * i / cols
            d = (math.cos(lat) * math.sin(lon), math.sin(lat),
                 math.cos(lat) * math.cos(lon))
            n = [a / s for a, s in zip(d, size)]
            ln = math.hypot(*n)
            verts.append((*(c + a * s for c, a, s in zip(center, d, size)),
                          i / cols if u is None else u, j / rows,
                          *(a / ln for a in n)))
    for j in range(rows):
        for i in range(cols):
            a = base + j * (cols + 1) + i
            b = a + cols + 1
            idx += [a, a + 1, b + 1, a, b + 1, b]


def bake_toys() -> None:
    os.makedirs(_path('meshes'), exist_ok=True)
    os.makedirs(_path('textures'), exist_ok=True)

    verts: list = []
    idx: list = []
    r = TOYS['ball']['radius']
    _blob(verts, idx, (0, 0, 0), (r, r, r))
    _write('meshes/toy1_ball.bob', _mesh_data(verts, idx))

    verts, idx = [], []
    yellow, orange, black = 0.17, 0.5, 0.83
    for center, size, u in (
            ((0, -0.08, -0.02), (0.23, 0.19, 0.30), yellow),  # body
            ((0, 0.02, -0.29), (0.09, 0.11, 0.11), yellow),  # tail
            ((0, 0.17, 0.13), (0.17, 0.16, 0.16), yellow),  # head
            ((0, 0.13, 0.30), (0.09, 0.04, 0.09), orange),  # beak
            ((-0.09, 0.22, 0.26), (0.03, 0.035, 0.03), black),
            ((0.09, 0.22, 0.26), (0.03, 0.035, 0.03), black),
            ((-0.20, -0.06, -0.05), (0.06, 0.10, 0.18), yellow),  # wings
            ((0.20, -0.06, -0.05), (0.06, 0.10, 0.18), yellow)):
        _blob(verts, idx, center, size, u)
    _write('meshes/toy1_duck.bob', _mesh_data(verts, idx))

    h = TOYS['iron']['radius']
    c = [(x, y, z) for x in (-h, h) for y in (-h, h) for z in (-h, h)]
    faces = (((0, 1, 3, 2), (-1, 0, 0)), ((4, 6, 7, 5), (1, 0, 0)),
             ((0, 4, 5, 1), (0, -1, 0)), ((2, 3, 7, 6), (0, 1, 0)),
             ((0, 2, 6, 4), (0, 0, -1)), ((1, 5, 7, 3), (0, 0, 1)))
    verts, idx = [], []
    for corners, normal in faces:
        a = len(verts)
        for i, (u, v) in zip(corners, ((0, 0), (0, 1), (1, 1), (1, 0))):
            verts.append((*c[i], u, v, *normal))
        idx += [a, a + 1, a + 2, a, a + 2, a + 3]
    _write('meshes/toy1_iron.bob', _mesh_data(verts, idx))

    stripes = ((230, 30, 40), (245, 245, 245), (30, 90, 220),
               (245, 245, 245), (250, 200, 20), (245, 245, 245),
               (30, 170, 70), (245, 245, 245))
    _solid_textures('toy1_ball', lambda u, v: stripes[int(u * 8) % 8])
    swatches = ((255, 205, 20), (250, 110, 10), (16, 16, 20))
    _solid_textures('toy1_duck', lambda u, v: swatches[int(u * 3) % 3])

    def iron(u: float, v: float) -> tuple[int, int, int]:
        edge = min(u, v, 1 - u, 1 - v)
        rivet = any(math.hypot(u - a, v - b) < 0.06
                    for a in (0.08, 0.5, 0.92) for b in (0.08, 0.5, 0.92)
                    if (a, b) != (0.5, 0.5))
        g = 165 if rivet else 60 if edge < 0.16 else 100
        g += int(10 * math.sin(u * 37) * math.sin(v * 23))
        return g, g + 4, g + 12

    _solid_textures('toy1_iron', iron)
    bake_beach_toys()


PALETTE = ((230, 30, 40), (245, 245, 245), (30, 90, 220), (250, 200, 20),
           (30, 150, 60), (20, 80, 35), (110, 70, 35), (60, 38, 20),
           (255, 110, 170), (16, 16, 20), (250, 120, 20), (60, 200, 210),
           (120, 125, 135), (175, 120, 60), (230, 205, 140), (150, 60, 190))
(RED, WHITE, BLUE, YELLOW, GREEN, DKGREEN, BROWN, DKBROWN, PINK, BLACK,
 ORANGE, CYAN, GRAY, WOOD, SAND, PURPLE) = range(16)


def bake_beach_toys() -> None:
    def circle(n: int, r: float):
        for i in range(n):
            a = math.tau * i / n
            yield i, math.cos(a) * r, math.sin(a) * r

    # Each part: (center, half sizes, color), relative to the body center.
    models = {
        'ring': [((x, 0, z), (0.11, 0.11, 0.11), RED if i % 4 < 2 else WHITE)
                 for i, x, z in circle(16, 0.33)],
        'melon': [((0, 0, 0), (0.30, 0.30, 0.38), GREEN)] + [
            ((x, y, 0), (0.035, 0.035, 0.37), DKGREEN)
            for _i, x, y in circle(8, 0.28)],
        'coconut': [((0, 0, 0), (0.21, 0.22, 0.21), BROWN)] + [
            ((x, 0.19, z), (0.035, 0.03, 0.035), DKBROWN)
            for _i, x, z in circle(3, 0.07)],
        'flamingo': [((x, -0.22, z), (0.13, 0.13, 0.13), PINK)
                     for _i, x, z in circle(14, 0.30)] + [
            ((0, -0.05, 0.30), (0.07, 0.17, 0.07), PINK),
            ((0, 0.17, 0.34), (0.06, 0.15, 0.06), PINK),
            ((0, 0.33, 0.39), (0.11, 0.09, 0.11), PINK),
            ((0, 0.31, 0.51), (0.05, 0.05, 0.08), BLACK),
            ((0.09, 0.36, 0.42), (0.025, 0.025, 0.025), BLACK),
            ((-0.09, 0.36, 0.42), (0.025, 0.025, 0.025), BLACK),
            ((0, -0.12, -0.36), (0.07, 0.11, 0.09), PINK)],
        'star': [((0, -0.15, 0), (0.11, 0.07, 0.11), ORANGE)] + [
            ((x * k, -0.17, z * k), (0.08 - 0.05 * k, 0.05, 0.08 - 0.05 * k),
             ORANGE)
            for _i, x, z in circle(5, 0.3) for k in (0.35, 0.6, 0.85, 1.0)],
        'surf': [((0, -0.22, 0), (0.27, 0.05, 0.80), CYAN),
                 ((0, -0.20, 0), (0.06, 0.05, 0.78), WHITE),
                 ((0, -0.30, -0.55), (0.02, 0.09, 0.10), BLUE)],
        'bucket': [((0, y, 0), (0.17 + y * 0.2, 0.06, 0.17 + y * 0.2), BLUE)
                   for y in (-0.21, -0.11, -0.01, 0.09)] + [
            ((0, 0.14, 0), (0.18, 0.05, 0.18), SAND),
            *[((x, 0.14 + z, 0), (0.025, 0.025, 0.025), YELLOW)
            for _i, x, z in list(circle(16, 0.2))[:9]]],
        'cooler': [((0, -0.07, 0), (0.40, 0.29, 0.30), RED, True),
                   ((0, 0.27, 0), (0.42, 0.07, 0.32), WHITE, True),
                   ((0, 0.37, 0), (0.16, 0.03, 0.03), GRAY, True)],
        'chest': [((0, -0.11, 0), (0.40, 0.26, 0.28), WOOD, True),
                  ((0, 0.19, 0), (0.41, 0.09, 0.29), BROWN, True),
                  ((-0.25, 0.0, 0), (0.04, 0.39, 0.30), DKBROWN, True),
                  ((0.25, 0.0, 0), (0.04, 0.39, 0.30), DKBROWN, True),
                  ((0, 0.08, 0.30), (0.07, 0.09, 0.02), YELLOW, True)],
        'anchor': [((0, 0.02, 0), (0.05, 0.31, 0.05), GRAY, True),
                   ((0, 0.20, 0), (0.22, 0.04, 0.04), GRAY, True)] + [
            ((x, 0.39 + y, 0), (0.035, 0.035, 0.035), GRAY)
            for _i, x, y in circle(12, 0.08)] + [
            ((x, -0.04 - abs(y), 0), (0.065, 0.065, 0.065), GRAY)
            for _i, x, y in circle(20, 0.26)],
    }
    def ball(x, y, z, r, color):
        return ((x, y, z), (r, r, r), color)

    models.update({
        'machine': [((0, -0.25, 0), (0.55, 0.35, 0.45), RED, True),
                    ((0, 0.14, 0), (0.60, 0.05, 0.50), YELLOW, True),
                    ((0, 0.55, 0), (0.45, 0.40, 0.38), CYAN),
                    ((0, 0.97, 0), (0.16, 0.08, 0.16), RED),
                    ((0, -0.20, 0.46), (0.32, 0.18, 0.02), WHITE, True),
                    ((0, -0.30, 0.49), (0.18, 0.07, 0.02), BLACK, True),
                    ball(-0.14, -0.10, 0.50, 0.06, BLUE),
                    ball(0.14, -0.10, 0.50, 0.06, GREEN),
                    ball(-0.20, 0.55, 0.34, 0.12, PINK),
                    ball(0.16, 0.45, 0.37, 0.12, YELLOW),
                    ball(0.05, 0.75, 0.32, 0.11, PURPLE)],
        'umbrella': [((0, -0.32, 0), (0.22, 0.03, 0.22), GRAY),
                     ((0, 0.15, 0), (0.035, 0.48, 0.035), WHITE)] + [
            ((x * k, 0.72 - 0.22 * k * k, z * k), (0.15, 0.07, 0.15),
             RED if i % 4 < 2 else WHITE)
            for k in (0.33, 0.66, 1.0) for i, x, z in circle(16, 0.65)] + [
            ball(0, 0.75, 0, 0.09, YELLOW)],
        'chair': [((x, -0.23, z), (0.03, 0.12, 0.03), WOOD, True)
                  for x in (-0.24, 0.24) for z in (-0.24, 0.24)] + [
            ((0, -0.10, z), (0.27, 0.025, 0.045),
             CYAN if i % 2 else WHITE, True)
            for i, z in enumerate((-0.21, -0.11, -0.01, 0.09, 0.19, 0.29))] + [
            ((0, -0.03 + 0.1 * i, -0.24 - 0.035 * i), (0.27, 0.05, 0.025),
             WHITE if i % 2 else CYAN, True) for i in range(6)],
        'castle': [((0, -0.27, 0), (0.38, 0.115, 0.38), SAND, True),
                   ((0, -0.04, 0), (0.17, 0.13, 0.17), SAND, True),
                   ((0, -0.29, 0.39), (0.07, 0.09, 0.01), DKBROWN, True),
                   ((0, 0.22, 0), (0.012, 0.14, 0.012), BROWN, True),
                   ((0.08, 0.31, 0), (0.08, 0.05, 0.008), RED, True)] + [
            part for x in (-0.3, 0.3) for z in (-0.3, 0.3) for part in (
                ((x, -0.08, z), (0.10, 0.13, 0.10), SAND, True),
                ((x, 0.07, z), (0.06, 0.04, 0.06), WOOD, True))],
        'crab': [((0, -0.07, 0), (0.25, 0.12, 0.18), RED)] + [
            part for s in (-1, 1) for part in [
                ball(s * 0.29, 0.01, 0.17, 0.09, RED),
                ball(s * 0.34, 0.08, 0.23, 0.045, ORANGE),
                ((s * 0.09, 0.08, 0.13), (0.02, 0.09, 0.02), RED),
                ball(s * 0.09, 0.18, 0.14, 0.05, WHITE),
                ball(s * 0.09, 0.19, 0.185, 0.022, BLACK)] + [
                ((s * 0.29, -0.20, z), (0.09, 0.07, 0.025), ORANGE)
                for z in (-0.12, -0.02, 0.08)]],
        'turtle': [((0, -0.10, 0), (0.27, 0.17, 0.32), DKGREEN),
                   ((0, -0.15, 0), (0.30, 0.07, 0.35), BROWN),
                   ((0, -0.08, 0.38), (0.11, 0.10, 0.12), GREEN),
                   ((0, -0.18, -0.36), (0.04, 0.035, 0.08), GREEN)] + [
            ((s * 0.28, -0.26, z), (0.14, 0.05, 0.08), GREEN)
            for s in (-1, 1) for z in (-0.22, 0.20)] + [
            ball(s * 0.06, -0.04, 0.48, 0.025, BLACK) for s in (-1, 1)] + [
            ((x, 0.055, z), (0.06, 0.025, 0.07), GREEN)
            for x, z in ((0, 0), (0, 0.15), (0, -0.15))],
        'shark': [((0, -0.20, 0), (0.22, 0.16, 0.50), GRAY),
                  ((0, -0.25, 0.04), (0.18, 0.11, 0.44), WHITE),
                  ((0, -0.20, -0.52), (0.04, 0.07, 0.14), GRAY),
                  ((0, -0.05, -0.62), (0.025, 0.17, 0.07), GRAY)] + [
            ((0, -0.04 + 0.07 * i, 0.02 - 0.05 * i),
             (0.03, 0.07, 0.15 - 0.03 * i), GRAY) for i in range(5)] + [
            ball(s * 0.17, -0.15, 0.30, 0.035, BLACK) for s in (-1, 1)],
        'pineapple': [((0, -0.04, 0), (0.20, 0.25, 0.20), YELLOW)] + [
            ball(x * w, y, z * w, 0.035, ORANGE)
            for y, w in ((-0.17, 0.8), (-0.04, 1.0), (0.09, 0.85))
            for _i, x, z in circle(9, 0.19)] + [
            ((x, 0.28, z), (0.035, 0.13, 0.035), GREEN)
            for _i, x, z in circle(6, 0.07)] + [
            ((0, 0.35, 0), (0.04, 0.17, 0.04), DKGREEN)],
        'icecream': [((0, -0.24 + 0.07 * i, 0),
                      (0.04 + 0.025 * i, 0.05, 0.04 + 0.025 * i), WOOD)
                     for i in range(5)] + [
            ball(0, 0.14, 0, 0.17, PINK), ball(0, 0.34, 0, 0.14, WHITE),
            ball(0, 0.50, 0, 0.11, BROWN), ball(0.02, 0.62, 0, 0.045, RED)],
        'radio': [((0, -0.08, 0), (0.42, 0.23, 0.13), BLACK, True),
                  ((0, 0.0, 0.14), (0.12, 0.08, 0.01), GRAY, True),
                  ((0, -0.15, 0.14), (0.11, 0.05, 0.01), PURPLE, True),
                  ((0, 0.26, 0), (0.30, 0.025, 0.025), GRAY, True),
                  ((-0.29, 0.20, 0), (0.025, 0.06, 0.025), GRAY, True),
                  ((0.29, 0.20, 0), (0.025, 0.06, 0.025), GRAY, True)] + [
            part for x in (-0.27, 0.27) for part in (
                ((x, -0.09, 0.13), (0.13, 0.13, 0.025), GRAY),
                ((x, -0.09, 0.155), (0.085, 0.085, 0.02), BLACK),
                ball(x, -0.09, 0.175, 0.03, CYAN))],
        'barrel': [((0, 0, 0), (0.30, 0.38, 0.30), WOOD),
                   ((0, 0.34, 0), (0.20, 0.03, 0.20), BROWN),
                   ((0, -0.34, 0), (0.20, 0.03, 0.20), BROWN)] + [
            ball(x * w, y, z * w, 0.035, GRAY)
            for y, w in ((-0.22, 0.83), (0.22, 0.83))
            for _i, x, z in circle(26, 0.295)],
    })
    faces = (((0, 1, 3, 2), (-1, 0, 0)), ((4, 6, 7, 5), (1, 0, 0)),
             ((0, 4, 5, 1), (0, -1, 0)), ((2, 3, 7, 6), (0, 1, 0)),
             ((0, 2, 6, 4), (0, 0, -1)), ((1, 5, 7, 3), (0, 0, 1)))
    for kind, parts in models.items():
        verts: list = []
        idx: list = []
        for part in parts:
            center, size, color = part[:3]
            u = (color + 0.5) / 16
            if len(part) == 3:
                _blob(verts, idx, center, size, u)
                continue
            c = [tuple(p + d * h for p, d, h in zip(center, (x, y, z), size))
                 for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
            for corners, normal in faces:
                a = len(verts)
                verts += [(*c[i], u, 0.5, *normal) for i in corners]
                idx += [a, a + 1, a + 2, a, a + 2, a + 3]
        _write(f'meshes/toy1_{kind}.bob', _mesh_data(verts, idx))
    _solid_textures('toy2_palette', lambda u, v: PALETTE[int(u * 16) % 16])


class Toy(bs.Actor):
    """A grabbable, punchable pool object."""

    def __init__(self, kind: str, position: tuple[float, float, float]):
        super().__init__()
        self.kind, self.home = kind, position
        spec = TOYS[kind]
        shared = SharedObjects.get()
        materials = [shared.object_material]
        if kind == 'iron':
            materials.append(shared.footing_material)
        self.node = bs.newnode('prop', delegate=self, attrs={
            'density': spec['density'], 'body_scale': spec['body_scale'],
            'body': spec['body'], 'position': position,
            'mesh': bs.getmesh(f'toy1_{kind}'),
            'light_mesh': bs.getmesh(f'toy1_{kind}'),
            'color_texture': bs.gettexture(
                spec.get('texture', f'toy1_{kind}')),
            'max_speed': spec['max_speed'],
            'shadow_size': spec['radius'] * 1.3,
            'reflection': 'powerup' if kind == 'iron' else 'soft',
            'reflection_scale': [0.5 if kind == 'iron' else 0.2],
            'materials': materials})
        self.upright()

    def upright(self, amount: float = 1.0) -> None:
        """Turn toward level, keeping the heading."""
        try:
            w, x, y, z = self.node.rotate
            ln = math.hypot(w, y) or 1.0
            goal = (w / ln, 0.0, y / ln, 0.0) if ln > 0.01 else (1, 0, 0, 0)
            self.node.rotate = tuple(
                a + (b - a) * amount for a, b in zip((w, x, y, z), goal))
        except AttributeError:  # Older builds have no prop rotation.
            pass

    @override
    def handlemessage(self, msg: Any) -> Any:
        if isinstance(msg, bs.DieMessage):
            if self.node:
                self.node.delete()
        elif isinstance(msg, bs.OutOfBoundsMessage):
            if self.node:
                self.node.delete()
        elif isinstance(msg, bs.HitMessage):
            if self.node:
                self.node.handlemessage(
                    'impulse', *msg.pos, *msg.velocity, msg.magnitude,
                    msg.velocity_magnitude, msg.radius, 0,
                    *msg.force_direction)
        else:
            return super().handlemessage(msg)
        return None


class Machine(bs.Actor):
    """Punch it to get a random prop. It can't be moved or picked up."""

    RADIUS = 0.6

    def __init__(self, home: tuple, on_punch: Any):
        super().__init__()
        self.home, self.on_punch = home, on_punch
        shared = SharedObjects.get()
        no_pickup = bs.Material()
        no_pickup.add_actions(
            conditions=('they_have_material', shared.pickup_material),
            actions=('modify_part_collision', 'collide', False))
        mesh = bs.getmesh('toy1_machine')
        self.node = bs.newnode('prop', delegate=self, attrs={
            'body': 'crate', 'body_scale': 1.7, 'density': 20.0,
            'position': home, 'mesh': mesh, 'light_mesh': mesh,
            'color_texture': bs.gettexture('toy2_palette'),
            'gravity_scale': 0.0, 'shadow_size': 0.9,
            'reflection': 'soft', 'reflection_scale': [0.3],
            'materials': [shared.object_material, no_pickup]})

    def hold(self) -> None:
        if not self.node:
            return
        self.node.position = self.home
        self.node.velocity = (0, 0, 0)
        try:
            self.node.rotate = (1.0, 0.0, 0.0, 0.0)
        except AttributeError:
            pass

    @override
    def handlemessage(self, msg: Any) -> Any:
        if isinstance(msg, bs.DieMessage):
            if self.node:
                self.node.delete()
        elif isinstance(msg, bs.HitMessage):
            if msg.hit_type == 'punch':
                self.on_punch()
        elif not isinstance(msg, bs.OutOfBoundsMessage):
            return super().handlemessage(msg)
        return None


def _wake(node: bs.Node) -> None:
    """The engine freezes still bodies; a tiny nudge restarts them."""
    x, y, z = node.position
    node.handlemessage('impulse', x, y, z, 0, 0, 0,
                       0.001, 0, 0, 0, 0, 1, 0)


class Water:

    def __init__(self, activity: bs.Activity, depth: float):
        game_map = activity.map
        if isinstance(game_map, WaterMap):
            self.floor, cx, cz = WATER_Y - depth, 0.0, 0.0
        else:
            spawns = game_map.ffa_spawn_points
            self.floor = sorted(p[1] for p in spawns)[len(spawns) // 2] - 0.1
            cx = sum(p[0] for p in spawns) / len(spawns)
            cz = sum(p[2] for p in spawns) / len(spawns)
        self.ground = 0.0 if isinstance(game_map, WaterMap) else self.floor
        self.x0, self.z0 = cx - N * TILE / 2, cz - N * TILE / 2
        self.sim = Sim(N, TILE, depth)
        self.meshes: dict[int, bs.Mesh] = {}
        self.seen: dict[bs.Node, bool] = {}
        self.toys: dict[bs.Node, Toy] = {}
        self.blasts: set[bs.Node] = set()
        self.cooldown = 0.0
        self.n, self.tile, self.hz = N, TILE, HZ
        self.nx = N
        self.cost = 0.0
        texture = bs.gettexture('water_surface')
        self.sound = bs.getsound('water_splash')
        self.state: list[tuple[int, int, int] | None] = [None] * (N * N)
        self.nodes = [bs.newnode('terrain', attrs={
            'color_texture': texture, 'mesh': self._mesh(0),
            'position': (0, -100, 0), 'opacity': 0.55, 'lighting': True,
            'color': COLOR, 'reflection': 'soft',
            'reflection_scale': (0.3, 0.4, 0.55),
            'affect_bg_dynamics': False,
        }) for _ in range(N * N)]
        self.timer = bs.Timer(1.0 / HZ, self.tick, repeat=True)

    def _home(self, kind: str) -> tuple[float, float, float]:
        spec = TOYS[kind]
        return (self.x0 + self.nx * self.tile - SIZE / 2 + spec['spot'],
                self.ground + spec['radius'] + 0.1,
                self.z0 + SIZE + spec.get('row', 1.0))

    def _add_toy(self, kind: str, position: tuple) -> Toy:
        toy = Toy(kind, position)
        self.toys[toy.node] = toy
        return toy

    def spawn_toys(self, iron: Toy | None = None,
                   machine: Machine | None = None,
                   ball: Toy | None = None) -> None:
        if ball and ball.node:
            self.ball = self.toys[ball.node] = ball
        else:
            self.ball = self._add_toy('ball', self._home('ball'))
        if iron and iron.node:
            self.iron = self.toys[iron.node] = iron
        else:
            self.iron = self._add_toy('iron', self._home('iron'))
        # North west of the pool (north is -z, away from the camera).
        if machine and machine.node:
            self.machine = machine
            machine.on_punch = self._dispense
        else:
            self.machine = Machine(
            (self.x0 + self.nx * self.tile - SIZE / 2 - 11.5,
             self.ground + Machine.RADIUS,
             self.z0 + SIZE / 2 - 10.5), self._dispense)
        self.ready = 0.0
        self.keeper = bs.Timer(1.0 / 30, self._keep, repeat=True)

    def _keep(self) -> None:
        """Hold the machine still, forget dead props, bring the defaults back."""
        self.machine.hold()
        for node in [n for n in self.toys if not n]:
            del self.toys[node]
            self.seen.pop(node, None)
        if not self.iron.node:
            self.iron = self._add_toy('iron', self._home('iron'))
        if not self.ball.node:
            self.ball = self._add_toy('ball', self._home('ball'))

    def _dispense(self) -> None:
        if bs.time() < self.ready:
            return
        self.ready = bs.time() + 0.8
        extra = [t for t in self.toys.values()
                 if t not in (self.iron, self.ball) and t.node]
        if len(extra) >= MAX_PROPS:
            extra[0].handlemessage(bs.DieMessage())
        x, _y, z = self.machine.home
        kind = random.choice([k for k in TOYS if k != 'iron'])
        toy = self._add_toy(kind, (x + 1.3, self.ground + 1.5, z + 1.3))
        toy.node.velocity = (1.5, 2.5, 1.5)
        bs.getsound('dingSmall').play(position=self.machine.home)

    def _spec(self, node: bs.Node) -> dict:
        toy = self.toys.get(node)
        return OTHER if toy is None else TOYS[toy.kind]

    def _float(self, node: bs.Node, surface: float, gx: float, gz: float,
               dt: float) -> None:
        """Buoyancy, drag and wave push for one wet prop or bomb."""
        spec, toy = self._spec(node), self.toys.get(node)
        x, y, z = node.position
        vx, vy, vz = node.velocity
        r = spec['radius']
        under = min(1.0, max(0.0, (surface - (y - r)) / (2 * r)))
        node.gravity_scale = 1.0 - under / spec['float']
        if under <= 0.0:
            return

        # Passing waves push things downhill.
        sim = self.sim
        sx = (sim.height(gx + 0.5, gz) - sim.height(gx - 0.5, gz)) / self.tile
        sz = (sim.height(gx, gz + 0.5) - sim.height(gx, gz - 0.5)) / self.tile
        wave = math.hypot(sx, sz) > 0.08
        if wave and spec['float'] < 1.0:
            vx -= 6.0 * sx * under * dt
            vz -= 6.0 * sz * under * dt

        wet = min(1.0, under * 3.0)
        glide = math.exp(-spec['glide'] * wet * dt)
        vx, vz = vx * glide, vz * glide
        vy *= math.exp(-spec['bob'] * wet * dt)

        # Bounce gently off the pool edges instead of drifting out.
        if toy is not None:
            margin = r / self.tile
            if (gx < margin and vx < 0) or (gx > self.nx - margin and vx > 0):
                vx *= -0.6
            if (gz < margin and vz < 0) or (gz > self.n - margin and vz > 0):
                vz *= -0.6

        still = math.hypot(vx, vz) < 0.1 and abs(vy) < 0.15
        if still and not wave:
            vx = vz = 0.0
        if wave or (spec['float'] < 1.0
                    and abs(under - spec['float']) > 0.08):
            _wake(node)
        node.velocity = (vx, vy, vz)
        if toy is not None and TOYS[toy.kind].get('upright') and vy > -1.0:
            toy.upright(min(1.0, 4.0 * dt))

    def _land(self, node: bs.Node, dt: float) -> None:
        """Let toys on the deck roll to a stop."""
        toy = self.toys.get(node)
        if toy is None:
            return
        x, y, z = node.position
        if y - TOYS[toy.kind]['radius'] > self.ground + 0.08:
            return
        vx, vy, vz = node.velocity
        k = math.exp(-1.2 * dt)
        if math.hypot(vx, vz) < 0.1:
            k = 0.0
        node.velocity = (vx * k, vy, vz * k)
        if TOYS[toy.kind].get('upright') and k:
            toy.upright(min(1.0, 4.0 * dt))

    def _mesh(self, code: int) -> bs.Mesh:
        mesh = self.meshes.get(code)
        if mesh is None:
            mesh = self.meshes[code] = bs.getmesh(mesh_name(code))
        return mesh

    def stop(self) -> None:
        self.timer = None
        for node in self.nodes:
            if node:
                node.delete()
        self.keeper = None
        self.machine.handlemessage(bs.DieMessage())
        for toy in self.toys.values():
            toy.handlemessage(bs.DieMessage())
        self.toys = {}
        for node in self.seen:
            if node and node.getnodetype() in ('prop', 'bomb'):
                node.gravity_scale = 1.0
                _wake(node)
        self.seen = {}

    def _splash(self, x: float, y: float, z: float, power: float) -> None:
        if self.cooldown > 0.0:
            return
        self.cooldown = 0.1
        self.sound.play(volume=min(1.0, power * 0.25), position=(x, y, z))
        bs.emitfx(position=(x, y, z), velocity=(0, 2 + power, 0),
                  count=int(6 + 5 * power), scale=0.8, spread=0.5,
                  chunk_type='sweat')

    def tick(self) -> None:
        if _has_clients():
            self.stop()
            babase.screenmessage('Water off: other players joined.')
            return
        started = time.perf_counter()
        dt = 1.0 / HZ
        sim = self.sim
        self.cooldown -= dt
        self._bodies(dt)
        if random.random() < 0.15:
            i = random.randrange(sim.w * sim.w - 1)
            sim.move(i, i + 1, 0.025)
        speed = math.sqrt(G * max(sim.rest * 2, 0.1))
        steps = max(2, math.ceil(speed * dt / (0.45 * sim.dx)))
        for _ in range(steps):
            sim.step(dt / steps)
        for i, tile in enumerate(sim.tiles()):
            old = self.state[i]
            if tile == old:
                continue
            node = self.nodes[i]
            x = self.x0 + (i % N + 0.5) * TILE
            z = self.z0 + (i // N + 0.5) * TILE
            if tile is None:
                node.position = (x, -100, z)
            else:
                if old is None or old[1] != tile[1]:
                    node.mesh = self._mesh(tile[1])
                if old is None or old[0] != tile[0]:
                    node.position = (x, self.floor + tile[0] * STEP, z)
                if old is None or old[2] != tile[2]:
                    k = 1.0 + tile[2] / 16
                    foam = max(0, tile[2] - 3) * 0.08
                    node.color = (COLOR[0] * k + foam, COLOR[1] * k + foam,
                                  COLOR[2] * k + foam)
            self.state[i] = tile
        spent = time.perf_counter() - started
        self.cost += (spent - self.cost) * (0.1 if self.cost else 1.0)

    def _bodies(self, dt: float) -> None:
        sim = self.sim
        seen: dict[bs.Node, bool] = {}
        blasts: set[bs.Node] = set()
        nodes = bs.getnodes()
        held = {n.hold_node for n in nodes
                if n.getnodetype() == 'spaz' and n.hold_node}
        for node in nodes:
            kind = node.getnodetype()
            if kind not in ('spaz', 'prop', 'bomb', 'explosion'):
                continue
            x, y, z = node.position
            gx, gz = (x - self.x0) / self.tile, (z - self.z0) / self.tile
            if not (0 <= gx <= self.nx and 0 <= gz <= self.n):
                if kind in ('prop', 'bomb') and self.seen.get(node):
                    node.gravity_scale = 1.0
                if node not in held:
                    self._land(node, dt)
                continue
            surface = self.floor + sim.height(gx, gz)
            if kind == 'explosion':
                blasts.add(node)
                if node not in self.blasts and y - surface < 1.5:
                    sim.crater(gx, gz, 0.4, 2.0 * self.n / 16)
                    self._splash(x, surface, z, 3.0)
                continue
            if node in held:
                node.gravity_scale = 1.0
                seen[node] = False
                continue
            vx, vy, vz = node.velocity
            sub = min(1.0, max(0.0, (surface - y) / 0.5 + 0.3))
            spec = self._spec(node)
            wet = (sub > 0.0 if kind == 'spaz'
                   else y - spec['radius'] < surface)
            seen[node] = wet
            if wet:
                speed = math.hypot(vx, vz)
                if speed > 0.3:
                    scale = self.n / 16
                    amount = min(4.0, speed) * 0.3 * dt
                    reach = max(0, int(scale) - 1)
                    for ox in range(-reach, reach + 1):
                        for oz in range(-reach, reach + 1):
                            here = sim.point(gx + ox, gz + oz)
                            ahead = sim.point(
                                gx + ox + 1.5 * scale * vx / speed,
                                gz + oz + 1.5 * scale * vz / speed)
                            if ahead != here:
                                sim.move(here, ahead, amount)
                if self.seen.get(node) is False and vy < -1.5:
                    weight = 1.0 if kind == 'spaz' else spec['splash']
                    power = min(5.0, -vy / 3 * weight)
                    sim.crater(gx, gz, 0.09 * power, 1.3 * self.n / 16)
                    self._splash(x, surface, z, power)
            if kind == 'spaz':
                if wet:
                    # Sideways wading drag only; nothing pushes up.
                    fx, fz = -6 * vx, -6 * vz
                    mag = math.hypot(fx, fz)
                    if mag > 0.1:
                        node.handlemessage('impulse', x, y, z, 0, 0, 0,
                                           mag * sub, 0, 0, 0, fx, 0, fz)
            elif wet:
                self._float(node, surface, gx, gz, dt)
            else:
                if self.seen.get(node):
                    node.gravity_scale = 1.0
                self._land(node, dt)
        self.seen, self.blasts = seen, blasts


BLOCKS_SIDE = 16
BLOCK = SIZE / BLOCKS_SIDE
SUB = 8
FPS = 60
DIP = 0.4
STEP_WAVE, SMALL_WAVE, MEDIUM_WAVE, BIG_WAVE = range(4)
KINDS = (
    (2, 48, 0.17, 0.35, 9.0, 1.1, 2.0),
    (3, 66, 0.28, 0.45, 7.5, 1.4, 1.4),
    (4, 90, 0.42, 0.60, 6.0, 1.6, 1.0),
    (6, 120, 0.60, 0.75, 5.0, 1.8, 0.7),
)
OPACITY = 0.65
LAYERS = 3
MAX_LIVE = 14

# Walking wake: a V shaped line wave that points where you walk.
WAKE_SPAN = 3       # blocks each way from the drop point
WAKE_FPS = 30
WAKE_FRAMES = 42    # 1.4 s
WAKE_DIRS = 16      # headings; 4 are baked, the rest are rotations
WAKE_AMP = 0.34     # ridge height
WAKE_ANGLE = 35.0   # degrees between each arm and the walking line
WAKE_SPREAD = 0.75  # how fast the arms move apart
WAKE_GLOW = 1.25    # brighter crests
WAKE_EVERY = 0.45   # distance walked between wakes
SURGE_SPEED = 1.5   # upward speed that splashes from below
SURGE_DEPTH = 1.2   # how far under the surface that still shows
MAX_WAKES = 8
# Baked wake strengths: light, medium (a player), heavy.
WAKE_TIERS = (0.22, 0.45, 0.8)
PLAYER_MASS = 1.0


def wake_tier(mass: float) -> int:
    return 0 if mass < 0.8 else 1 if mass < 1.8 else 2


def body_mass(spec: dict) -> float:
    """Mass relative to a player."""
    if 'density' not in spec:
        return PLAYER_MASS
    return spec['density'] * spec['body_scale'] ** 3


def _envelope(r: float, t: float, kind: int):
    span, frames, amp, width, _k, speed, decay = KINDS[kind]
    reach, life = span * BLOCK, frames / FPS
    if r >= reach or t >= life:
        return None
    rise = min(1.0, t / 0.12)
    scale = (amp * (1.0 - (r / reach) ** 4) ** 2 * rise * rise
             * (3 - 2 * rise) * (1.0 - (t / life) ** 2))
    front = 0.2 + speed * t
    ring = math.exp(-((r - front) / width) ** 2 - decay * t)
    core = math.exp(-(r / (width * 0.7)) ** 2 - 3 * t)
    return scale, front, ring, core


def ripple_height(r: float, t: float, kind: int = BIG_WAVE) -> float:
    env = _envelope(r, t, kind)
    if env is None:
        return 0.0
    scale, front, ring, core = env
    y = scale * (ring * 1.2 * math.cos((r - front) * KINDS[kind][4])
                 - core * math.cos(11 * t))
    return y if y >= 0.0 else DIP * math.tanh(y / DIP)


def ripple_weight(r: float, t: float, kind: int) -> float:
    env = _envelope(r, t, kind)
    return 0.0 if env is None else env[0] * (env[2] + env[3])


def _wake_env(x: float, z: float, t: float, ang: int):
    """Strength, distance from the leading crest, along and side."""
    life = WAKE_FRAMES / WAKE_FPS
    edge = max(abs(x), abs(z)) / (WAKE_SPAN * BLOCK)
    if t >= life or edge >= 1.0:
        return 0.0, 0.0, 0.0, 0.0
    a = math.tau * ang / WAKE_DIRS
    along = x * math.cos(a) - z * math.sin(a)
    side = x * math.sin(a) + z * math.cos(a)
    # A slightly rounded tip, so the V doesn't have a sharp crease.
    bent = math.sqrt(side * side + 0.01) - 0.1
    beta = math.radians(WAKE_ANGLE)
    d = along * math.sin(beta) + bent * math.cos(beta) - WAKE_SPREAD * t
    # The arms get longer as they spread. Height holds, then dies late.
    length = 0.45 + 1.15 * t
    end = min(1.0, max(0.0, (t / life - 0.75) / 0.25))
    # The tip breaks up first, leaving the two arms to travel apart.
    gap = max(0.0, t - 0.45) * 0.9
    split = min(1.0, abs(side) / gap) ** 2 if gap else 1.0
    amp = (WAKE_AMP * min(1.0, t / 0.07) / math.sqrt(1.0 + 0.9 * t)
           * (1.0 - end * end * (3 - 2 * end))
           * math.exp(-(math.hypot(along, side) / length) ** 6)
           * (1.0 - edge ** 6) ** 2 * split)
    return amp, d, along, side


def wake_height(x: float, z: float, t: float, ang: int) -> float:
    amp, d, along, side = _wake_env(x, z, t, ang)
    if amp == 0.0:
        return 0.0
    # Leading ridge, trough, then two smaller ridges following it.
    y = amp * (math.exp(-(d / 0.15) ** 2)
               - 0.7 * math.exp(-((d + 0.23) / 0.13) ** 2)
               + 0.6 * math.exp(-((d + 0.45) / 0.13) ** 2)
               - 0.3 * math.exp(-((d + 0.66) / 0.13) ** 2))
    # Churned water where the foot went in.
    churn = math.exp(-(along * along + side * side) / 0.16 - 3.5 * t)
    return y + (0.7 * WAKE_AMP * churn * min(1.0, t / 0.05)
                * math.sin(11 * along + 17 * t) * math.cos(12 * side - 9 * t))


def wake_weight(x: float, z: float, t: float, ang: int) -> float:
    """How strongly a block shows a wake (decides which layers to keep)."""
    return max(abs(wake_height(x + (i / 4 - 0.5) * BLOCK,
                               z + (j / 4 - 0.5) * BLOCK, t, ang))
               for i in range(5) for j in range(5))


def _wake_block(b: int) -> tuple[float, float]:
    side = 2 * WAKE_SPAN
    return ((b % side - WAKE_SPAN + 0.5) * BLOCK,
            (b // side - WAKE_SPAN + 0.5) * BLOCK)


def _turn(x: float, z: float, turns: int) -> tuple[float, float]:
    """Undo `turns` quarter turns of a node."""
    for _ in range(turns % 4):
        x, z = -z, x
    return x, z


def bake_wakes(step: Any = None) -> None:
    for tier, power in enumerate(WAKE_TIERS):
        for ang in range(WAKE_DIRS // 4):
            for f in range(WAKE_FRAMES):
                t = f / WAKE_FPS
                if step:
                    step()
                for b in range((2 * WAKE_SPAN) ** 2):
                    rel = f'meshes/wake4_{tier}_{ang}_{f}_{b}.bob'
                    cx, cz = _wake_block(b)
                    if (os.path.isfile(_path(rel))
                            or power * wake_weight(cx, cz, t, ang) < 0.012):
                        continue

                    def height(x: float, z: float) -> float:
                        y = power * wake_height(x, z, t, ang)
                        return y if y >= 0.0 else DIP * math.tanh(y / DIP)

                    _write(rel, _block_bob(cx, cz, t, 0, height, WAKE_GLOW))


def _depth_color(u: float, v: float) -> tuple[int, int, int]:
    stops = ((0.0, (2, 8, 32)), (0.22, (6, 34, 92)), (0.42, (20, 100, 170)),
             (0.6, (50, 180, 220)), (0.8, (165, 232, 245)),
             (1.0, (255, 255, 255)))
    for (a, low), (b, high) in zip(stops, stops[1:]):
        if u <= b:
            k = max(0.0, (u - a) / (b - a))
            return tuple(int(x + (y - x) * k) for x, y in zip(low, high))
    return stops[-1][1]


def _tone(y: float, slope: float) -> int:
    u = 0.42 + y * (0.95 if y > 0 else 1.5) - 0.12 * slope
    return int(min(0.97, max(0.03, u)) * 65535)


def _block_bob(cx: float, cz: float, t: float, kind: int,
               height=None, glow: float = 1.0) -> bytes:
    step = BLOCK / SUB
    w = SUB + 1
    pad = w + 2
    if height is None:
        def height(x: float, z: float) -> float:
            return ripple_height(math.hypot(x, z), t, kind)
    hs = [height(cx - BLOCK / 2 + (i - 1) * step,
                 cz - BLOCK / 2 + (j - 1) * step)
          for j in range(pad) for i in range(pad)]
    verts, idx = bytearray(), []
    for j in range(w):
        for i in range(w):
            k = (j + 1) * pad + i + 1
            sx = (hs[k + 1] - hs[k - 1]) / (2 * step)
            sz = (hs[k + pad] - hs[k - pad]) / (2 * step)
            ln = math.sqrt(sx * sx + 1 + sz * sz)
            verts += struct.pack(
                '<3f2H3h2x', i * step - BLOCK / 2, hs[k],
                j * step - BLOCK / 2, _tone(hs[k] * glow, math.hypot(sx, sz)), 32768,
                int(-sx / ln * 32767), int(32767 / ln), int(-sz / ln * 32767))
    for j in range(SUB):
        for i in range(SUB):
            a = j * w + i
            idx += [a, a + w, a + w + 1, a, a + w + 1, a + 1]
    return (struct.pack('<4I', 45623, 1, w * w, len(idx) // 3) + bytes(verts)
            + struct.pack(f'<{len(idx)}H', *idx))


def _reached(kind: int, b: int) -> bool:
    span = KINDS[kind][0]
    return (b % span) ** 2 + (b // span) ** 2 < span * span


def bake_ripples(step: Any = None) -> None:
    os.makedirs(_path('meshes'), exist_ok=True)
    _solid_textures('water_depth', _depth_color, 256, 16)
    if not os.path.isfile(_path('meshes/wrip4_flat.bob')):
        _write('meshes/wrip4_flat.bob', _block_bob(0, 0, 9.0, STEP_WAVE))
    for kind, (span, frames, *_rest) in enumerate(KINDS):
        for f in range(frames):
            if step:
                step()
            for b in range(span * span):
                rel = f'meshes/wrip4_{kind}_{f}_{b}.bob'
                if _reached(kind, b) and not os.path.isfile(_path(rel)):
                    _write(rel, _block_bob((b % span + 0.5) * BLOCK,
                                           (b // span + 0.5) * BLOCK,
                                           f / FPS, kind))


def quadrant(ox: float, oz: float) -> tuple[int, int, int]:
    if ox > 0 and oz > 0:
        a, b, turns = ox, oz, 0
    elif ox > 0:
        a, b, turns = -oz, ox, 1
    elif oz < 0:
        a, b, turns = -ox, -oz, 2
    else:
        a, b, turns = oz, -ox, 3
    return int(a), int(b), turns


class RippleField:
    n, dx = BLOCKS_SIDE, BLOCK

    def __init__(self, depth: float):
        self.rest = depth
        self.live: list[dict] = []
        self.pending: list[tuple[int, int, int]] = []
        self.wakes: list[dict] = []

    def wake(self, gx: float, gz: float, vx: float, vz: float,
             mass: float = PLAYER_MASS) -> None:
        heading = math.atan2(-vz, vx) / math.tau
        turns, ang = divmod(int(round(heading * WAKE_DIRS)) % WAKE_DIRS,
                            WAKE_DIRS // 4)
        if len(self.wakes) >= MAX_WAKES:
            self.wakes.pop(0)
        self.wakes.append({'x': int(gx + 0.5), 'z': int(gz + 0.5),
                           'turns': turns, 'ang': ang, 'start': bs.time(),
                           'tier': wake_tier(mass)})

    def drop(self, gx: float, gz: float, kind: int) -> None:
        self.pending.append((int(gx + 0.5), int(gz + 0.5), kind))

    def crater(self, gx: float, gz: float, amount: float = 0.0,
               radius: float = 0.0) -> None:
        self.drop(gx, gz, BIG_WAVE)

    def height(self, gx: float, gz: float) -> float:
        now = bs.time()
        total = sum(
            ripple_height(math.hypot(gx - r['x'], gz - r['z']) * BLOCK,
                          now - r['start'], r['kind'])
            for r in self.live if r['kind'] != STEP_WAVE)
        total += sum(
            WAKE_TIERS[w['tier']] * wake_height(*_turn((gx - w['x']) * BLOCK, (gz - w['z']) * BLOCK,
                               w['turns']), now - w['start'], w['ang'])
            for w in self.wakes)
        return self.rest + max(-DIP, min(0.7, total))


class RippleWater(Water):
    def __init__(self, activity: bs.Activity, depth: float):
        game_map = activity.map  # type: ignore[attr-defined]
        if isinstance(game_map, WaterMap):
            self.floor, cx, cz = WATER_Y - depth, 0.0, 0.0
        else:
            spawns = game_map.ffa_spawn_points
            self.floor = sorted(p[1] for p in spawns)[len(spawns) // 2] - 0.1
            cx = sum(p[0] for p in spawns) / len(spawns)
            cz = sum(p[2] for p in spawns) / len(spawns)
        self.ground = 0.0 if isinstance(game_map, WaterMap) else self.floor
        ext = WEST_EXT if isinstance(game_map, WaterMap) else 0.0
        self.x0, self.z0 = cx - SIZE / 2 - ext, cz - SIZE / 2
        self.n, self.tile, self.hz = BLOCKS_SIDE, BLOCK, FPS
        self.nx = BLOCKS_SIDE + int(round(ext / BLOCK))
        self.sim = RippleField(depth)
        self.seen, self.blasts = {}, set()
        self.toys: dict[bs.Node, Toy] = {}
        self.fall: dict[bs.Node, float] = {}
        self.surged: set[bs.Node] = set()
        self.travel: dict[bs.Node, tuple[float, float]] = {}
        self.cooldown, self.cost, self.frame = 0.0, 0.0, 0
        bake_ripples()
        bake_wakes()
        self.flat = bs.getmesh('wrip4_flat')
        self.wake_frames = []
        for tier, power in enumerate(WAKE_TIERS):
            angles = []
            for ang in range(WAKE_DIRS // 4):
                frames = []
                for f in range(WAKE_FRAMES):
                    blocks = []
                    for i in range((2 * WAKE_SPAN) ** 2):
                        weight = power * wake_weight(
                            *_wake_block(i), f / WAKE_FPS, ang)
                        blocks.append(None if weight < 0.012 else (
                            weight,
                            bs.getmesh(f'wake4_{tier}_{ang}_{f}_{i}')))
                    frames.append(blocks)
                angles.append(frames)
            self.wake_frames.append(angles)
        self.frames = [
            [[bs.getmesh(f'wrip4_{kind}_{f}_{b}') if _reached(kind, b)
              else self.flat for b in range(span * span)]
             for f in range(frames)]
            for kind, (span, frames, *_rest) in enumerate(KINDS)]
        self.weights = [
            [[ripple_weight(math.hypot(b % span + 0.5, b // span + 0.5)
                            * BLOCK, f / FPS, kind)
              for b in range(span * span)] for f in range(frames)]
            for kind, (span, frames, *_rest) in enumerate(KINDS)]
        self.sound = bs.getsound('water_splash')
        self.texture = bs.gettexture('water_depth')
        n, nx = BLOCKS_SIDE, self.nx
        self.spots = [(self.x0 + (i % nx + 0.5) * BLOCK, self.floor + depth,
                       self.z0 + (i // nx + 0.5) * BLOCK)
                      for i in range(nx * n)]
        self.layers = [[self._layer(k)] for k in range(nx * n)]
        self.nodes = [layers[0][0] for layers in self.layers]
        self.dirty: set[int] = set()
        self.timer = bs.Timer(1.0 / FPS, self.tick, repeat=True)

    def _layer(self, k: int) -> list:
        node = bs.newnode('terrain', attrs={
            'color_texture': self.texture, 'mesh': self.flat,
            'position': self.spots[k], 'opacity': OPACITY, 'lighting': True,
            'color': (1.0, 1.0, 1.0), 'reflection': 'soft',
            'reflection_scale': (0.12, 0.16, 0.22),
            'affect_bg_dynamics': False,
        })
        return [node, (self.flat, 0, OPACITY)]

    def stop(self) -> None:
        for layers in self.layers:
            for node, _state in layers[1:]:
                if node:
                    node.delete()
            del layers[1:]
        super().stop()

    def _launch(self, x: int, z: int, kind: int) -> None:
        now = bs.time()
        live = self.sim.live
        if any(r['x'] == x and r['z'] == z and r['kind'] >= kind
               and now - r['start'] < 0.15 for r in live):
            return
        if len(live) >= MAX_LIVE:
            live.remove(min(live, key=lambda r: (r['kind'], r['start'])))
        live.append({'x': x, 'z': z, 'start': now, 'kind': kind})

    def _blend(self) -> None:
        n, nx = BLOCKS_SIDE, self.nx
        now = bs.time()
        found: dict[int, list] = {}
        for ripple in list(self.sim.live):
            kind, x, z = ripple['kind'], ripple['x'], ripple['z']
            span, frames = KINDS[kind][0], KINDS[kind][1]
            f = int((now - ripple['start']) * FPS)
            if f >= frames:
                self.sim.live.remove(ripple)
                continue
            meshes, weights = self.frames[kind][f], self.weights[kind][f]
            for j in range(max(0, z - span), min(n, z + span)):
                for i in range(max(0, x - span), min(nx, x + span)):
                    a, b, turns = quadrant(i - x + 0.5, j - z + 0.5)
                    at = b * span + a
                    if meshes[at] is not self.flat:
                        found.setdefault(j * nx + i, []).append(
                            (weights[at], meshes[at], turns))
        for wake in list(self.sim.wakes):
            f = int((now - wake['start']) * WAKE_FPS)
            if f >= WAKE_FRAMES:
                self.sim.wakes.remove(wake)
                continue
            x, z, turns = wake['x'], wake['z'], wake['turns']
            blocks = self.wake_frames[wake['tier']][wake['ang']][f]
            for j in range(max(0, z - WAKE_SPAN), min(n, z + WAKE_SPAN)):
                for i in range(max(0, x - WAKE_SPAN), min(nx, x + WAKE_SPAN)):
                    a, b = _turn(i - x + 0.5, j - z + 0.5, turns)
                    part = blocks[int(b + WAKE_SPAN) * 2 * WAKE_SPAN
                                  + int(a + WAKE_SPAN)]
                    if part is not None:
                        found.setdefault(j * nx + i, []).append(
                            (part[0], part[1], turns))
        for k in self.dirty | set(found):
            self._show(k, found.get(k, []))
        self.dirty = set(found)

    def _show(self, k: int, parts: list) -> None:
        parts.sort(key=lambda p: p[0], reverse=True)
        parts = parts[:LAYERS]
        parts = parts[:1] + [p for p in parts[1:] if p[0] > 0.012]
        total = sum(p[0] for p in parts)
        if len(parts) < 2:
            wanted = [(parts[0][1], parts[0][2], OPACITY) if parts
                      else (self.flat, 0, OPACITY)]
        else:
            wanted = [
                (mesh, turns,
                 round(1.0 - (1.0 - OPACITY) ** (weight / total), 2))
                for weight, mesh, turns in parts]
        layers = self.layers[k]
        while len(layers) < len(wanted):
            layers.append(self._layer(k))
        while len(layers) > len(wanted):
            layers.pop()[0].delete()
        for layer, want in zip(layers, wanted):
            node, have = layer
            if have == want:
                continue
            if have[0] is not want[0]:
                node.mesh = want[0]
            if have[1] != want[1]:
                node.rotate = (0, 90 * want[1], 0)
            if have[2] != want[2]:
                node.opacity = want[2]
            layer[1] = want

    def _bodies(self, dt: float) -> None:
        sim = self.sim
        now = bs.time()
        level = self.floor + sim.rest
        seen: dict[bs.Node, bool] = {}
        fall: dict[bs.Node, float] = {}
        travel: dict[bs.Node, tuple[float, float]] = {}
        blasts: set[bs.Node] = set()
        surged: set[bs.Node] = set()
        nodes = bs.getnodes()
        held = {n.hold_node for n in nodes
                if n.getnodetype() == 'spaz' and n.hold_node}
        for node in nodes:
            kind = node.getnodetype()
            if kind not in ('spaz', 'prop', 'bomb', 'explosion'):
                continue
            x, y, z = node.position
            gx, gz = (x - self.x0) / self.tile, (z - self.z0) / self.tile
            if not (0 <= gx <= self.nx and 0 <= gz <= self.n):
                if kind in ('prop', 'bomb') and self.seen.get(node):
                    node.gravity_scale = 1.0
                if node not in held:
                    self._land(node, dt)
                continue
            surface = self.floor + sim.height(gx, gz)
            if kind == 'explosion':
                blasts.add(node)
                if node not in self.blasts and y - surface < 1.5:
                    sim.drop(gx, gz, BIG_WAVE)
                    self._splash(x, surface, z, 3.0)
                continue
            if node in held:
                node.gravity_scale = 1.0
                seen[node] = False
                continue
            vx, vy, vz = node.velocity
            speed = math.hypot(vx, vz)
            sub = min(1.0, max(0.0, (surface - y) / 0.5 + 0.3))
            spec = self._spec(node)
            wet = (y < level + 0.15 if kind == 'spaz'
                   else y - spec['radius'] < level + 0.05)
            seen[node] = wet
            fall[node] = -vy
            # Bursting up from below also rings the surface, once per jump.
            if node in self.surged and vy > 0.0:
                surged.add(node)
            elif (vy > SURGE_SPEED and (wet or self.seen.get(node))
                    and y > level - SURGE_DEPTH):
                weight = 1.0 if kind == 'spaz' else spec['splash']
                impact = (vy + 0.25 * speed) * weight
                sim.drop(gx, gz, SMALL_WAVE if impact < 3.0 else
                         MEDIUM_WAVE if impact < 6.0 else BIG_WAVE)
                self._splash(x, level, z, min(5.0, impact / 2))
                surged.add(node)
            if wet:
                drop = max(-vy, self.fall.get(node, 0.0))
                gone, last = self.travel.get(node, (9.0, -9.0))
                gone += speed * dt
                if self.seen.get(node) is False and drop > 0.8:
                    weight = 1.0 if kind == 'spaz' else spec['splash']
                    impact = (drop + 0.25 * speed) * weight
                    wave = (SMALL_WAVE if impact < 3.0 else
                            MEDIUM_WAVE if impact < 6.0 else BIG_WAVE)
                    sim.drop(gx, gz, wave)
                    self._splash(x, level, z, min(5.0, impact / 2))
                    gone, last = 0.0, now
                elif kind == 'spaz' and speed > 0.6:
                    if gone >= WAKE_EVERY and now - last >= 0.1:
                        mass = PLAYER_MASS
                        if node.hold_node:
                            mass += body_mass(self._spec(node.hold_node))
                        sim.wake(gx, gz, vx, vz, mass)
                        gone, last = 0.0, now
                elif (kind == 'prop' and speed > 1.2
                        and 'density' in spec and spec['float'] < 1.0):
                    if gone >= WAKE_EVERY and now - last >= 0.18:
                        sim.wake(gx, gz, vx, vz, body_mass(spec))
                        gone, last = 0.0, now
                elif kind != 'spaz' and speed > 1.2:
                    fast = speed > 4.5
                    if gone >= (1.1 if fast else 0.6) and now - last >= 0.18:
                        sim.drop(gx, gz, SMALL_WAVE if fast else STEP_WAVE)
                        gone, last = 0.0, now
                travel[node] = (gone, last)
            if kind == 'spaz':
                if sub > 0.0:
                    # Sideways wading drag only; nothing pushes up.
                    fx, fz = -6 * vx, -6 * vz
                    mag = math.hypot(fx, fz)
                    if mag > 0.1:
                        node.handlemessage('impulse', x, y, z, 0, 0, 0,
                                           mag * sub, 0, 0, 0, fx, 0, fz)
            elif wet:
                self._float(node, surface, gx, gz, dt)
            else:
                if self.seen.get(node) is not None:
                    node.gravity_scale = 1.0
                self._land(node, dt)
        self.seen, self.blasts = seen, blasts
        self.fall, self.travel = fall, travel
        self.surged = surged

    def tick(self) -> None:
        if _has_clients():
            self.stop()
            babase.screenmessage('Water off: other players joined.')
            return
        started = time.perf_counter()
        self.frame += 1
        if self.frame % 2 == 0:
            self.cooldown -= 2.0 / FPS
            self._bodies(2.0 / FPS)
        for x, z, kind in self.sim.pending:
            self._launch(x, z, kind)
        self.sim.pending.clear()
        self._blend()
        spent = time.perf_counter() - started
        self.cost += (spent - self.cost) * (0.1 if self.cost else 1.0)


def _mode() -> str:
    return babase.app.config.get('water_mode', 'ripple')


def mode(name: str) -> None:
    if name not in ('ripple', 'sim'):
        babase.screenmessage("Use water.mode('ripple') or water.mode('sim').")
        return
    act, water = _current()
    if water is not None:
        toggle()
    babase.app.config['water_mode'] = name
    babase.app.config.commit()
    if water is not None:
        toggle()
    babase.screenmessage(f'Water mode: {name}.')


_BUILD_LOCK = threading.Lock()


class Builder:
    """Bakes files on a worker thread and shows each thing once ready.

    Only file writing happens on the thread; every node is made back on
    the game thread.
    """

    WIDTH, HEIGHT, Y = 500.0, 22.0, 220.0
    PAUSE = 0.3  # so cached builds still animate
    STEPS = 828  # ripple plus wake frames
    COLUMNS = int(round((SIZE + WEST_EXT) / BLOCK))

    def __init__(self, activity: bs.Activity, depth: float):
        self.activity, self.depth = activity, depth
        self.ripple = _mode() != 'sim'
        game_map = activity.map
        self.map = game_map if isinstance(game_map, WaterMap) else None
        self.iron: Toy | None = None
        self.ball: Toy | None = None
        self.machine: Machine | None = None
        self.blocks: list[bs.Node] = []
        self.done = 0
        white = bs.gettexture('white')
        self.ui = [bs.newnode('image', attrs={
            'texture': white, 'attach': 'center', 'absolute_scale': True,
            'position': (x, self.Y), 'scale': (w, h), 'color': color,
            'opacity': 0.85}) for x, w, h, color in (
                (0, self.WIDTH + 8, self.HEIGHT + 8, (0.05, 0.05, 0.08)),
                (-self.WIDTH / 2, 1, self.HEIGHT, (0.2, 0.8, 1.0)))]
        self.fill = self.ui[1]
        self.label = bs.newnode('text', attrs={
            'text': 'Build progress: 0%', 'h_attach': 'center',
            'v_attach': 'center', 'h_align': 'center', 'v_align': 'center',
            'position': (0, self.Y + 34), 'scale': 1.1,
            'color': (1, 1, 1, 1), 'shadow': 1.0})
        self.ui.append(self.label)
        self.holder = bs.Timer(1.0 / 30, self._hold, repeat=True)
        threading.Thread(target=self._work, daemon=True).start()

    def _post(self, call: Any, *args: Any) -> None:
        """Run call on the game thread, if the activity still exists."""
        def run() -> None:
            if self.activity.expired:
                return
            with self.activity.context:
                call(*args)

        babase.pushcall(run, from_other_thread=True)

    def _work(self) -> None:
        try:
            with _BUILD_LOCK:
                stages = (
                    (bake_deck, 8, 'show_deck'), (bake_sky, 10, 'show_sky'),
                    (bake_pool, 20, 'show_pool'),
                    (bake_toys, 27, self._show_machine),
                    (None, 30, self._show_iron),
                    (bake, 35, None))
                for job, percent, show in stages:
                    if job:
                        job()
                    if isinstance(show, str):
                        if self.map is not None:
                            self._post(getattr(self.map, show))
                    elif show:
                        self._post(show)
                    self._post(self._progress, percent)
                    time.sleep(self.PAUSE)
                if self.ripple:
                    bake_ripples(self._step)
                    bake_wakes(self._step)
            self._post(self._finish)
        except Exception:
            logging.exception('water: build failed')
            self._post(self._fail)

    def _step(self) -> None:
        self.done += 1
        if self.done % 6 == 0:
            self._post(self._fill_water, min(1.0, self.done / self.STEPS))
            time.sleep(0.01)  # leave the game some breathing room

    def _progress(self, percent: int) -> None:
        if not self.label:
            return
        width = max(1.0, self.WIDTH * percent / 100)
        self.fill.scale = (width, self.HEIGHT)
        self.fill.position = ((width - self.WIDTH) / 2, self.Y)
        self.label.text = f'Build progress: {percent}%'

    def _fill_water(self, part: float) -> None:
        """Lay the water down block by block while the waves bake."""
        self._progress(35 + int(part * 64))
        if self.map is None:
            return
        total = self.COLUMNS * BLOCKS_SIDE
        while len(self.blocks) < int(part * total):
            row, column = divmod(len(self.blocks), self.COLUMNS)
            x = -SIZE / 2 - WEST_EXT + (column + 0.5) * BLOCK
            z = -SIZE / 2 + (row + 0.5) * BLOCK
            self.blocks.append(bs.newnode('terrain', attrs={
                'mesh': bs.getmesh('wrip4_flat'),
                'color_texture': bs.gettexture('water_depth'),
                'position': (x, WATER_Y, z), 'opacity': OPACITY,
                'lighting': True, 'affect_bg_dynamics': False}))

    def _show_machine(self) -> None:
        if self.map is None:
            return
        self.machine = Machine((-11.5, Machine.RADIUS, -10.5), lambda: None)

    def _show_iron(self) -> None:
        if self.map is None:
            return
        def show(kind: str) -> Toy:
            spec = TOYS[kind]
            return Toy(kind, (spec['spot'], spec['radius'] + 0.1,
                              SIZE / 2 + spec.get('row', 1.0)))

        self.iron = show('iron')
        self.ball = show('ball')

    def _hold(self) -> None:
        if self.machine:
            self.machine.hold()

    def _clear(self) -> None:
        self.holder = None
        for node in self.ui + self.blocks:
            if node:
                node.delete()
        self.blocks = []
        self.activity.customdata.pop('building', None)

    def _finish(self) -> None:
        self._clear()
        if _has_clients():
            babase.screenmessage('Water off: other players joined.')
            return
        kind = RippleWater if self.ripple else Water
        water = self.activity.customdata['water'] = kind(
            self.activity, self.depth)
        water.spawn_toys(self.iron, self.machine, self.ball)

    def _fail(self) -> None:
        self._clear()
        babase.screenmessage('Water build failed, see the log.',
                             color=(1, 0, 0))


def _start(activity: bs.Activity, depth: float = DEPTH) -> None:
    if _has_clients():
        babase.screenmessage('Water is local play only.')
        return
    if activity.customdata.get('building'):
        return
    bake_core()
    with activity.context:
        activity.customdata['building'] = Builder(activity, depth)


def _current() -> tuple[bs.Activity | None, Water | None]:
    act = bs.get_foreground_host_activity()
    return act, act.customdata.get('water') if act else None


def toggle() -> None:
    act, water = _current()
    if act is None:
        return
    if water is None:
        _start(act)
    else:
        with act.context:
            water.stop()
        del act.customdata['water']


def level(depth: float) -> None:
    if _current()[1] is not None:
        toggle()
    act = _current()[0]
    if act is not None:
        _start(act, depth)


def splash() -> None:
    water = _current()[1]
    if water is not None:
        water.sim.crater(water.n / 2, water.n / 2, 0.35,
                         2.2 * water.n / 16)


def _set_res(n: int) -> None:
    global N, TILE
    N = max(4, min(96, int(n)))
    TILE = SIZE / N


def res(n: int) -> None:
    act, water = _current()
    if water is not None:
        toggle()
    _set_res(n)
    babase.app.config['water_res'] = N
    babase.app.config.commit()
    if water is not None:
        toggle()
    babase.screenmessage(
        f'Water: {N}x{N} = {N * N} squares, {TILE:.2f} wide.')


def load() -> None:
    water = _current()[1]
    if water is None:
        babase.screenmessage('Water is not running.')
        return
    ms = water.cost * 1000
    babase.screenmessage(
        f'Water {water.n}x{water.n}: {ms:.1f} ms of '
        f'{1000 / water.hz:.0f} ms per update.')


def _bob(quads: list) -> bytes:
    verts, idx = bytearray(), []
    for n, quad in enumerate(quads):
        for (x, y, z), (u, v) in zip(quad, ((0, 0), (0, 1), (1, 1), (1, 0))):
            verts += struct.pack('<3f2H3h2x', x, y, z, u * 65535, v * 65535,
                                 0, 32767, 0)
        b = n * 4
        idx += [b, b + 1, b + 2, b, b + 2, b + 3]
    return (struct.pack('<4I', 45623, 1, len(quads) * 4, len(quads) * 2)
            + bytes(verts) + struct.pack(f'<{len(idx)}H', *idx))


def _flat(x0: float, z0: float, x1: float, z1: float, y: float) -> list:
    return [(x0, y, z0), (x0, y, z1), (x1, y, z1), (x1, y, z0)]


def _void() -> list:
    r = 60.0
    c = [(x, y, z) for x in (-r, r) for y in (-r, r) for z in (-r, r)]
    faces = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1),
             (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
    quads = []
    for f in faces:
        quads.append([c[i] for i in f])
        quads.append([c[i] for i in reversed(f)])
    return quads


def _solid_textures(name: str, color, w: int = 64, h: int = 64,
                    sized: bool = False) -> None:
    mips = max(w, h).bit_length()
    ktx = bytearray(b'\xabKTX 11\xbb\r\n\x1a\n')
    ktx += struct.pack('<13I', 0x04030201, 0, 1, 0, 0x8D64, 0x1907,
                       w, h, 0, 0, 1, mips, 0)
    dds = bytearray(b'DDS ')
    dds += struct.pack('<7I44x', 124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x20000,
                       h, w, w * h // 2, 0, mips)
    dds += struct.pack('<2I4s5I', 32, 4, b'DXT1', 0, 0, 0, 0, 0)
    dds += struct.pack('<5I', 0x401008, 0, 0, 0, 0)
    for level in range(mips):
        bx = max(1, (w >> level) // 4)
        by = max(1, (h >> level) // 4)
        etc, dxt = bytearray(), bytearray()
        for y in range(by):
            for x in range(bx):
                at = ((x + 0.5) / bx, (y + 0.5) / by)
                r, g, b = color(*at, bx) if sized else color(*at)
                low = 0xFF if max(r, g, b) < 8 else 0
                etc += bytes((r & 0xF8, g & 0xF8, b & 0xF8, 2,
                              low, low, low, low))
                c565 = (r >> 3) << 11 | (g >> 2) << 5 | b >> 3
                dxt += struct.pack('<2HI', c565, c565, 0)
        ktx += struct.pack('<I', len(etc)) + etc
        dds += dxt
    _write(f'textures/{name}.ktx', bytes(ktx))
    _write(f'textures/{name}.dds', bytes(dds))


def _preview(u: float, v: float) -> tuple[int, int, int]:
    x, z = (u - 0.5) / 0.34, (v - 0.5) / 0.36
    edge = max(abs(x), abs(z))
    if edge > 1.0:
        return (0, 0, 0)
    r = math.hypot(x * 1.5, z)
    wave = math.sin(r * 17.0) * math.exp(-r * 0.9)
    wave += 0.25 * math.sin(x * 9 + z * 5) * math.sin(z * 11 - x * 4)
    glint = max(0.0, wave - 0.45) * 220
    return tuple(int(max(0, min(255, c + wave * k + glint)))
                 for c, k in ((16, 24), (90, 55), (160, 65)))


def _pool_floor() -> None:
    gray = zlib.decompress(base64.b64decode(POOL_TILES))
    levels = {}
    size, data = 128, list(gray)
    while size:
        levels[size] = data
        half_size = size // 2
        data = [(data[y * size + x] + data[y * size + x + 1]
                 + data[(y + 1) * size + x] + data[(y + 1) * size + x + 1]) // 4
                for y in range(0, half_size * 2, 2)
                for x in range(0, half_size * 2, 2)]
        size = half_size

    def color(u: float, v: float, side: int) -> tuple[int, int, int]:
        g = levels[side][int(v * side) * side + int(u * side)]
        return int(g * 0.74), int(g * 0.94), g

    _solid_textures('water_tiles', color, 512, 512, sized=True)


def _pool_quads() -> tuple[list, list]:
    """Return (deck, pool) quads, each wound to face into open space."""
    h = SIZE / 2
    deck = []
    w = -h - WEST_EXT  # west wall
    for x0, x1, z0, z1 in ((-HALF_X - WEST_EXT, w, -HALF_Z, HALF_Z),
                           (h, HALF_X, -HALF_Z, HALF_Z),
                           (w, h, -HALF_Z, -h),
                           (w, h, h, HALF_Z)):
        deck.append(_flat(x0, z0, x1, z1, 0.0))

    pool = [
        # End walls.
        [(w, PIT_Y, -h), (w, 0, -h), (w, 0, h), (w, PIT_Y, h)],
        [(h, SHALLOW_Y, h), (h, 0, h), (h, 0, -h), (h, SHALLOW_Y, -h)],
    ]
    profile = ((w, PIT_Y), (-h - PIT_RAMP, PIT_Y),
               (-h, DEEP_Y), (-RAMP_X, DEEP_Y),
               (RAMP_X, SHALLOW_Y), (h, SHALLOW_Y))
    for (xa, ya), (xb, yb) in zip(profile, profile[1:]):
        # Bottom, then the two side walls above it.
        pool.append([(xa, ya, -h), (xa, ya, h), (xb, yb, h), (xb, yb, -h)])
        pool.append([(xb, yb, -h), (xb, 0, -h), (xa, 0, -h), (xa, ya, -h)])
        pool.append([(xa, ya, h), (xa, 0, h), (xb, 0, h), (xb, yb, h)])

    # Exit ramp from the shallow floor to the deck (+x, +z corner).
    x0, z0 = h - EXIT_LENGTH, h - EXIT_WIDTH
    low, top = (x0, SHALLOW_Y, z0), (h, 0, z0)
    base = (h, SHALLOW_Y, z0)
    pool.append([low, (x0, SHALLOW_Y, h), (h, 0, h), top])
    # Its open side: a triangle, split so no collision face is flat.
    pool.append([low, top, (h, SHALLOW_Y / 2, z0), base])
    return deck, pool


def _tiled(quads: list, cell: float) -> bytes:
    """Split quads so the texture repeats every `cell` units."""
    verts: list = []
    idx: list = []
    for p0, p1, p2, p3 in quads:
        u_len = max(math.dist(p0, p3), math.dist(p1, p2))
        v_len = max(math.dist(p0, p1), math.dist(p3, p2))
        nu = max(1, math.ceil(u_len / cell))
        nv = max(1, math.ceil(v_len / cell))
        e1 = [b - a for a, b in zip(p0, p1)]
        e2 = [b - a for a, b in zip(p0, p2)]
        n = (e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2],
             e1[0] * e2[1] - e1[1] * e2[0])
        ln = math.hypot(*n)
        n = tuple(c / ln for c in n)

        def at(u: float, v: float) -> tuple:
            return tuple((a * (1 - v) + b * v) * (1 - u)
                         + (d * (1 - v) + c * v) * u
                         for a, b, c, d in zip(p0, p1, p2, p3))

        for i in range(nu):
            for j in range(nv):
                base = len(verts)
                tu = min(1.0, u_len / nu / cell)
                tv = min(1.0, v_len / nv / cell)
                for du, dv in ((0, 0), (0, 1), (1, 1), (1, 0)):
                    verts.append((*at((i + du) / nu, (j + dv) / nv),
                                  du * tu, dv * tv, *n))
                idx += [base, base + 1, base + 2, base, base + 2, base + 3]
    return _mesh_data(verts, idx)


def _collision(quads: list) -> bytes:
    points = [p for quad in quads for p in quad]
    idx = [n * 4 + i for n in range(len(quads)) for i in (0, 1, 2, 0, 2, 3)]
    return (struct.pack('<3I', 13467, len(points), len(quads) * 2)
            + b''.join(struct.pack('<3f', *p) for p in points)
            + struct.pack(f'<{len(idx)}I', *idx))


def _grass(u: float, v: float) -> tuple[int, int, int]:
    speck = random.Random(int(u * 4096) * 7919 + int(v * 4096)).uniform(-1, 1)
    patch = math.sin(u * math.tau * 2) * math.sin(v * math.tau * 3)
    k = 1.0 + 0.16 * speck + 0.07 * patch
    return int(72 * k), int(150 * k), int(48 * k)


def bake_core() -> None:
    """The tiny part that must exist before the map loads."""
    for folder in ('meshes', 'textures', 'audio'):
        os.makedirs(_path(folder), exist_ok=True)
    deck, pool = _pool_quads()
    _write('meshes/water_solid6.cob', _collision(deck + pool))
    _solid_textures('water_preview2', _preview, 512, 256)


def bake_deck() -> None:
    # New file names, since _write() keeps an old file of the same size.
    _write('meshes/water_deck5.bob', _tiled(_pool_quads()[0], 2.5))
    _solid_textures('water_grass', _grass, 256, 256)


def bake_sky() -> None:
    _write('meshes/water_void.bob', _bob(_void()))
    _solid_textures('water_sky', lambda u, v: (135, 206, 235))


def bake_pool() -> None:
    _write('meshes/water_pool5.bob', _tiled(_pool_quads()[1], SIZE / 3))
    _pool_floor()


def _box(x, y, z, sx, sy, sz):
    return (x, y, z, 0.0, 0.0, 0.0, sx, sy, sz)


def _defs() -> SimpleNamespace:
    points: dict = {
        'spawn1': (-7.0 - WEST_EXT, 0.05, 0.0, 0.5, 1.0, 2.5),
        'spawn2': (7.0, 0.05, 0.0, 0.5, 1.0, 2.5),
        'flag1': (-8.0 - WEST_EXT, 0.05, 0.0),
        'flag2': (8.0, 0.05, 0.0),
        'flag_default': (0.0, 0.05, 0.0),
    }
    west = -7 - WEST_EXT
    spots = [(west, -4), (7, 4), (7, -4), (west, 4), (0, -6.3), (0, 6.3)]
    for i, (x, z) in enumerate(spots, 1):
        points[f'ffa_spawn{i}'] = (x, 0.05, z, 0.8, 1.0, 0.5)
    boxes = {
        'area_of_interest_bounds': _box(-WEST_EXT / 2, 1, 0, 17 + WEST_EXT, 5, 21),
        'map_bounds': _box(-WEST_EXT / 2, 5, 0, 30 + WEST_EXT, 22, 40),
    }
    return SimpleNamespace(points=points, boxes=boxes)


class WaterMap(bs.Map):

    name = 'Water'
    defs = _defs()

    @override
    @classmethod
    def get_play_types(cls) -> list[str]:
        return ['water']

    @override
    @classmethod
    def get_preview_texture_name(cls) -> str:
        return 'water_preview2'

    @override
    @classmethod
    def on_preload(cls) -> Any:
        bake_core()
        return {'solid': bs.getcollisionmesh('water_solid6')}

    def __init__(self) -> None:
        super().__init__()
        shared = SharedObjects.get()
        # Solid from the start; the looks arrive as they are built.
        self.node = bs.newnode('terrain', delegate=self, attrs={
            'collision_mesh': self.preloaddata['solid'],
            'materials': [shared.footing_material]})
        self.pool: bs.Node | None = None
        self.void: bs.Node | None = None
        gnode = bs.getactivity().globalsnode
        gnode.tint = (1.0, 1.05, 1.15)
        gnode.ambient_color = (1.0, 1.05, 1.15)
        gnode.vignette_outer = (0.7, 0.7, 0.75)
        gnode.vignette_inner = (0.95, 0.95, 0.98)

    def show_deck(self) -> None:
        self.node.color_texture = bs.gettexture('water_grass')
        self.node.mesh = bs.getmesh('water_deck5')

    def show_sky(self) -> None:
        self.void = bs.newnode('terrain', attrs={
            'mesh': bs.getmesh('water_void'),
            'color_texture': bs.gettexture('water_sky'),
            'lighting': False, 'background': True})

    def show_pool(self) -> None:
        self.pool = bs.newnode('terrain', attrs={
            'mesh': bs.getmesh('water_pool5'),
            'color_texture': bs.gettexture('water_tiles'),
            'lighting': True, 'affect_bg_dynamics': False})

    @override
    def is_point_near_edge(self, point, running: bool = False) -> bool:
        margin = 1.5 if running else 0.8
        return (point.x > HALF_X - margin
                or point.x < -HALF_X - WEST_EXT + margin
                or abs(point.z) > HALF_Z - margin)


def _register() -> None:
    classic = babase.app.classic
    if classic is not None and WaterMap.name not in classic.maps:
        bake_core()
        bs.register_map(WaterMap)


class Player(bs.Player['Team']):
    pass


class Team(bs.Team[Player]):
    pass


# ba_meta export bascenev1.GameActivity
class WaterGame(bs.TeamGameActivity[Player, Team]):

    name = 'Water'
    description = 'water everything water'

    @override
    @classmethod
    def get_available_settings(cls, sessiontype):
        return []

    @override
    @classmethod
    def supports_session_type(cls, sessiontype) -> bool:
        return issubclass(sessiontype,
                          (bs.DualTeamSession, bs.FreeForAllSession))

    @override
    @classmethod
    def get_supported_maps(cls, sessiontype) -> list[str]:
        _register()
        return ['Water']

    def __init__(self, settings: dict):
        super().__init__(settings)
        self.default_music = bs.MusicType.GRAND_ROMP

    @override
    def on_begin(self) -> None:
        super().on_begin()
        _start(self)

    @override
    def handlemessage(self, msg: Any) -> Any:
        if isinstance(msg, bs.PlayerDiedMessage):
            super().handlemessage(msg)
            self.respawn_player(msg.getplayer(Player))
            return None
        return super().handlemessage(msg)

    @override
    def end_game(self) -> None:
        self.end(results=bs.GameResults())


# ba_meta export babase.Plugin
class WaterPlugin(babase.Plugin):
    def on_app_running(self) -> None:
        _set_res(babase.app.config.get('water_res', N))
        _register()
        original = bs.GameActivity.on_begin

        def on_begin(activity: bs.GameActivity) -> None:
            original(activity)
            if AUTO and not isinstance(activity, WaterGame):
                try:
                    _start(activity)
                except Exception:
                    babase.print_exception('water: start failed')

        bs.GameActivity.on_begin = on_begin


_register()
