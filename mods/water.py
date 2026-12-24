# ba_meta require api 9
"""Water: one plugin, all water. Local play only.

Adds the "Water" map and "Water" game, and lets you add water elsewhere.
Dev console:  import water
  water.toggle()     water on/off in the current game
  water.level(0.8)   set depth
  water.splash()     big wave in the middle
  water.res(32)      squares per side (16 = default); saved
  water.load()       cost of the water per update
"""
from __future__ import annotations

import base64
import math
import os
import random
import struct
import time
from types import SimpleNamespace
from typing import Any, override

import babase
import bascenev1 as bs
from bascenev1lib.gameutils import SharedObjects

N = 16            # tiles per side (N*N nodes; lower this if FPS drops)
SIZE = 8.8        # pool width in world units
TILE = SIZE / N   # tile width; change with water.res()
DEPTH = 0.5       # resting depth above the spawn floor
STEP = 0.05       # height quantum
K = 6             # corner levels within one tile
HZ = 30.0         # simulation rate
G = 9.8           # gravity used by the water
AUTO = False      # True: also add water to every other game
HALF_X, HALF_Z = 10.0, 8.0  # half size of the walkable floor
GAIN = 2.2        # how much taller waves are drawn than simulated
SHADE = 1.0       # strength of crest/trough colouring (0 = off)
COLOR = (0.55, 0.85, 1.1)

SPLASH_OGG = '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'


class Sim:
    """Shallow water on (n+1)^2 points using the virtual pipe method."""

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
        # Never let a point give away more water than it holds.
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
        """A broad dip with a raised rim around it (volume is kept)."""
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
        # Limit the strength so no point would go below empty.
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
        """Per tile: (base level, shape code, shade), or None if dry.

        Neighbours share quantized corners, so their edges line up exactly
        (unless a tile is steeper than K-1 levels and gets clamped).
        """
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


# ---------------------------------------------------------------- assets

def _path(rel: str) -> str:
    return os.path.join(babase.app.env.python_directory_user, rel)


def _write(rel: str, data: bytes) -> None:
    path = _path(rel)
    if os.path.isfile(path) and os.path.getsize(path) == len(data):
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(data)


def mesh_name(code: int) -> str:
    return f'water2_{N}_{int(STEP * 1000)}_{code}'


def patch_bob(corners: list[float]) -> bytes:
    """A 2x2-quad bilinear patch centred on the origin."""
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
    """64x64 tileable ripples as (ktx/ETC1, dds/DXT1), solid 4x4 blocks."""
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
        if min(levels) == 0:  # other codes can't occur
            _write(f'meshes/{mesh_name(code)}.bob',
                   patch_bob([v * STEP for v in levels]))
    ktx, dds = water_texture()
    _write('textures/water_surface.ktx', ktx)
    _write('textures/water_surface.dds', dds)
    _write('audio/water_splash.ogg', base64.b64decode(SPLASH_OGG))


# ---------------------------------------------------------------- in game

def _has_clients() -> bool:
    # Clients don't have our generated files, so we must stay off.
    return any(c['client_id'] != -1 for c in bs.get_game_roster())


class Water:
    """Water living in one activity. Create inside its context."""

    def __init__(self, activity: bs.Activity, depth: float):
        game_map = activity.map  # type: ignore[attr-defined]
        if isinstance(game_map, WaterMap):
            self.floor, cx, cz = 0.0, 0.0, 0.0
        else:  # sit on the floor level of the spawn points
            spawns = game_map.ffa_spawn_points
            self.floor = sorted(p[1] for p in spawns)[len(spawns) // 2] - 0.1
            cx = sum(p[0] for p in spawns) / len(spawns)
            cz = sum(p[2] for p in spawns) / len(spawns)
        self.x0, self.z0 = cx - N * TILE / 2, cz - N * TILE / 2
        self.sim = Sim(N, TILE, depth)
        self.meshes: dict[int, bs.Mesh] = {}
        self.seen: dict[bs.Node, bool] = {}
        self.blasts: set[bs.Node] = set()
        self.cooldown = 0.0
        self.cost = 0.0  # smoothed seconds per update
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
        for node in self.seen:
            if node and node.getnodetype() in ('prop', 'bomb'):
                node.gravity_scale = 1.0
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
        if random.random() < 0.15:  # idle ripples
            i = random.randrange(sim.w * sim.w - 1)
            sim.move(i, i + 1, 0.025)
        # Smaller squares need shorter steps to stay stable.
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
                    foam = max(0, tile[2] - 3) * 0.08  # whiten tall crests
                    node.color = (COLOR[0] * k + foam, COLOR[1] * k + foam,
                                  COLOR[2] * k + foam)
            self.state[i] = tile
        spent = time.perf_counter() - started
        self.cost += (spent - self.cost) * (0.1 if self.cost else 1.0)

    def _bodies(self, dt: float) -> None:
        sim = self.sim
        seen: dict[bs.Node, bool] = {}
        blasts: set[bs.Node] = set()
        for node in bs.getnodes():
            kind = node.getnodetype()
            if kind not in ('spaz', 'prop', 'bomb', 'explosion'):
                continue
            x, y, z = node.position
            gx, gz = (x - self.x0) / TILE, (z - self.z0) / TILE
            if not (0 <= gx <= N and 0 <= gz <= N):
                if kind in ('prop', 'bomb') and self.seen.get(node):
                    node.gravity_scale = 1.0
                continue
            surface = self.floor + sim.height(gx, gz)
            if kind == 'explosion':
                blasts.add(node)
                if node not in self.blasts and y - surface < 1.5:
                    sim.crater(gx, gz, 0.4, 2.0 * N / 16)
                    self._splash(x, surface, z, 3.0)
                continue
            vx, vy, vz = node.velocity
            sub = min(1.0, max(0.0, (surface - y) / 0.5 + 0.3))
            wet = sub > 0.0
            seen[node] = wet
            if wet:
                speed = math.hypot(vx, vz)
                if speed > 0.3:  # wake: shove water from behind to ahead
                    scale = N / 16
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
                    power = min(3.0, -vy / 3)
                    sim.crater(gx, gz, 0.09 * power, 1.3 * N / 16)
                    self._splash(x, surface, z, power)
            if kind == 'spaz':
                if wet:  # gentle lift and drag; tune to taste
                    fx, fy, fz = -6 * vx, 18 * sub - 4 * vy, -6 * vz
                    mag = math.sqrt(fx * fx + fy * fy + fz * fz)
                    if mag > 0.1:
                        node.handlemessage('impulse', x, y, z, 0, 0, 0,
                                           mag * sub, 0, 0, 0, fx, fy, fz)
            elif wet:
                node.gravity_scale = 1.0 - 1.7 * sub  # buoyancy
                k = max(0.0, 1.0 - 3.0 * sub * dt)
                node.velocity = (vx * k, vy * k, vz * k)
            elif self.seen.get(node):
                node.gravity_scale = 1.0
        self.seen, self.blasts = seen, blasts


def _start(activity: bs.Activity, depth: float = DEPTH) -> None:
    if _has_clients():
        babase.screenmessage('Water is local play only.')
        return
    bake()
    with activity.context:
        activity.customdata['water'] = Water(activity, depth)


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
        water.sim.crater(N / 2, N / 2, 0.35, 2.2 * N / 16)


def _set_res(n: int) -> None:
    global N, TILE
    N = max(4, min(96, int(n)))
    TILE = SIZE / N


def res(n: int) -> None:
    """Set squares per side. Higher is finer and heavier."""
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
        f'Water {N}x{N}: {ms:.1f} ms of {1000 / HZ:.0f} ms per update.')


# ---------------------------------------------------------------- map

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
    """An upward facing rectangle."""
    return [(x0, y, z0), (x0, y, z1), (x1, y, z1), (x1, y, z0)]


def _void() -> list:
    """A big box around everything, visible from both sides."""
    r = 60.0
    c = [(x, y, z) for x in (-r, r) for y in (-r, r) for z in (-r, r)]
    faces = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1),
             (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
    quads = []
    for f in faces:
        quads.append([c[i] for i in f])
        quads.append([c[i] for i in reversed(f)])
    return quads


def _solid_textures(name: str, color, w: int = 64, h: int = 64) -> None:
    """Write name.ktx/.dds; color(u, v) is sampled per 4x4 block."""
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
                r, g, b = color((x + 0.5) / bx, (y + 0.5) / by)
                # ETC1 adds 2 to each channel, so true black needs care:
                # table 0 with selector 3 subtracts 8 instead.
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
    """A rippling pool seen at an angle, on black."""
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


def bake_map() -> None:
    bake()
    floor = _flat(-HALF_X, -HALF_Z, HALF_X, HALF_Z, 0.0)
    _write('meshes/water_floor.bob', _bob([floor]))
    _write('meshes/water_void.bob', _bob(_void()))
    # Collision file: id, counts, float vertices, uint32 indices.
    cob = struct.pack('<3I', 13467, 4, 2)
    cob += b''.join(struct.pack('<3f', *p) for p in floor)
    cob += struct.pack('<6I', 0, 1, 2, 0, 2, 3)
    _write('meshes/water_floor.cob', cob)
    _solid_textures('water_black', lambda u, v: (0, 0, 0))
    _solid_textures('water_preview2', _preview, 512, 256)


def _box(x, y, z, sx, sy, sz):
    return (x, y, z, 0.0, 0.0, 0.0, sx, sy, sz)


def _defs() -> SimpleNamespace:
    points: dict = {
        'spawn1': (-7.0, 0.05, 0.0, 0.5, 1.0, 2.5),
        'spawn2': (7.0, 0.05, 0.0, 0.5, 1.0, 2.5),
        'flag1': (-8.0, 0.05, 0.0),
        'flag2': (8.0, 0.05, 0.0),
        'flag_default': (0.0, 0.05, 0.0),
    }
    spots = [(-7, -4), (7, 4), (7, -4), (-7, 4), (0, -6.3), (0, 6.3)]
    for i, (x, z) in enumerate(spots, 1):
        points[f'ffa_spawn{i}'] = (x, 0.05, z, 0.8, 1.0, 0.5)
    boxes = {
        'area_of_interest_bounds': _box(0, 1, 0, 17, 5, 13),
        'map_bounds': _box(0, 5, 0, 30, 22, 26),
    }
    return SimpleNamespace(points=points, boxes=boxes)


class WaterMap(bs.Map):
    """Black void, black floor, water in the middle."""

    name = 'Water'
    defs = _defs()

    @override
    @classmethod
    def get_play_types(cls) -> list[str]:
        return ['water']  # keeps other game types off this map

    @override
    @classmethod
    def get_preview_texture_name(cls) -> str:
        return 'water_preview2'

    @override
    @classmethod
    def on_preload(cls) -> Any:
        bake_map()
        return {
            'floor': bs.getmesh('water_floor'),
            'solid': bs.getcollisionmesh('water_floor'),
            'void': bs.getmesh('water_void'),
            'black': bs.gettexture('water_black'),
        }

    def __init__(self) -> None:
        super().__init__()
        data = self.preloaddata
        shared = SharedObjects.get()
        self.node = bs.newnode('terrain', delegate=self, attrs={
            'mesh': data['floor'], 'color_texture': data['black'],
            'collision_mesh': data['solid'], 'lighting': False,
            'materials': [shared.footing_material]})
        self.void = bs.newnode('terrain', attrs={
            'mesh': data['void'], 'color_texture': data['black'],
            'lighting': False, 'background': True})
        gnode = bs.getactivity().globalsnode
        gnode.tint = (1.0, 1.05, 1.15)
        gnode.ambient_color = (1.0, 1.05, 1.15)
        gnode.vignette_outer = (0.7, 0.7, 0.75)
        gnode.vignette_inner = (0.95, 0.95, 0.98)

    @override
    def is_point_near_edge(self, point, running: bool = False) -> bool:
        margin = 1.5 if running else 0.8
        return (abs(point.x) > HALF_X - margin
                or abs(point.z) > HALF_Z - margin)


def _register() -> None:
    classic = babase.app.classic
    if classic is not None and WaterMap.name not in classic.maps:
        bake_map()  # the preview must exist before menus show it
        bs.register_map(WaterMap)


# ---------------------------------------------------------------- game

class Player(bs.Player['Team']):
    """Our player type."""


class Team(bs.Team[Player]):
    """Our team type."""


# ba_meta export bascenev1.GameActivity
class WaterGame(bs.TeamGameActivity[Player, Team]):
    """Death match in the water."""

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


# ---------------------------------------------------------------- plugin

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

        bs.GameActivity.on_begin = on_begin  # type: ignore[method-assign]


_register()
