# KaboomCube - a ClassiCube-style client inside BombSquad.
# Built on a stripped-down Minesquad by byBordd (Copyright 2026).
#
# Menu layout and colors follow ClassiCube (src/LScreens.c, src/Launcher.c):
#
# Copyright (c) 2014 - 2024, UnknownShadow200
# All rights reserved.
#
# Redistribution and use in source and binary forms, with or without modification,
# are permitted provided that the following conditions are met:
#
# 1. Redistributions of source code must retain the above copyright notice, this
# list of conditions and the following disclaimer.
#
# 2. Redistributions in binary form must reproduce the above copyright notice, this
# list of conditions and the following disclaimer in the documentation and/or other
# materials provided with the distribution.
#
# 3. Neither the name of ClassiCube nor the names of its contributors may be
# used to endorse or promote products derived from this software without specific prior
# written permission.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND ANY
# EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES
# OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT
# SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
# SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT
# OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION)
# HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
# (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE,
# EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

# ba_meta require api 9

import zlib
import zipfile
import base64
import collections
import functools
import gzip
import hashlib
import logging
import math
import os
import random
import struct
import time

import babase
import bauiv1 as bui
import bascenev1 as bs
from bacommon.depiction import (
    CharacterViewerDepiction,
    Depiction,
    DepictionTypeID,
)
from efro.dataclassio import dataclass_from_json, dataclass_to_json


def bob(quads):
    verts, idx = bytearray(), []
    for i, (normal, points, uvs) in enumerate(quads):
        for p, (u, v) in zip(points, uvs):
            verts += struct.pack(
                '<3f2H3h2x',
                *p,
                round(u * 65535),
                round(v * 65535),
                *(round(c * 32767) for c in normal),
            )
        b = i * 4
        idx += [b, b + 1, b + 2, b, b + 2, b + 3]
    return (
        struct.pack('<4I', 45623, 1, len(quads) * 4, len(quads) * 2)
        + bytes(verts)
        + struct.pack(f'<{len(idx)}H', *idx)
    )


def mesh_file(prefix, data):
    name = prefix + hashlib.md5(data).hexdigest()[:12]
    path = os.path.join(
        babase.app.env.python_directory_user, 'meshes', f'{name}.bob'
    )
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as f:
            f.write(data)
    return name


@functools.lru_cache(maxsize=None)
def block_etc1(rgb):
    r, g, b = (c >> 3 for c in rgb)
    return bytes((r << 3, g << 3, b << 3, 2, 0, 0, 0, 0))


@functools.lru_cache(maxsize=None)
def block_dxt1(rgb):
    c = (rgb[0] >> 3) << 11 | (rgb[1] >> 2) << 5 | rgb[2] >> 3
    return struct.pack('<2HI', c, c, 0)


def mip_chain(px):
    levels = []
    w, h = len(px[0]) * 4, len(px) * 4
    while True:
        levels.append((w, h, px))
        if w == h == 1:
            return levels
        w, h = max(1, w // 2), max(1, h // 2)
        rows, cols = len(px), len(px[0])
        if rows > 1 or cols > 1:
            out = []
            for y in range(0, rows, 2):
                top, low = px[y], px[min(y + 1, rows - 1)]
                line = []
                for x in range(0, cols, 2):
                    x1 = min(x + 1, cols - 1)
                    a, b, c, d = top[x], top[x1], low[x], low[x1]
                    line.append(a if a == b == c == d else tuple(
                        sum(v) // 4 for v in zip(a, b, c, d)))
                out.append(line)
            px = out


def ktx(px):
    levels = mip_chain(px)
    w, h = levels[0][:2]
    out = bytearray(b'\xabKTX 11\xbb\r\n\x1a\n')
    out += struct.pack(
        '<13I', 0x04030201, 0, 1, 0, 0x8D64, 0x1907,
        w, h, 0, 0, 1, len(levels), 0,
    )
    for _w, _h, level in levels:
        data = b''.join(block_etc1(c) for row in level for c in row)
        out += struct.pack('<I', len(data)) + data
    return bytes(out)


def dds(px):
    levels = mip_chain(px)
    w, h = levels[0][:2]
    out = bytearray(b'DDS ')
    out += struct.pack(
        '<7I44x', 124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x20000,
        h, w, w * h // 2, 0, len(levels),
    )
    out += struct.pack('<2I4s5I', 32, 4, b'DXT1', 0, 0, 0, 0, 0)
    out += struct.pack('<5I', 0x401008, 0, 0, 0, 0)
    for _w, _h, level in levels:
        out += b''.join(block_dxt1(c) for row in level for c in row)
    return bytes(out)


def ktx_alpha(px):
    levels = mip_chain(px)
    w, h = levels[0][:2]
    out = bytearray(b'\xabKTX 11\xbb\r\n\x1a\n')
    out += struct.pack(
        '<13I', 0x04030201, 0, 1, 0, 0x9278, 0x1908,
        w, h, 0, 0, 1, len(levels), 0,
    )
    for _w, _h, level in levels:
        data = b''.join(bytes((c[3], 0, 0, 0, 0, 0, 0, 0))
                        + block_etc1(c[:3]) for row in level for c in row)
        out += struct.pack('<I', len(data)) + data
    return bytes(out)


def dds_alpha(px):
    levels = mip_chain(px)
    w, h = levels[0][:2]
    out = bytearray(b'DDS ')
    out += struct.pack(
        '<7I44x', 124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x20000 | 0x80000,
        h, w, w * h, 0, len(levels),
    )
    out += struct.pack('<2I4s5I', 32, 4, b'DXT5', 0, 0, 0, 0, 0)
    out += struct.pack('<5I', 0x401008, 0, 0, 0, 0)
    for _w, _h, level in levels:
        out += b''.join(bytes((c[3], c[3], 0, 0, 0, 0, 0, 0))
                        + block_dxt1(c[:3]) for row in level for c in row)
    return bytes(out)


def cube_icon(block, top, side):
    def texel(art, s, t, light):
        color, k = art[int(t * 16)][int(s * 16)]
        return (*(min(255, int(v * k * light)) for v in color), 255)

    low = int(16 * (1 - TALL.get(block, 1.0)))
    px = [[(0, 0, 0, 0)] * 32 for _ in range(32)]
    for row in range(32):
        for col in range(32):
            x, y = col + 0.5, row + 0.5
            s = ((y - 1 - low) / 7 + (x - 16) / 14) / 2
            t = ((y - 1 - low) / 7 - (x - 16) / 14) / 2
            if 0 <= s < 1 and 0 <= t < 1:
                px[row][col] = texel(top, s, t, 1.0)
                continue
            if 2 <= x < 16:
                s = (x - 2) / 14
                t, light = (y - 8 - low - 7 * s) / (16 - low), 0.8
            elif 16 <= x < 30:
                s = (x - 16) / 14
                t, light = (y - 15 - low + 7 * s) / (16 - low), 0.6
            else:
                continue
            if 0 <= t < 1:
                px[row][col] = texel(side, s, t, light)
    return px


def icon_name(block):
    if cfg('cubes'):
        return f'{CUBE}_{block}'
    return f'{ICON}_{BLOCKS[block][2]}'


def asset_path(rel):
    return os.path.join(babase.app.env.python_directory_user, rel)


def write_file(rel, data):
    path = asset_path(rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(data)



def rgb(r, g, b):
    return (r / 255, g / 255, b / 255)


BACK = rgb(153, 127, 172)
BORDER = rgb(97, 81, 110)
FORE = rgb(141, 114, 165)
HIGHLIGHT = rgb(162, 131, 186)


JOKES = (
    'The server is a creeper. It left with a bang.',
    'Multiplayer is out mining. Back never.',
    'Your friends are imaginary blocks for now.',
    'A bomb ate the network cable.',
    'Server full: population zero.',
    'Spaz tripped over the router again.',
    'Ping: yes. Pong: no.',
    'You are the only player. You are winning!',
)


OPTIONS = {
    'crosshair': ('Crosshair', (False, True)),
    'autojump': ('Auto-jump', (True, False)),
    'sounds': ('Sounds', (True, False)),
    'fov': ('Field of view', (70.0, 90.0, 60.0)),
    'look': ('Look speed', (1.0, 1.5, 2.0, 0.5)),
    'fps': ('Show FPS', (False, True)),
    'slot': ('World slot', (1, 2, 3, 4, 5, 6)),
    'clouds': ('Clouds', (True, False)),
    'anim': ('Moving liquids', (True, False)),
    'bob': ('View bobbing', (True, False)),
    'cubes': ('3D block icons', (True, False)),
    'view': ('View distance', (0, 32, 64)),
    'music': ('Music', (True, False)),
    'volume': ('Sound volume', (100, 50, 25)),
    'tunes': ('Music volume', (100, 50, 25)),
    'leaves': ('Fancy leaves', (True, False)),
    'physics': ('Block physics', (True, False)),
    'invert': ('Invert look', (False, True)),
    'weather': ('Weather', ('Sunny', 'Rainy', 'Snowy')),
    'sky': ('Sky', ('Day', 'Sunset', 'Night', 'Overcast')),
    'hand': ('Show held block', (True, False)),
    'model': ('Player model', (True, False)),
    'shadow': ('Entity shadow', (True, False)),
    'distance': ('Camera distance', (4, 6, 10, 2)),
    'clip': ('Camera clipping', (True, False)),
    'shape': ('Model', ('humanoid', 'chibi', 'giant', 'sitting', 'head',
                        'zombie', 'skeleton', 'creeper', 'pig', 'sheep',
                        'chicken', 'spider')),
    'reach': ('Reach distance', (5, 7, 10, 16)),
    'boost': ('Speed multiplier', (10, 15, 20, 2, 5)),
    'jump': ('Jump height', ('Normal', '2 blocks', '4 blocks')),
    'double': ('Double jump', (False, True)),
    'climb': ('Full block step', (False, True)),
    'liquids': ('Edit liquids', (False, True)),
    'pushback': ('Pushback placing', (False, True)),
    'slide': ('Noclip slide', (True, False)),
    'smooth': ('Smooth camera', (False, True)),
    'tap': ('Tap action', ('Place', 'Break', 'None')),
    'hold': ('Hold action', ('Break', 'Place', 'None')),
}
HACKS = ('reach', 'boost', 'jump', 'double', 'climb', 'liquids',
         'pushback', 'slide')
LEAPS = {'Normal': 0.42, '2 blocks': 0.57, '4 blocks': 0.84}
SKIES = {'Day': ((153, 204, 255), (255, 255, 255)),
         'Sunset': ((240, 150, 100), (255, 205, 170)),
         'Night': ((18, 22, 52), (65, 70, 100)),
         'Overcast': ((130, 138, 150), (170, 172, 178))}


def cfg(key):
    values = OPTIONS[key][1]
    value = babase.app.config.get('kaboomcube', {}).get(key, values[0])
    return value if value in values else values[0]


def put_cfg(key, value):
    data = dict(babase.app.config.get('kaboomcube', {}))
    data[key] = value
    babase.app.config['kaboomcube'] = data
    babase.app.config.commit()


def cycle(key):
    values = OPTIONS[key][1]
    data = dict(babase.app.config.get('kaboomcube', {}))
    data[key] = values[(values.index(cfg(key)) + 1) % len(values)]
    babase.app.config['kaboomcube'] = data
    babase.app.config.commit()


SHAPES = {'box': (16, 16), 'wide': (32, 16), 'long': (64, 8)}
STYLES = {'up': (rgb(112, 112, 112), rgb(170, 170, 170)),
          'on': (rgb(122, 132, 188), rgb(180, 190, 240))}


def build_ui():
    rng = random.Random(3)
    for shape, (wide, high) in SHAPES.items():
        for style, (fore, light) in STYLES.items():
            name = f'textures/kbc_ui2_{shape}_{style}'
            if all(os.path.exists(asset_path(f'{name}.{kind}'))
                   for kind in ('ktx', 'dds')):
                continue
            px = []
            for y in range(high):
                row = []
                for x in range(wide):
                    if x in (0, wide - 1) or y in (0, high - 1):
                        color = (0.08, 0.06, 0.1)
                    else:
                        base = light if y == 1 else fore
                        k = rng.uniform(0.93, 1.07)
                        if y == high - 2:
                            k = 0.7
                        color = tuple(v * k for v in base)
                    row.append(tuple(min(255, int(v * 255)) for v in color))
                px.append(row)
            write_file(f'{name}.ktx', ktx(px))
            write_file(f'{name}.dds', dds(px))


def skin(w, h, style='up'):
    shape = 'box' if w < h * 1.5 else 'wide' if w < h * 3.5 else 'long'
    return bui.gettexture(f'kbc_ui2_{shape}_{style}')


def game_button(parent, x, y, w, h, label, call):
    return bui.buttonwidget(
        parent=parent, position=(x, y), size=(w, h), label=label,
        texture=skin(w, h), color=(1, 1, 1), textcolor=(1, 1, 1),
        on_activate_call=call, enable_sound=False)


def options_panel(parent, size, changed, closed):
    build_ui()
    sw, sh = size
    panel = bui.containerwidget(parent=parent, size=size, background=False)
    bui.buttonwidget(
        parent=panel, position=(0, 0), size=size, label='',
        texture=bui.gettexture('empty'), enable_sound=False,
        on_activate_call=closed)
    keys = [key for key in OPTIONS if key != 'slot' and key not in HACKS]
    rows = (len(keys) + 1) // 2 + 1
    step = min(60.0, (sh - 60) / rows)
    top = sh / 2 + step * rows / 2
    bui.imagewidget(
        parent=panel, texture=bui.gettexture('white'), color=(0.04, 0.04, 0.04),
        opacity=0.92, position=(sw / 2 - 310, top - step * rows - 10),
        size=(620, step * rows + 20))

    def text(key):
        value = cfg(key)
        if isinstance(value, bool) and key != 'view':
            value = 'On' if value else 'Off'
        if key == 'view':
            value = f'{value} blocks' if value else 'All'
        elif key in ('volume', 'tunes'):
            value = f'{value}%'
        elif key in ('reach', 'distance'):
            value = f'{value} blocks'
        elif key == 'boost':
            value = f'x{value}'
        return f'{OPTIONS[key][0]}: {value}'

    def add(i, label, call, side=0):
        x = sw / 2 - 300 + (side if i is None else i % 2) * 305
        row = rows - 1 if i is None else i // 2
        return game_button(panel, x, top - step * (row + 1) + 4,
                           295, step - 8, label, call)

    def press(key):
        cycle(key)
        if key == 'shape':
            put_cfg('mblock', None)
        if key == 'sky':
            put_cfg('env_skycol', None)
            put_cfg('env_cloudcol', None)
        bui.buttonwidget(edit=buttons[key], label=text(key))
        changed()

    buttons, shown, hacking = {}, [], [False]

    def fill():
        for button in shown:
            button.delete()
        names = HACKS if hacking[0] else keys
        buttons.clear()
        buttons.update(
            (key, add(i, text(key), functools.partial(press, key)))
            for i, key in enumerate(names))
        other = 'Options...' if hacking[0] else 'Hacks settings...'
        shown[:] = [*buttons.values(), add(None, other, flip),
                    add(None, 'Done', closed, 1)]

    def flip():
        hacking[0] = not hacking[0]
        babase.pushcall(refill)

    def refill():
        if panel.exists():
            fill()

    fill()
    return panel


class MainMenu:
    cur = None

    def __init__(self):
        self.parts = []
        self.name_field = None
        self.username = ''
        self.status = ''
        self.size = bui.get_virtual_screen_size()
        self.root = bui.containerwidget(
            parent=bui.get_special_widget('overlay_stack'),
            size=self.size, background=False, transition='in_scale')
        self.draw()
        self.timer = babase.AppTimer(0.25, self._fit, repeat=True)
        MainMenu.cur = self


    def _image(self, x, y, w, h, color):
        self.parts.append(bui.imagewidget(
            parent=self.root, texture=bui.gettexture('white'),
            position=(x, y), size=(w, h), color=color))

    def _text(self, x, y, text, scale, color=(1, 1, 1), align='center'):
        widget = bui.textwidget(
            parent=self.root, text=text, position=(x, y), size=(0, 0),
            h_align=align, v_align='center', scale=scale, color=color,
            flatness=1.0, shadow=1.0)
        self.parts.append(widget)
        return widget

    def _rect(self, cx, cy, w, h):
        s = self.s
        sw, sh = self.size
        return (sw / 2 + (cx - w / 2) * s, sh / 2 - (cy + h / 2) * s,
                w * s, h * s)

    def _button(self, rect, label, call):
        x, y, w, h = rect
        e = 2.0 * self.s
        self._image(x, y, w, h, BORDER)
        self._image(x + e, y + e, w - 2 * e, h - 2 * e, FORE)
        self._image(x + e, y + h - 2 * e, w - 2 * e, e, HIGHLIGHT)
        self.parts.append(bui.buttonwidget(
            parent=self.root, position=(x, y), size=(w, h), label=label,
            texture=bui.gettexture('empty'), textcolor=(1, 1, 1),
            text_scale=0.6 * self.s, enable_sound=False,
            on_activate_call=functools.partial(self._click, call)))
        return self.parts[-1]

    def _input(self, cy):
        x, y, w, h = self._rect(0, cy, 280, 32)
        self._image(x - 2, y - 2, w + 4, h + 4, BORDER)
        self._image(x, y, w, h, (0.88, 0.88, 0.88))
        return x, y, w, h


    def draw(self):
        if self.name_field is not None and self.name_field.exists():
            self.username = bui.textwidget(query=self.name_field)
        for widget in self.parts:
            if widget.exists():
                widget.delete()
        self.parts = []
        sw, sh = self.size
        self.s = s = min(sh / 430, sw / 520)

        self.parts.append(bui.buttonwidget(
            parent=self.root, position=(0, 0), size=self.size, label='',
            texture=bui.gettexture('empty'), enable_sound=False))
        self._image(-sw / 4, -sh / 4, sw * 1.5, sh * 1.5, BACK)
        self._text(sw / 2, sh / 2 + 178 * s, 'KaboomCube', 1.5 * s)

        x, y, w, h = self._input(-120)
        self.name_field = bui.textwidget(
            parent=self.root, position=(x + 10, y), size=(w - 20, h),
            color=(0.05, 0.05, 0.05), flatness=1.0, shadow=0.0,
            text=self.username, editable=True, max_chars=64,
            v_align='center', description='Username')
        self.parts.append(self.name_field)
        self._text(x + w + 8 * s, y + h / 2, 'Username', 0.45 * s,
                   align='left')

        x, y, w, h = self._input(-75)
        self._text(x + 10, y + h / 2, 'Password..', 0.55 * s,
                   (0.4, 0.4, 0.4), 'left')

        self._button(self._rect(-90, -25, 100, 35), 'Sign in',
                     self._no_multiplayer)
        self._button(self._rect(90, -25, 100, 35), 'Resume',
                     self._no_multiplayer)
        self.status_text = self._text(
            sw / 2, sh / 2 - 20 * s, self.status, 0.5 * s, (1, 1, 0.4))
        self._button(self._rect(0, 60, 200, 35), 'Direct connect',
                     self._no_multiplayer)
        self._button(self._rect(0, 110, 200, 35), 'Singleplayer',
                     open_game)

        w, h, pad = 100 * s, 35 * s, 6 * s
        self._button((pad, pad, w, h), 'Register',
                     self._no_multiplayer)
        self._button(((sw - w) / 2, pad, w, h), 'Options',
                     self._options)
        self._button((sw - w - pad, pad, w, h), 'Updates',
                     functools.partial(self._stub, 'Updates'))
        quit_button = self._button(
            (sw - h - pad, sh - h - pad, h, h),
            bui.SpecialChar.CLOSE.value, self.close)
        bui.containerwidget(edit=self.root, cancel_button=quit_button)


    def _click(self, call):
        bui.getsound('click01').play()
        babase.pushcall(call)

    def _options(self):
        if not self.root.exists():
            return

        def closed():
            panel.delete()

        panel = options_panel(self.root, self.size, lambda: None, closed)
        self.parts.append(panel)

    def _stub(self, name):
        if not self.root.exists():
            return
        self.status = f'{name}: not implemented yet'
        bui.textwidget(edit=self.status_text, text=self.status)

    def _no_multiplayer(self):
        if not self.root.exists():
            return
        self.status = random.choice(
            [j for j in JOKES if j != self.status])
        bui.textwidget(edit=self.status_text, text=self.status)

    def _fit(self):
        if not self.root.exists():
            self.timer = None
            return
        size = bui.get_virtual_screen_size()
        if size != self.size:
            self.size = size
            bui.containerwidget(edit=self.root, size=size)
            self.draw()

    def close(self):
        self.timer = None
        if self.root.exists():
            bui.containerwidget(edit=self.root, transition='out_scale')
        if MainMenu.cur is self:
            MainMenu.cur = None



KEY = 'kaboomcube'
MARK = '__kaboomcube__'
LIBNAME = 'libkbc.so'
ATLAS = 'kbc_atlas6'
ICON = 'kbc_icon1'
HOLD, MINE = 0.25, 0.4
CUBE = 'kbc_cube2'
CLEAR = 0.999
SORT_RANGE = 24.0
HOLES = frozenset(random.Random(5).sample(range(256), 80))
SPRITES = (
    ('...gg...', '..gggg..', '.gggggg.', '..gggg..', '.gg.ggg.', '...bb...', '...bb...', '...bb...'),
    ('........', '........', '...yy...', '..yooy..', '...yy...', '...s....', '..ss.s..', '...sss..'),
    ('........', '..r.r...', '..rrr...', '..rrr...', '...s....', '.s.s....', '..ss.s..', '...sss..'),
    ('........', '........', '........', '..nnnn..', '.nnnnnn.', '...ww...', '...ww...', '...ww...'),
    ('........', '........', '..rrrr..', '.rwrrwr.', '.rrrrrr.', '...ww...', '...ww...', '...ww...'),
    ('...pp...', '...qp...', '...pq...', '...pp...', '...qp...', '...pq...', '...pp...', '...qp...'),
    ('...o....', '...oo.o.', '.o.oo.o.', '.oooooo.', 'ooyooyoo', 'oyyoyyoo', 'oyyyyyyo', '.oyyyyo.'))
INKS = {'g': (60, 150, 45), 'b': (110, 80, 45), 'y': (245, 215, 40),
        'o': (235, 150, 30), 's': (60, 130, 40), 'r': (215, 35, 35),
        'n': (150, 110, 80), 'w': (225, 215, 195),
        'p': (185, 150, 95), 'q': (125, 95, 55)}
SWING = 0.25
CHUNK = 8
WIDTH, HEIGHT, LENGTH = 72, 32, 72
SIZES = {'Small': 48, 'Medium': 64, 'Normal': 72, 'Large': 128}
HEIGHTS = (32, 64)
FOV = 70.0
TICK = 0.05
REACH = 5.0
PAD = (130.0, 180.0, 90.0)

COLORS = (
    (95, 159, 53), (134, 96, 67), (134, 96, 67), (125, 125, 125),
    (115, 115, 115), (160, 130, 80), (100, 80, 50), (170, 140, 90),
    (219, 207, 160), (150, 75, 60), (85, 85, 85), (135, 125, 122),
    (125, 125, 125), (125, 125, 125), (125, 125, 125), (200, 200, 75),
    (245, 215, 65), (215, 215, 215), (165, 165, 165), (170, 170, 170),
    (190, 55, 40), (190, 55, 40), (160, 130, 80), (115, 115, 115),
    (30, 22, 45))
WOOL = (
    ('Red', (222, 50, 50)), ('Orange', (222, 136, 50)),
    ('Yellow', (222, 222, 50)), ('Lime', (136, 222, 50)),
    ('Green', (50, 222, 50)), ('Teal', (50, 222, 136)),
    ('Aqua', (50, 222, 222)), ('Cyan', (104, 163, 222)),
    ('Blue', (120, 120, 222)), ('Indigo', (136, 50, 222)),
    ('Violet', (174, 74, 222)), ('Magenta', (222, 50, 222)),
    ('Pink', (222, 50, 136)), ('Black', (77, 77, 77)),
    ('Gray', (143, 143, 143)), ('White', (222, 222, 222)))
ORES = {12: (250, 220, 60), 13: (215, 170, 140), 14: (35, 35, 35)}
BLOCKS = {
    1: ('Stone', 3, 3, 3), 2: ('Grass', 0, 1, 2), 3: ('Dirt', 2, 2, 2),
    4: ('Cobble', 4, 4, 4), 5: ('Planks', 5, 5, 5),
    6: ('Sapling', 41, 41, 6), 7: ('Bedrock', 10, 10, 10), 9: ('Water', 42, 42, 42),
    11: ('Lava', 43, 43, 43), 12: ('Sand', 8, 8, 8),
    13: ('Gravel', 11, 11, 11), 14: ('Gold ore', 12, 12, 12),
    15: ('Iron ore', 13, 13, 13), 16: ('Coal ore', 14, 14, 14),
    17: ('Log', 7, 6, 7), 18: ('Leaves', 41, 41, 41), 19: ('Sponge', 15, 15, 15),
    **{21 + i: (name, 25 + i, 25 + i, 25 + i)
       for i, (name, _) in enumerate(WOOL)},
    20: ('Glass', 44, 44, 44), 37: ('Dandelion', 45, 45, 49),
    38: ('Rose', 46, 46, 49), 39: ('Brown shroom', 47, 47, 49),
    40: ('Red shroom', 48, 48, 49), 44: ('Slab', 19, 18, 19),
    41: ('Gold', 16, 16, 16), 42: ('Iron', 17, 17, 17),
    43: ('Double slab', 19, 18, 19), 45: ('Brick', 9, 9, 9),
    46: ('TNT', 21, 20, 21), 47: ('Bookshelf', 5, 22, 5),
    48: ('Mossy', 23, 23, 23), 49: ('Obsidian', 24, 24, 24),
    52: ('Sandstone', 8, 55, 8), 62: ('Magma', 56, 56, 56),
    65: ('Stone brick', 57, 57, 57), 55: ('Light pink', 58, 58, 58),
    56: ('Forest green', 59, 59, 59), 57: ('Brown', 60, 60, 60),
    58: ('Deep blue', 61, 61, 61), 59: ('Turquoise', 62, 62, 62), 50: ('Cobble slab', 4, 4, 4),
    51: ('Rope', 64, 64, 64), 53: ('Snow', 66, 66, 66),
    54: ('Fire', 65, 65, 65), 60: ('Ice', 67, 67, 67),
    61: ('Ceramic tile', 68, 68, 68), 63: ('Pillar', 70, 69, 70),
    64: ('Crate', 71, 71, 71),
}
BLASTPROOF = frozenset((1, 4, 7, 8, 9, 10, 11, 14, 15, 16, 41, 42, 43, 44, 45,
                        48, 49, 50, 52, 60, 61, 62, 63, 65))
NEWER = ((215, 200, 145), (85, 35, 22), (122, 122, 122), (240, 160, 185),
         (65, 110, 45), (115, 78, 48), (50, 60, 150), (65, 170, 165))
HOTBAR = (1, 4, 45, 3, 5, 17, 12, 2, 13)
BLACK = 63
WATER, LAVA = 9, 11
PASS = (0, WATER, LAVA)
DELAY = {WATER: 5, LAVA: 30}
SLAB, GLASS = 44, 20
THIN = (6, 37, 38, 39, 40)
ROPE, ICE = 51, 60
CROSS = {6: 50, 37: 51, 38: 52, 39: 53, 40: 54, ROPE: 64, 54: 65}
SPRITE_TILES = tuple(CROSS.values())
TALL = {SLAB: 0.5, 50: 0.5, 53: 0.25}
DOUBLE = {SLAB: 43, 50: 4}
SOFT = PASS + THIN + (ROPE, 53, 54)
EXTRA = ((55, 120, 40), (45, 85, 200), (235, 105, 20), (200, 230, 240),
         (240, 225, 40), (215, 35, 35), (145, 110, 80), (200, 40, 35),
         (60, 130, 40))

STRIDE = 1.7
SOUNDS = {
    'music': (
        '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'
        'ZdN1bdl1ZVtXZVn4NVWVZdN1bdl0Xdl2ZVe3VVnWbdF1fV2VZeE3Zdn3ZVvXfVm3lWF0'
        'XdtXZVn3TVkWftmWhd3VdV+YRFFVPVWVXVFVXdd0XVtXXde2NdWUXdN1bdlUXVlWZVn3'
        'XVfWdU1VZdmUZds2XVeWVVn2dVeWdVt0XV03ZVn4VVfWdVe3jWO2bV8YXVf3TVnWfVWW'
        'dV/WdWGYddvXNVXVfVN2feF0ZV3Yfd8YZl0Xjs91fV+VbeFYZdn4deEXllvXhd9zXV9X'
        'bdkYVtk2ht33jWH2feNYddsYZls3urpOGH5hOG7fOKq2LXR1W1he3Tbqxk+4jd+oqaqv'
        'm65r/KYs+7qs28Jw+75yfK7r+6osG78q28Jv67py7L5P+VzXF1ZZFobVloVh1nVh2YVh'
        'qdq6Mry6bxyvrSvD7QuN31eGqm0by6vbwjD7tvDbwm8cu7EzBgAADDgAAASYUAYKDVkR'
        'AMQJAFgkyfMsyxJFy7JEUTRFVRVFUVUtTTNNTfNMU9M80zRNU3VF01RdS9NMU/M009Q8'
        'zTRN1XRV0zRlUzRN1zVV03ZFVZVl1ZVlWXVdXRZN05VF1XRl01RdWXVdV1ZdV5YlTTNN'
        'zfNMU/M80zRV05VNU3Vdy/NUU/NE0/VEUVVVU1VdU1VlV/M8U/VETzU9UVRV0zVl1VRV'
        'WTZV05ZNU5Vl01Vt2VVlV5Zd2bZNVZVlUzVd2XRd13Zd13Zd2RV2SdNMU/M809Q8TzVN'
        'U3VdU1Vd2fI81fREUVU1TzRVVVVd1zRVV7Y8z1Q9UVRVTdRU03RdWVZVU1ZF1bRlVVV1'
        '2TRVWXZl2bZd1XVlU1Vd2VRdWTZVU3ZdV7a5siqrnmnKsqmqtmyqquzKtm3rruvqtqia'
        'smuaqmyrqqq7smvrvizLtiyqquuarirLpqrKtizLui7LtrCrrmvbpurKuivLdFm1Xd/2'
        'bbrquravyq6vu7Js667t6rJu277vmaYsm6op26aqyrIsu7Zty7IvjKbp2qar2rKpurLt'
        'uq6uy7Js26JpyrKpuq5tqqYsy7Js+7Is27bqyrrs2rLtu64s27JtC7vsCrOvurKtu7Jt'
        'C6ur2rbs2z5bV3VVAADAgAMAQIAJZaDQkJUAQBQAAGAMY4xBaJRyzjkIjVLOOQchcw5C'
        'CKlkzkEIoaTMOQilpJQ5B6GUlEIIpaTUWgihlJRaKwAAoMABACDABk2JxQEKDVkJAKQC'
        'ABgcR9NM03Vl2RgWyxJFVZVl2zaGxbJEUVVl2baFYxNFVZVl29Z1NFFUVVm2bd1XjlNV'
        'Zdm2fV04MlVVlm1b130jVZZtW9eFoZIqy7Zt675RSbZtXTeG46gk27bu+75xLPGFobAs'
        'lfCVXzgqgQAA8AQHAKACG1ZHOCkaCyw0ZCUAkAEAABiklFFKKaOUUkopxpRSjAkAABhw'
        'AAAIMKEMFBqyIgCIAgAAnHPOOeecc84555xzzjnnnHPOOecYY4wxxhhjjDHGGGOMMcYY'
        'Y4wxxhhjjDHGGGOMMcYEAOxEOADsRFgIhYasBADCAQAAhBSCklIppZQSOeeklFJKKaWU'
        'yEEIpZRSSimlRNJJKaWUUkoppXFQSimllFJKKaGUUkoppZRSSgmllFJKKaWUUkoppZRS'
        'SimllFJKKaWUUkoppZRSSimllFJKKaWUUkoppZRSSimllFJKKaWUUkoppZRSSimllFJK'
        'KaWUUkoppZRSSimllFJKKaWUUkoBACYPDgBQCTbOsJJ0VjgaXGjISgAgNwAAUIo5xiSU'
        'kEpIJYQQSuUYhM5JCSm1VkIKrYQKOmido5BSS62VlEpJmYQQQiihhFJaKSW1UjIIoYRQ'
        'SgghpVJKCaFlUEIKJZSUUkkttFRKySCEUFoJqZXUWgollZRBKamEklIqrbWUSkqtg9JS'
        'Ka211kpKIZWWUgelpJZSKaW1FkprrbVOUiktpNZSa62VVkopnaWUSkmttZZaaymlVkIp'
        'rbTSWikltdZSay2V1FpLraXWUmutpdZKKSWlllprrbWWWioptZRCKaWVkkJqqaXWSiot'
        'hNBSSaWVVlprKaWUSigllZRaKqm1llJopYXSSkklpZZKKiml1FIqoZQSUiqhldRSa6ml'
        'lkoqLbXUUiuplJZKSqkUAAB04AAAEGBEpYXYacaVR+CIQoYJKAAAEAQAGIiQmUCgAAoM'
        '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'
        'AAAApvplVQIAAAAAAAAAAAA='),
    'splash0': (
        'T2dnUwACAAAAAAAAAAB3VabmAAAAAFE15KkBHgF2b3JiaXMAAAAAAUSsAAAAAAAAYOoA'
        'AAAAAAC4AU9nZ1MAAAAAAAAAAAAAd1Wm5gEAAABFWk4PDUD//////////////8kDdm9y'
        'YmlzDQAAAExhdmY2MC4xNi4xMDABAAAAHwAAAGVuY29kZXI9TGF2YzYwLjMxLjEwMiBs'
        'aWJ2b3JiaXMBBXZvcmJpcx9CQ1YBAAABABhjVClGmVLSSokZc5QxRplikkqJpYQWQkid'
        'cxRTqTnXnGusubUghBAaU1ApBZlSjlJpGWOQKQWZUhBLSSV0EjonnWMQW0nB1phri0G2'
        'HIQNmlJMKcSUUopCCBlTjCnFlFJKQgcldA465hxTjkooQbicc6u1lpZji6l0kkrnJGRM'
        'QkgphZJKB6VTTkJINZbWUikdc1JSakHoIIQQQrYghA2C0JBVAAABAMBAEBqyCgBQAAAQ'
        'iqEYigKEhqwCADIAAASgKI7iKI4jOZJjSRYQGrIKAAACABAAAMBwFEmRFMmxJEvSLEvT'
        'RFFVfdU2VVX2dV3XdV3XdSA0ZBUAAAEAQEinmaUaIMIMZBgIDVkFACAAAABGKMIQA0JD'
        'VgEAAAEAAGIoOYgmtOZ8c46DZjloKsXmdHAi1eZJbirm5pxzzjknm3PGOOecc4pyZjFo'
        'JrTmnHMSg2YpaCa05pxznsTmQWuqtOacc8Y5p4NxRhjnnHOatOZBajbW5pxzFrSmOWou'
        'xeaccyLl5kltLtXmnHPOOeecc84555xzqhenc3BOOOecc6L25lpuQhfnnHM+Gad7c0I4'
        '55xzzjnnnHPOOeecc4LQkFUAABAAAEEYNoZxpyBIn6OBGEWIacikB92jwyRoDHIKqUej'
        'o5FS6iCUVMZJKZ0gNGQVAAAIAAAhhBRSSCGFFFJIIYUUUoghhhhiyCmnnIIKKqmkoooy'
        'yiyzzDLLLLPMMuuws8467DDEEEMMrbQSS0211VhjrbnnnGsO0lpprbXWSimllFJKKQgN'
        'WQUAgAAAEAgZZJBBRiGFFFKIIaaccsopqKACQkNWAQCAAAACAAAAPMlzREd0REd0REd0'
        'REd0RMdzPEeUREmUREm0TMvUTE8VVdWVXVvWZd32bWEXdt33dd/3dePXhWFZlmVZlmVZ'
        'lmVZlmVZlmVZgtCQVQAACAAAgBBCCCGFFFJIIaUYY8wx56CTUEIgNGQVAAAIACAAAADA'
        'URzFcSRHciTJkixJkzRLszzN0zxN9ERRFE3TVEVXdEXdtEXZlE3XdE3ZdFVZtV1Ztm3Z'
        '1m1flm3f933f933f933f933f93UdCA1ZBQBIAADoSI6kSIqkSI7jOJIkAaEhqwAAGQAA'
        'AQAoiqM4juNIkiRJlqRJnuVZomZqpmd6qqgCoSGrAABAAAABAAAAAAAomuIppuIpouI5'
        'oiNKomVaoqZqriibsuu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6LhAa'
        'sgoAkAAA0JEcyZEcSZEUSZEcyQFCQ1YBADIAAAIAcAzHkBTJsSxL0zzN0zxN9ERP9ExP'
        'FV3RBUJDVgEAgAAAAgAAAAAAMCTDUixHczRJlFRLtVRNtVRLFVVPVVVVVVVVVVVVVVVV'
        'VVVVVVVVVVVVVVVVVVVVVVVVVVVVNU3TNE0gNGQlAAAEAMBijcHlICElJeXeEMIQk54x'
        'JiG1XiEEkZLeMQYVg54yogxy3kLjEIMeCA1ZEQBEAQAAxiDHEHPIOUepkxI556h0lBrn'
        'HKWOUmcpxZhizSiV2FKsjXOOUketo5RiLC12lFKNqcYCAAACHAAAAiyEQkNWBABRAACE'
        'MUgppBRijDmnnEOMKeeYc4Yx5hxzjjnnoHRSKuecdE5KxBhzjjmnnHNSOieVc05KJ6EA'
        'AIAABwCAAAuh0JAVAUCcAIBBkjxP8jRRlDRPFEVTdF1RNF3X8jzV9ExTVT3RVFVTVW3Z'
        'VFVZljzPND3TVFXPNFXVVFVZNlVVlkVV1W3TdXXbdFXdlm3b911bFnZRVW3dVF3bN1XX'
        '9l3Z9n1Z1nVj8jxV9UzTdT3TdGXVdW1bdV1d90xTlk3XlWXTdW3blWVdd2XZ9zXTdF3T'
        'VWXZdF3ZdmVXt11Z9n3TdYXflWVfV2VZGHZd94Vb15XldF3dV2VXN1ZZ9n1b14Xh1nVh'
        'mTxPVT3TdF3PNF1XdV1fV13X1jXTlGXTdW3ZVF1ZdmXZ911X1nXPNGXZdF3bNl1Xll1Z'
        '9n1XlnXddF1fV2VZ+FVX9nVZ15Xh1m3hN13X91VZ9oVXlnXh1nVhuXVdGD5V9X1TdoXh'
        'dGXf14XfWW5dOJbRdX1hlW3hWGVZOX7hWJbd95VldF1fWG3ZGFZZFoZf+J3l9n3jeHVd'
        'GW7d58y67wzH76T7ytPVbWOZfd1ZZl93juEYOr/w46mqr5uuKwynLAu/7evGs/u+soyu'
        '6/uqLAu/KtvCseu+8/y+sCyj7PrCasvCsNq2Mdy+biy/cBzLa+vKMeu+UbZ1fF94CsPz'
        'dHVdeWZdx/Z1dONHOH7KAACAAQcAgAATykChISsCgDgBAI8kiaJkWaIoWZYoiqbouqJo'
        'uq6kaaapaZ5pWppnmqZpqrIpmq4saZppWp5mmpqnmaZomq5rmqasiqYpy6ZqyrJpmrLs'
        'urJtu65s26JpyrJpmrJsmqYsu7Kr267s6rqkWaapeZ5pap5nmqZqyrJpmq6reZ5qep5o'
        'qp4oqqpqqqqtqqosW55nmproqaYniqpqqqatmqoqy6aq2rJpqrZsqqptu6rs+rJt67pp'
        'qrJtqqYtm6pq267s6rIs27ovaZppap5nmprnmaZpmrJsmqorW56nmp4oqqrmiaZqqqos'
        'm6aqypbnmaoniqrqiZ5rmqoqy6Zq2qppmrZsqqotm6Yqy65t+77ryrJuqqpsm6pq66Zq'
        'yrJsy77vyqruiqYpy6aq2rJpqrIt27Lvy7Ks+6JpyrJpqrJtqqouy7JtG7Ns+7pomrJt'
        'qqYtm6oq27It+7os27rvyq5vq6qs67It+7ru+q5w67owvLJs+6qs+ror27pv6zLb9n1E'
        '05RlUzVt21RVWXZl2fZl2/Z90TRtW1VVWzZN1bZlWfZ9WbZtYTRN2TZVVdZN1bRtWZZt'
        'YbZl4XZl2bdlW/Z115V1X9d949dl3ea6su3Lsq37qqv6tu77wnDrrvAKAAAYcAAACDCh'
        'DBQashIAiAIAAIxhjDEIjVLOOQehUco55yBkzkEIIZXMOQghlJI5B6GUlDLnIJSSUgih'
        'lJRaCyGUlFJrBQAAFDgAAATYoCmxOEChISsBgFQAAIPjWJbnmaJq2rJjSZ4niqqpqrbt'
        'SJbniaJpqqptW54niqapqq7r65rniaJpqqrr6rpomqapqq7ruroumqKpqqrrurKum6aq'
        'qq4ru7Ls66aqqqrryq4s+8Kquq4ry7Jt68Kwqq7ryrJs27Zv3Lqu677v+8KRreu6LvzC'
        'MQxHAQDgCQ4AQAU2rI5wUjQWWGjISgAgAwCAMAYhgxBCBiGEkFJKIaWUEgAAMOAAABBg'
        'QhkoNGQlABADAAAQASGDEEIIIYQQQgghhBBCCCGEEELnnHPOOeecc84JANiPcACQejAx'
        'MYWFhqwEAFIBAABjlFKKMecgRIw5xhh0EkqKGHOOMQelpFQ5ByGEVFrLrXIOQggptVRb'
        '5pyU1mKMOcbMOSkpxVZzzqGU1GKsueaaOymt1ZprzbmW1mrNNedccy6txZprzjXn3HLM'
        'Neecc845xpxzzjnnnHMBADgNDgCgBzasjnBSNBZYaMhKACAVAIBARinGnHMOOoQUY845'
        'ByGESCHGnHMOQggVY845Bx2EECrGHHMOQgghZM45ByGEEELInIMOOgghhNBBByGEEEIo'
        'pXMQQgghhBJKCCGEEEIIIYQOQgghhBBCCCGEEEIIoZQSQgghhFBCKCUUAABY4AAAEGDD'
        '6ggnRWOBhYasBACAAAAghyWolDNhkGPQY0OQctRMgxBTTnSmmJPaTMUUZA5EJ51EhlpQ'
        'tpfMAgAAIAgACDABBAYICr4QAmIMAEAQIjNEQmEVLDAogwaHeQDwABEhEQAkJijSLi6g'
        'ywAXdHHXgRCCEIQgFgdQQAIOTrjhiTc84QYn6BSVOggAAAAAAAMAeAAAOCiAiIjmKiwu'
        'MDI0Njg6PAIAAAAAwAUAPgAAjg8gIqK5CosLjAyNDY4OjwAAAAAAAAAAACAgIAAAAAAA'
        'EAAAACAgT2dnUwAESjwAAAAAAAB3VabmAgAAAJszELMTJyQhtaWorbCwsqqor6qrsKuo'
        'btxMB0JP9beEZsRh/+04ju9CJTt3/T79/jfrun5xrt7/IwrnHedmACxXFNCefKqxpZhi'
        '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'),
    'splash1': (
        'T2dnUwACAAAAAAAAAADcKOWiAAAAABhFIqEBHgF2b3JiaXMAAAAAAUSsAAAAAAAAYOoA'
        'AAAAAAC4AU9nZ1MAAAAAAAAAAAAA3CjlogEAAACOpgtODUD//////////////8kDdm9y'
        'YmlzDQAAAExhdmY2MC4xNi4xMDABAAAAHwAAAGVuY29kZXI9TGF2YzYwLjMxLjEwMiBs'
        'aWJ2b3JiaXMBBXZvcmJpcx9CQ1YBAAABABhjVClGmVLSSokZc5QxRplikkqJpYQWQkid'
        'cxRTqTnXnGusubUghBAaU1ApBZlSjlJpGWOQKQWZUhBLSSV0EjonnWMQW0nB1phri0G2'
        'HIQNmlJMKcSUUopCCBlTjCnFlFJKQgcldA465hxTjkooQbicc6u1lpZji6l0kkrnJGRM'
        'QkgphZJKB6VTTkJINZbWUikdc1JSakHoIIQQQrYghA2C0JBVAAABAMBAEBqyCgBQAAAQ'
        'iqEYigKEhqwCADIAAASgKI7iKI4jOZJjSRYQGrIKAAACABAAAMBwFEmRFMmxJEvSLEvT'
        'RFFVfdU2VVX2dV3XdV3XdSA0ZBUAAAEAQEinmaUaIMIMZBgIDVkFACAAAABGKMIQA0JD'
        'VgEAAAEAAGIoOYgmtOZ8c46DZjloKsXmdHAi1eZJbirm5pxzzjknm3PGOOecc4pyZjFo'
        'JrTmnHMSg2YpaCa05pxznsTmQWuqtOacc8Y5p4NxRhjnnHOatOZBajbW5pxzFrSmOWou'
        'xeaccyLl5kltLtXmnHPOOeecc84555xzqhenc3BOOOecc6L25lpuQhfnnHM+Gad7c0I4'
        '55xzzjnnnHPOOeecc4LQkFUAABAAAEEYNoZxpyBIn6OBGEWIacikB92jwyRoDHIKqUej'
        'o5FS6iCUVMZJKZ0gNGQVAAAIAAAhhBRSSCGFFFJIIYUUUoghhhhiyCmnnIIKKqmkoooy'
        'yiyzzDLLLLPMMuuws8467DDEEEMMrbQSS0211VhjrbnnnGsO0lpprbXWSimllFJKKQgN'
        'WQUAgAAAEAgZZJBBRiGFFFKIIaaccsopqKACQkNWAQCAAAACAAAAPMlzREd0REd0REd0'
        'REd0RMdzPEeUREmUREm0TMvUTE8VVdWVXVvWZd32bWEXdt33dd/3dePXhWFZlmVZlmVZ'
        'lmVZlmVZlmVZgtCQVQAACAAAgBBCCCGFFFJIIaUYY8wx56CTUEIgNGQVAAAIACAAAADA'
        'URzFcSRHciTJkixJkzRLszzN0zxN9ERRFE3TVEVXdEXdtEXZlE3XdE3ZdFVZtV1Ztm3Z'
        '1m1flm3f933f933f933f933f93UdCA1ZBQBIAADoSI6kSIqkSI7jOJIkAaEhqwAAGQAA'
        'AQAoiqM4juNIkiRJlqRJnuVZomZqpmd6qqgCoSGrAABAAAABAAAAAAAomuIppuIpouI5'
        'oiNKomVaoqZqriibsuu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6LhAa'
        'sgoAkAAA0JEcyZEcSZEUSZEcyQFCQ1YBADIAAAIAcAzHkBTJsSxL0zzN0zxN9ERP9ExP'
        'FV3RBUJDVgEAgAAAAgAAAAAAMCTDUixHczRJlFRLtVRNtVRLFVVPVVVVVVVVVVVVVVVV'
        'VVVVVVVVVVVVVVVVVVVVVVVVVVVVNU3TNE0gNGQlAAAEAMBijcHlICElJeXeEMIQk54x'
        'JiG1XiEEkZLeMQYVg54yogxy3kLjEIMeCA1ZEQBEAQAAxiDHEHPIOUepkxI556h0lBrn'
        'HKWOUmcpxZhizSiV2FKsjXOOUketo5RiLC12lFKNqcYCAAACHAAAAiyEQkNWBABRAACE'
        'MUgppBRijDmnnEOMKeeYc4Yx5hxzjjnnoHRSKuecdE5KxBhzjjmnnHNSOieVc05KJ6EA'
        'AIAABwCAAAuh0JAVAUCcAIBBkjxP8jRRlDRPFEVTdF1RNF3X8jzV9ExTVT3RVFVTVW3Z'
        'VFVZljzPND3TVFXPNFXVVFVZNlVVlkVV1W3TdXXbdFXdlm3b911bFnZRVW3dVF3bN1XX'
        '9l3Z9n1Z1nVj8jxV9UzTdT3TdGXVdW1bdV1d90xTlk3XlWXTdW3blWVdd2XZ9zXTdF3T'
        'VWXZdF3ZdmVXt11Z9n3TdYXflWVfV2VZGHZd94Vb15XldF3dV2VXN1ZZ9n1b14Xh1nVh'
        'mTxPVT3TdF3PNF1XdV1fV13X1jXTlGXTdW3ZVF1ZdmXZ911X1nXPNGXZdF3bNl1Xll1Z'
        '9n1XlnXddF1fV2VZ+FVX9nVZ15Xh1m3hN13X91VZ9oVXlnXh1nVhuXVdGD5V9X1TdoXh'
        'dGXf14XfWW5dOJbRdX1hlW3hWGVZOX7hWJbd95VldF1fWG3ZGFZZFoZf+J3l9n3jeHVd'
        'GW7d58y67wzH76T7ytPVbWOZfd1ZZl93juEYOr/w46mqr5uuKwynLAu/7evGs/u+soyu'
        '6/uqLAu/KtvCseu+8/y+sCyj7PrCasvCsNq2Mdy+biy/cBzLa+vKMeu+UbZ1fF94CsPz'
        'dHVdeWZdx/Z1dONHOH7KAACAAQcAgAATykChISsCgDgBAI8kiaJkWaIoWZYoiqbouqJo'
        'uq6kaaapaZ5pWppnmqZpqrIpmq4saZppWp5mmpqnmaZomq5rmqasiqYpy6ZqyrJpmrLs'
        'urJtu65s26JpyrJpmrJsmqYsu7Kr267s6rqkWaapeZ5pap5nmqZqyrJpmq6reZ5qep5o'
        'qp4oqqpqqqqtqqosW55nmproqaYniqpqqqatmqoqy6aq2rJpqrZsqqptu6rs+rJt67pp'
        'qrJtqqYtm6pq267s6rIs27ovaZppap5nmprnmaZpmrJsmqorW56nmp4oqqrmiaZqqqos'
        'm6aqypbnmaoniqrqiZ5rmqoqy6Zq2qppmrZsqqotm6Yqy65t+77ryrJuqqpsm6pq66Zq'
        'yrJsy77vyqruiqYpy6aq2rJpqrIt27Lvy7Ks+6JpyrJpqrJtqqouy7JtG7Ns+7pomrJt'
        'qqYtm6oq27It+7os27rvyq5vq6qs67It+7ru+q5w67owvLJs+6qs+ror27pv6zLb9n1E'
        '05RlUzVt21RVWXZl2fZl2/Z90TRtW1VVWzZN1bZlWfZ9WbZtYTRN2TZVVdZN1bRtWZZt'
        'YbZl4XZl2bdlW/Z115V1X9d949dl3ea6su3Lsq37qqv6tu77wnDrrvAKAAAYcAAACDCh'
        'DBQashIAiAIAAIxhjDEIjVLOOQehUco55yBkzkEIIZXMOQghlJI5B6GUlDLnIJSSUgih'
        'lJRaCyGUlFJrBQAAFDgAAATYoCmxOEChISsBgFQAAIPjWJbnmaJq2rJjSZ4niqqpqrbt'
        'SJbniaJpqqptW54niqapqq7r65rniaJpqqrr6rpomqapqq7ruroumqKpqqrrurKum6aq'
        'qq4ru7Ls66aqqqrryq4s+8Kquq4ry7Jt68Kwqq7ryrJs27Zv3Lqu677v+8KRreu6LvzC'
        'MQxHAQDgCQ4AQAU2rI5wUjQWWGjISgAgAwCAMAYhgxBCBiGEkFJKIaWUEgAAMOAAABBg'
        'QhkoNGQlABADAAAQASGDEEIIIYQQQgghhBBCCCGEEELnnHPOOeecc84JANiPcACQejAx'
        'MYWFhqwEAFIBAABjlFKKMecgRIw5xhh0EkqKGHOOMQelpFQ5ByGEVFrLrXIOQggptVRb'
        '5pyU1mKMOcbMOSkpxVZzzqGU1GKsueaaOymt1ZprzbmW1mrNNedccy6txZprzjXn3HLM'
        'Neecc845xpxzzjnnnHMBADgNDgCgBzasjnBSNBZYaMhKACAVAIBARinGnHMOOoQUY845'
        'ByGESCHGnHMOQggVY845Bx2EECrGHHMOQgghZM45ByGEEELInIMOOgghhNBBByGEEEIo'
        'pXMQQgghhBJKCCGEEEIIIYQOQgghhBBCCCGEEEIIoZQSQgghhFBCKCUUAABY4AAAEGDD'
        '6ggnRWOBhYasBACAAAAghyWolDNhkGPQY0OQctRMgxBTTnSmmJPaTMUUZA5EJ51EhlpQ'
        'tpfMAgAAIAgACDABBAYICr4QAmIMAEAQIjNEQmEVLDAogwaHeQDwABEhEQAkJijSLi6g'
        'ywAXdHHXgRCCEIQgFgdQQAIOTrjhiTc84QYn6BSVOggAAAAAAAMAeAAAOCiAiIjmKiwu'
        'MDI0Njg6PAIAAAAAwAUAPgAAjg8gIqK5CosLjAyNDY4OjwAAAAAAAAAAACAgIAAAAAAA'
        'EAAAACAgT2dnUwAESjwAAAAAAADcKOWiAgAAAKLNm20TKCQms5+qramuqLanrLaqsaej'
        'cOxGlLV99cTOUOT2HtckBPWbUS6+3pvn029daLOo/l/xRfXOc9bf5AMsVZSCfU/PIMUj'
        '7FFNNN8y7A7B8dO3KPMtF/cqSidMEEzFGwAUX1Vn9uTTi4QszpxDXFfrT5fh19BS7FP1'
        'ubumuc4aNUH3aL6hEVrJ3YDQsAEA4NV/mOwzT35yVNTHdoreZoGVLEuxJIzQvk+V5x5/'
        'naWHpzu1u421FhUy6/PWHxWgROBGQlQpy1VObHKZFLZ/FF2LGVn1qommc3n5gOYKW2bX'
        'SjbPfrWrLEzch2Gfs1xjYbcx5yR9ZjOk0LfKCv8PJWQU7TcRa/fM3rn8G1tPidphNzXu'
        'XizU2lS9vBfkPnzlXr28cmQ675fw4J0V51YTj9+6dLLPlRgYxIsHvjnNAQE4AMAjzlNC'
        '1y1wdK5kYWUlSzgsQz23V/L6sn/2Hb7tfm7XrJTuRIKpKbs+fd7Fg6ypgA2NmzTtVoZ9'
        'YnxVNbNdv8ewqFf0rE/CLcZN2ft+rT0wkgHTsuvcY0cW1Y/z+raWZUqXKJdPEqZCWXYp'
        'WjxEfhsCLN5rjlHQ27HBJ6uE2SPSq30+G738pKnJMrOIXi2xj0BnD1NFNygAPrrNAg0I'
        'AICr5Rzaqlf2ellWVpKwUEY8zDbet83Tmvf+on5conBT/K0uFc+Vn0vqaeywrhnXdXBh'
        '3M3Q5G6eMwHSBOKPTXr9Y7pnJNpi3BjS1N6aVCLpWd0RYd+PaRRgetZNQ1bZB5zrGjNR'
        'lcuuU1MUWdXk4/SQNWViXdsP1divyePH/wWlK9Em14TojEU0W6iGY0TMsWqaLYwTfStR'
        'qOgmR2FOvqlvJQBeiR3iHOCAAvDcc8RG2Dh7zkh06ga9amWlWFZSWUhU+Rrrc64b7nno'
        'PvRZ95f2/pZ64l81wvWmgGTrreV4JhcienQZ1fbGp6DcMMPDfa3hKruJGN6ulZ5FSh2/'
        'Q/n9aF5QjTWYhnovFBlJlcw5BrqTie3kS68D4/K3L27ABo4qNVXIuH1LYZDwolnsQmm/'
        '9XzMpH8trO8kpYYHpotP4/GXZUg760FRDQ1B2yWEO375DAEDFAAjuDDPG+bUtT6sFCOV'
        'wwyt5zxb7dE+b5v7+Lt8/NKdii/O+d/8eQrzyLmzKGTkIHuQqd5rOTZrO8u5V1ha6Ky+'
        'eKKUcRqUjWQu8ADbM4/zvWE0WlWlJ+LmwIckW70y5eCln2lm0p+pF2muxDmtmBFb3jPv'
        'FD+PsOJ9iMi/1CtYrmIV9oTTVrRirDjkTG/+qKkJ34TjZ3P2uGFqB4Om8u74hgleSc0D'
        'CQAAcMmN6y4jt6eTlSwrSZEEihqTZ249u+0mpnz1c65/U4+8/46Uqj4e8Yj/vm+w6of9'
        'TO+m4iXD3oZeRFN2c9v7+NUoOuybeLP1VLhETMeJybA76UhxrNGQ8IXtlGQCoJMlHb/q'
        'z6ep9+Z/DddE/3fJ2PnxJpxgXZO6/ZpNlGfLpZs1sIcbebdm8sdvELaEAivRp47yCKoR'
        'MLskfELXz100CTZpmPa7sQK+yMwBCQQAwLOHFHuONDIsPQC7aiXFkiJhqMtYD1v1dmg8'
        'jj2RjmHms8JuF7IKk5x7GDJvCp6LVCuBgWkmrqJ0/SVl0SveuFpfzRaY4rv5oqHN7Zqu'
        'ZFPYpdzOnnutFBJKS77W7YcUENVSVPH1cvWwMUF+U9aK7WuKxI/Wi6EQBeFyrZgUtDL4'
        'CNBggFdSBBmAsxM4b8mboG3C088bKaU7V5DOIyhawTie+BzOGSAAATN8I7oe25Ftu7Zt'
        '6wzAqmJZoUtRw9BnnjHFf7TdjlfDf43Vmedhv+TUYcbvsXuinud58QY9JJwf5v3ory4b'
        'sfG5SnrP2LI9by9OLKHnzHJSESTOHqXTH37eWGpUFA/ySMONkUN8M5uHwasXBmPtWO8i'
        'C9pVG1WtmmJLK5WivWVcmIRYTDT2HGXuyaPFYZ/D6kknhLhJ2pg0ldzCFkMlTjZzPYcE'
        'CseFtob5jqboDf7XHGYJcIUGRuAtJ+yZtjbW4AAaq4qVLMEEodH0bKnPik1tSQ6Pim1q'
        'xeytrN74clZVZftqCznREGvcod4ONL8uZm0dfdvTKo0dutS827FhsOnpdCIc2Lou1NYf'
        '7SfqRrux4vUrRpcv70RmSKysObFds6vVk7XFmHBCe63bN6Q+ez+fh7Yfie/HW7PpO/Ci'
        '5SaLFmeeRSHNWUN7LEwsW569jBX0Td0C/pfMkxos0ADwRM7mtjlv6KhDsglYVevKsiwJ'
        'Q7H9XZtvbZKz/cZ5/9GePTaAoMQr5+p6bO9sbefMOcspENu/SJ/EUFr6LyPNTL5pcnxp'
        'Dj9l8HO9999z4zn3kDEfCrUg+8SSdZ52O0fLxvkfGnmOjAHZaQ7amsi5WjzLCxNr/q15'
        'Z7jPx8J96n83cYCBzSjXgPv+ol/AIopMKg3A0KwYDAomrmVSySd37bhvAL7IzAENBADA'
        '67FsHZzJPSN757CNFaysrKzUlSQIifi+9sjoM/TzCHFM4ybLefuztnXe2FDQDyXWHtdl'
        'Q84L0tw8UzfU47F8t7sTaHLbCsmJ3VmXp69OaCwvPPola0Igv57czYRCEyc9VWVwv7zS'
        'C83sjtdBZ7bp/9I2zl66pGBQwkqTzPX70jaaMr+EJ8xpY6+RXex3Eb0aDQ68Z645w+Nn'
        'EXMkuJFD5oGs8jN2ah7D8xfFKOcBnrfMAQcQAMDV8vnUp/PBOWGlnEpThCAk8jebffs1'
        're81quHLa+7F2fDfuLktOQ3nz7eV/Xdb3JapShURZfnobtr0Xvxove528DDC85qJkq9B'
        'fpdC8cjEFp1pQhPK8dN4i10pHXeeXpMXM1Qc+slRCDLe7FMPkbWB/TzGCGbJlw5q4LKb'
        'M7sg8jnXTuyRDUkXrxXbHd/vdNDD54ihtW1Zul43HmwkPFArTgD+h8wBDSigAVycufX1'
        'rpzbqpVVS7GSIELDjJs/4WqfTfaR7sSPT1N9/sV1PrzmhSmHF3VuqKMwLjIStGN+NsKy'
        '+tpsflFpKYU1e6v29uwyorEmOruauRFmJUWcGb8xE4WKx7BeZV/nyRaH0c37ds0NRi7A'
        'L8nEMGFV0dnMMJqAp5pI/GBOomj9Wb05kXgRhmIj6TB+fjtBNMOh+t9M/jqAPJm4KGMn'
        'UXzRGXHq90n6ZAK+x8wBA1AAwLWpO+05G/OwMl9JiiQIiTwlc/fxBnWzHaTzgy9369Gm'
        'qr7v5kavdJjvwWgCUMyiV1clzKx8uhn5V0aI4YyeDUwYM8sE6pu7AfVsrRKCbk5rOnI6'
        '9BnLKaMlpcaCpbacyM4rG0x00bXQWpyJVmrX83SRMxcvGjQUG+1k7LrSwwmeGxsRDquD'
        'V0oGqcJjGJWCMRbBHLZpo4X9IhF115S8Bj43BSbSMn4SASS+55zDnnAig6FHArDTlaUG'
        'I0IidAbSua6+dzfWhk9fjuzxmpOS+PJi7tiezldNetuw01tT3sxHTlKSN4/1ofvQl6mu'
        'jArXmarDYwPeCJUG/zDD3gTasgCeHWyzvnCH5TV0ekKf473ylqI8UmbWefNw3gLOVxg1'
        'ttTrUTJcCskRs66sF14f7AUk6fRchuhe1eZS/AqPh5aZkwK+R/25zh9CQTEBXJZlUVEo'
        'AHoZu1tJLmq7FQ33A80eRVwtx7R2N29SrJss59o3ao/OZiWxKZPTr/S6l85YdTIu5h27'
        'y6EcWy3fXjpDAbBfGbsrx6IA8/gK7Wq2BMBPwNXoWC9WAAJ0MLWndIACYAI6'),
    'stone0': (
        'T2dnUwACAAAAAAAAAADBrDSlAAAAAJC3Y7kBHgF2b3JiaXMAAAAAAUSsAAAAAAAAYOoA'
        'AAAAAAC4AU9nZ1MAAAAAAAAAAAAAwaw0pQEAAACs9ox1DUD//////////////8kDdm9y'
        'YmlzDQAAAExhdmY2MC4xNi4xMDABAAAAHwAAAGVuY29kZXI9TGF2YzYwLjMxLjEwMiBs'
        'aWJ2b3JiaXMBBXZvcmJpcx9CQ1YBAAABABhjVClGmVLSSokZc5QxRplikkqJpYQWQkid'
        'cxRTqTnXnGusubUghBAaU1ApBZlSjlJpGWOQKQWZUhBLSSV0EjonnWMQW0nB1phri0G2'
        'HIQNmlJMKcSUUopCCBlTjCnFlFJKQgcldA465hxTjkooQbicc6u1lpZji6l0kkrnJGRM'
        'QkgphZJKB6VTTkJINZbWUikdc1JSakHoIIQQQrYghA2C0JBVAAABAMBAEBqyCgBQAAAQ'
        'iqEYigKEhqwCADIAAASgKI7iKI4jOZJjSRYQGrIKAAACABAAAMBwFEmRFMmxJEvSLEvT'
        'RFFVfdU2VVX2dV3XdV3XdSA0ZBUAAAEAQEinmaUaIMIMZBgIDVkFACAAAABGKMIQA0JD'
        'VgEAAAEAAGIoOYgmtOZ8c46DZjloKsXmdHAi1eZJbirm5pxzzjknm3PGOOecc4pyZjFo'
        'JrTmnHMSg2YpaCa05pxznsTmQWuqtOacc8Y5p4NxRhjnnHOatOZBajbW5pxzFrSmOWou'
        'xeaccyLl5kltLtXmnHPOOeecc84555xzqhenc3BOOOecc6L25lpuQhfnnHM+Gad7c0I4'
        '55xzzjnnnHPOOeecc4LQkFUAABAAAEEYNoZxpyBIn6OBGEWIacikB92jwyRoDHIKqUej'
        'o5FS6iCUVMZJKZ0gNGQVAAAIAAAhhBRSSCGFFFJIIYUUUoghhhhiyCmnnIIKKqmkoooy'
        'yiyzzDLLLLPMMuuws8467DDEEEMMrbQSS0211VhjrbnnnGsO0lpprbXWSimllFJKKQgN'
        'WQUAgAAAEAgZZJBBRiGFFFKIIaaccsopqKACQkNWAQCAAAACAAAAPMlzREd0REd0REd0'
        'REd0RMdzPEeUREmUREm0TMvUTE8VVdWVXVvWZd32bWEXdt33dd/3dePXhWFZlmVZlmVZ'
        'lmVZlmVZlmVZgtCQVQAACAAAgBBCCCGFFFJIIaUYY8wx56CTUEIgNGQVAAAIACAAAADA'
        'URzFcSRHciTJkixJkzRLszzN0zxN9ERRFE3TVEVXdEXdtEXZlE3XdE3ZdFVZtV1Ztm3Z'
        '1m1flm3f933f933f933f933f93UdCA1ZBQBIAADoSI6kSIqkSI7jOJIkAaEhqwAAGQAA'
        'AQAoiqM4juNIkiRJlqRJnuVZomZqpmd6qqgCoSGrAABAAAABAAAAAAAomuIppuIpouI5'
        'oiNKomVaoqZqriibsuu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6LhAa'
        'sgoAkAAA0JEcyZEcSZEUSZEcyQFCQ1YBADIAAAIAcAzHkBTJsSxL0zzN0zxN9ERP9ExP'
        'FV3RBUJDVgEAgAAAAgAAAAAAMCTDUixHczRJlFRLtVRNtVRLFVVPVVVVVVVVVVVVVVVV'
        'VVVVVVVVVVVVVVVVVVVVVVVVVVVVNU3TNE0gNGQlAAAEAMBijcHlICElJeXeEMIQk54x'
        'JiG1XiEEkZLeMQYVg54yogxy3kLjEIMeCA1ZEQBEAQAAxiDHEHPIOUepkxI556h0lBrn'
        'HKWOUmcpxZhizSiV2FKsjXOOUketo5RiLC12lFKNqcYCAAACHAAAAiyEQkNWBABRAACE'
        'MUgppBRijDmnnEOMKeeYc4Yx5hxzjjnnoHRSKuecdE5KxBhzjjmnnHNSOieVc05KJ6EA'
        'AIAABwCAAAuh0JAVAUCcAIBBkjxP8jRRlDRPFEVTdF1RNF3X8jzV9ExTVT3RVFVTVW3Z'
        'VFVZljzPND3TVFXPNFXVVFVZNlVVlkVV1W3TdXXbdFXdlm3b911bFnZRVW3dVF3bN1XX'
        '9l3Z9n1Z1nVj8jxV9UzTdT3TdGXVdW1bdV1d90xTlk3XlWXTdW3blWVdd2XZ9zXTdF3T'
        'VWXZdF3ZdmVXt11Z9n3TdYXflWVfV2VZGHZd94Vb15XldF3dV2VXN1ZZ9n1b14Xh1nVh'
        'mTxPVT3TdF3PNF1XdV1fV13X1jXTlGXTdW3ZVF1ZdmXZ911X1nXPNGXZdF3bNl1Xll1Z'
        '9n1XlnXddF1fV2VZ+FVX9nVZ15Xh1m3hN13X91VZ9oVXlnXh1nVhuXVdGD5V9X1TdoXh'
        'dGXf14XfWW5dOJbRdX1hlW3hWGVZOX7hWJbd95VldF1fWG3ZGFZZFoZf+J3l9n3jeHVd'
        'GW7d58y67wzH76T7ytPVbWOZfd1ZZl93juEYOr/w46mqr5uuKwynLAu/7evGs/u+soyu'
        '6/uqLAu/KtvCseu+8/y+sCyj7PrCasvCsNq2Mdy+biy/cBzLa+vKMeu+UbZ1fF94CsPz'
        'dHVdeWZdx/Z1dONHOH7KAACAAQcAgAATykChISsCgDgBAI8kiaJkWaIoWZYoiqbouqJo'
        'uq6kaaapaZ5pWppnmqZpqrIpmq4saZppWp5mmpqnmaZomq5rmqasiqYpy6ZqyrJpmrLs'
        'urJtu65s26JpyrJpmrJsmqYsu7Kr267s6rqkWaapeZ5pap5nmqZqyrJpmq6reZ5qep5o'
        'qp4oqqpqqqqtqqosW55nmproqaYniqpqqqatmqoqy6aq2rJpqrZsqqptu6rs+rJt67pp'
        'qrJtqqYtm6pq267s6rIs27ovaZppap5nmprnmaZpmrJsmqorW56nmp4oqqrmiaZqqqos'
        'm6aqypbnmaoniqrqiZ5rmqoqy6Zq2qppmrZsqqotm6Yqy65t+77ryrJuqqpsm6pq66Zq'
        'yrJsy77vyqruiqYpy6aq2rJpqrIt27Lvy7Ks+6JpyrJpqrJtqqouy7JtG7Ns+7pomrJt'
        'qqYtm6oq27It+7os27rvyq5vq6qs67It+7ru+q5w67owvLJs+6qs+ror27pv6zLb9n1E'
        '05RlUzVt21RVWXZl2fZl2/Z90TRtW1VVWzZN1bZlWfZ9WbZtYTRN2TZVVdZN1bRtWZZt'
        'YbZl4XZl2bdlW/Z115V1X9d949dl3ea6su3Lsq37qqv6tu77wnDrrvAKAAAYcAAACDCh'
        'DBQashIAiAIAAIxhjDEIjVLOOQehUco55yBkzkEIIZXMOQghlJI5B6GUlDLnIJSSUgih'
        'lJRaCyGUlFJrBQAAFDgAAATYoCmxOEChISsBgFQAAIPjWJbnmaJq2rJjSZ4niqqpqrbt'
        'SJbniaJpqqptW54niqapqq7r65rniaJpqqrr6rpomqapqq7ruroumqKpqqrrurKum6aq'
        'qq4ru7Ls66aqqqrryq4s+8Kquq4ry7Jt68Kwqq7ryrJs27Zv3Lqu677v+8KRreu6LvzC'
        'MQxHAQDgCQ4AQAU2rI5wUjQWWGjISgAgAwCAMAYhgxBCBiGEkFJKIaWUEgAAMOAAABBg'
        'QhkoNGQlABADAAAQASGDEEIIIYQQQgghhBBCCCGEEELnnHPOOeecc84JANiPcACQejAx'
        'MYWFhqwEAFIBAABjlFKKMecgRIw5xhh0EkqKGHOOMQelpFQ5ByGEVFrLrXIOQggptVRb'
        '5pyU1mKMOcbMOSkpxVZzzqGU1GKsueaaOymt1ZprzbmW1mrNNedccy6txZprzjXn3HLM'
        'Neecc845xpxzzjnnnHMBADgNDgCgBzasjnBSNBZYaMhKACAVAIBARinGnHMOOoQUY845'
        'ByGESCHGnHMOQggVY845Bx2EECrGHHMOQgghZM45ByGEEELInIMOOgghhNBBByGEEEIo'
        'pXMQQgghhBJKCCGEEEIIIYQOQgghhBBCCCGEEEIIoZQSQgghhFBCKCUUAABY4AAAEGDD'
        '6ggnRWOBhYasBACAAAAghyWolDNhkGPQY0OQctRMgxBTTnSmmJPaTMUUZA5EJ51EhlpQ'
        'tpfMAgAAIAgACDABBAYICr4QAmIMAEAQIjNEQmEVLDAogwaHeQDwABEhEQAkJijSLi6g'
        'ywAXdHHXgRCCEIQgFgdQQAIOTrjhiTc84QYn6BSVOggAAAAAAAMAeAAAOCiAiIjmKiwu'
        'MDI0Njg6PAIAAAAAwAUAPgAAjg8gIqK5CosLjAyNDY4OjwAAAAAAAAAAACAgIAAAAAAA'
        'EAAAACAgT2dnUwAE8xIAAAAAAADBrDSlAgAAAEdOHKAIJiSvrKytqRMUX5b5+jMeBU2K'
        'zz+nf4n59ErlznOXfu/iIr9N54d55xcXsZm2AFRpTIX7R/cmJHxt5203zPxIujuzb2Bj'
        'X1m0oocuLv7jH57RcXrpHQ4YvgGAIPC+ffqF6fzD9MjiLh7LjICRCcwLuhK6Eg6UHt46'
        '2vesqfsaafP5Sz+/Y7Rg/TX+zYYnBA0/LUPz76GivfmN+UhdNwfLv4QCQgpmGxee4Ugt'
        'eu6AUflLUyZNKDen3teBy6pUP0NpuzCQa94M845Ia5F6HR5ca9+jmb1/hL7MEBmWnbQu'
        'cd2CP9ZIiBxqc0jGdak7a5s2W5Ju4LZmDgwfPY0xxtmmoAD+qB2yKDgAwPgiRfTF9sq2'
        'XlZWsjCHIVHMh+b42GS3M5p5HhkVHx9356fi7enipcWR06N4ot6pPlfEbmV42PXeVNqn'
        'xDdStqQYldtnKPW1yYcZdAWuXJ+uM5M7VB/Cluev0bc2zWeiIZTZHE8IzUtWfnF1HyvO'
        'Oqbsd6ZpAUySHNXjXrimUzTY4RqIq7G6luUGHJl6q6MT63WKTcRJfVWhozYgvdwNBEJZ'
        'DpQAPijdUBGAACSAt+tQ7wa1GDlgzxL0ykrNsiQRet2f7bRPNq7+23oD8c4YfV+en/B2'
        'pI0nAWWfoJMDx07ssoTcTEb83mM3eC+rdjsxFu/NL4Tjxt3nxF57jbG2XEe83q3oNZzg'
        '+bWRf2AxU6nwHOhVTwh5m4gP322MhNmb6W67VaImxaSfqcn+OrjIHF7H7CwDc5nRcOfC'
        'WrFXpxaQ2wHbd0eusVqrGeppkVTj/J7X3FARgAIAvHNa1pkdG0K+TqaIWItctZJ5isRA'
        'out+65nxsGpu1/PIun373+fmS208ppvqh96e54kwv4go4j16WkMzU/Vx/8ai1M1NZV+S'
        'cXMaRiRv+1EhGk6sPh4CqzXBNS8Ozx9qtSg6MUnULnTB5C7+Kbag2Jwa24ZkXSKdzfrS'
        'GGVYS6LnZZx2NDwMZKQDck3RrzbwHOJwdsrkmeJsz2PjKLwas2LDorUCPvfMAUlY4XgA'
        '3GcMRuqB8Ti3xwYAKysrWSfIQiKW9/eIRt5bLWxyHqXx8skz9lPxjjiZgZ2b0LnYSZap'
        'JkOdse96aaOzODrL6+nV/k2Cd6wqDRWzdMurf1LeMwLwlqJPCsWPpLzKmh495M3daZqm'
        'HnaKoYtfV3q97V5XlteluHWdwwGPN0jsMuXVK8ZGjdtzAWv1ddb0VaCLAZtFlTgDjO7t'
        'gT6y7FJIAL5H/e8sXzoDDgAAFAAAAAAAgAc='),
    'stone1': (
        'T2dnUwACAAAAAAAAAABgdSYpAAAAAIb1DN8BHgF2b3JiaXMAAAAAAUSsAAAAAAAAYOoA'
        'AAAAAAC4AU9nZ1MAAAAAAAAAAAAAYHUmKQEAAACqV3dJDUD//////////////8kDdm9y'
        'YmlzDQAAAExhdmY2MC4xNi4xMDABAAAAHwAAAGVuY29kZXI9TGF2YzYwLjMxLjEwMiBs'
        'aWJ2b3JiaXMBBXZvcmJpcx9CQ1YBAAABABhjVClGmVLSSokZc5QxRplikkqJpYQWQkid'
        'cxRTqTnXnGusubUghBAaU1ApBZlSjlJpGWOQKQWZUhBLSSV0EjonnWMQW0nB1phri0G2'
        'HIQNmlJMKcSUUopCCBlTjCnFlFJKQgcldA465hxTjkooQbicc6u1lpZji6l0kkrnJGRM'
        'QkgphZJKB6VTTkJINZbWUikdc1JSakHoIIQQQrYghA2C0JBVAAABAMBAEBqyCgBQAAAQ'
        'iqEYigKEhqwCADIAAASgKI7iKI4jOZJjSRYQGrIKAAACABAAAMBwFEmRFMmxJEvSLEvT'
        'RFFVfdU2VVX2dV3XdV3XdSA0ZBUAAAEAQEinmaUaIMIMZBgIDVkFACAAAABGKMIQA0JD'
        'VgEAAAEAAGIoOYgmtOZ8c46DZjloKsXmdHAi1eZJbirm5pxzzjknm3PGOOecc4pyZjFo'
        'JrTmnHMSg2YpaCa05pxznsTmQWuqtOacc8Y5p4NxRhjnnHOatOZBajbW5pxzFrSmOWou'
        'xeaccyLl5kltLtXmnHPOOeecc84555xzqhenc3BOOOecc6L25lpuQhfnnHM+Gad7c0I4'
        '55xzzjnnnHPOOeecc4LQkFUAABAAAEEYNoZxpyBIn6OBGEWIacikB92jwyRoDHIKqUej'
        'o5FS6iCUVMZJKZ0gNGQVAAAIAAAhhBRSSCGFFFJIIYUUUoghhhhiyCmnnIIKKqmkoooy'
        'yiyzzDLLLLPMMuuws8467DDEEEMMrbQSS0211VhjrbnnnGsO0lpprbXWSimllFJKKQgN'
        'WQUAgAAAEAgZZJBBRiGFFFKIIaaccsopqKACQkNWAQCAAAACAAAAPMlzREd0REd0REd0'
        'REd0RMdzPEeUREmUREm0TMvUTE8VVdWVXVvWZd32bWEXdt33dd/3dePXhWFZlmVZlmVZ'
        'lmVZlmVZlmVZgtCQVQAACAAAgBBCCCGFFFJIIaUYY8wx56CTUEIgNGQVAAAIACAAAADA'
        'URzFcSRHciTJkixJkzRLszzN0zxN9ERRFE3TVEVXdEXdtEXZlE3XdE3ZdFVZtV1Ztm3Z'
        '1m1flm3f933f933f933f933f93UdCA1ZBQBIAADoSI6kSIqkSI7jOJIkAaEhqwAAGQAA'
        'AQAoiqM4juNIkiRJlqRJnuVZomZqpmd6qqgCoSGrAABAAAABAAAAAAAomuIppuIpouI5'
        'oiNKomVaoqZqriibsuu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6LhAa'
        'sgoAkAAA0JEcyZEcSZEUSZEcyQFCQ1YBADIAAAIAcAzHkBTJsSxL0zzN0zxN9ERP9ExP'
        'FV3RBUJDVgEAgAAAAgAAAAAAMCTDUixHczRJlFRLtVRNtVRLFVVPVVVVVVVVVVVVVVVV'
        'VVVVVVVVVVVVVVVVVVVVVVVVVVVVNU3TNE0gNGQlAAAEAMBijcHlICElJeXeEMIQk54x'
        'JiG1XiEEkZLeMQYVg54yogxy3kLjEIMeCA1ZEQBEAQAAxiDHEHPIOUepkxI556h0lBrn'
        'HKWOUmcpxZhizSiV2FKsjXOOUketo5RiLC12lFKNqcYCAAACHAAAAiyEQkNWBABRAACE'
        'MUgppBRijDmnnEOMKeeYc4Yx5hxzjjnnoHRSKuecdE5KxBhzjjmnnHNSOieVc05KJ6EA'
        'AIAABwCAAAuh0JAVAUCcAIBBkjxP8jRRlDRPFEVTdF1RNF3X8jzV9ExTVT3RVFVTVW3Z'
        'VFVZljzPND3TVFXPNFXVVFVZNlVVlkVV1W3TdXXbdFXdlm3b911bFnZRVW3dVF3bN1XX'
        '9l3Z9n1Z1nVj8jxV9UzTdT3TdGXVdW1bdV1d90xTlk3XlWXTdW3blWVdd2XZ9zXTdF3T'
        'VWXZdF3ZdmVXt11Z9n3TdYXflWVfV2VZGHZd94Vb15XldF3dV2VXN1ZZ9n1b14Xh1nVh'
        'mTxPVT3TdF3PNF1XdV1fV13X1jXTlGXTdW3ZVF1ZdmXZ911X1nXPNGXZdF3bNl1Xll1Z'
        '9n1XlnXddF1fV2VZ+FVX9nVZ15Xh1m3hN13X91VZ9oVXlnXh1nVhuXVdGD5V9X1TdoXh'
        'dGXf14XfWW5dOJbRdX1hlW3hWGVZOX7hWJbd95VldF1fWG3ZGFZZFoZf+J3l9n3jeHVd'
        'GW7d58y67wzH76T7ytPVbWOZfd1ZZl93juEYOr/w46mqr5uuKwynLAu/7evGs/u+soyu'
        '6/uqLAu/KtvCseu+8/y+sCyj7PrCasvCsNq2Mdy+biy/cBzLa+vKMeu+UbZ1fF94CsPz'
        'dHVdeWZdx/Z1dONHOH7KAACAAQcAgAATykChISsCgDgBAI8kiaJkWaIoWZYoiqbouqJo'
        'uq6kaaapaZ5pWppnmqZpqrIpmq4saZppWp5mmpqnmaZomq5rmqasiqYpy6ZqyrJpmrLs'
        'urJtu65s26JpyrJpmrJsmqYsu7Kr267s6rqkWaapeZ5pap5nmqZqyrJpmq6reZ5qep5o'
        'qp4oqqpqqqqtqqosW55nmproqaYniqpqqqatmqoqy6aq2rJpqrZsqqptu6rs+rJt67pp'
        'qrJtqqYtm6pq267s6rIs27ovaZppap5nmprnmaZpmrJsmqorW56nmp4oqqrmiaZqqqos'
        'm6aqypbnmaoniqrqiZ5rmqoqy6Zq2qppmrZsqqotm6Yqy65t+77ryrJuqqpsm6pq66Zq'
        'yrJsy77vyqruiqYpy6aq2rJpqrIt27Lvy7Ks+6JpyrJpqrJtqqouy7JtG7Ns+7pomrJt'
        'qqYtm6oq27It+7os27rvyq5vq6qs67It+7ru+q5w67owvLJs+6qs+ror27pv6zLb9n1E'
        '05RlUzVt21RVWXZl2fZl2/Z90TRtW1VVWzZN1bZlWfZ9WbZtYTRN2TZVVdZN1bRtWZZt'
        'YbZl4XZl2bdlW/Z115V1X9d949dl3ea6su3Lsq37qqv6tu77wnDrrvAKAAAYcAAACDCh'
        'DBQashIAiAIAAIxhjDEIjVLOOQehUco55yBkzkEIIZXMOQghlJI5B6GUlDLnIJSSUgih'
        'lJRaCyGUlFJrBQAAFDgAAATYoCmxOEChISsBgFQAAIPjWJbnmaJq2rJjSZ4niqqpqrbt'
        'SJbniaJpqqptW54niqapqq7r65rniaJpqqrr6rpomqapqq7ruroumqKpqqrrurKum6aq'
        'qq4ru7Ls66aqqqrryq4s+8Kquq4ry7Jt68Kwqq7ryrJs27Zv3Lqu677v+8KRreu6LvzC'
        'MQxHAQDgCQ4AQAU2rI5wUjQWWGjISgAgAwCAMAYhgxBCBiGEkFJKIaWUEgAAMOAAABBg'
        'QhkoNGQlABADAAAQASGDEEIIIYQQQgghhBBCCCGEEELnnHPOOeecc84JANiPcACQejAx'
        'MYWFhqwEAFIBAABjlFKKMecgRIw5xhh0EkqKGHOOMQelpFQ5ByGEVFrLrXIOQggptVRb'
        '5pyU1mKMOcbMOSkpxVZzzqGU1GKsueaaOymt1ZprzbmW1mrNNedccy6txZprzjXn3HLM'
        'Neecc845xpxzzjnnnHMBADgNDgCgBzasjnBSNBZYaMhKACAVAIBARinGnHMOOoQUY845'
        'ByGESCHGnHMOQggVY845Bx2EECrGHHMOQgghZM45ByGEEELInIMOOgghhNBBByGEEEIo'
        'pXMQQgghhBJKCCGEEEIIIYQOQgghhBBCCCGEEEIIoZQSQgghhFBCKCUUAABY4AAAEGDD'
        '6ggnRWOBhYasBACAAAAghyWolDNhkGPQY0OQctRMgxBTTnSmmJPaTMUUZA5EJ51EhlpQ'
        'tpfMAgAAIAgACDABBAYICr4QAmIMAEAQIjNEQmEVLDAogwaHeQDwABEhEQAkJijSLi6g'
        'ywAXdHHXgRCCEIQgFgdQQAIOTrjhiTc84QYn6BSVOggAAAAAAAMAeAAAOCiAiIjmKiwu'
        'MDI0Njg6PAIAAAAAwAUAPgAAjg8gIqK5CosLjAyNDY4OjwAAAAAAAAAAACAgIAAAAAAA'
        'EAAAACAgT2dnUwAE8xIAAAAAAABgdSYpAgAAAHtQBSwIJie8rbSouAEEYeetPO/fxQwx'
        'niMfLsjw7QuVn4fHr3R6kUmik1lKFr6NcSaOAExrVdXyJx7XgAjIcjUr2lMWh/lHjiaY'
        'xjx1zpl1NXlk/E5tY7zxAFrp3RgyRCYAjRDw++lcP/xG1atONZ5emDciYt4MCFivrNBi'
        'qQlDor1GmGeNtxNC2Nd7zaGiiG92lxw/eidruJl07g77SK1jb+aYfWDbtvX+ys+JegPe'
        'gYpxQFuo26tCPd0KkU0jguIIaiWTr96NapObXHokL+XDIFjseBz7rNDHWwixnkqqmX6G'
        '5ns1Odd9Pb19ZycBO4eglIYx1nT+4baDSjrI9+qNorg0r4IL5rKWPLUnRsOWQJAO2dQB'
        'XnkdAgIQAADvhIcNI860XY6chz1Iab2yFMtImKHN9vaEXLZ5znkbso8j3ehnyG8KX7uc'
        'xh3U5cieUfxj32UP3NWMyXW3BGbre2Lavk6Ck14B+e3VoJLDct4ihWc02v2s1Ipf14lo'
        'r6lSzUweBjNhqnOFsHfcYJvOpoyw9Nmk+9Angd8d0gJeGHCFxeLOWymqaxSgdF5oJwWR'
        'jLPNwrl6QkyKTXOg7ekcQNHyaAGeOB0GBCABrcCZl9myu0fenUeuPrs6JKwUKylSk0Ai'
        'N3NOr5OypSbqIX+3a5zPfNNsI11uuzMutbtMO2VvEGO0bk7vo/b+z/cR60N3fkuMtDFP'
        'QJm1Y4jKcO81TelRs91TGVuTFdvuu+Lqb+h30pwEp3eKQJ7Ze0ucuLE9R+66OBJ2OZse'
        'NBkP55jbnqniWtQ17PYySJcY2389BLx18uBZ85Piu0TUNWYNRrHz8h12PdWUOADe5xyu'
        'CAAAgOfEigdHSLsYA4BlZWWpIUkgkb/W1kbco7xmLH3I57jB7p0vPJvMZzJbtblWtzzy'
        'vkgozCszKmrGBALOpLjc2HFfHiFG9sYNV7WuleByAar0aZGjS0M8fB5+0LWcv37p0TJ/'
        'as89bwnmIsjtNf/Ekfwuelsq1Gkz5umU9BCPvqM+rLySNvLkzB47RtnLbgWOvVA35fMr'
        'cG1jFjuFdAzJRAB+58wiCd2d9AEIrY9zDvTIkHsYHAmsLMsaV5YlCIng0RZMaz51/OsI'
        'a3jLldOhz/D6blK1bG4HkaFzNtkGc6reO3DDZMY2o8MvUt7O8qxQn3zFu/3d818b8LNy'
        'sTJ85+2+jGHqqnnq7PMDjvTd2OvDufph9S7tEnt9vb4x4uprIkzEsLyDgQascMXmuQDG'
        '1ndv4rHWYzc3d4HJ0N1bTVPW9FnZiQtwpO0UHoDbQSFl74Gdcry1daUVDg=='),
    'wood0': (
        'T2dnUwACAAAAAAAAAAA5LYLMAAAAANqP6qsBHgF2b3JiaXMAAAAAAUSsAAAAAAAAYOoA'
        'AAAAAAC4AU9nZ1MAAAAAAAAAAAAAOS2CzAEAAADF5N8PDUD//////////////8kDdm9y'
        'YmlzDQAAAExhdmY2MC4xNi4xMDABAAAAHwAAAGVuY29kZXI9TGF2YzYwLjMxLjEwMiBs'
        'aWJ2b3JiaXMBBXZvcmJpcx9CQ1YBAAABABhjVClGmVLSSokZc5QxRplikkqJpYQWQkid'
        'cxRTqTnXnGusubUghBAaU1ApBZlSjlJpGWOQKQWZUhBLSSV0EjonnWMQW0nB1phri0G2'
        'HIQNmlJMKcSUUopCCBlTjCnFlFJKQgcldA465hxTjkooQbicc6u1lpZji6l0kkrnJGRM'
        'QkgphZJKB6VTTkJINZbWUikdc1JSakHoIIQQQrYghA2C0JBVAAABAMBAEBqyCgBQAAAQ'
        'iqEYigKEhqwCADIAAASgKI7iKI4jOZJjSRYQGrIKAAACABAAAMBwFEmRFMmxJEvSLEvT'
        'RFFVfdU2VVX2dV3XdV3XdSA0ZBUAAAEAQEinmaUaIMIMZBgIDVkFACAAAABGKMIQA0JD'
        'VgEAAAEAAGIoOYgmtOZ8c46DZjloKsXmdHAi1eZJbirm5pxzzjknm3PGOOecc4pyZjFo'
        'JrTmnHMSg2YpaCa05pxznsTmQWuqtOacc8Y5p4NxRhjnnHOatOZBajbW5pxzFrSmOWou'
        'xeaccyLl5kltLtXmnHPOOeecc84555xzqhenc3BOOOecc6L25lpuQhfnnHM+Gad7c0I4'
        '55xzzjnnnHPOOeecc4LQkFUAABAAAEEYNoZxpyBIn6OBGEWIacikB92jwyRoDHIKqUej'
        'o5FS6iCUVMZJKZ0gNGQVAAAIAAAhhBRSSCGFFFJIIYUUUoghhhhiyCmnnIIKKqmkoooy'
        'yiyzzDLLLLPMMuuws8467DDEEEMMrbQSS0211VhjrbnnnGsO0lpprbXWSimllFJKKQgN'
        'WQUAgAAAEAgZZJBBRiGFFFKIIaaccsopqKACQkNWAQCAAAACAAAAPMlzREd0REd0REd0'
        'REd0RMdzPEeUREmUREm0TMvUTE8VVdWVXVvWZd32bWEXdt33dd/3dePXhWFZlmVZlmVZ'
        'lmVZlmVZlmVZgtCQVQAACAAAgBBCCCGFFFJIIaUYY8wx56CTUEIgNGQVAAAIACAAAADA'
        'URzFcSRHciTJkixJkzRLszzN0zxN9ERRFE3TVEVXdEXdtEXZlE3XdE3ZdFVZtV1Ztm3Z'
        '1m1flm3f933f933f933f933f93UdCA1ZBQBIAADoSI6kSIqkSI7jOJIkAaEhqwAAGQAA'
        'AQAoiqM4juNIkiRJlqRJnuVZomZqpmd6qqgCoSGrAABAAAABAAAAAAAomuIppuIpouI5'
        'oiNKomVaoqZqriibsuu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6LhAa'
        'sgoAkAAA0JEcyZEcSZEUSZEcyQFCQ1YBADIAAAIAcAzHkBTJsSxL0zzN0zxN9ERP9ExP'
        'FV3RBUJDVgEAgAAAAgAAAAAAMCTDUixHczRJlFRLtVRNtVRLFVVPVVVVVVVVVVVVVVVV'
        'VVVVVVVVVVVVVVVVVVVVVVVVVVVVNU3TNE0gNGQlAAAEAMBijcHlICElJeXeEMIQk54x'
        'JiG1XiEEkZLeMQYVg54yogxy3kLjEIMeCA1ZEQBEAQAAxiDHEHPIOUepkxI556h0lBrn'
        'HKWOUmcpxZhizSiV2FKsjXOOUketo5RiLC12lFKNqcYCAAACHAAAAiyEQkNWBABRAACE'
        'MUgppBRijDmnnEOMKeeYc4Yx5hxzjjnnoHRSKuecdE5KxBhzjjmnnHNSOieVc05KJ6EA'
        'AIAABwCAAAuh0JAVAUCcAIBBkjxP8jRRlDRPFEVTdF1RNF3X8jzV9ExTVT3RVFVTVW3Z'
        'VFVZljzPND3TVFXPNFXVVFVZNlVVlkVV1W3TdXXbdFXdlm3b911bFnZRVW3dVF3bN1XX'
        '9l3Z9n1Z1nVj8jxV9UzTdT3TdGXVdW1bdV1d90xTlk3XlWXTdW3blWVdd2XZ9zXTdF3T'
        'VWXZdF3ZdmVXt11Z9n3TdYXflWVfV2VZGHZd94Vb15XldF3dV2VXN1ZZ9n1b14Xh1nVh'
        'mTxPVT3TdF3PNF1XdV1fV13X1jXTlGXTdW3ZVF1ZdmXZ911X1nXPNGXZdF3bNl1Xll1Z'
        '9n1XlnXddF1fV2VZ+FVX9nVZ15Xh1m3hN13X91VZ9oVXlnXh1nVhuXVdGD5V9X1TdoXh'
        'dGXf14XfWW5dOJbRdX1hlW3hWGVZOX7hWJbd95VldF1fWG3ZGFZZFoZf+J3l9n3jeHVd'
        'GW7d58y67wzH76T7ytPVbWOZfd1ZZl93juEYOr/w46mqr5uuKwynLAu/7evGs/u+soyu'
        '6/uqLAu/KtvCseu+8/y+sCyj7PrCasvCsNq2Mdy+biy/cBzLa+vKMeu+UbZ1fF94CsPz'
        'dHVdeWZdx/Z1dONHOH7KAACAAQcAgAATykChISsCgDgBAI8kiaJkWaIoWZYoiqbouqJo'
        'uq6kaaapaZ5pWppnmqZpqrIpmq4saZppWp5mmpqnmaZomq5rmqasiqYpy6ZqyrJpmrLs'
        'urJtu65s26JpyrJpmrJsmqYsu7Kr267s6rqkWaapeZ5pap5nmqZqyrJpmq6reZ5qep5o'
        'qp4oqqpqqqqtqqosW55nmproqaYniqpqqqatmqoqy6aq2rJpqrZsqqptu6rs+rJt67pp'
        'qrJtqqYtm6pq267s6rIs27ovaZppap5nmprnmaZpmrJsmqorW56nmp4oqqrmiaZqqqos'
        'm6aqypbnmaoniqrqiZ5rmqoqy6Zq2qppmrZsqqotm6Yqy65t+77ryrJuqqpsm6pq66Zq'
        'yrJsy77vyqruiqYpy6aq2rJpqrIt27Lvy7Ks+6JpyrJpqrJtqqouy7JtG7Ns+7pomrJt'
        'qqYtm6oq27It+7os27rvyq5vq6qs67It+7ru+q5w67owvLJs+6qs+ror27pv6zLb9n1E'
        '05RlUzVt21RVWXZl2fZl2/Z90TRtW1VVWzZN1bZlWfZ9WbZtYTRN2TZVVdZN1bRtWZZt'
        'YbZl4XZl2bdlW/Z115V1X9d949dl3ea6su3Lsq37qqv6tu77wnDrrvAKAAAYcAAACDCh'
        'DBQashIAiAIAAIxhjDEIjVLOOQehUco55yBkzkEIIZXMOQghlJI5B6GUlDLnIJSSUgih'
        'lJRaCyGUlFJrBQAAFDgAAATYoCmxOEChISsBgFQAAIPjWJbnmaJq2rJjSZ4niqqpqrbt'
        'SJbniaJpqqptW54niqapqq7r65rniaJpqqrr6rpomqapqq7ruroumqKpqqrrurKum6aq'
        'qq4ru7Ls66aqqqrryq4s+8Kquq4ry7Jt68Kwqq7ryrJs27Zv3Lqu677v+8KRreu6LvzC'
        'MQxHAQDgCQ4AQAU2rI5wUjQWWGjISgAgAwCAMAYhgxBCBiGEkFJKIaWUEgAAMOAAABBg'
        'QhkoNGQlABADAAAQASGDEEIIIYQQQgghhBBCCCGEEELnnHPOOeecc84JANiPcACQejAx'
        'MYWFhqwEAFIBAABjlFKKMecgRIw5xhh0EkqKGHOOMQelpFQ5ByGEVFrLrXIOQggptVRb'
        '5pyU1mKMOcbMOSkpxVZzzqGU1GKsueaaOymt1ZprzbmW1mrNNedccy6txZprzjXn3HLM'
        'Neecc845xpxzzjnnnHMBADgNDgCgBzasjnBSNBZYaMhKACAVAIBARinGnHMOOoQUY845'
        'ByGESCHGnHMOQggVY845Bx2EECrGHHMOQgghZM45ByGEEELInIMOOgghhNBBByGEEEIo'
        'pXMQQgghhBJKCCGEEEIIIYQOQgghhBBCCCGEEEIIoZQSQgghhFBCKCUUAABY4AAAEGDD'
        '6ggnRWOBhYasBACAAAAghyWolDNhkGPQY0OQctRMgxBTTnSmmJPaTMUUZA5EJ51EhlpQ'
        'tpfMAgAAIAgACDABBAYICr4QAmIMAEAQIjNEQmEVLDAogwaHeQDwABEhEQAkJijSLi6g'
        'ywAXdHHXgRCCEIQgFgdQQAIOTrjhiTc84QYn6BSVOggAAAAAAAMAeAAAOCiAiIjmKiwu'
        'MDI0Njg6PAIAAAAAwAUAPgAAjg8gIqK5CosLjAyNDY4OjwAAAAAAAAAAACAgIAAAAAAA'
        'EAAAACAgT2dnUwAErBQAAAAAAAA5LYLMAgAAAHJV/8UIISivtKqusaWEXfte/eEhmGHc'
        '27lzt5lfmvp/qv/TRfAWxLT1N3kbJXN0YSTQOkCR9oCzrfXFrt2JqZjF2Bc97JR5M5f9'
        'PF/NyCQJFj5QKtcHeismtAd8AsC99nz7YRo59MWJh4dYtbIUCw2HIdHdzvyf5j/MEW2Q'
        '/P12+jl2d78PWayqszBe6H5ZmZ3XYbMzBwafmG8TZOJ00plGH4sTNFVNp6at1m9SNzjE'
        '5duWlKdmvLXN23W6WFeEcV/qOJ6HPUQV3x4hjDmSmhnY3XA3FjW6s/3ULrVqTEGjKk3U'
        'cG6DuDsTyPZlN8TPts2aNkQ5UoBXxSdrvb1Rr6nW7IHLHt5qJagDtIEW4MqFt+g0Mk+w'
        'r6xXapIwJGL0ZW2l0Fbz8/9ee1z/de0vhQ03fWfsS86P+abPZmknk2Pb1/PYzb2/1p3n'
        '6nzCw1+uT1KwOFaEaajzILJ7Pu1k2SXHW3bjaM+bt9HTpm67aQ3tM+AywtbZNem4E9Or'
        'yaXr1XmSHL+PjgpFxCrLi/cu2+QoxqQkBzu4wusAWUKorz2byIAdiqZILcqYcfKQz2WU'
        'lHxTpiISvC2lNl66RNIAAQiY4FkPDZlZj1xjJCyNVcW8XA4NM9T3PTB9Hncc/oexlxmb'
        'z9jD9XsSitNHYd7cs0mrh1QUDXhx1XfOiylvMlKz6TdsJ7wothb6vhtbn1ph5do8Nzic'
        'bJ3VtByHJXByw5LFMlRz+DmatqCMDTWzokMuR0NiTnDNWGB2Dccyo+FinSsPYXcoTNKa'
        'qBpvCcHgJIa9qDUyZsycDArUOUSX9mZ0MNoBngnF1ICgA8C98DTIPivSqiXLQlNTIRHd'
        'tLhrbfc/2rxeZX55cJqHy3dezUrFy3n57ulW/WbQUz1sy5Jy2pdOsM77UaLZq8Q+4S09'
        '0OH4s4GWns/y1tXp5t/wdjRUsp/Lc85lusgaiKO3HppZTMr6lzZ5uzTRNskYe5ZdM1oi'
        'UlyjlvQf6QW3g9J6m/PznyMkUivOu9BGj7d7WGu8fIknzic8hh4wr5Gme4kGyDxbnigl'
        'RAF8BwUT/7MmdazVY2Ok05mxLWHVqpUiSaUMieo5tlv93WT79pJzrHY2E+Z6ohHQaz1W'
        'jC+RYqebm04HdPCBVn7DwGTKjWV6znT7rWHKNORzo8vpvwLjkgRfYzNc6A85krSTFycy'
        '7YppwFAeVkvmcvmsmLU/eN5YOVvSr6H44pxkbG/l5UDKJ4R6fqT3oulD9KfkyNmuvAgb'
        'PCkhHt46uYG0fMRWSAw1eNOE+qUB/lZ1ZRrG09pWA2PwcM6BcwAjF8DKSpElGBiERPje'
        '57eFSM2wsp8lu4RjPHIqMZYBM1UvAzO7vKOHtu3eOIUtvOu6zj/LoiN+nQWzNcLIuFvR'
        'I/RR2uVkrCKoPysX3qndrST22B19weYregCgOTmxcSzYb0vxW80+XjEePMsQuK2xtvOA'
        'C8+m2HvWlGdMoe2axe0ZqM4zHSxV0mCNk3lqtsdTwxYA'),
    'wood1': (
        'T2dnUwACAAAAAAAAAAAu7BMdAAAAADBJkHUBHgF2b3JiaXMAAAAAAUSsAAAAAAAAYOoA'
        'AAAAAAC4AU9nZ1MAAAAAAAAAAAAALuwTHQEAAACX39EbDUD//////////////8kDdm9y'
        'YmlzDQAAAExhdmY2MC4xNi4xMDABAAAAHwAAAGVuY29kZXI9TGF2YzYwLjMxLjEwMiBs'
        'aWJ2b3JiaXMBBXZvcmJpcx9CQ1YBAAABABhjVClGmVLSSokZc5QxRplikkqJpYQWQkid'
        'cxRTqTnXnGusubUghBAaU1ApBZlSjlJpGWOQKQWZUhBLSSV0EjonnWMQW0nB1phri0G2'
        'HIQNmlJMKcSUUopCCBlTjCnFlFJKQgcldA465hxTjkooQbicc6u1lpZji6l0kkrnJGRM'
        'QkgphZJKB6VTTkJINZbWUikdc1JSakHoIIQQQrYghA2C0JBVAAABAMBAEBqyCgBQAAAQ'
        'iqEYigKEhqwCADIAAASgKI7iKI4jOZJjSRYQGrIKAAACABAAAMBwFEmRFMmxJEvSLEvT'
        'RFFVfdU2VVX2dV3XdV3XdSA0ZBUAAAEAQEinmaUaIMIMZBgIDVkFACAAAABGKMIQA0JD'
        'VgEAAAEAAGIoOYgmtOZ8c46DZjloKsXmdHAi1eZJbirm5pxzzjknm3PGOOecc4pyZjFo'
        'JrTmnHMSg2YpaCa05pxznsTmQWuqtOacc8Y5p4NxRhjnnHOatOZBajbW5pxzFrSmOWou'
        'xeaccyLl5kltLtXmnHPOOeecc84555xzqhenc3BOOOecc6L25lpuQhfnnHM+Gad7c0I4'
        '55xzzjnnnHPOOeecc4LQkFUAABAAAEEYNoZxpyBIn6OBGEWIacikB92jwyRoDHIKqUej'
        'o5FS6iCUVMZJKZ0gNGQVAAAIAAAhhBRSSCGFFFJIIYUUUoghhhhiyCmnnIIKKqmkoooy'
        'yiyzzDLLLLPMMuuws8467DDEEEMMrbQSS0211VhjrbnnnGsO0lpprbXWSimllFJKKQgN'
        'WQUAgAAAEAgZZJBBRiGFFFKIIaaccsopqKACQkNWAQCAAAACAAAAPMlzREd0REd0REd0'
        'REd0RMdzPEeUREmUREm0TMvUTE8VVdWVXVvWZd32bWEXdt33dd/3dePXhWFZlmVZlmVZ'
        'lmVZlmVZlmVZgtCQVQAACAAAgBBCCCGFFFJIIaUYY8wx56CTUEIgNGQVAAAIACAAAADA'
        'URzFcSRHciTJkixJkzRLszzN0zxN9ERRFE3TVEVXdEXdtEXZlE3XdE3ZdFVZtV1Ztm3Z'
        '1m1flm3f933f933f933f933f93UdCA1ZBQBIAADoSI6kSIqkSI7jOJIkAaEhqwAAGQAA'
        'AQAoiqM4juNIkiRJlqRJnuVZomZqpmd6qqgCoSGrAABAAAABAAAAAAAomuIppuIpouI5'
        'oiNKomVaoqZqriibsuu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6LhAa'
        'sgoAkAAA0JEcyZEcSZEUSZEcyQFCQ1YBADIAAAIAcAzHkBTJsSxL0zzN0zxN9ERP9ExP'
        'FV3RBUJDVgEAgAAAAgAAAAAAMCTDUixHczRJlFRLtVRNtVRLFVVPVVVVVVVVVVVVVVVV'
        'VVVVVVVVVVVVVVVVVVVVVVVVVVVVNU3TNE0gNGQlAAAEAMBijcHlICElJeXeEMIQk54x'
        'JiG1XiEEkZLeMQYVg54yogxy3kLjEIMeCA1ZEQBEAQAAxiDHEHPIOUepkxI556h0lBrn'
        'HKWOUmcpxZhizSiV2FKsjXOOUketo5RiLC12lFKNqcYCAAACHAAAAiyEQkNWBABRAACE'
        'MUgppBRijDmnnEOMKeeYc4Yx5hxzjjnnoHRSKuecdE5KxBhzjjmnnHNSOieVc05KJ6EA'
        'AIAABwCAAAuh0JAVAUCcAIBBkjxP8jRRlDRPFEVTdF1RNF3X8jzV9ExTVT3RVFVTVW3Z'
        'VFVZljzPND3TVFXPNFXVVFVZNlVVlkVV1W3TdXXbdFXdlm3b911bFnZRVW3dVF3bN1XX'
        '9l3Z9n1Z1nVj8jxV9UzTdT3TdGXVdW1bdV1d90xTlk3XlWXTdW3blWVdd2XZ9zXTdF3T'
        'VWXZdF3ZdmVXt11Z9n3TdYXflWVfV2VZGHZd94Vb15XldF3dV2VXN1ZZ9n1b14Xh1nVh'
        'mTxPVT3TdF3PNF1XdV1fV13X1jXTlGXTdW3ZVF1ZdmXZ911X1nXPNGXZdF3bNl1Xll1Z'
        '9n1XlnXddF1fV2VZ+FVX9nVZ15Xh1m3hN13X91VZ9oVXlnXh1nVhuXVdGD5V9X1TdoXh'
        'dGXf14XfWW5dOJbRdX1hlW3hWGVZOX7hWJbd95VldF1fWG3ZGFZZFoZf+J3l9n3jeHVd'
        'GW7d58y67wzH76T7ytPVbWOZfd1ZZl93juEYOr/w46mqr5uuKwynLAu/7evGs/u+soyu'
        '6/uqLAu/KtvCseu+8/y+sCyj7PrCasvCsNq2Mdy+biy/cBzLa+vKMeu+UbZ1fF94CsPz'
        'dHVdeWZdx/Z1dONHOH7KAACAAQcAgAATykChISsCgDgBAI8kiaJkWaIoWZYoiqbouqJo'
        'uq6kaaapaZ5pWppnmqZpqrIpmq4saZppWp5mmpqnmaZomq5rmqasiqYpy6ZqyrJpmrLs'
        'urJtu65s26JpyrJpmrJsmqYsu7Kr267s6rqkWaapeZ5pap5nmqZqyrJpmq6reZ5qep5o'
        'qp4oqqpqqqqtqqosW55nmproqaYniqpqqqatmqoqy6aq2rJpqrZsqqptu6rs+rJt67pp'
        'qrJtqqYtm6pq267s6rIs27ovaZppap5nmprnmaZpmrJsmqorW56nmp4oqqrmiaZqqqos'
        'm6aqypbnmaoniqrqiZ5rmqoqy6Zq2qppmrZsqqotm6Yqy65t+77ryrJuqqpsm6pq66Zq'
        'yrJsy77vyqruiqYpy6aq2rJpqrIt27Lvy7Ks+6JpyrJpqrJtqqouy7JtG7Ns+7pomrJt'
        'qqYtm6oq27It+7os27rvyq5vq6qs67It+7ru+q5w67owvLJs+6qs+ror27pv6zLb9n1E'
        '05RlUzVt21RVWXZl2fZl2/Z90TRtW1VVWzZN1bZlWfZ9WbZtYTRN2TZVVdZN1bRtWZZt'
        'YbZl4XZl2bdlW/Z115V1X9d949dl3ea6su3Lsq37qqv6tu77wnDrrvAKAAAYcAAACDCh'
        'DBQashIAiAIAAIxhjDEIjVLOOQehUco55yBkzkEIIZXMOQghlJI5B6GUlDLnIJSSUgih'
        'lJRaCyGUlFJrBQAAFDgAAATYoCmxOEChISsBgFQAAIPjWJbnmaJq2rJjSZ4niqqpqrbt'
        'SJbniaJpqqptW54niqapqq7r65rniaJpqqrr6rpomqapqq7ruroumqKpqqrrurKum6aq'
        'qq4ru7Ls66aqqqrryq4s+8Kquq4ry7Jt68Kwqq7ryrJs27Zv3Lqu677v+8KRreu6LvzC'
        'MQxHAQDgCQ4AQAU2rI5wUjQWWGjISgAgAwCAMAYhgxBCBiGEkFJKIaWUEgAAMOAAABBg'
        'QhkoNGQlABADAAAQASGDEEIIIYQQQgghhBBCCCGEEELnnHPOOeecc84JANiPcACQejAx'
        'MYWFhqwEAFIBAABjlFKKMecgRIw5xhh0EkqKGHOOMQelpFQ5ByGEVFrLrXIOQggptVRb'
        '5pyU1mKMOcbMOSkpxVZzzqGU1GKsueaaOymt1ZprzbmW1mrNNedccy6txZprzjXn3HLM'
        'Neecc845xpxzzjnnnHMBADgNDgCgBzasjnBSNBZYaMhKACAVAIBARinGnHMOOoQUY845'
        'ByGESCHGnHMOQggVY845Bx2EECrGHHMOQgghZM45ByGEEELInIMOOgghhNBBByGEEEIo'
        'pXMQQgghhBJKCCGEEEIIIYQOQgghhBBCCCGEEEIIoZQSQgghhFBCKCUUAABY4AAAEGDD'
        '6ggnRWOBhYasBACAAAAghyWolDNhkGPQY0OQctRMgxBTTnSmmJPaTMUUZA5EJ51EhlpQ'
        'tpfMAgAAIAgACDABBAYICr4QAmIMAEAQIjNEQmEVLDAogwaHeQDwABEhEQAkJijSLi6g'
        'ywAXdHHXgRCCEIQgFgdQQAIOTrjhiTc84QYn6BSVOggAAAAAAAMAeAAAOCiAiIjmKiwu'
        'MDI0Njg6PAIAAAAAwAUAPgAAjg8gIqK5CosLjAyNDY4OjwAAAAAAAAAAACAgIAAAAAAA'
        'EAAAACAgT2dnUwAErBQAAAAAAAAu7BMdAgAAAAb+GhEIJCSxqa2yqah8X+3R86WRIKat'
        'fbqlLTmurF9cmO5cCd6s/o9Vvit5IYltAgR0YSFiX6XIQKZoy+66bam86ZFd28Fk3XEr'
        'm6dtEx+KpTf/vacayyW0hA0NADgZAGBlpciSJIFi/THIPicIsQuabLky7M8Vgs2D877+'
        'wcfzxe6p8LLcr0bMX+Yq6wfwziIgPePfjTi9qrUgjE13EGMFrZSX2Hsj5Dqr+bxQrmlB'
        'YGjbDGzMmvapa0g8KV9Jl8H3YJwGO+PNjQokbFfXk8T7xGa1X3qBXdfEHEPOHO+51GOP'
        'UilrHm1Om1Agl48s6ZC+dImtvUaBe7dobRXDbWmom7OuKgv+WsVSQ6LRAPDwzYY2kjkw'
        'RGrASpHULEkgEdRtW3zjlKd92zs/kdfq+P9mjAQt/vZit6rurd5AC4iq8c4Xbx9naCwm'
        'S9gckLOrxgoHj2vyjdVh5Q9xfeNp0viLfse8lcLsM+8XV2pfS6NS143kzjMPj9DX27HJ'
        'bXpS16mFgFBOHq7OtD6XW68edcmqgSR9H4WzN51vE0HT5s1+yUSLQqBUGNVen7zKExwA'
        'HqoEUIMECgCe9cqmNYYTJARYtawUK0kNQ8nbs7a597xPYnvuUjFBl23/G7vf6rhWHW8M'
        'U2x2kuIpI+HPPsPDCs5sxg4zmUhysP5IKq/ou6QDDv0+N9nWAqfYvGp/ebBdZaY7PNF0'
        'WMtB2xYc5qIQJsCAmSJrk8fsicCi6CMIbru6WxgrPMuynuJc31X8kp8M+RzT9O+T1LEf'
        'AmM8I0T2SS5PcGmnWC5Su+fNgw7++OSBB9VGA2b20/mc6VYjmw0HCexZmRdJEijybmf+'
        'hT/uYQ37Ru0jmnUGbaHNVK9JxEjfGjurioHRuYrbVo3t2aZJp6ytj9lPWXF+vVvMFeC6'
        'eB/QTV416NKsjEZOeKau+Pr62rMpnaeDnS7LxLRi9olbyrfftCfFeT57eHQurkTKgVlZ'
        'nWcOzMYul7tEQigLo2IpDoxuKB7d1epwOmV73eTCMdHWmtqz+6ZMwRnUHFMH/idViAjE'
        'CzRwnzjGQqToMclqCFhZVlZqMAm0skb2at9m7ar5fMFzCn9W83d93M84h8O4TBYk6NBn'
        'TGi7HR4zdka10dD56hdmfU3XXP0HvctCFfd00yWnRLYM8YUn9xBjik2/LJBsGC/ieuNd'
        'Mdc95s62o1sx59Y8drKaeMn6jgtvUPMksRTLIW1fQ+bh1ZPBkhwBzOPBE8EtpVC+iYdb'
        'CFHFi6LYpQx+FD5HNXU+8QS7AZ5+PNgTxp7oXG0BWFaKpUhiIFG1+71nNv6Hz7+y6zC/'
        'PUbzUyXWJx2+LZ9k60uGXaaMLgTXcL0xdtRXet12Vw24Odhsd4FQpqxfpICr+lrpOjPY'
        'yQw8qauvPn9XppSvNdtj4YzdrT0AkOHSdXjPe4R1eLx1OGPFD84sDyy7tzW4GNuN2Qi8'
        '4tk80vab88XAA8vak7KGo20P1nnya9vQAA=='),
    'gravel0': (
        'T2dnUwACAAAAAAAAAABy6ZT4AAAAAPT6JxYBHgF2b3JiaXMAAAAAAUSsAAAAAAAAYOoA'
        'AAAAAAC4AU9nZ1MAAAAAAAAAAAAAcumU+AEAAAAXzo6tDUD//////////////8kDdm9y'
        'YmlzDQAAAExhdmY2MC4xNi4xMDABAAAAHwAAAGVuY29kZXI9TGF2YzYwLjMxLjEwMiBs'
        'aWJ2b3JiaXMBBXZvcmJpcx9CQ1YBAAABABhjVClGmVLSSokZc5QxRplikkqJpYQWQkid'
        'cxRTqTnXnGusubUghBAaU1ApBZlSjlJpGWOQKQWZUhBLSSV0EjonnWMQW0nB1phri0G2'
        'HIQNmlJMKcSUUopCCBlTjCnFlFJKQgcldA465hxTjkooQbicc6u1lpZji6l0kkrnJGRM'
        'QkgphZJKB6VTTkJINZbWUikdc1JSakHoIIQQQrYghA2C0JBVAAABAMBAEBqyCgBQAAAQ'
        'iqEYigKEhqwCADIAAASgKI7iKI4jOZJjSRYQGrIKAAACABAAAMBwFEmRFMmxJEvSLEvT'
        'RFFVfdU2VVX2dV3XdV3XdSA0ZBUAAAEAQEinmaUaIMIMZBgIDVkFACAAAABGKMIQA0JD'
        'VgEAAAEAAGIoOYgmtOZ8c46DZjloKsXmdHAi1eZJbirm5pxzzjknm3PGOOecc4pyZjFo'
        'JrTmnHMSg2YpaCa05pxznsTmQWuqtOacc8Y5p4NxRhjnnHOatOZBajbW5pxzFrSmOWou'
        'xeaccyLl5kltLtXmnHPOOeecc84555xzqhenc3BOOOecc6L25lpuQhfnnHM+Gad7c0I4'
        '55xzzjnnnHPOOeecc4LQkFUAABAAAEEYNoZxpyBIn6OBGEWIacikB92jwyRoDHIKqUej'
        'o5FS6iCUVMZJKZ0gNGQVAAAIAAAhhBRSSCGFFFJIIYUUUoghhhhiyCmnnIIKKqmkoooy'
        'yiyzzDLLLLPMMuuws8467DDEEEMMrbQSS0211VhjrbnnnGsO0lpprbXWSimllFJKKQgN'
        'WQUAgAAAEAgZZJBBRiGFFFKIIaaccsopqKACQkNWAQCAAAACAAAAPMlzREd0REd0REd0'
        'REd0RMdzPEeUREmUREm0TMvUTE8VVdWVXVvWZd32bWEXdt33dd/3dePXhWFZlmVZlmVZ'
        'lmVZlmVZlmVZgtCQVQAACAAAgBBCCCGFFFJIIaUYY8wx56CTUEIgNGQVAAAIACAAAADA'
        'URzFcSRHciTJkixJkzRLszzN0zxN9ERRFE3TVEVXdEXdtEXZlE3XdE3ZdFVZtV1Ztm3Z'
        '1m1flm3f933f933f933f933f93UdCA1ZBQBIAADoSI6kSIqkSI7jOJIkAaEhqwAAGQAA'
        'AQAoiqM4juNIkiRJlqRJnuVZomZqpmd6qqgCoSGrAABAAAABAAAAAAAomuIppuIpouI5'
        'oiNKomVaoqZqriibsuu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6LhAa'
        'sgoAkAAA0JEcyZEcSZEUSZEcyQFCQ1YBADIAAAIAcAzHkBTJsSxL0zzN0zxN9ERP9ExP'
        'FV3RBUJDVgEAgAAAAgAAAAAAMCTDUixHczRJlFRLtVRNtVRLFVVPVVVVVVVVVVVVVVVV'
        'VVVVVVVVVVVVVVVVVVVVVVVVVVVVNU3TNE0gNGQlAAAEAMBijcHlICElJeXeEMIQk54x'
        'JiG1XiEEkZLeMQYVg54yogxy3kLjEIMeCA1ZEQBEAQAAxiDHEHPIOUepkxI556h0lBrn'
        'HKWOUmcpxZhizSiV2FKsjXOOUketo5RiLC12lFKNqcYCAAACHAAAAiyEQkNWBABRAACE'
        'MUgppBRijDmnnEOMKeeYc4Yx5hxzjjnnoHRSKuecdE5KxBhzjjmnnHNSOieVc05KJ6EA'
        'AIAABwCAAAuh0JAVAUCcAIBBkjxP8jRRlDRPFEVTdF1RNF3X8jzV9ExTVT3RVFVTVW3Z'
        'VFVZljzPND3TVFXPNFXVVFVZNlVVlkVV1W3TdXXbdFXdlm3b911bFnZRVW3dVF3bN1XX'
        '9l3Z9n1Z1nVj8jxV9UzTdT3TdGXVdW1bdV1d90xTlk3XlWXTdW3blWVdd2XZ9zXTdF3T'
        'VWXZdF3ZdmVXt11Z9n3TdYXflWVfV2VZGHZd94Vb15XldF3dV2VXN1ZZ9n1b14Xh1nVh'
        'mTxPVT3TdF3PNF1XdV1fV13X1jXTlGXTdW3ZVF1ZdmXZ911X1nXPNGXZdF3bNl1Xll1Z'
        '9n1XlnXddF1fV2VZ+FVX9nVZ15Xh1m3hN13X91VZ9oVXlnXh1nVhuXVdGD5V9X1TdoXh'
        'dGXf14XfWW5dOJbRdX1hlW3hWGVZOX7hWJbd95VldF1fWG3ZGFZZFoZf+J3l9n3jeHVd'
        'GW7d58y67wzH76T7ytPVbWOZfd1ZZl93juEYOr/w46mqr5uuKwynLAu/7evGs/u+soyu'
        '6/uqLAu/KtvCseu+8/y+sCyj7PrCasvCsNq2Mdy+biy/cBzLa+vKMeu+UbZ1fF94CsPz'
        'dHVdeWZdx/Z1dONHOH7KAACAAQcAgAATykChISsCgDgBAI8kiaJkWaIoWZYoiqbouqJo'
        'uq6kaaapaZ5pWppnmqZpqrIpmq4saZppWp5mmpqnmaZomq5rmqasiqYpy6ZqyrJpmrLs'
        'urJtu65s26JpyrJpmrJsmqYsu7Kr267s6rqkWaapeZ5pap5nmqZqyrJpmq6reZ5qep5o'
        'qp4oqqpqqqqtqqosW55nmproqaYniqpqqqatmqoqy6aq2rJpqrZsqqptu6rs+rJt67pp'
        'qrJtqqYtm6pq267s6rIs27ovaZppap5nmprnmaZpmrJsmqorW56nmp4oqqrmiaZqqqos'
        'm6aqypbnmaoniqrqiZ5rmqoqy6Zq2qppmrZsqqotm6Yqy65t+77ryrJuqqpsm6pq66Zq'
        'yrJsy77vyqruiqYpy6aq2rJpqrIt27Lvy7Ks+6JpyrJpqrJtqqouy7JtG7Ns+7pomrJt'
        'qqYtm6oq27It+7os27rvyq5vq6qs67It+7ru+q5w67owvLJs+6qs+ror27pv6zLb9n1E'
        '05RlUzVt21RVWXZl2fZl2/Z90TRtW1VVWzZN1bZlWfZ9WbZtYTRN2TZVVdZN1bRtWZZt'
        'YbZl4XZl2bdlW/Z115V1X9d949dl3ea6su3Lsq37qqv6tu77wnDrrvAKAAAYcAAACDCh'
        'DBQashIAiAIAAIxhjDEIjVLOOQehUco55yBkzkEIIZXMOQghlJI5B6GUlDLnIJSSUgih'
        'lJRaCyGUlFJrBQAAFDgAAATYoCmxOEChISsBgFQAAIPjWJbnmaJq2rJjSZ4niqqpqrbt'
        'SJbniaJpqqptW54niqapqq7r65rniaJpqqrr6rpomqapqq7ruroumqKpqqrrurKum6aq'
        'qq4ru7Ls66aqqqrryq4s+8Kquq4ry7Jt68Kwqq7ryrJs27Zv3Lqu677v+8KRreu6LvzC'
        'MQxHAQDgCQ4AQAU2rI5wUjQWWGjISgAgAwCAMAYhgxBCBiGEkFJKIaWUEgAAMOAAABBg'
        'QhkoNGQlABADAAAQASGDEEIIIYQQQgghhBBCCCGEEELnnHPOOeecc84JANiPcACQejAx'
        'MYWFhqwEAFIBAABjlFKKMecgRIw5xhh0EkqKGHOOMQelpFQ5ByGEVFrLrXIOQggptVRb'
        '5pyU1mKMOcbMOSkpxVZzzqGU1GKsueaaOymt1ZprzbmW1mrNNedccy6txZprzjXn3HLM'
        'Neecc845xpxzzjnnnHMBADgNDgCgBzasjnBSNBZYaMhKACAVAIBARinGnHMOOoQUY845'
        'ByGESCHGnHMOQggVY845Bx2EECrGHHMOQgghZM45ByGEEELInIMOOgghhNBBByGEEEIo'
        'pXMQQgghhBJKCCGEEEIIIYQOQgghhBBCCCGEEEIIoZQSQgghhFBCKCUUAABY4AAAEGDD'
        '6ggnRWOBhYasBACAAAAghyWolDNhkGPQY0OQctRMgxBTTnSmmJPaTMUUZA5EJ51EhlpQ'
        'tpfMAgAAIAgACDABBAYICr4QAmIMAEAQIjNEQmEVLDAogwaHeQDwABEhEQAkJijSLi6g'
        'ywAXdHHXgRCCEIQgFgdQQAIOTrjhiTc84QYn6BSVOggAAAAAAAMAeAAAOCiAiIjmKiwu'
        'MDI0Njg6PAIAAAAAwAUAPgAAjg8gIqK5CosLjAyNDY4OjwAAAAAAAAAAACAgIAAAAAAA'
        'EAAAACAgT2dnUwAEkBsAAAAAAABy6ZT4AgAAAD7hB8cPKCi1taiwp7gcHhwfJCQpLFtM'
        'i/vDZk1dK1KPPW3/fxggvvXZjjmPz5170elFgt6s5IXwv4S8AFRlegLO63KpkYt3E9ts'
        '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'),
    'gravel1': (
        'T2dnUwACAAAAAAAAAAC+5ijnAAAAAOt4vtIBHgF2b3JiaXMAAAAAAUSsAAAAAAAAYOoA'
        'AAAAAAC4AU9nZ1MAAAAAAAAAAAAAvuYo5wEAAABsj2BqDUD//////////////8kDdm9y'
        'YmlzDQAAAExhdmY2MC4xNi4xMDABAAAAHwAAAGVuY29kZXI9TGF2YzYwLjMxLjEwMiBs'
        'aWJ2b3JiaXMBBXZvcmJpcx9CQ1YBAAABABhjVClGmVLSSokZc5QxRplikkqJpYQWQkid'
        'cxRTqTnXnGusubUghBAaU1ApBZlSjlJpGWOQKQWZUhBLSSV0EjonnWMQW0nB1phri0G2'
        'HIQNmlJMKcSUUopCCBlTjCnFlFJKQgcldA465hxTjkooQbicc6u1lpZji6l0kkrnJGRM'
        'QkgphZJKB6VTTkJINZbWUikdc1JSakHoIIQQQrYghA2C0JBVAAABAMBAEBqyCgBQAAAQ'
        'iqEYigKEhqwCADIAAASgKI7iKI4jOZJjSRYQGrIKAAACABAAAMBwFEmRFMmxJEvSLEvT'
        'RFFVfdU2VVX2dV3XdV3XdSA0ZBUAAAEAQEinmaUaIMIMZBgIDVkFACAAAABGKMIQA0JD'
        'VgEAAAEAAGIoOYgmtOZ8c46DZjloKsXmdHAi1eZJbirm5pxzzjknm3PGOOecc4pyZjFo'
        'JrTmnHMSg2YpaCa05pxznsTmQWuqtOacc8Y5p4NxRhjnnHOatOZBajbW5pxzFrSmOWou'
        'xeaccyLl5kltLtXmnHPOOeecc84555xzqhenc3BOOOecc6L25lpuQhfnnHM+Gad7c0I4'
        '55xzzjnnnHPOOeecc4LQkFUAABAAAEEYNoZxpyBIn6OBGEWIacikB92jwyRoDHIKqUej'
        'o5FS6iCUVMZJKZ0gNGQVAAAIAAAhhBRSSCGFFFJIIYUUUoghhhhiyCmnnIIKKqmkoooy'
        'yiyzzDLLLLPMMuuws8467DDEEEMMrbQSS0211VhjrbnnnGsO0lpprbXWSimllFJKKQgN'
        'WQUAgAAAEAgZZJBBRiGFFFKIIaaccsopqKACQkNWAQCAAAACAAAAPMlzREd0REd0REd0'
        'REd0RMdzPEeUREmUREm0TMvUTE8VVdWVXVvWZd32bWEXdt33dd/3dePXhWFZlmVZlmVZ'
        'lmVZlmVZlmVZgtCQVQAACAAAgBBCCCGFFFJIIaUYY8wx56CTUEIgNGQVAAAIACAAAADA'
        'URzFcSRHciTJkixJkzRLszzN0zxN9ERRFE3TVEVXdEXdtEXZlE3XdE3ZdFVZtV1Ztm3Z'
        '1m1flm3f933f933f933f933f93UdCA1ZBQBIAADoSI6kSIqkSI7jOJIkAaEhqwAAGQAA'
        'AQAoiqM4juNIkiRJlqRJnuVZomZqpmd6qqgCoSGrAABAAAABAAAAAAAomuIppuIpouI5'
        'oiNKomVaoqZqriibsuu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6LhAa'
        'sgoAkAAA0JEcyZEcSZEUSZEcyQFCQ1YBADIAAAIAcAzHkBTJsSxL0zzN0zxN9ERP9ExP'
        'FV3RBUJDVgEAgAAAAgAAAAAAMCTDUixHczRJlFRLtVRNtVRLFVVPVVVVVVVVVVVVVVVV'
        'VVVVVVVVVVVVVVVVVVVVVVVVVVVVNU3TNE0gNGQlAAAEAMBijcHlICElJeXeEMIQk54x'
        'JiG1XiEEkZLeMQYVg54yogxy3kLjEIMeCA1ZEQBEAQAAxiDHEHPIOUepkxI556h0lBrn'
        'HKWOUmcpxZhizSiV2FKsjXOOUketo5RiLC12lFKNqcYCAAACHAAAAiyEQkNWBABRAACE'
        'MUgppBRijDmnnEOMKeeYc4Yx5hxzjjnnoHRSKuecdE5KxBhzjjmnnHNSOieVc05KJ6EA'
        'AIAABwCAAAuh0JAVAUCcAIBBkjxP8jRRlDRPFEVTdF1RNF3X8jzV9ExTVT3RVFVTVW3Z'
        'VFVZljzPND3TVFXPNFXVVFVZNlVVlkVV1W3TdXXbdFXdlm3b911bFnZRVW3dVF3bN1XX'
        '9l3Z9n1Z1nVj8jxV9UzTdT3TdGXVdW1bdV1d90xTlk3XlWXTdW3blWVdd2XZ9zXTdF3T'
        'VWXZdF3ZdmVXt11Z9n3TdYXflWVfV2VZGHZd94Vb15XldF3dV2VXN1ZZ9n1b14Xh1nVh'
        'mTxPVT3TdF3PNF1XdV1fV13X1jXTlGXTdW3ZVF1ZdmXZ911X1nXPNGXZdF3bNl1Xll1Z'
        '9n1XlnXddF1fV2VZ+FVX9nVZ15Xh1m3hN13X91VZ9oVXlnXh1nVhuXVdGD5V9X1TdoXh'
        'dGXf14XfWW5dOJbRdX1hlW3hWGVZOX7hWJbd95VldF1fWG3ZGFZZFoZf+J3l9n3jeHVd'
        'GW7d58y67wzH76T7ytPVbWOZfd1ZZl93juEYOr/w46mqr5uuKwynLAu/7evGs/u+soyu'
        '6/uqLAu/KtvCseu+8/y+sCyj7PrCasvCsNq2Mdy+biy/cBzLa+vKMeu+UbZ1fF94CsPz'
        'dHVdeWZdx/Z1dONHOH7KAACAAQcAgAATykChISsCgDgBAI8kiaJkWaIoWZYoiqbouqJo'
        'uq6kaaapaZ5pWppnmqZpqrIpmq4saZppWp5mmpqnmaZomq5rmqasiqYpy6ZqyrJpmrLs'
        'urJtu65s26JpyrJpmrJsmqYsu7Kr267s6rqkWaapeZ5pap5nmqZqyrJpmq6reZ5qep5o'
        'qp4oqqpqqqqtqqosW55nmproqaYniqpqqqatmqoqy6aq2rJpqrZsqqptu6rs+rJt67pp'
        'qrJtqqYtm6pq267s6rIs27ovaZppap5nmprnmaZpmrJsmqorW56nmp4oqqrmiaZqqqos'
        'm6aqypbnmaoniqrqiZ5rmqoqy6Zq2qppmrZsqqotm6Yqy65t+77ryrJuqqpsm6pq66Zq'
        'yrJsy77vyqruiqYpy6aq2rJpqrIt27Lvy7Ks+6JpyrJpqrJtqqouy7JtG7Ns+7pomrJt'
        'qqYtm6oq27It+7os27rvyq5vq6qs67It+7ru+q5w67owvLJs+6qs+ror27pv6zLb9n1E'
        '05RlUzVt21RVWXZl2fZl2/Z90TRtW1VVWzZN1bZlWfZ9WbZtYTRN2TZVVdZN1bRtWZZt'
        'YbZl4XZl2bdlW/Z115V1X9d949dl3ea6su3Lsq37qqv6tu77wnDrrvAKAAAYcAAACDCh'
        'DBQashIAiAIAAIxhjDEIjVLOOQehUco55yBkzkEIIZXMOQghlJI5B6GUlDLnIJSSUgih'
        'lJRaCyGUlFJrBQAAFDgAAATYoCmxOEChISsBgFQAAIPjWJbnmaJq2rJjSZ4niqqpqrbt'
        'SJbniaJpqqptW54niqapqq7r65rniaJpqqrr6rpomqapqq7ruroumqKpqqrrurKum6aq'
        'qq4ru7Ls66aqqqrryq4s+8Kquq4ry7Jt68Kwqq7ryrJs27Zv3Lqu677v+8KRreu6LvzC'
        'MQxHAQDgCQ4AQAU2rI5wUjQWWGjISgAgAwCAMAYhgxBCBiGEkFJKIaWUEgAAMOAAABBg'
        'QhkoNGQlABADAAAQASGDEEIIIYQQQgghhBBCCCGEEELnnHPOOeecc84JANiPcACQejAx'
        'MYWFhqwEAFIBAABjlFKKMecgRIw5xhh0EkqKGHOOMQelpFQ5ByGEVFrLrXIOQggptVRb'
        '5pyU1mKMOcbMOSkpxVZzzqGU1GKsueaaOymt1ZprzbmW1mrNNedccy6txZprzjXn3HLM'
        'Neecc845xpxzzjnnnHMBADgNDgCgBzasjnBSNBZYaMhKACAVAIBARinGnHMOOoQUY845'
        'ByGESCHGnHMOQggVY845Bx2EECrGHHMOQgghZM45ByGEEELInIMOOgghhNBBByGEEEIo'
        'pXMQQgghhBJKCCGEEEIIIYQOQgghhBBCCCGEEEIIoZQSQgghhFBCKCUUAABY4AAAEGDD'
        '6ggnRWOBhYasBACAAAAghyWolDNhkGPQY0OQctRMgxBTTnSmmJPaTMUUZA5EJ51EhlpQ'
        'tpfMAgAAIAgACDABBAYICr4QAmIMAEAQIjNEQmEVLDAogwaHeQDwABEhEQAkJijSLi6g'
        'ywAXdHHXgRCCEIQgFgdQQAIOTrjhiTc84QYn6BSVOggAAAAAAAMAeAAAOCiAiIjmKiwu'
        'MDI0Njg6PAIAAAAAwAUAPgAAjg8gIqK5CosLjAyNDY4OjwAAAAAAAAAAACAgIAAAAAAA'
        'EAAAACAgT2dnUwAEkBsAAAAAAAC+5ijnAgAAAIlyxOsKJiSnpq+rq6ivvDxdeqLnBxcJ'
        'Cp/v9/9/lP+NU7/49oXNmOf5dMGY22vF+iazJGscPGNqFe7n+4mkI8Zj/qbqs1VeG7S9'
        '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'
        'br/iFL4cgE7u9jndcLFyAPSrUQ=='),
    'grass0': (
        'T2dnUwACAAAAAAAAAADlnkfqAAAAAI+9rPUBHgF2b3JiaXMAAAAAAUSsAAAAAAAAYOoA'
        'AAAAAAC4AU9nZ1MAAAAAAAAAAAAA5Z5H6gEAAADgOS2jDUD//////////////8kDdm9y'
        'YmlzDQAAAExhdmY2MC4xNi4xMDABAAAAHwAAAGVuY29kZXI9TGF2YzYwLjMxLjEwMiBs'
        'aWJ2b3JiaXMBBXZvcmJpcx9CQ1YBAAABABhjVClGmVLSSokZc5QxRplikkqJpYQWQkid'
        'cxRTqTnXnGusubUghBAaU1ApBZlSjlJpGWOQKQWZUhBLSSV0EjonnWMQW0nB1phri0G2'
        'HIQNmlJMKcSUUopCCBlTjCnFlFJKQgcldA465hxTjkooQbicc6u1lpZji6l0kkrnJGRM'
        'QkgphZJKB6VTTkJINZbWUikdc1JSakHoIIQQQrYghA2C0JBVAAABAMBAEBqyCgBQAAAQ'
        'iqEYigKEhqwCADIAAASgKI7iKI4jOZJjSRYQGrIKAAACABAAAMBwFEmRFMmxJEvSLEvT'
        'RFFVfdU2VVX2dV3XdV3XdSA0ZBUAAAEAQEinmaUaIMIMZBgIDVkFACAAAABGKMIQA0JD'
        'VgEAAAEAAGIoOYgmtOZ8c46DZjloKsXmdHAi1eZJbirm5pxzzjknm3PGOOecc4pyZjFo'
        'JrTmnHMSg2YpaCa05pxznsTmQWuqtOacc8Y5p4NxRhjnnHOatOZBajbW5pxzFrSmOWou'
        'xeaccyLl5kltLtXmnHPOOeecc84555xzqhenc3BOOOecc6L25lpuQhfnnHM+Gad7c0I4'
        '55xzzjnnnHPOOeecc4LQkFUAABAAAEEYNoZxpyBIn6OBGEWIacikB92jwyRoDHIKqUej'
        'o5FS6iCUVMZJKZ0gNGQVAAAIAAAhhBRSSCGFFFJIIYUUUoghhhhiyCmnnIIKKqmkoooy'
        'yiyzzDLLLLPMMuuws8467DDEEEMMrbQSS0211VhjrbnnnGsO0lpprbXWSimllFJKKQgN'
        'WQUAgAAAEAgZZJBBRiGFFFKIIaaccsopqKACQkNWAQCAAAACAAAAPMlzREd0REd0REd0'
        'REd0RMdzPEeUREmUREm0TMvUTE8VVdWVXVvWZd32bWEXdt33dd/3dePXhWFZlmVZlmVZ'
        'lmVZlmVZlmVZgtCQVQAACAAAgBBCCCGFFFJIIaUYY8wx56CTUEIgNGQVAAAIACAAAADA'
        'URzFcSRHciTJkixJkzRLszzN0zxN9ERRFE3TVEVXdEXdtEXZlE3XdE3ZdFVZtV1Ztm3Z'
        '1m1flm3f933f933f933f933f93UdCA1ZBQBIAADoSI6kSIqkSI7jOJIkAaEhqwAAGQAA'
        'AQAoiqM4juNIkiRJlqRJnuVZomZqpmd6qqgCoSGrAABAAAABAAAAAAAomuIppuIpouI5'
        'oiNKomVaoqZqriibsuu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6LhAa'
        'sgoAkAAA0JEcyZEcSZEUSZEcyQFCQ1YBADIAAAIAcAzHkBTJsSxL0zzN0zxN9ERP9ExP'
        'FV3RBUJDVgEAgAAAAgAAAAAAMCTDUixHczRJlFRLtVRNtVRLFVVPVVVVVVVVVVVVVVVV'
        'VVVVVVVVVVVVVVVVVVVVVVVVVVVVNU3TNE0gNGQlAAAEAMBijcHlICElJeXeEMIQk54x'
        'JiG1XiEEkZLeMQYVg54yogxy3kLjEIMeCA1ZEQBEAQAAxiDHEHPIOUepkxI556h0lBrn'
        'HKWOUmcpxZhizSiV2FKsjXOOUketo5RiLC12lFKNqcYCAAACHAAAAiyEQkNWBABRAACE'
        'MUgppBRijDmnnEOMKeeYc4Yx5hxzjjnnoHRSKuecdE5KxBhzjjmnnHNSOieVc05KJ6EA'
        'AIAABwCAAAuh0JAVAUCcAIBBkjxP8jRRlDRPFEVTdF1RNF3X8jzV9ExTVT3RVFVTVW3Z'
        'VFVZljzPND3TVFXPNFXVVFVZNlVVlkVV1W3TdXXbdFXdlm3b911bFnZRVW3dVF3bN1XX'
        '9l3Z9n1Z1nVj8jxV9UzTdT3TdGXVdW1bdV1d90xTlk3XlWXTdW3blWVdd2XZ9zXTdF3T'
        'VWXZdF3ZdmVXt11Z9n3TdYXflWVfV2VZGHZd94Vb15XldF3dV2VXN1ZZ9n1b14Xh1nVh'
        'mTxPVT3TdF3PNF1XdV1fV13X1jXTlGXTdW3ZVF1ZdmXZ911X1nXPNGXZdF3bNl1Xll1Z'
        '9n1XlnXddF1fV2VZ+FVX9nVZ15Xh1m3hN13X91VZ9oVXlnXh1nVhuXVdGD5V9X1TdoXh'
        'dGXf14XfWW5dOJbRdX1hlW3hWGVZOX7hWJbd95VldF1fWG3ZGFZZFoZf+J3l9n3jeHVd'
        'GW7d58y67wzH76T7ytPVbWOZfd1ZZl93juEYOr/w46mqr5uuKwynLAu/7evGs/u+soyu'
        '6/uqLAu/KtvCseu+8/y+sCyj7PrCasvCsNq2Mdy+biy/cBzLa+vKMeu+UbZ1fF94CsPz'
        'dHVdeWZdx/Z1dONHOH7KAACAAQcAgAATykChISsCgDgBAI8kiaJkWaIoWZYoiqbouqJo'
        'uq6kaaapaZ5pWppnmqZpqrIpmq4saZppWp5mmpqnmaZomq5rmqasiqYpy6ZqyrJpmrLs'
        'urJtu65s26JpyrJpmrJsmqYsu7Kr267s6rqkWaapeZ5pap5nmqZqyrJpmq6reZ5qep5o'
        'qp4oqqpqqqqtqqosW55nmproqaYniqpqqqatmqoqy6aq2rJpqrZsqqptu6rs+rJt67pp'
        'qrJtqqYtm6pq267s6rIs27ovaZppap5nmprnmaZpmrJsmqorW56nmp4oqqrmiaZqqqos'
        'm6aqypbnmaoniqrqiZ5rmqoqy6Zq2qppmrZsqqotm6Yqy65t+77ryrJuqqpsm6pq66Zq'
        'yrJsy77vyqruiqYpy6aq2rJpqrIt27Lvy7Ks+6JpyrJpqrJtqqouy7JtG7Ns+7pomrJt'
        'qqYtm6oq27It+7os27rvyq5vq6qs67It+7ru+q5w67owvLJs+6qs+ror27pv6zLb9n1E'
        '05RlUzVt21RVWXZl2fZl2/Z90TRtW1VVWzZN1bZlWfZ9WbZtYTRN2TZVVdZN1bRtWZZt'
        'YbZl4XZl2bdlW/Z115V1X9d949dl3ea6su3Lsq37qqv6tu77wnDrrvAKAAAYcAAACDCh'
        'DBQashIAiAIAAIxhjDEIjVLOOQehUco55yBkzkEIIZXMOQghlJI5B6GUlDLnIJSSUgih'
        'lJRaCyGUlFJrBQAAFDgAAATYoCmxOEChISsBgFQAAIPjWJbnmaJq2rJjSZ4niqqpqrbt'
        'SJbniaJpqqptW54niqapqq7r65rniaJpqqrr6rpomqapqq7ruroumqKpqqrrurKum6aq'
        'qq4ru7Ls66aqqqrryq4s+8Kquq4ry7Jt68Kwqq7ryrJs27Zv3Lqu677v+8KRreu6LvzC'
        'MQxHAQDgCQ4AQAU2rI5wUjQWWGjISgAgAwCAMAYhgxBCBiGEkFJKIaWUEgAAMOAAABBg'
        'QhkoNGQlABADAAAQASGDEEIIIYQQQgghhBBCCCGEEELnnHPOOeecc84JANiPcACQejAx'
        'MYWFhqwEAFIBAABjlFKKMecgRIw5xhh0EkqKGHOOMQelpFQ5ByGEVFrLrXIOQggptVRb'
        '5pyU1mKMOcbMOSkpxVZzzqGU1GKsueaaOymt1ZprzbmW1mrNNedccy6txZprzjXn3HLM'
        'Neecc845xpxzzjnnnHMBADgNDgCgBzasjnBSNBZYaMhKACAVAIBARinGnHMOOoQUY845'
        'ByGESCHGnHMOQggVY845Bx2EECrGHHMOQgghZM45ByGEEELInIMOOgghhNBBByGEEEIo'
        'pXMQQgghhBJKCCGEEEIIIYQOQgghhBBCCCGEEEIIoZQSQgghhFBCKCUUAABY4AAAEGDD'
        '6ggnRWOBhYasBACAAAAghyWolDNhkGPQY0OQctRMgxBTTnSmmJPaTMUUZA5EJ51EhlpQ'
        'tpfMAgAAIAgACDABBAYICr4QAmIMAEAQIjNEQmEVLDAogwaHeQDwABEhEQAkJijSLi6g'
        'ywAXdHHXgRCCEIQgFgdQQAIOTrjhiTc84QYn6BSVOggAAAAAAAMAeAAAOCiAiIjmKiwu'
        'MDI0Njg6PAIAAAAAwAUAPgAAjg8gIqK5CosLjAyNDY4OjwAAAAAAAAAAACAgIAAAAAAA'
        'EAAAACAgT2dnUwAEHhgAAAAAAADlnkfqAgAAAGG3TcYPKSe1ra6wth0dHRwdJCJm9GDq'
        '89DzY2VsIsNfz3l42Op+cWHnuSfyb8fH374Qbse5WXETA/hECwE0aeqocV55EYQiajS1'
        'u/2nrJzqQlVp93C3rrc57YcHxOQV4KRuLxy6R94UDtIHAADuirep/6WLr8W3b+eEcl0s'
        'KytJInSNUPE07w3rbfui+n93L7EHp3tHyqfppjjVeZM3d3tKO9eGs3ndmP2Fpgsr/pr7'
        'Y35vQ4an8LXOncaVH7mv0uGYeljVxZYzwIrSxyRmdATj9jSdIctTiqqeeKeclP6baJFK'
        'C6ESXIgvXMp3m+R6VF57is/CkYrq6m5U90bu1eHyF6yaMtilkE9Ioveu0G2j2mjzxMu8'
        'lqBYnljeOAABAAETPObOWTQR3eY9udYsCKtWaMpFJSwk4uo63Mz3nc+/qnzk3+gvdyMG'
        'grszXj8uj1cXY/Uu4zR+V1JSOH1qFv/YnkxVqYGnjeyb7Clik+Vl1fYHRicNfVQU/Rt2'
        'T4Yt2z+/tDWom3qX5RM4fts71bhHZ7yaId6a9ikM3Fri1r/59EogdmPVRqPs85v6kkR8'
        'd4nUOLpi6pXhucwsneEKiqe1qIN3sQC+J94UHgMKaACP1KPrToNgndwQJ4hdVlZWCpJw'
        'oITjzX+9NZuEerss9t20GDR30+3+jL+J2oCoRI6hyO+0pVXb7mamdZWRNqYdOlM3jXvZ'
        'ZvonnXEU1duDl8mROoOMpMdECPIIbkwz1eS8ekhSrYshfYuaRhGddFzvXaTohKFLaNNe'
        'SGrd4Sph5T394CghXL/hcLs/yJP28KlDS55Lr37TciIjRsFkPPayZHawFA8e991kEkIO'
        'FABcHSmmI6Ij5jgrsC0rCw1GqP/vc+ZTt7rzN78enN0fPRbVp8qNg7/jY9OH1/DbHWWV'
        'APF2YawJNdoAgaD+jB8ZyuZ6jmGbHbKa3rzidGdq1V/yovYzqDJSPSZInI/EcwckZjC/'
        'tVv3eyk+dRtr/6cc1G4HvyuMOP5+59Qut050BXndjfKrxbDTYnM3jTNlzU0y1FFac7kk'
        'a/e1RzpTV0dknyVLgMlQJfaX3VAC/lwAEmETwVvv5+uvuri496FPjMnNM3QDVlZWink4'
        'KPSdn12/P/1Zalouc4R2PKHdJSs3X2c688uqHatVqC4SVnTnBst5caJK07TKo57Sdg+U'
        'YAL4evWURpoZmxftBvQatGUyKdP5Ce5tavqKvsK+cBEc909N90PU2WMfeu5Op9ZXQ8pa'
        'invuX3EppySiklOUFVFzr6NSHlobkmJco3w/ON+BVxBWi+n4TupUmS9HVRUd9GAwZWI/'
        'X0uwl94UNNrVNSmUry8evD2RYNqVShX0XnBewZ4fFtjmTaERRM93mtmXFNei7+mVoJnI'
        'MdRc8PQL9m3ejbW39X0dX8kTqmeK6tGsro06Ldl/7F7wZMKu3wCDtecZ+192l0Y6ly5i'
        'Ml32vXciKMxcsDQE2yRgv4FH9KmNiUFmtkzqIBJ24XDndFsC1FKWR6SepyexMjcG7zrS'
        '/vV/54S7jIGcxE7yo87b+/SqrNm3pEzqO2bveQ4atqxVrn/+OouaM759c683UW9ouFip'
        'vz6vAbpH/e8sX4wCZdqFDSQoF1zIrAJ4e3t7e3sL8Hjim3ETxYaGd/vdfrfXbRy9vu4a'
        'm//cP/fPbW7Ksr5eDAQAel153r7/5zY3WYCGC6gCgDPA25sHpwOAtfVi+DusATBoAAAL'
        'CJDwAA=='),
    'grass1': (
        'T2dnUwACAAAAAAAAAAAC6VXlAAAAAAFmdooBHgF2b3JiaXMAAAAAAUSsAAAAAAAAYOoA'
        'AAAAAAC4AU9nZ1MAAAAAAAAAAAAAAulV5QEAAAAZ06AmDUD//////////////8kDdm9y'
        'YmlzDQAAAExhdmY2MC4xNi4xMDABAAAAHwAAAGVuY29kZXI9TGF2YzYwLjMxLjEwMiBs'
        'aWJ2b3JiaXMBBXZvcmJpcx9CQ1YBAAABABhjVClGmVLSSokZc5QxRplikkqJpYQWQkid'
        'cxRTqTnXnGusubUghBAaU1ApBZlSjlJpGWOQKQWZUhBLSSV0EjonnWMQW0nB1phri0G2'
        'HIQNmlJMKcSUUopCCBlTjCnFlFJKQgcldA465hxTjkooQbicc6u1lpZji6l0kkrnJGRM'
        'QkgphZJKB6VTTkJINZbWUikdc1JSakHoIIQQQrYghA2C0JBVAAABAMBAEBqyCgBQAAAQ'
        'iqEYigKEhqwCADIAAASgKI7iKI4jOZJjSRYQGrIKAAACABAAAMBwFEmRFMmxJEvSLEvT'
        'RFFVfdU2VVX2dV3XdV3XdSA0ZBUAAAEAQEinmaUaIMIMZBgIDVkFACAAAABGKMIQA0JD'
        'VgEAAAEAAGIoOYgmtOZ8c46DZjloKsXmdHAi1eZJbirm5pxzzjknm3PGOOecc4pyZjFo'
        'JrTmnHMSg2YpaCa05pxznsTmQWuqtOacc8Y5p4NxRhjnnHOatOZBajbW5pxzFrSmOWou'
        'xeaccyLl5kltLtXmnHPOOeecc84555xzqhenc3BOOOecc6L25lpuQhfnnHM+Gad7c0I4'
        '55xzzjnnnHPOOeecc4LQkFUAABAAAEEYNoZxpyBIn6OBGEWIacikB92jwyRoDHIKqUej'
        'o5FS6iCUVMZJKZ0gNGQVAAAIAAAhhBRSSCGFFFJIIYUUUoghhhhiyCmnnIIKKqmkoooy'
        'yiyzzDLLLLPMMuuws8467DDEEEMMrbQSS0211VhjrbnnnGsO0lpprbXWSimllFJKKQgN'
        'WQUAgAAAEAgZZJBBRiGFFFKIIaaccsopqKACQkNWAQCAAAACAAAAPMlzREd0REd0REd0'
        'REd0RMdzPEeUREmUREm0TMvUTE8VVdWVXVvWZd32bWEXdt33dd/3dePXhWFZlmVZlmVZ'
        'lmVZlmVZlmVZgtCQVQAACAAAgBBCCCGFFFJIIaUYY8wx56CTUEIgNGQVAAAIACAAAADA'
        'URzFcSRHciTJkixJkzRLszzN0zxN9ERRFE3TVEVXdEXdtEXZlE3XdE3ZdFVZtV1Ztm3Z'
        '1m1flm3f933f933f933f933f93UdCA1ZBQBIAADoSI6kSIqkSI7jOJIkAaEhqwAAGQAA'
        'AQAoiqM4juNIkiRJlqRJnuVZomZqpmd6qqgCoSGrAABAAAABAAAAAAAomuIppuIpouI5'
        'oiNKomVaoqZqriibsuu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6LhAa'
        'sgoAkAAA0JEcyZEcSZEUSZEcyQFCQ1YBADIAAAIAcAzHkBTJsSxL0zzN0zxN9ERP9ExP'
        'FV3RBUJDVgEAgAAAAgAAAAAAMCTDUixHczRJlFRLtVRNtVRLFVVPVVVVVVVVVVVVVVVV'
        'VVVVVVVVVVVVVVVVVVVVVVVVVVVVNU3TNE0gNGQlAAAEAMBijcHlICElJeXeEMIQk54x'
        'JiG1XiEEkZLeMQYVg54yogxy3kLjEIMeCA1ZEQBEAQAAxiDHEHPIOUepkxI556h0lBrn'
        'HKWOUmcpxZhizSiV2FKsjXOOUketo5RiLC12lFKNqcYCAAACHAAAAiyEQkNWBABRAACE'
        'MUgppBRijDmnnEOMKeeYc4Yx5hxzjjnnoHRSKuecdE5KxBhzjjmnnHNSOieVc05KJ6EA'
        'AIAABwCAAAuh0JAVAUCcAIBBkjxP8jRRlDRPFEVTdF1RNF3X8jzV9ExTVT3RVFVTVW3Z'
        'VFVZljzPND3TVFXPNFXVVFVZNlVVlkVV1W3TdXXbdFXdlm3b911bFnZRVW3dVF3bN1XX'
        '9l3Z9n1Z1nVj8jxV9UzTdT3TdGXVdW1bdV1d90xTlk3XlWXTdW3blWVdd2XZ9zXTdF3T'
        'VWXZdF3ZdmVXt11Z9n3TdYXflWVfV2VZGHZd94Vb15XldF3dV2VXN1ZZ9n1b14Xh1nVh'
        'mTxPVT3TdF3PNF1XdV1fV13X1jXTlGXTdW3ZVF1ZdmXZ911X1nXPNGXZdF3bNl1Xll1Z'
        '9n1XlnXddF1fV2VZ+FVX9nVZ15Xh1m3hN13X91VZ9oVXlnXh1nVhuXVdGD5V9X1TdoXh'
        'dGXf14XfWW5dOJbRdX1hlW3hWGVZOX7hWJbd95VldF1fWG3ZGFZZFoZf+J3l9n3jeHVd'
        'GW7d58y67wzH76T7ytPVbWOZfd1ZZl93juEYOr/w46mqr5uuKwynLAu/7evGs/u+soyu'
        '6/uqLAu/KtvCseu+8/y+sCyj7PrCasvCsNq2Mdy+biy/cBzLa+vKMeu+UbZ1fF94CsPz'
        'dHVdeWZdx/Z1dONHOH7KAACAAQcAgAATykChISsCgDgBAI8kiaJkWaIoWZYoiqbouqJo'
        'uq6kaaapaZ5pWppnmqZpqrIpmq4saZppWp5mmpqnmaZomq5rmqasiqYpy6ZqyrJpmrLs'
        'urJtu65s26JpyrJpmrJsmqYsu7Kr267s6rqkWaapeZ5pap5nmqZqyrJpmq6reZ5qep5o'
        'qp4oqqpqqqqtqqosW55nmproqaYniqpqqqatmqoqy6aq2rJpqrZsqqptu6rs+rJt67pp'
        'qrJtqqYtm6pq267s6rIs27ovaZppap5nmprnmaZpmrJsmqorW56nmp4oqqrmiaZqqqos'
        'm6aqypbnmaoniqrqiZ5rmqoqy6Zq2qppmrZsqqotm6Yqy65t+77ryrJuqqpsm6pq66Zq'
        'yrJsy77vyqruiqYpy6aq2rJpqrIt27Lvy7Ks+6JpyrJpqrJtqqouy7JtG7Ns+7pomrJt'
        'qqYtm6oq27It+7os27rvyq5vq6qs67It+7ru+q5w67owvLJs+6qs+ror27pv6zLb9n1E'
        '05RlUzVt21RVWXZl2fZl2/Z90TRtW1VVWzZN1bZlWfZ9WbZtYTRN2TZVVdZN1bRtWZZt'
        'YbZl4XZl2bdlW/Z115V1X9d949dl3ea6su3Lsq37qqv6tu77wnDrrvAKAAAYcAAACDCh'
        'DBQashIAiAIAAIxhjDEIjVLOOQehUco55yBkzkEIIZXMOQghlJI5B6GUlDLnIJSSUgih'
        'lJRaCyGUlFJrBQAAFDgAAATYoCmxOEChISsBgFQAAIPjWJbnmaJq2rJjSZ4niqqpqrbt'
        'SJbniaJpqqptW54niqapqq7r65rniaJpqqrr6rpomqapqq7ruroumqKpqqrrurKum6aq'
        'qq4ru7Ls66aqqqrryq4s+8Kquq4ry7Jt68Kwqq7ryrJs27Zv3Lqu677v+8KRreu6LvzC'
        'MQxHAQDgCQ4AQAU2rI5wUjQWWGjISgAgAwCAMAYhgxBCBiGEkFJKIaWUEgAAMOAAABBg'
        'QhkoNGQlABADAAAQASGDEEIIIYQQQgghhBBCCCGEEELnnHPOOeecc84JANiPcACQejAx'
        'MYWFhqwEAFIBAABjlFKKMecgRIw5xhh0EkqKGHOOMQelpFQ5ByGEVFrLrXIOQggptVRb'
        '5pyU1mKMOcbMOSkpxVZzzqGU1GKsueaaOymt1ZprzbmW1mrNNedccy6txZprzjXn3HLM'
        'Neecc845xpxzzjnnnHMBADgNDgCgBzasjnBSNBZYaMhKACAVAIBARinGnHMOOoQUY845'
        'ByGESCHGnHMOQggVY845Bx2EECrGHHMOQgghZM45ByGEEELInIMOOgghhNBBByGEEEIo'
        'pXMQQgghhBJKCCGEEEIIIYQOQgghhBBCCCGEEEIIoZQSQgghhFBCKCUUAABY4AAAEGDD'
        '6ggnRWOBhYasBACAAAAghyWolDNhkGPQY0OQctRMgxBTTnSmmJPaTMUUZA5EJ51EhlpQ'
        'tpfMAgAAIAgACDABBAYICr4QAmIMAEAQIjNEQmEVLDAogwaHeQDwABEhEQAkJijSLi6g'
        'ywAXdHHXgRCCEIQgFgdQQAIOTrjhiTc84QYn6BSVOggAAAAAAAMAeAAAOCiAiIjmKiwu'
        'MDI0Njg6PAIAAAAAwAUAPgAAjg8gIqK5CosLjAyNDY4OjwAAAAAAAAAAACAgIAAAAAAA'
        'EAAAACAgT2dnUwAEHhgAAAAAAAAC6VXlAgAAACOsrHcPJCaznK6etB4cIR4eJiQiBGHq'
        'KNTvj0cTkHBrbhN+hCbuUr8nCBWSCD/V6fTm335ayaMHLGtsFh7V09IpbpN3H/Le7cLt'
        'aag4trbxDKvqHXbcNCjTubvKPgJaWN4ESnlGB8AEz9d/Gj+Pa88m6zEptzOggfUKbFnm'
        'QRRal+N9TBvnoXk9n4enqyU8NxSf4abHduNgyB7yqk78u7OPPJFkJdVTiLzPDyYMZHId'
        'XQPu08IM823XoCdT/bg1dI+FPRq9ULQbW9ZqHpupUzHPdqZMSGkcKN5K3zp7V+5Gsb0z'
        'zqiOupNyEs6uDP0jhlR74sTXbwxQ8bitSHB5Z01aysiV6/j+vn0oxTyGNWupBv4X3ngA'
        'AAAAXmdNjBPnOXJ+LojYHTOJXkmWJFFouIet9H/xrq2ubP9mf2u2JqMtzH3RtHREArQF'
        'ZhRpdVvYAvjCys9ru2TiRtfocfaLmfeZ4qKtpNnf24PSjdWZEtC03JcZtByZ7Is7XnZ4'
        'vf1JeShX7X3NvpEp82TW5BrARGpoVDYmhKiIzpHgzCVhpJRndKIL8Bft+AjC4u9RBb4n'
        '3hQVAAAA/G4eq8eO0GYZncuypJWVlSVJWEi0MFNrC7qb/5rXLXaGuLa9/v2UEe/Hk8Lw'
        's3rTglVGCPVDH5FQ6HMzlzWw50xK5WZ3we4RmoMaR4o+iWaJm1wUvrfl/5M1vx1HGJry'
        'aGFoV0103b8djn2pPFpnH6dS8qRiTgr1AolnCu7ozjqTjeDqycAc9Crsg6MzVXQaTdrw'
        '6bYw58GNlAbCiPLKXul20iG9B54X3mQVAAAAvNPq+pUr6uQQzsnBtrQrK0tNEoXWKds/'
        'g9na/zdboWZmxdR6ckU42mI/Xr7WTGiZQp+IFtrxXg8gkJNqPRX3s58RlyOd/lJoGn3n'
        'Nbgfydv9fWV8RU479fYjEUn84gA2XxbuGLl1QasiK5XjMioFHaw8Y53TQnFYIHtZnavj'
        'rgauWTKSRl6krnMLas2u3+b8LQKRTsUC9sfdKAV8IwAAz6ui/tun8w9jfuicI5a2Fpb1'
        'srLMkwQhEf6bGevI52pbP+9/VJN57Gt00a1i7mOoZ84GMV2d3H2bu58Uf2WD3tlgVP13'
        'VfDcult5Fk2snN/s2OHY60wcRwh6ZcWpMe1MeGcsyguUex5zruYoU2v78bWnpc/0VdZD'
        'GOg2kToFuNE1dx6cOFnKHKnr5kljCmFwTvY69JMPauW6lXZOuaXlb5eQPBv5mA6KM6EE'
        '3GKwpIfs43MmWGY/RqqS/Wh7XRuejXj8SjRkz+UE3GKwPBTZxSmAZf6YF8Jqj4qNm3pu'
        '6mJ37qA7ANxgsKyE9KssEuy4Tmm9u9acnumbpNy/MPVmrJ/BFKMzAuxg8NQk+/oQBBEM'
        '9TZrtY+nawWDh6LpyBswu+DJDsRgsDQG9KNTg+gsc5SViIorkQTQzYhNeiuEmv04A+xW'
        '7Cnu+uKGKNKZHuvnf85HH/EcQ279XDWkh5tAiWiEWluNG8JhrEr5Mmg/3saR8CLa/Z6B'
        'cD/j0llsbFeTDR2uOPPWi+uum6gAhMp4+AscTM/lL7H1N3r7ufFLryQXKyVnvIn2SZsv'
        'Y2deAw=='),
    'sand0': (
        'T2dnUwACAAAAAAAAAADwp/keAAAAALMGt8YBHgF2b3JiaXMAAAAAAUSsAAAAAAAAYOoA'
        'AAAAAAC4AU9nZ1MAAAAAAAAAAAAA8Kf5HgEAAADIg8YZDUD//////////////8kDdm9y'
        'YmlzDQAAAExhdmY2MC4xNi4xMDABAAAAHwAAAGVuY29kZXI9TGF2YzYwLjMxLjEwMiBs'
        'aWJ2b3JiaXMBBXZvcmJpcx9CQ1YBAAABABhjVClGmVLSSokZc5QxRplikkqJpYQWQkid'
        'cxRTqTnXnGusubUghBAaU1ApBZlSjlJpGWOQKQWZUhBLSSV0EjonnWMQW0nB1phri0G2'
        'HIQNmlJMKcSUUopCCBlTjCnFlFJKQgcldA465hxTjkooQbicc6u1lpZji6l0kkrnJGRM'
        'QkgphZJKB6VTTkJINZbWUikdc1JSakHoIIQQQrYghA2C0JBVAAABAMBAEBqyCgBQAAAQ'
        'iqEYigKEhqwCADIAAASgKI7iKI4jOZJjSRYQGrIKAAACABAAAMBwFEmRFMmxJEvSLEvT'
        'RFFVfdU2VVX2dV3XdV3XdSA0ZBUAAAEAQEinmaUaIMIMZBgIDVkFACAAAABGKMIQA0JD'
        'VgEAAAEAAGIoOYgmtOZ8c46DZjloKsXmdHAi1eZJbirm5pxzzjknm3PGOOecc4pyZjFo'
        'JrTmnHMSg2YpaCa05pxznsTmQWuqtOacc8Y5p4NxRhjnnHOatOZBajbW5pxzFrSmOWou'
        'xeaccyLl5kltLtXmnHPOOeecc84555xzqhenc3BOOOecc6L25lpuQhfnnHM+Gad7c0I4'
        '55xzzjnnnHPOOeecc4LQkFUAABAAAEEYNoZxpyBIn6OBGEWIacikB92jwyRoDHIKqUej'
        'o5FS6iCUVMZJKZ0gNGQVAAAIAAAhhBRSSCGFFFJIIYUUUoghhhhiyCmnnIIKKqmkoooy'
        'yiyzzDLLLLPMMuuws8467DDEEEMMrbQSS0211VhjrbnnnGsO0lpprbXWSimllFJKKQgN'
        'WQUAgAAAEAgZZJBBRiGFFFKIIaaccsopqKACQkNWAQCAAAACAAAAPMlzREd0REd0REd0'
        'REd0RMdzPEeUREmUREm0TMvUTE8VVdWVXVvWZd32bWEXdt33dd/3dePXhWFZlmVZlmVZ'
        'lmVZlmVZlmVZgtCQVQAACAAAgBBCCCGFFFJIIaUYY8wx56CTUEIgNGQVAAAIACAAAADA'
        'URzFcSRHciTJkixJkzRLszzN0zxN9ERRFE3TVEVXdEXdtEXZlE3XdE3ZdFVZtV1Ztm3Z'
        '1m1flm3f933f933f933f933f93UdCA1ZBQBIAADoSI6kSIqkSI7jOJIkAaEhqwAAGQAA'
        'AQAoiqM4juNIkiRJlqRJnuVZomZqpmd6qqgCoSGrAABAAAABAAAAAAAomuIppuIpouI5'
        'oiNKomVaoqZqriibsuu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6LhAa'
        'sgoAkAAA0JEcyZEcSZEUSZEcyQFCQ1YBADIAAAIAcAzHkBTJsSxL0zzN0zxN9ERP9ExP'
        'FV3RBUJDVgEAgAAAAgAAAAAAMCTDUixHczRJlFRLtVRNtVRLFVVPVVVVVVVVVVVVVVVV'
        'VVVVVVVVVVVVVVVVVVVVVVVVVVVVNU3TNE0gNGQlAAAEAMBijcHlICElJeXeEMIQk54x'
        'JiG1XiEEkZLeMQYVg54yogxy3kLjEIMeCA1ZEQBEAQAAxiDHEHPIOUepkxI556h0lBrn'
        'HKWOUmcpxZhizSiV2FKsjXOOUketo5RiLC12lFKNqcYCAAACHAAAAiyEQkNWBABRAACE'
        'MUgppBRijDmnnEOMKeeYc4Yx5hxzjjnnoHRSKuecdE5KxBhzjjmnnHNSOieVc05KJ6EA'
        'AIAABwCAAAuh0JAVAUCcAIBBkjxP8jRRlDRPFEVTdF1RNF3X8jzV9ExTVT3RVFVTVW3Z'
        'VFVZljzPND3TVFXPNFXVVFVZNlVVlkVV1W3TdXXbdFXdlm3b911bFnZRVW3dVF3bN1XX'
        '9l3Z9n1Z1nVj8jxV9UzTdT3TdGXVdW1bdV1d90xTlk3XlWXTdW3blWVdd2XZ9zXTdF3T'
        'VWXZdF3ZdmVXt11Z9n3TdYXflWVfV2VZGHZd94Vb15XldF3dV2VXN1ZZ9n1b14Xh1nVh'
        'mTxPVT3TdF3PNF1XdV1fV13X1jXTlGXTdW3ZVF1ZdmXZ911X1nXPNGXZdF3bNl1Xll1Z'
        '9n1XlnXddF1fV2VZ+FVX9nVZ15Xh1m3hN13X91VZ9oVXlnXh1nVhuXVdGD5V9X1TdoXh'
        'dGXf14XfWW5dOJbRdX1hlW3hWGVZOX7hWJbd95VldF1fWG3ZGFZZFoZf+J3l9n3jeHVd'
        'GW7d58y67wzH76T7ytPVbWOZfd1ZZl93juEYOr/w46mqr5uuKwynLAu/7evGs/u+soyu'
        '6/uqLAu/KtvCseu+8/y+sCyj7PrCasvCsNq2Mdy+biy/cBzLa+vKMeu+UbZ1fF94CsPz'
        'dHVdeWZdx/Z1dONHOH7KAACAAQcAgAATykChISsCgDgBAI8kiaJkWaIoWZYoiqbouqJo'
        'uq6kaaapaZ5pWppnmqZpqrIpmq4saZppWp5mmpqnmaZomq5rmqasiqYpy6ZqyrJpmrLs'
        'urJtu65s26JpyrJpmrJsmqYsu7Kr267s6rqkWaapeZ5pap5nmqZqyrJpmq6reZ5qep5o'
        'qp4oqqpqqqqtqqosW55nmproqaYniqpqqqatmqoqy6aq2rJpqrZsqqptu6rs+rJt67pp'
        'qrJtqqYtm6pq267s6rIs27ovaZppap5nmprnmaZpmrJsmqorW56nmp4oqqrmiaZqqqos'
        'm6aqypbnmaoniqrqiZ5rmqoqy6Zq2qppmrZsqqotm6Yqy65t+77ryrJuqqpsm6pq66Zq'
        'yrJsy77vyqruiqYpy6aq2rJpqrIt27Lvy7Ks+6JpyrJpqrJtqqouy7JtG7Ns+7pomrJt'
        'qqYtm6oq27It+7os27rvyq5vq6qs67It+7ru+q5w67owvLJs+6qs+ror27pv6zLb9n1E'
        '05RlUzVt21RVWXZl2fZl2/Z90TRtW1VVWzZN1bZlWfZ9WbZtYTRN2TZVVdZN1bRtWZZt'
        'YbZl4XZl2bdlW/Z115V1X9d949dl3ea6su3Lsq37qqv6tu77wnDrrvAKAAAYcAAACDCh'
        'DBQashIAiAIAAIxhjDEIjVLOOQehUco55yBkzkEIIZXMOQghlJI5B6GUlDLnIJSSUgih'
        'lJRaCyGUlFJrBQAAFDgAAATYoCmxOEChISsBgFQAAIPjWJbnmaJq2rJjSZ4niqqpqrbt'
        'SJbniaJpqqptW54niqapqq7r65rniaJpqqrr6rpomqapqq7ruroumqKpqqrrurKum6aq'
        'qq4ru7Ls66aqqqrryq4s+8Kquq4ry7Jt68Kwqq7ryrJs27Zv3Lqu677v+8KRreu6LvzC'
        'MQxHAQDgCQ4AQAU2rI5wUjQWWGjISgAgAwCAMAYhgxBCBiGEkFJKIaWUEgAAMOAAABBg'
        'QhkoNGQlABADAAAQASGDEEIIIYQQQgghhBBCCCGEEELnnHPOOeecc84JANiPcACQejAx'
        'MYWFhqwEAFIBAABjlFKKMecgRIw5xhh0EkqKGHOOMQelpFQ5ByGEVFrLrXIOQggptVRb'
        '5pyU1mKMOcbMOSkpxVZzzqGU1GKsueaaOymt1ZprzbmW1mrNNedccy6txZprzjXn3HLM'
        'Neecc845xpxzzjnnnHMBADgNDgCgBzasjnBSNBZYaMhKACAVAIBARinGnHMOOoQUY845'
        'ByGESCHGnHMOQggVY845Bx2EECrGHHMOQgghZM45ByGEEELInIMOOgghhNBBByGEEEIo'
        'pXMQQgghhBJKCCGEEEIIIYQOQgghhBBCCCGEEEIIoZQSQgghhFBCKCUUAABY4AAAEGDD'
        '6ggnRWOBhYasBACAAAAghyWolDNhkGPQY0OQctRMgxBTTnSmmJPaTMUUZA5EJ51EhlpQ'
        'tpfMAgAAIAgACDABBAYICr4QAmIMAEAQIjNEQmEVLDAogwaHeQDwABEhEQAkJijSLi6g'
        'ywAXdHHXgRCCEIQgFgdQQAIOTrjhiTc84QYn6BSVOggAAAAAAAMAeAAAOCiAiIjmKiwu'
        'MDI0Njg6PAIAAAAAwAUAPgAAjg8gIqK5CosLjAyNDY4OjwAAAAAAAAAAACAgIAAAAAAA'
        'EAAAACAgT2dnUwAEkBsAAAAAAADwp/keAgAAALPW+EYKJiO4t66ysbOxnwxnbAqefhQz'
        'pBg6x/RQc7945dyLC3HXkU8O70fv8krJhBA3U5kFDG1u/WBn1RnEJE04qe3Pv7F0E3Ze'
        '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'),
    'sand1': (
        'T2dnUwACAAAAAAAAAABL+pIrAAAAAEbFmwkBHgF2b3JiaXMAAAAAAUSsAAAAAAAAYOoA'
        'AAAAAAC4AU9nZ1MAAAAAAAAAAAAAS/qSKwEAAACjS7FJDUD//////////////8kDdm9y'
        'YmlzDQAAAExhdmY2MC4xNi4xMDABAAAAHwAAAGVuY29kZXI9TGF2YzYwLjMxLjEwMiBs'
        'aWJ2b3JiaXMBBXZvcmJpcx9CQ1YBAAABABhjVClGmVLSSokZc5QxRplikkqJpYQWQkid'
        'cxRTqTnXnGusubUghBAaU1ApBZlSjlJpGWOQKQWZUhBLSSV0EjonnWMQW0nB1phri0G2'
        'HIQNmlJMKcSUUopCCBlTjCnFlFJKQgcldA465hxTjkooQbicc6u1lpZji6l0kkrnJGRM'
        'QkgphZJKB6VTTkJINZbWUikdc1JSakHoIIQQQrYghA2C0JBVAAABAMBAEBqyCgBQAAAQ'
        'iqEYigKEhqwCADIAAASgKI7iKI4jOZJjSRYQGrIKAAACABAAAMBwFEmRFMmxJEvSLEvT'
        'RFFVfdU2VVX2dV3XdV3XdSA0ZBUAAAEAQEinmaUaIMIMZBgIDVkFACAAAABGKMIQA0JD'
        'VgEAAAEAAGIoOYgmtOZ8c46DZjloKsXmdHAi1eZJbirm5pxzzjknm3PGOOecc4pyZjFo'
        'JrTmnHMSg2YpaCa05pxznsTmQWuqtOacc8Y5p4NxRhjnnHOatOZBajbW5pxzFrSmOWou'
        'xeaccyLl5kltLtXmnHPOOeecc84555xzqhenc3BOOOecc6L25lpuQhfnnHM+Gad7c0I4'
        '55xzzjnnnHPOOeecc4LQkFUAABAAAEEYNoZxpyBIn6OBGEWIacikB92jwyRoDHIKqUej'
        'o5FS6iCUVMZJKZ0gNGQVAAAIAAAhhBRSSCGFFFJIIYUUUoghhhhiyCmnnIIKKqmkoooy'
        'yiyzzDLLLLPMMuuws8467DDEEEMMrbQSS0211VhjrbnnnGsO0lpprbXWSimllFJKKQgN'
        'WQUAgAAAEAgZZJBBRiGFFFKIIaaccsopqKACQkNWAQCAAAACAAAAPMlzREd0REd0REd0'
        'REd0RMdzPEeUREmUREm0TMvUTE8VVdWVXVvWZd32bWEXdt33dd/3dePXhWFZlmVZlmVZ'
        'lmVZlmVZlmVZgtCQVQAACAAAgBBCCCGFFFJIIaUYY8wx56CTUEIgNGQVAAAIACAAAADA'
        'URzFcSRHciTJkixJkzRLszzN0zxN9ERRFE3TVEVXdEXdtEXZlE3XdE3ZdFVZtV1Ztm3Z'
        '1m1flm3f933f933f933f933f93UdCA1ZBQBIAADoSI6kSIqkSI7jOJIkAaEhqwAAGQAA'
        'AQAoiqM4juNIkiRJlqRJnuVZomZqpmd6qqgCoSGrAABAAAABAAAAAAAomuIppuIpouI5'
        'oiNKomVaoqZqriibsuu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6LhAa'
        'sgoAkAAA0JEcyZEcSZEUSZEcyQFCQ1YBADIAAAIAcAzHkBTJsSxL0zzN0zxN9ERP9ExP'
        'FV3RBUJDVgEAgAAAAgAAAAAAMCTDUixHczRJlFRLtVRNtVRLFVVPVVVVVVVVVVVVVVVV'
        'VVVVVVVVVVVVVVVVVVVVVVVVVVVVNU3TNE0gNGQlAAAEAMBijcHlICElJeXeEMIQk54x'
        'JiG1XiEEkZLeMQYVg54yogxy3kLjEIMeCA1ZEQBEAQAAxiDHEHPIOUepkxI556h0lBrn'
        'HKWOUmcpxZhizSiV2FKsjXOOUketo5RiLC12lFKNqcYCAAACHAAAAiyEQkNWBABRAACE'
        'MUgppBRijDmnnEOMKeeYc4Yx5hxzjjnnoHRSKuecdE5KxBhzjjmnnHNSOieVc05KJ6EA'
        'AIAABwCAAAuh0JAVAUCcAIBBkjxP8jRRlDRPFEVTdF1RNF3X8jzV9ExTVT3RVFVTVW3Z'
        'VFVZljzPND3TVFXPNFXVVFVZNlVVlkVV1W3TdXXbdFXdlm3b911bFnZRVW3dVF3bN1XX'
        '9l3Z9n1Z1nVj8jxV9UzTdT3TdGXVdW1bdV1d90xTlk3XlWXTdW3blWVdd2XZ9zXTdF3T'
        'VWXZdF3ZdmVXt11Z9n3TdYXflWVfV2VZGHZd94Vb15XldF3dV2VXN1ZZ9n1b14Xh1nVh'
        'mTxPVT3TdF3PNF1XdV1fV13X1jXTlGXTdW3ZVF1ZdmXZ911X1nXPNGXZdF3bNl1Xll1Z'
        '9n1XlnXddF1fV2VZ+FVX9nVZ15Xh1m3hN13X91VZ9oVXlnXh1nVhuXVdGD5V9X1TdoXh'
        'dGXf14XfWW5dOJbRdX1hlW3hWGVZOX7hWJbd95VldF1fWG3ZGFZZFoZf+J3l9n3jeHVd'
        'GW7d58y67wzH76T7ytPVbWOZfd1ZZl93juEYOr/w46mqr5uuKwynLAu/7evGs/u+soyu'
        '6/uqLAu/KtvCseu+8/y+sCyj7PrCasvCsNq2Mdy+biy/cBzLa+vKMeu+UbZ1fF94CsPz'
        'dHVdeWZdx/Z1dONHOH7KAACAAQcAgAATykChISsCgDgBAI8kiaJkWaIoWZYoiqbouqJo'
        'uq6kaaapaZ5pWppnmqZpqrIpmq4saZppWp5mmpqnmaZomq5rmqasiqYpy6ZqyrJpmrLs'
        'urJtu65s26JpyrJpmrJsmqYsu7Kr267s6rqkWaapeZ5pap5nmqZqyrJpmq6reZ5qep5o'
        'qp4oqqpqqqqtqqosW55nmproqaYniqpqqqatmqoqy6aq2rJpqrZsqqptu6rs+rJt67pp'
        'qrJtqqYtm6pq267s6rIs27ovaZppap5nmprnmaZpmrJsmqorW56nmp4oqqrmiaZqqqos'
        'm6aqypbnmaoniqrqiZ5rmqoqy6Zq2qppmrZsqqotm6Yqy65t+77ryrJuqqpsm6pq66Zq'
        'yrJsy77vyqruiqYpy6aq2rJpqrIt27Lvy7Ks+6JpyrJpqrJtqqouy7JtG7Ns+7pomrJt'
        'qqYtm6oq27It+7os27rvyq5vq6qs67It+7ru+q5w67owvLJs+6qs+ror27pv6zLb9n1E'
        '05RlUzVt21RVWXZl2fZl2/Z90TRtW1VVWzZN1bZlWfZ9WbZtYTRN2TZVVdZN1bRtWZZt'
        'YbZl4XZl2bdlW/Z115V1X9d949dl3ea6su3Lsq37qqv6tu77wnDrrvAKAAAYcAAACDCh'
        'DBQashIAiAIAAIxhjDEIjVLOOQehUco55yBkzkEIIZXMOQghlJI5B6GUlDLnIJSSUgih'
        'lJRaCyGUlFJrBQAAFDgAAATYoCmxOEChISsBgFQAAIPjWJbnmaJq2rJjSZ4niqqpqrbt'
        'SJbniaJpqqptW54niqapqq7r65rniaJpqqrr6rpomqapqq7ruroumqKpqqrrurKum6aq'
        'qq4ru7Ls66aqqqrryq4s+8Kquq4ry7Jt68Kwqq7ryrJs27Zv3Lqu677v+8KRreu6LvzC'
        'MQxHAQDgCQ4AQAU2rI5wUjQWWGjISgAgAwCAMAYhgxBCBiGEkFJKIaWUEgAAMOAAABBg'
        'QhkoNGQlABADAAAQASGDEEIIIYQQQgghhBBCCCGEEELnnHPOOeecc84JANiPcACQejAx'
        'MYWFhqwEAFIBAABjlFKKMecgRIw5xhh0EkqKGHOOMQelpFQ5ByGEVFrLrXIOQggptVRb'
        '5pyU1mKMOcbMOSkpxVZzzqGU1GKsueaaOymt1ZprzbmW1mrNNedccy6txZprzjXn3HLM'
        'Neecc845xpxzzjnnnHMBADgNDgCgBzasjnBSNBZYaMhKACAVAIBARinGnHMOOoQUY845'
        'ByGESCHGnHMOQggVY845Bx2EECrGHHMOQgghZM45ByGEEELInIMOOgghhNBBByGEEEIo'
        'pXMQQgghhBJKCCGEEEIIIYQOQgghhBBCCCGEEEIIoZQSQgghhFBCKCUUAABY4AAAEGDD'
        '6ggnRWOBhYasBACAAAAghyWolDNhkGPQY0OQctRMgxBTTnSmmJPaTMUUZA5EJ51EhlpQ'
        'tpfMAgAAIAgACDABBAYICr4QAmIMAEAQIjNEQmEVLDAogwaHeQDwABEhEQAkJijSLi6g'
        'ywAXdHHXgRCCEIQgFgdQQAIOTrjhiTc84QYn6BSVOggAAAAAAAMAeAAAOCiAiIjmKiwu'
        'MDI0Njg6PAIAAAAAwAUAPgAAjg8gIqK5CosLjAyNDY4OjwAAAAAAAAAAACAgIAAAAAAA'
        'EAAAACAgT2dnUwAEkBsAAAAAAABL+pIrAgAAABuaxe0KJybHsq6osqmuruxg55nceTQR'
        'oEj9jO8/CdOcn9/KPV1YdV3H7ZV6d/Wqc6XPda+AcwxtMNWLPa5rNJx9/rz1/nJ4rmhB'
        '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'
        'ARhFAQ=='),
    'cloth0': (
        'T2dnUwACAAAAAAAAAAAnGRocAAAAAJ2vejcBHgF2b3JiaXMAAAAAAUSsAAAAAAAAYOoA'
        'AAAAAAC4AU9nZ1MAAAAAAAAAAAAAJxkaHAEAAAAJg7aGDUD//////////////8kDdm9y'
        'YmlzDQAAAExhdmY2MC4xNi4xMDABAAAAHwAAAGVuY29kZXI9TGF2YzYwLjMxLjEwMiBs'
        'aWJ2b3JiaXMBBXZvcmJpcx9CQ1YBAAABABhjVClGmVLSSokZc5QxRplikkqJpYQWQkid'
        'cxRTqTnXnGusubUghBAaU1ApBZlSjlJpGWOQKQWZUhBLSSV0EjonnWMQW0nB1phri0G2'
        'HIQNmlJMKcSUUopCCBlTjCnFlFJKQgcldA465hxTjkooQbicc6u1lpZji6l0kkrnJGRM'
        'QkgphZJKB6VTTkJINZbWUikdc1JSakHoIIQQQrYghA2C0JBVAAABAMBAEBqyCgBQAAAQ'
        'iqEYigKEhqwCADIAAASgKI7iKI4jOZJjSRYQGrIKAAACABAAAMBwFEmRFMmxJEvSLEvT'
        'RFFVfdU2VVX2dV3XdV3XdSA0ZBUAAAEAQEinmaUaIMIMZBgIDVkFACAAAABGKMIQA0JD'
        'VgEAAAEAAGIoOYgmtOZ8c46DZjloKsXmdHAi1eZJbirm5pxzzjknm3PGOOecc4pyZjFo'
        'JrTmnHMSg2YpaCa05pxznsTmQWuqtOacc8Y5p4NxRhjnnHOatOZBajbW5pxzFrSmOWou'
        'xeaccyLl5kltLtXmnHPOOeecc84555xzqhenc3BOOOecc6L25lpuQhfnnHM+Gad7c0I4'
        '55xzzjnnnHPOOeecc4LQkFUAABAAAEEYNoZxpyBIn6OBGEWIacikB92jwyRoDHIKqUej'
        'o5FS6iCUVMZJKZ0gNGQVAAAIAAAhhBRSSCGFFFJIIYUUUoghhhhiyCmnnIIKKqmkoooy'
        'yiyzzDLLLLPMMuuws8467DDEEEMMrbQSS0211VhjrbnnnGsO0lpprbXWSimllFJKKQgN'
        'WQUAgAAAEAgZZJBBRiGFFFKIIaaccsopqKACQkNWAQCAAAACAAAAPMlzREd0REd0REd0'
        'REd0RMdzPEeUREmUREm0TMvUTE8VVdWVXVvWZd32bWEXdt33dd/3dePXhWFZlmVZlmVZ'
        'lmVZlmVZlmVZgtCQVQAACAAAgBBCCCGFFFJIIaUYY8wx56CTUEIgNGQVAAAIACAAAADA'
        'URzFcSRHciTJkixJkzRLszzN0zxN9ERRFE3TVEVXdEXdtEXZlE3XdE3ZdFVZtV1Ztm3Z'
        '1m1flm3f933f933f933f933f93UdCA1ZBQBIAADoSI6kSIqkSI7jOJIkAaEhqwAAGQAA'
        'AQAoiqM4juNIkiRJlqRJnuVZomZqpmd6qqgCoSGrAABAAAABAAAAAAAomuIppuIpouI5'
        'oiNKomVaoqZqriibsuu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6LhAa'
        'sgoAkAAA0JEcyZEcSZEUSZEcyQFCQ1YBADIAAAIAcAzHkBTJsSxL0zzN0zxN9ERP9ExP'
        'FV3RBUJDVgEAgAAAAgAAAAAAMCTDUixHczRJlFRLtVRNtVRLFVVPVVVVVVVVVVVVVVVV'
        'VVVVVVVVVVVVVVVVVVVVVVVVVVVVNU3TNE0gNGQlAAAEAMBijcHlICElJeXeEMIQk54x'
        'JiG1XiEEkZLeMQYVg54yogxy3kLjEIMeCA1ZEQBEAQAAxiDHEHPIOUepkxI556h0lBrn'
        'HKWOUmcpxZhizSiV2FKsjXOOUketo5RiLC12lFKNqcYCAAACHAAAAiyEQkNWBABRAACE'
        'MUgppBRijDmnnEOMKeeYc4Yx5hxzjjnnoHRSKuecdE5KxBhzjjmnnHNSOieVc05KJ6EA'
        'AIAABwCAAAuh0JAVAUCcAIBBkjxP8jRRlDRPFEVTdF1RNF3X8jzV9ExTVT3RVFVTVW3Z'
        'VFVZljzPND3TVFXPNFXVVFVZNlVVlkVV1W3TdXXbdFXdlm3b911bFnZRVW3dVF3bN1XX'
        '9l3Z9n1Z1nVj8jxV9UzTdT3TdGXVdW1bdV1d90xTlk3XlWXTdW3blWVdd2XZ9zXTdF3T'
        'VWXZdF3ZdmVXt11Z9n3TdYXflWVfV2VZGHZd94Vb15XldF3dV2VXN1ZZ9n1b14Xh1nVh'
        'mTxPVT3TdF3PNF1XdV1fV13X1jXTlGXTdW3ZVF1ZdmXZ911X1nXPNGXZdF3bNl1Xll1Z'
        '9n1XlnXddF1fV2VZ+FVX9nVZ15Xh1m3hN13X91VZ9oVXlnXh1nVhuXVdGD5V9X1TdoXh'
        'dGXf14XfWW5dOJbRdX1hlW3hWGVZOX7hWJbd95VldF1fWG3ZGFZZFoZf+J3l9n3jeHVd'
        'GW7d58y67wzH76T7ytPVbWOZfd1ZZl93juEYOr/w46mqr5uuKwynLAu/7evGs/u+soyu'
        '6/uqLAu/KtvCseu+8/y+sCyj7PrCasvCsNq2Mdy+biy/cBzLa+vKMeu+UbZ1fF94CsPz'
        'dHVdeWZdx/Z1dONHOH7KAACAAQcAgAATykChISsCgDgBAI8kiaJkWaIoWZYoiqbouqJo'
        'uq6kaaapaZ5pWppnmqZpqrIpmq4saZppWp5mmpqnmaZomq5rmqasiqYpy6ZqyrJpmrLs'
        'urJtu65s26JpyrJpmrJsmqYsu7Kr267s6rqkWaapeZ5pap5nmqZqyrJpmq6reZ5qep5o'
        'qp4oqqpqqqqtqqosW55nmproqaYniqpqqqatmqoqy6aq2rJpqrZsqqptu6rs+rJt67pp'
        'qrJtqqYtm6pq267s6rIs27ovaZppap5nmprnmaZpmrJsmqorW56nmp4oqqrmiaZqqqos'
        'm6aqypbnmaoniqrqiZ5rmqoqy6Zq2qppmrZsqqotm6Yqy65t+77ryrJuqqpsm6pq66Zq'
        'yrJsy77vyqruiqYpy6aq2rJpqrIt27Lvy7Ks+6JpyrJpqrJtqqouy7JtG7Ns+7pomrJt'
        'qqYtm6oq27It+7os27rvyq5vq6qs67It+7ru+q5w67owvLJs+6qs+ror27pv6zLb9n1E'
        '05RlUzVt21RVWXZl2fZl2/Z90TRtW1VVWzZN1bZlWfZ9WbZtYTRN2TZVVdZN1bRtWZZt'
        'YbZl4XZl2bdlW/Z115V1X9d949dl3ea6su3Lsq37qqv6tu77wnDrrvAKAAAYcAAACDCh'
        'DBQashIAiAIAAIxhjDEIjVLOOQehUco55yBkzkEIIZXMOQghlJI5B6GUlDLnIJSSUgih'
        'lJRaCyGUlFJrBQAAFDgAAATYoCmxOEChISsBgFQAAIPjWJbnmaJq2rJjSZ4niqqpqrbt'
        'SJbniaJpqqptW54niqapqq7r65rniaJpqqrr6rpomqapqq7ruroumqKpqqrrurKum6aq'
        'qq4ru7Ls66aqqqrryq4s+8Kquq4ry7Jt68Kwqq7ryrJs27Zv3Lqu677v+8KRreu6LvzC'
        'MQxHAQDgCQ4AQAU2rI5wUjQWWGjISgAgAwCAMAYhgxBCBiGEkFJKIaWUEgAAMOAAABBg'
        'QhkoNGQlABADAAAQASGDEEIIIYQQQgghhBBCCCGEEELnnHPOOeecc84JANiPcACQejAx'
        'MYWFhqwEAFIBAABjlFKKMecgRIw5xhh0EkqKGHOOMQelpFQ5ByGEVFrLrXIOQggptVRb'
        '5pyU1mKMOcbMOSkpxVZzzqGU1GKsueaaOymt1ZprzbmW1mrNNedccy6txZprzjXn3HLM'
        'Neecc845xpxzzjnnnHMBADgNDgCgBzasjnBSNBZYaMhKACAVAIBARinGnHMOOoQUY845'
        'ByGESCHGnHMOQggVY845Bx2EECrGHHMOQgghZM45ByGEEELInIMOOgghhNBBByGEEEIo'
        'pXMQQgghhBJKCCGEEEIIIYQOQgghhBBCCCGEEEIIoZQSQgghhFBCKCUUAABY4AAAEGDD'
        '6ggnRWOBhYasBACAAAAghyWolDNhkGPQY0OQctRMgxBTTnSmmJPaTMUUZA5EJ51EhlpQ'
        'tpfMAgAAIAgACDABBAYICr4QAmIMAEAQIjNEQmEVLDAogwaHeQDwABEhEQAkJijSLi6g'
        'ywAXdHHXgRCCEIQgFgdQQAIOTrjhiTc84QYn6BSVOggAAAAAAAMAeAAAOCiAiIjmKiwu'
        'MDI0Njg6PAIAAAAAwAUAPgAAjg8gIqK5CosLjAyNDY4OjwAAAAAAAAAAACAgIAAAAAAA'
        'EAAAACAgT2dnUwAErBQAAAAAAAAnGRocAgAAAEyGkPgIJiO4r6CrsKw8WYWP9uXriYAs'
        'HpV36b172/Q/4Y+7/Mvbxy8qN83ex3veWdbfG1RhlA90teYCFFEP+9zoav40aBpWyojZ'
        'Dh3vq/tm5zt7H+MZmmrNYAd5AQC89z+ZnNLj+vE3p95ijciRoS2wLMVSZElFSPTkvh1W'
        'zvMwj31zD/373fr4j5I1g8w+LMVb/c201I3EE5+VhsksDnE0Gbr5nb1h7MW1tej72V9I'
        'orvuBqTIh1dVoWZpqmMMAx24iV81NG+x6+Q8NXaqZu4DNskuJfwPBoOLvcHSkJ8DUzeY'
        'mBQcC68udSv2n7u64gUpzmekx83NBs9aa6eDR6aZA7uKFtq2yy3XDMJZAR4rBUADAAB8'
        'PYbItVokA07oBVZWspKVlSTQ/lt5jfns90ppDc/t+M6X9/gQE737D21810s/qanzdfaF'
        'ZY/gGwTo+spjHBqMDIa/vJ2JnzLZcTwrJQnP8YYZRmKjm3AGxtEdCn3vIiS6FEQnY7Wr'
        '6dlfij3iOpPOXgjEEHLK27H2ftMui5TXx8r2euAmRV/M7byxuhrsuj4JxtU58Ct1wior'
        'XOA4Icl+OB/ITurlJhY+ugQAAAAA/F2O0zkI5Dmybfau1clhpSiQFYVmM7v5e5j1vMbP'
        'NuR5Ft+xwnq/YZ7SKacYzt+I8cfOY9Mw9ml7vmmx0QahWoN060Lp6qai69D2mvgNTya9'
        'bjo8/oEFmzH8gzoKS70tbJ1VM9upK0X1notk7TDRsO9his/31d7mjvGEphX6QV6GVtbk'
        'b/329qL1TxQqyJpSr7/E36hNZKgB3pkEQAIAANyefjBuzdaOXFlJmRYJBxJdfZatVl38'
        'n7KOvvN3j6tOt6dIGzen3hLNX/nspUU13sk3ETxT85tZC/ljIwFZv6aePwUQzP3nyXDe'
        'vV3PPHchPTRYxnVGWOEoZyKGt/5MIjV+PnK51tSWLz18OEtSady5XRldv4coja5V8DAk'
        '+21KonymtOt1JLcWThZsa41MvYA7YgiMXcsF57xScFOmFTMYeeAA3sjkFQdNOw0g80Nj'
        'zzmHsdsZ2RsAVlaWpUgRGkgU/m+KrPMxazxmHYIKsXIrJFPf3+iWhzaVVuByDN+taAM1'
        'SfVLwzPQmYMGuueBPlPLlNHE3MmoxILH4/GiID1lwSirdt+SKnFL4pZhXzwJe0/syDV6'
        'ABPunsvaKCfL9kj0gXAhBkUbIlYI0H6s27XMq/CaMh9n8FKr88KAESG12rtcodRHovlJ'
        '570XzYkJrNov5hSeN3W+/XEDBZivtacTPTkflpWVZJZwIFEdI5gKDcnHIeMZk18Ozs4P'
        '53fsrAqwS4ffRB9Vq8vjXazsaheb7+S6LhaczTqgjM5YV/k/yYJwP6NBGzqYCXkuwLLy'
        'unJnxuxn7fUsj6w/snK3YpNiVvSM2XvvVEz8OgsXozPaALyydrf26i0XY3crdyt6hOWR'
        'tr0Dy92Y/bpG268w78TLs6acsYuaDcdbh9r6q7R6'),
    'cloth1': (
        'T2dnUwACAAAAAAAAAABFuV0XAAAAAK5LP9IBHgF2b3JiaXMAAAAAAUSsAAAAAAAAYOoA'
        'AAAAAAC4AU9nZ1MAAAAAAAAAAAAARbldFwEAAABticHJDUD//////////////8kDdm9y'
        'YmlzDQAAAExhdmY2MC4xNi4xMDABAAAAHwAAAGVuY29kZXI9TGF2YzYwLjMxLjEwMiBs'
        'aWJ2b3JiaXMBBXZvcmJpcx9CQ1YBAAABABhjVClGmVLSSokZc5QxRplikkqJpYQWQkid'
        'cxRTqTnXnGusubUghBAaU1ApBZlSjlJpGWOQKQWZUhBLSSV0EjonnWMQW0nB1phri0G2'
        'HIQNmlJMKcSUUopCCBlTjCnFlFJKQgcldA465hxTjkooQbicc6u1lpZji6l0kkrnJGRM'
        'QkgphZJKB6VTTkJINZbWUikdc1JSakHoIIQQQrYghA2C0JBVAAABAMBAEBqyCgBQAAAQ'
        'iqEYigKEhqwCADIAAASgKI7iKI4jOZJjSRYQGrIKAAACABAAAMBwFEmRFMmxJEvSLEvT'
        'RFFVfdU2VVX2dV3XdV3XdSA0ZBUAAAEAQEinmaUaIMIMZBgIDVkFACAAAABGKMIQA0JD'
        'VgEAAAEAAGIoOYgmtOZ8c46DZjloKsXmdHAi1eZJbirm5pxzzjknm3PGOOecc4pyZjFo'
        'JrTmnHMSg2YpaCa05pxznsTmQWuqtOacc8Y5p4NxRhjnnHOatOZBajbW5pxzFrSmOWou'
        'xeaccyLl5kltLtXmnHPOOeecc84555xzqhenc3BOOOecc6L25lpuQhfnnHM+Gad7c0I4'
        '55xzzjnnnHPOOeecc4LQkFUAABAAAEEYNoZxpyBIn6OBGEWIacikB92jwyRoDHIKqUej'
        'o5FS6iCUVMZJKZ0gNGQVAAAIAAAhhBRSSCGFFFJIIYUUUoghhhhiyCmnnIIKKqmkoooy'
        'yiyzzDLLLLPMMuuws8467DDEEEMMrbQSS0211VhjrbnnnGsO0lpprbXWSimllFJKKQgN'
        'WQUAgAAAEAgZZJBBRiGFFFKIIaaccsopqKACQkNWAQCAAAACAAAAPMlzREd0REd0REd0'
        'REd0RMdzPEeUREmUREm0TMvUTE8VVdWVXVvWZd32bWEXdt33dd/3dePXhWFZlmVZlmVZ'
        'lmVZlmVZlmVZgtCQVQAACAAAgBBCCCGFFFJIIaUYY8wx56CTUEIgNGQVAAAIACAAAADA'
        'URzFcSRHciTJkixJkzRLszzN0zxN9ERRFE3TVEVXdEXdtEXZlE3XdE3ZdFVZtV1Ztm3Z'
        '1m1flm3f933f933f933f933f93UdCA1ZBQBIAADoSI6kSIqkSI7jOJIkAaEhqwAAGQAA'
        'AQAoiqM4juNIkiRJlqRJnuVZomZqpmd6qqgCoSGrAABAAAABAAAAAAAomuIppuIpouI5'
        'oiNKomVaoqZqriibsuu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6ruu6LhAa'
        'sgoAkAAA0JEcyZEcSZEUSZEcyQFCQ1YBADIAAAIAcAzHkBTJsSxL0zzN0zxN9ERP9ExP'
        'FV3RBUJDVgEAgAAAAgAAAAAAMCTDUixHczRJlFRLtVRNtVRLFVVPVVVVVVVVVVVVVVVV'
        'VVVVVVVVVVVVVVVVVVVVVVVVVVVVNU3TNE0gNGQlAAAEAMBijcHlICElJeXeEMIQk54x'
        'JiG1XiEEkZLeMQYVg54yogxy3kLjEIMeCA1ZEQBEAQAAxiDHEHPIOUepkxI556h0lBrn'
        'HKWOUmcpxZhizSiV2FKsjXOOUketo5RiLC12lFKNqcYCAAACHAAAAiyEQkNWBABRAACE'
        'MUgppBRijDmnnEOMKeeYc4Yx5hxzjjnnoHRSKuecdE5KxBhzjjmnnHNSOieVc05KJ6EA'
        'AIAABwCAAAuh0JAVAUCcAIBBkjxP8jRRlDRPFEVTdF1RNF3X8jzV9ExTVT3RVFVTVW3Z'
        'VFVZljzPND3TVFXPNFXVVFVZNlVVlkVV1W3TdXXbdFXdlm3b911bFnZRVW3dVF3bN1XX'
        '9l3Z9n1Z1nVj8jxV9UzTdT3TdGXVdW1bdV1d90xTlk3XlWXTdW3blWVdd2XZ9zXTdF3T'
        'VWXZdF3ZdmVXt11Z9n3TdYXflWVfV2VZGHZd94Vb15XldF3dV2VXN1ZZ9n1b14Xh1nVh'
        'mTxPVT3TdF3PNF1XdV1fV13X1jXTlGXTdW3ZVF1ZdmXZ911X1nXPNGXZdF3bNl1Xll1Z'
        '9n1XlnXddF1fV2VZ+FVX9nVZ15Xh1m3hN13X91VZ9oVXlnXh1nVhuXVdGD5V9X1TdoXh'
        'dGXf14XfWW5dOJbRdX1hlW3hWGVZOX7hWJbd95VldF1fWG3ZGFZZFoZf+J3l9n3jeHVd'
        'GW7d58y67wzH76T7ytPVbWOZfd1ZZl93juEYOr/w46mqr5uuKwynLAu/7evGs/u+soyu'
        '6/uqLAu/KtvCseu+8/y+sCyj7PrCasvCsNq2Mdy+biy/cBzLa+vKMeu+UbZ1fF94CsPz'
        'dHVdeWZdx/Z1dONHOH7KAACAAQcAgAATykChISsCgDgBAI8kiaJkWaIoWZYoiqbouqJo'
        'uq6kaaapaZ5pWppnmqZpqrIpmq4saZppWp5mmpqnmaZomq5rmqasiqYpy6ZqyrJpmrLs'
        'urJtu65s26JpyrJpmrJsmqYsu7Kr267s6rqkWaapeZ5pap5nmqZqyrJpmq6reZ5qep5o'
        'qp4oqqpqqqqtqqosW55nmproqaYniqpqqqatmqoqy6aq2rJpqrZsqqptu6rs+rJt67pp'
        'qrJtqqYtm6pq267s6rIs27ovaZppap5nmprnmaZpmrJsmqorW56nmp4oqqrmiaZqqqos'
        'm6aqypbnmaoniqrqiZ5rmqoqy6Zq2qppmrZsqqotm6Yqy65t+77ryrJuqqpsm6pq66Zq'
        'yrJsy77vyqruiqYpy6aq2rJpqrIt27Lvy7Ks+6JpyrJpqrJtqqouy7JtG7Ns+7pomrJt'
        'qqYtm6oq27It+7os27rvyq5vq6qs67It+7ru+q5w67owvLJs+6qs+ror27pv6zLb9n1E'
        '05RlUzVt21RVWXZl2fZl2/Z90TRtW1VVWzZN1bZlWfZ9WbZtYTRN2TZVVdZN1bRtWZZt'
        'YbZl4XZl2bdlW/Z115V1X9d949dl3ea6su3Lsq37qqv6tu77wnDrrvAKAAAYcAAACDCh'
        'DBQashIAiAIAAIxhjDEIjVLOOQehUco55yBkzkEIIZXMOQghlJI5B6GUlDLnIJSSUgih'
        'lJRaCyGUlFJrBQAAFDgAAATYoCmxOEChISsBgFQAAIPjWJbnmaJq2rJjSZ4niqqpqrbt'
        'SJbniaJpqqptW54niqapqq7r65rniaJpqqrr6rpomqapqq7ruroumqKpqqrrurKum6aq'
        'qq4ru7Ls66aqqqrryq4s+8Kquq4ry7Jt68Kwqq7ryrJs27Zv3Lqu677v+8KRreu6LvzC'
        'MQxHAQDgCQ4AQAU2rI5wUjQWWGjISgAgAwCAMAYhgxBCBiGEkFJKIaWUEgAAMOAAABBg'
        'QhkoNGQlABADAAAQASGDEEIIIYQQQgghhBBCCCGEEELnnHPOOeecc84JANiPcACQejAx'
        'MYWFhqwEAFIBAABjlFKKMecgRIw5xhh0EkqKGHOOMQelpFQ5ByGEVFrLrXIOQggptVRb'
        '5pyU1mKMOcbMOSkpxVZzzqGU1GKsueaaOymt1ZprzbmW1mrNNedccy6txZprzjXn3HLM'
        'Neecc845xpxzzjnnnHMBADgNDgCgBzasjnBSNBZYaMhKACAVAIBARinGnHMOOoQUY845'
        'ByGESCHGnHMOQggVY845Bx2EECrGHHMOQgghZM45ByGEEELInIMOOgghhNBBByGEEEIo'
        'pXMQQgghhBJKCCGEEEIIIYQOQgghhBBCCCGEEEIIoZQSQgghhFBCKCUUAABY4AAAEGDD'
        '6ggnRWOBhYasBACAAAAghyWolDNhkGPQY0OQctRMgxBTTnSmmJPaTMUUZA5EJ51EhlpQ'
        'tpfMAgAAIAgACDABBAYICr4QAmIMAEAQIjNEQmEVLDAogwaHeQDwABEhEQAkJijSLi6g'
        'ywAXdHHXgRCCEIQgFgdQQAIOTrjhiTc84QYn6BSVOggAAAAAAAMAeAAAOCiAiIjmKiwu'
        'MDI0Njg6PAIAAAAAwAUAPgAAjg8gIqK5CosLjAyNDY4OjwAAAAAAAAAAACAgIAAAAAAA'
        'EAAAACAgT2dnUwAErBQAAAAAAABFuV0XAgAAAMtYl7kIJiK6q6isq6psVcBw/qNHE0GN'
        'nWckE3ar25/oWbZ4SKH6cad//b8w/lb/nRbOX1RhZaV9Khek4j/c5c93becifg0slNsk'
        'pAnlW202C3duPiY6as0oGhAAAP+Jif9UXMzxgemifpg2Br1YAVYtKysFJgn0naLLvjb+'
        '+bxWt5mXxt+G8J32Wd/95uB0rd2cuhjjkx5OFiwnyUBW+nKz88l1JOy3r9zd5EM/FH16'
        'rCzxJJMGIz+5lx2uYjsuD3XIMOaIzNYfMdpIlRcrkY379uy7YR8m0LDUL5AVm/RlhcFx'
        'eSnkM6N760wh4HbhzQ6/+Y6JXnR4QNOSLOKixwpQsLLszJEFcunZQZX77QAeG8VAAAAA'
        'vLQnB7lxZMuIhgZWVpYsoUmgdm+2+xOO8PzWw/ub3pW88+vjabbwvPNkEl+X8ADjLdxz'
        'XtVJTm+Gs6LKmN64yVR5r4U9F0JC6sbvITbmu5QgHq9nw9sTar4xxQ65NVhnDiYcDhdc'
        'CdOrudpOVh4uHujdCC8B6f01mHTpjg56B/ItM3WIxHlMHGUB8ZxRrkKcE498sqvpJfbl'
        'rbkKtsP16+lRPAB+2uSwBwpQMIJf3F5Bpj0SBimwVlZW5kWSNFTqM9jjytlMjKmP/y4z'
        'fjc98Oc1mqPTrH1R45HGuDKHvk8x4swLJUukHOvSSL+vltpoVADLuqmwKwIvhFTN35iv'
        'ZWUbYlNjswynYhA7FAa35grPTBsoJBPsypeIpFkog9vK3W9tC5nbC5hq/Is2da8kJckp'
        '0SNvyfPhPdCaXdZFxYUDU02POtd9lcXwuwS+uSSAAVAA4L1ijdWdJwkcLRJrrcwXupIE'
        'A4ksGszM75RAvaP/xz2N3bPRyDa2HFD6bddkPmbLoHo7Gbfin52iL1Gxs5HP9NHawQ/H'
        'Dyde362gFg6QN2J91gP+8qwXD45Jnp2ZceV0cSFjD304o6zVXeAqdq9ruxTvevwm2cHu'
        '9qSM/IfwOPdCfo3uQwTCMaJres657rcfoj+zlwIOO2RbUG6lrseQy3RhrY4D/gjlcETg'
        'HQSMeK9T5Amyzafe6SE7QWAvVgqaJRH6tAr/OB8bvv845htPM8dzdEFPq15TeBSrhqxH'
        '2Nhwm6FP/P6M4bzk/Sh4aPQ3dS/zCpBT3wVWXFB3wRdDS2qQ50lU3lcWY8ZgN+9plLZX'
        'f42dd8c7kJZlvnLBJLuxc9LRZDXeh3UKq/Igy/pl+tke044w5son6NbYZNzhTlLG4CGL'
        'h/O8dvbiL6nWLzYBXjc1pr1xB31jYnqdxh5j7OncYOQ5SAdWpbwsiQYS+W8Sarav7VJr'
        'm/v5mb657sfdXYm5Y2cXr9HDjsFUYRba3VjeGytOMWuvtWftdcxOWexadNt48jvGG1DV'
        'A5cOBkBs+IcM1+LO25qeMc/dpQ6wPdEtF5IcWd+tvLJoSokmZVLswXqCSSkeuxi7WOHk'
        'ZI2t6vN2ompIP92fkUoDFzJ2TuwUvOIDkFLyCgA='),
}


def material(block):
    if block in (5, 17, 47, 54, 64):
        return 'wood'
    if block in (3, 13):
        return 'gravel'
    if block in (2, 18, 46, *THIN):
        return 'grass'
    if block == 12:
        return 'sand'
    if block == 19 or 21 <= block <= 36 or 55 <= block <= 59 or block in (ROPE, 53):
        return 'cloth'
    return 'stone'


def build_sounds():
    for name, data in SOUNDS.items():
        path = asset_path(f'audio/kbc_s_{name}.ogg')
        if not os.path.exists(path):
            write_file(f'audio/kbc_s_{name}.ogg', base64.b64decode(data))


def play(block, volume):
    play_named(f'kbc_s_{material(block)}{random.randrange(2)}', volume)


def play_named(name, volume):
    volume *= cfg('tunes' if name == 'kbc_s_music' else 'volume') / 100
    try:
        bui.getsound(name).play(volume=volume)
    except Exception:
        logging.exception('kaboomcube: could not play %s', name)


def env(key, default):
    return babase.app.config.get('kaboomcube', {}).get(f'env_{key}', default)


def tint(key, default):
    value = env(key, None)
    return default if value is None else tuple(bytes.fromhex(value))


def sky_colors():
    sky, cloud = SKIES[cfg('sky')]
    return tint('skycol', sky), tint('cloudcol', cloud)


def cloud_texture():
    color = sky_colors()[1]
    return color_texture(f'kbc_cloud3_{bytes(color).hex()}', color)


def export_world(slot):
    stem = ''.join(c for c in world_name(slot)
                   if c.isalnum() or c in ' -_').strip() or f'level{slot}'
    path, i = os.path.join(map_folder(), f'{stem}.cw'), 2
    while os.path.exists(path):
        path, i = os.path.join(map_folder(), f'{stem}-{i}.cw'), i + 1
    with open(world_path(slot), 'rb') as f:
        data = f.read()
    with open(path, 'wb') as f:
        f.write(data)
    return os.path.basename(path)


def edge_level():
    return max(2, min(HEIGHT, env('edgelevel', HEIGHT // 2)))


def map_folder():
    path = asset_path('kbc_maps')
    os.makedirs(path, exist_ok=True)
    return path


def dat_read(data):
    if data[:4] != b'\x27\x1b\xb7\x88':
        raise ValueError('not a Minecraft Classic .dat map')

    def text(at):
        n = struct.unpack_from('>H', data, at)[0]
        return data[at + 2:at + 2 + n].decode('utf-8', 'replace'), at + 2 + n

    if data[4] == 1:
        at = text(text(5)[1])[1] + 8
        side, length, height = struct.unpack_from('>3H', data, at)
        blocks = data[at + 6:at + 6 + side * height * length]
        spawn = {'X': side // 2, 'Y': height * 3 // 4, 'Z': length // 2, 'H': 0}
    elif data[5:11] == b'\xac\xed\x00\x05sr':
        at = text(11)[1] + 9
        count = struct.unpack_from('>H', data, at)[0]
        at += 2
        fields = []
        for _ in range(count):
            kind = chr(data[at])
            name, at = text(at + 1)
            fields.append((kind, name))
            if kind in 'L[':
                at = text(at + 1)[1] if data[at] == 0x74 else at + 5
        if data[at:at + 2] != b'xp':
            raise ValueError('this .dat layout is not supported')
        at += 2
        forms = {'B': '>b', 'C': '>H', 'D': '>d', 'F': '>f', 'I': '>i',
                 'J': '>q', 'S': '>h', 'Z': '>?'}
        found = {}
        for kind, name in fields:
            if kind in forms:
                found[name] = struct.unpack_from(forms[kind], data, at)[0]
                at += struct.calcsize(forms[kind])
        side, length, height = (found[k] for k in ('width', 'height', 'depth'))
        volume = side * height * length
        mark = struct.pack('>i', volume)
        start = data.find(mark, at)
        while start >= 0 and start + 4 + volume > len(data):
            start = data.find(mark, start + 1)
        if start < 0:
            raise ValueError('no block data found')
        blocks = data[start + 4:start + 4 + volume]
        spawn = {'X': found.get('xSpawn', side // 2),
                 'Y': found.get('ySpawn', height * 3 // 4),
                 'Z': found.get('zSpawn', length // 2),
                 'H': int(found.get('rotSpawn', 0) * 256 / 360)}
    else:
        raise ValueError('this .dat version is not supported')
    return {'X': side, 'Y': height, 'Z': length, 'BlockArray': blocks,
            'Spawn': spawn}


def fit_world(blocks, size, spawn):
    side, height, length = size
    wide, deep = (min(128, max(16, (v + 7) // 8 * 8)) for v in (side, length))
    tall = 32 if height <= 32 else 64
    x0 = max(0, min(int(spawn[0]) - wide // 2, side - wide))
    z0 = max(0, min(int(spawn[2]) - deep // 2, length - deep))
    y0 = max(0, min(int(spawn[1]) - 32, height - tall))
    out = bytearray(wide * tall * deep)
    run = min(wide, side - x0)
    for y in range(min(tall, height - y0)):
        for z in range(min(deep, length - z0)):
            a = ((y + y0) * length + z + z0) * side + x0
            b = (y * deep + z) * wide
            out[b:b + run] = blocks[a:a + run]
    moved = tuple(max(0, min(limit - 1, int(v - off))) + 0.5 for v, off, limit
                  in zip(spawn, (x0, y0, z0), (wide, tall, deep)))
    return out, (wide, tall, deep), moved


def import_world(path, slot):
    if not path.lower().endswith('.fcm'):
        with open(path, 'rb') as f:
            data = gzip.decompress(f.read())
    if path.lower().endswith('.fcm'):
        with open(path, 'rb') as f:
            raw = f.read()
        magic, revision, side, height, length, x, y, z, heading = (
            struct.unpack_from('<IB3H3iB', raw))
        if magic != 0x0FC2AF40 or revision != 13:
            raise ValueError('not a version 3 .fcm map')
        data = zlib.decompressobj(-15).decompress(raw[79:])
        at = 0
        for _ in range(struct.unpack_from('<I', raw, 75)[0] * 3):
            at += 2 + struct.unpack_from('<H', data, at)[0]
        root = {'X': side, 'Y': height, 'Z': length,
                'BlockArray': data[at:at + side * height * length],
                'Spawn': {'X': x // 32, 'Y': y // 32, 'Z': z // 32,
                          'H': heading}}
    elif path.lower().endswith('.lvl'):
        magic, side, length, height, x, z, y, heading = struct.unpack_from(
            '<7HB', data)
        if magic != 1874:
            raise ValueError('not an MCGalaxy .lvl map')
        root = {'X': side, 'Y': height, 'Z': length,
                'BlockArray': data[18:18 + side * height * length],
                'Spawn': {'X': x, 'Y': y, 'Z': z, 'H': heading}}
    elif path.lower().endswith(('.dat', '.mine')):
        root = dat_read(data)
    else:
        n = struct.unpack_from('>H', data, 1)[0]
        root = nbt_read(data, 3 + n, 10)[0]
        if path.lower().endswith('.mclevel'):
            level = root['Map']
            x, y, z = level['Spawn']
            indev = bytearray(b if b <= 49 else 1 for b in range(256))
            indev[50], indev[51] = 0, 54
            root = {'X': level['Width'], 'Y': level['Height'],
                    'Z': level['Length'],
                    'BlockArray': level['Blocks'].translate(bytes(indev)),
                    'Spawn': {'X': x, 'Y': y, 'Z': z, 'H': 0}}
    side, height, length = root['X'], root['Y'], root['Z']
    if min(side, height, length) < 1:
        raise ValueError('empty map')
    if len(root['BlockArray']) != side * height * length:
        raise ValueError('block data is damaged')
    table = bytearray(b if b in BLOCKS or b == 0 else 1 for b in range(256))
    table[8], table[10] = WATER, LAVA
    world = bytearray(root['BlockArray']).translate(bytes(table))
    at = root['Spawn']
    world, size, spawn = fit_world(
        world, (side, height, length), (at['X'], at['Y'], at['Z']))
    yaw = math.radians(180 - (at['H'] % 256) * 360 / 256)
    save_world(world, spawn, yaw, slot, size)


def world_name(slot):
    return babase.app.config.get('kaboomcube', {}).get(f'name{slot}', '')


def nbt(kind, name, value):
    head = struct.pack('>BH', kind, len(name)) + name.encode()
    if kind == 1:
        return head + struct.pack('>b', value)
    if kind == 2:
        return head + struct.pack('>h', value)
    if kind == 7:
        return head + struct.pack('>i', len(value)) + bytes(value)
    if kind == 8:
        return head + struct.pack('>H', len(value)) + value.encode()
    return head + b''.join(nbt(*tag) for tag in value) + b'\0'


def nbt_read(data, at, kind):
    sizes = {1: '>b', 2: '>h', 3: '>i', 4: '>q', 5: '>f', 6: '>d'}
    if kind in sizes:
        form = sizes[kind]
        return (struct.unpack_from(form, data, at)[0],
                at + struct.calcsize(form))
    if kind == 8:
        n = struct.unpack_from('>H', data, at)[0]
        return data[at + 2:at + 2 + n].decode('utf-8', 'replace'), at + 2 + n
    if kind in (7, 11, 12):
        n = struct.unpack_from('>i', data, at)[0]
        n *= {7: 1, 11: 4, 12: 8}[kind]
        return data[at + 4:at + 4 + n], at + 4 + n
    if kind == 9:
        item, n = struct.unpack_from('>bi', data, at)
        at += 5
        out = []
        for _ in range(n):
            value, at = nbt_read(data, at, item)
            out.append(value)
        return out, at
    if kind != 10:
        raise ValueError('bad NBT tag')
    out = {}
    while data[at]:
        item, n = struct.unpack_from('>BH', data, at)
        name = data[at + 3:at + 3 + n].decode()
        out[name], at = nbt_read(data, at + 3 + n, item)
    return out, at + 1


def world_path(slot):
    name = 'world' if slot == 1 else f'world{slot}'
    return asset_path(f'kaboomcube/{name}.cw')


def save_world(world, spawn, yaw, slot, size=None):
    wide, high, deep = size or (WIDTH, HEIGHT, LENGTH)
    path = world_path(slot)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    x, y, z = (math.floor(v) for v in spawn)
    heading = int((180 - math.degrees(yaw)) * 256 / 360) % 256
    data = nbt(10, 'ClassicWorld', (
        (1, 'FormatVersion', 1), (8, 'Name', 'KaboomCube'),
        (7, 'UUID', bytes(16)), (2, 'X', wide), (2, 'Y', high),
        (2, 'Z', deep),
        (10, 'Spawn', ((2, 'X', x), (2, 'Y', y), (2, 'Z', z),
                       (1, 'H', (heading + 128) % 256 - 128), (1, 'P', 0))),
        (7, 'BlockArray', world), (10, 'Metadata', ())))
    with open(path + '.tmp', 'wb') as f:
        f.write(gzip.compress(data, 1))
    os.replace(path + '.tmp', path)


def load_world(slot):
    path = world_path(slot)
    try:
        with open(path, 'rb') as f:
            data = gzip.decompress(f.read())
        n = struct.unpack_from('>H', data, 1)[0]
        root = nbt_read(data, 3 + n, 10)[0]
        side, height, length = root['X'], root['Y'], root['Z']
        if (any(v % CHUNK or not 16 <= v <= 128 for v in (side, length))
                or height not in HEIGHTS
                or len(root['BlockArray']) != side * height * length):
            raise ValueError('unsupported world size')
        set_size(side, height, length)
        at = root['Spawn']
        yaw = math.radians(180 - (at['H'] % 256) * 360 / 256)
        return (bytearray(root['BlockArray']),
                (at['X'] + 0.5, float(at['Y']), at['Z'] + 0.5), yaw)
    except FileNotFoundError:
        return None
    except Exception:
        logging.exception('kaboomcube: could not load world')
        os.replace(path, path + '.bad')
        return None


SKIN = ((186, 140, 105), (52, 160, 160), (62, 70, 150), (70, 48, 30),
        (240, 240, 240), (60, 80, 160), (80, 80, 85), (140, 95, 70),
        (80, 130, 70), (90, 180, 80), (30, 50, 30), (205, 205, 200),
        (235, 160, 160), (225, 220, 205), (245, 245, 245), (235, 180, 40))
MODELS = ('humanoid', 'chibi', 'giant', 'sitting', 'head', 'zombie',
          'skeleton', 'creeper', 'pig', 'sheep', 'chicken', 'spider')


def player_texture():
    px = [list(SKIN) for _ in range(16)]
    write_file('textures/kbc_skin2.ktx', ktx(px))
    write_file('textures/kbc_skin2.dds', dds(px))
    return bs.gettexture('kbc_skin2')


def model_parts(shape, swing, tilt):
    parts = []

    def add(low, high, color, pivot=(0, 0), angle=0.0):
        parts.append((low, high, color, pivot, angle))

    def head(y, color, z=0, half=4, eye=5):
        pivot, front = (y, z), z + half
        add((-half, y, z - half), (half, y + half * 2, front), color,
            pivot, tilt)
        for x in (-half + 1, half - 3):
            add((x, y + half - 1, front), (x + 2, y + half, front + 0.1),
                eye, pivot, tilt)

    if shape in ('pig', 'sheep'):
        hide = 12 if shape == 'pig' else 14
        leg = 6 if shape == 'pig' else 12
        add((-5, leg, -8), (5, leg + 8, 8), hide)
        head(leg + 4, hide if shape == 'pig' else 0, 10)
        for x in (-5, 1):
            for z, way in ((-6, 1), (6, -1)):
                if x > 0:
                    way = -way
                add((x, 0, z - 2), (x + 4, leg, z + 2),
                    hide if shape == 'pig' else 13, (leg, z), swing * way)
    elif shape == 'chicken':
        add((-3, 5, -4), (3, 11, 4), 14)
        head(9, 14, 4, 2, 6)
        add((-2, 10, 6), (2, 12, 8), 15, (9, 4), tilt)
        for x, way in ((-4, -1), (3, 1)):
            add((x, 6, -3), (x + 1, 10, 3), 13)
            add((x // 2, 0, -1), (x // 2 + 1, 5, 0), 15, (5, 0), swing * way)
    elif shape == 'spider':
        add((-5, 4, -12), (5, 12, -1), 6)
        add((-3, 5, -1), (3, 11, 3), 3)
        head(4, 6, 7, 4, 7)
        for z in (-2, 0, 2, 4):
            lift = swing * (2 if z % 4 else -2)
            for x in (-14, 3):
                add((x, 6 + lift, z - 1), (x + 11, 8 + lift, z), 3)
    elif shape == 'creeper':
        add((-4, 6, -2), (4, 18, 2), 9)
        head(18, 9, eye=10)
        add((-2, 19, 4), (2, 22, 4.1), 10, (18, 0), tilt)
        for x in (-4, 0):
            for z, way in ((-4, 1), (4, -1)):
                if x:
                    way = -way
                add((x, 0, z - 2), (x + 4, 6, z + 2), 8, (6, z), swing * way)
    elif shape == 'head':
        head(0, 0)
        add((-4.2, 6, -4.2), (4.2, 8.2, 4.2), 3, (0, 0), tilt)
    else:
        bone = shape == 'skeleton'
        skin = 8 if shape == 'zombie' else 13 if bone else 0
        shirt, pants = (13, 13) if bone else (1, 2)
        head(24, skin, eye=10 if shape in ('zombie', 'skeleton') else 5)
        if shape not in ('zombie', 'skeleton'):
            add((-4.2, 30, -4.2), (4.2, 32.2, 4.2), 3, (24, 0), tilt)
            add((-4.2, 25, -4.2), (4.2, 30, -2), 3, (24, 0), tilt)
        add((-4, 12, -2), (4, 24, 2), shirt)
        thin = 1 if bone else 0
        for x, way in ((-8, 1), (4, -1)):
            turn = swing * way
            if shape in ('zombie', 'skeleton'):
                turn -= math.pi / 2
            x += (2 if x < 0 else 0) * thin
            add((x, 12, -2 + thin), (x + 4 - 2 * thin, 24, 2 - thin), skin,
                (22, 0), turn)
        for x, way in ((-4, -1), (0, 1)):
            turn = -math.pi / 2 if shape == 'sitting' else swing * way
            add((x + thin, 0, -2 + thin), (x + 4 - thin, 12, 2 - thin),
                pants, (12, 0), turn)
    return parts


SKINNED = None


def skin_folder():
    path = asset_path('kbc_skins')
    os.makedirs(path, exist_ok=True)
    return path


def load_skin():
    global SKINNED
    SKINNED = None
    name = babase.app.config.get('kaboomcube', {}).get('skin', '')
    if name == '-':
        return
    try:
        if name:
            with open(os.path.join(skin_folder(), name), 'rb') as f:
                data = f.read()
        else:
            data = find_pack('char.png')
        if not data:
            return
        rows = read_png(data)
        high = len(rows)
        if len(rows[0]) != 64 or high not in (32, 64):
            raise ValueError('skin must be 64x32 or 64x64')
        hat = [rows[y][x] for y in range(16) for x in range(32, 64)]
        if len(set(hat)) > 1:
            for y in range(16):
                for x in range(32):
                    if rows[y][x + 32][3] > 127:
                        rows[y][x] = rows[y][x + 32]
        px = [[tuple(p[:3]) for p in row] for row in rows]
        px += [[(0, 0, 0)] * 64 for _ in range(64 - high)]
        texture = 'kbc_skin_' + hashlib.sha256(data).hexdigest()[:8]
        write_file(f'textures/{texture}.ktx', ktx(px))
        write_file(f'textures/{texture}.dds', dds(px))
        SKINNED = texture, high == 64
    except Exception:
        logging.exception('kaboomcube: bad skin')
        bui.screenmessage('Skin not supported', color=(1, 0, 0))


def skin_box(low, high, pivot, modern):
    size = tuple(round(b - a) for a, b in zip(low, high))
    left = low[0] >= 0
    if size == (8, 8, 8):
        return (0, 0), size, False
    if size == (8, 12, 4):
        return (16, 16), size, False
    if size != (4, 12, 4):
        return None
    if pivot == 22:
        origin = (32, 48) if left and modern else (40, 16)
    else:
        origin = (16, 48) if left and modern else (0, 16)
    return origin, size, left and not modern


def skin_uv(box, axis, side, t):
    (u, v), (w, h, d), mirror = box
    a, b, c = t
    if mirror:
        a, c = 1 - a, c
        if axis == 0:
            side, c = 1 - side, 1 - c
    if axis == 2:
        x, wide, across = (u + d, w, a) if side else (u + 2 * d + w, w, 1 - a)
        y, tall, down = v + d, h, 1 - b
    elif axis == 0:
        x, wide, across = (u + d + w, d, 1 - c) if side else (u, d, c)
        y, tall, down = v + d, h, 1 - b
    else:
        x, wide, across = (u + d, w, a) if side else (u + d + w, w, a)
        y, tall, down = v, d, c if side else 1 - c
    return ((x + 0.05 + across * (wide - 0.1)) / 64,
            (y + 0.05 + down * (tall - 0.1)) / 64)


def model_block():
    block = babase.app.config.get('kaboomcube', {}).get('mblock')
    return block if block in BLOCKS else None


def model_scale():
    size = babase.app.config.get('kaboomcube', {}).get('mscale')
    return size if isinstance(size, float) and 0.25 <= size <= 2.0 else 1.0


BODIES = {'humanoid': (0.3, 1.8, 1.62), 'zombie': (0.3, 1.8, 1.62),
          'skeleton': (0.25, 1.75, 1.62), 'creeper': (0.25, 1.62, 1.375),
          'pig': (0.44, 0.9, 0.75), 'sheep': (0.31, 1.4, 1.25),
          'chicken': (0.25, 1.0, 0.875), 'spider': (0.47, 0.75, 0.5),
          'sitting': (0.3, 1.17, 1.0), 'chibi': (0.2, 1.1, 0.875),
          'giant': (0.47, 3.5, 3.25), 'head': (0.25, 0.5, 0.375)}


def body_size():
    block, scale = model_block(), model_scale()
    if block is None:
        half, tall, sight = BODIES[cfg('shape')]
    else:
        tall = TALL.get(block, 1.0)
        half, sight = 0.47, tall / 2
    return (max(0.15, min(0.47, half * scale)), max(0.25, tall * scale),
            max(0.2, sight * scale))


def block_mesh(block, turn, scale):
    sin, cos = math.sin(turn), math.cos(turn)
    top, side, bottom = BLOCKS[block][1:4]
    high = TALL.get(block, 1.0)
    quads = []
    for normal, tile, shade, corners in (
            ((0, 1, 0), top, 3, ((0, 1, 1), (1, 1, 1), (1, 1, 0), (0, 1, 0))),
            ((0, -1, 0), bottom, 0,
             ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1))),
            ((0, 0, 1), side, 2, ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1))),
            ((0, 0, -1), side, 2,
             ((1, 0, 0), (0, 0, 0), (0, 1, 0), (1, 1, 0))),
            ((1, 0, 0), side, 1, ((1, 0, 1), (1, 0, 0), (1, 1, 0), (1, 1, 1))),
            ((-1, 0, 0), side, 1,
             ((0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0)))):
        cell = tile * 4 + shade
        col, row = cell % 16, cell // 16
        high_v = 0.98 - 0.96 * (high if not normal[1] else 1.0)
        uvs = tuple(((col + a) / 16, (row + b) / 32)
                    for a, b in ((0.02, 0.98), (0.98, 0.98),
                                 (0.98, high_v), (0.02, high_v)))
        points = []
        for x, y, z in corners:
            x, y, z = (x - 0.5) * scale, y * high * scale, (z - 0.5) * scale
            points.append((x * cos + z * sin, y, z * cos - x * sin))
        x, y, z = normal
        quads.append(((x * cos + z * sin, y, z * cos - x * sin), points, uvs))
    return bob(quads)


def player_mesh(shape, turn, swing, tilt, worn=None):
    sin, cos = math.sin(turn), math.cos(turn)
    size = (2.0 if shape == 'giant' else 1.0) * model_scale()
    drop = 10 if shape == 'sitting' else 0
    quads = []
    base = 'humanoid' if shape in ('chibi', 'giant') else shape
    for low, high, color, (py, pz), angle in model_parts(base, swing, tilt):
        box = None
        if worn and base in ('humanoid', 'head', 'sitting'):
            box = skin_box(low, high, py, worn[1])
            if box is None:
                continue
        if shape == 'chibi':
            if py == 24 and low[1] >= 24:
                low = (low[0], low[1] - 12, low[2])
                high = (high[0], high[1] - 12, high[2])
                py = 12
            else:
                low, high = ([v / 2 for v in p] for p in (low, high))
                py, pz = py / 2, pz / 2
        a, b = math.sin(angle), math.cos(angle)
        uv = (((color + 0.5) / 16, 0.5),) * 4
        for axis in range(3):
            for side in (0, 1):
                u, v = (axis + 1) % 3, (axis + 2) % 3
                corners = ((0, 0), (1, 0), (1, 1), (0, 1))
                if not side:
                    corners = corners[::-1]
                points, maps = [], []
                for i, j in corners:
                    p = [0, 0, 0]
                    p[axis] = (low, high)[side][axis]
                    p[u] = (low, high)[i][u]
                    p[v] = (low, high)[j][v]
                    x, y, z = p
                    if box:
                        t = [0, 0, 0]
                        t[axis], t[u], t[v] = side, i, j
                        maps.append(skin_uv(box, axis, side, t))
                    dy, dz = y - py, z - pz
                    y, z = py + dy * b - dz * a, pz + dz * b + dy * a
                    x, y, z = x * size, (y - drop) * size, z * size
                    points.append(((x * cos + z * sin) / 16, y / 16,
                                   (z * cos - x * sin) / 16))
                n = [0, 0, 0]
                n[axis] = 1 if side else -1
                x, y, z = n
                y, z = y * b - z * a, z * b + y * a
                quads.append(((x * cos + z * sin, y, z * cos - x * sin),
                              points, maps if box else uv))
    return bob(quads)


def outline_mesh(cell):
    faces = (
        ((1, 0, 0), ((1,0,1), (1,0,0), (1,1,0), (1,1,1))),
        ((-1, 0, 0), ((0,0,0), (0,0,1), (0,1,1), (0,1,0))),
        ((0, 1, 0), ((0,1,1), (1,1,1), (1,1,0), (0,1,0))),
        ((0, -1, 0), ((0,0,0), (1,0,0), (1,0,1), (0,0,1))),
        ((0, 0, 1), ((0,0,1), (1,0,1), (1,1,1), (0,1,1))),
        ((0, 0, -1), ((1,0,0), (0,0,0), (0,1,0), (1,1,0))))
    uvs = ((15.5 / 16, 15.5 / 32),) * 4
    low, high, half = -0.004, 1.004, 0.007
    quads = []
    for axis in range(3):
        for a in (low, high):
            for b in (low, high):
                mid = [a, b]
                mid.insert(axis, None)
                box = [(low - half, high + half) if m is None
                       else (m - half, m + half) for m in mid]
                for normal, corners in faces:
                    points = [tuple(cell[i] + box[i][c[i]] for i in range(3))
                              for c in corners]
                    quads.append((normal, points, uvs))
    return bob(quads)


def tile_art(tile, base, rng):
    seeds = [(rng.randrange(16), rng.randrange(16), rng.uniform(0.75, 1.15))
             for _ in range(26 if tile == 11 else 13)]

    def stones(x, y):
        near = sorted(
            (min(abs(x - a), 16 - abs(x - a)) ** 2
             + min(abs(y - b), 16 - abs(y - b)) ** 2, k)
            for a, b, k in seeds)
        return near[0][1], near[1][0] - near[0][0] < 7

    blobs = [(rng.randrange(2, 14), rng.randrange(2, 14)) for _ in range(5)]
    edge = [rng.randrange(3, 6) for _ in range(16)]
    letters = ('111.1..1.111', '.1..11.1..1.', '.1..1.11..1.',
               '.1..1..1..1.')

    def texel(x, y):
        color, k = base, rng.uniform(0.92, 1.08)
        rim = x in (0, 15) or y in (0, 15)
        if tile in (0, 2, 8):
            k = rng.choice((0.85, 0.93, 1.0, 1.0, 1.08, 1.15))
        elif tile == 1:
            k = rng.choice((0.85, 0.95, 1.0, 1.1))
            if y < edge[x]:
                color = COLORS[0]
        elif tile == 3:
            k *= 1 + 0.09 * math.sin(x * 0.8 + (y // 3) * 2.1)
        elif tile in (4, 11, 23):
            shade, gap = stones(x, y)
            k *= shade * (0.62 if gap else 1)
            if tile == 23 and stones((x + 5) % 16, y)[0] < 0.95:
                color = (80, 130, 60)
        elif tile == 5:
            if y % 4 == 3 or x == (y // 4 * 7 + 3) % 16:
                k *= 0.65
        elif tile == 6:
            k *= (0.7, 1.0, 0.85, 1.12)[(x + (y // 5) % 2) % 4]
        elif tile == 7:
            ring = max(abs(x - 7.5), abs(y - 7.5))
            if ring > 6.5:
                color, k = COLORS[6], k * 0.8
            elif int(ring) % 2:
                k *= 0.75
        elif tile == 9:
            if y % 4 == 3 or (x + y // 4 % 2 * 4) % 8 == 7:
                color = (190, 180, 170)
        elif tile == 10:
            k = rng.choice((0.5, 0.75, 1.0, 1.5))
        elif tile in ORES:
            k *= 1 + 0.07 * math.sin(x * 0.8 + (y // 3) * 2.1)
            if any(abs(x - a) + abs(y - b) < 2 + (a % 2) for a, b in blobs):
                color, k = ORES[tile], rng.choice((0.8, 1.0, 1.2))
        elif tile == 15:
            if any(abs(x - a) + abs(y - b) < 2 for a, b, _ in seeds):
                k *= 0.6
        elif tile in (16, 17, 19):
            k = 1.15 if x == 0 or y == 0 else 0.7 if rim else k
        elif tile == 18:
            k *= 0.7 if y in (7, 15) else 1.1 if y in (0, 8) else 1
        elif tile == 20:
            if 5 <= y < 11:
                color, k = (230, 230, 230), 1.0
                if 6 <= y < 10 and 2 <= x < 14:
                    if letters[y - 6][x - 2] == '1':
                        color = (30, 30, 30)
            elif x % 4 == 3:
                k *= 0.7
        elif tile == 21:
            if (x % 5 - 2) ** 2 + (y % 5 - 2) ** 2 < 3:
                color = (60, 55, 50)
        elif tile == 22:
            if y % 8 not in (0, 7):
                if x % 3 == 2:
                    k *= 0.55
                else:
                    color = ((150, 40, 40), (50, 90, 150), (60, 120, 60),
                             (170, 140, 60))[(x // 3 + y // 8 * 2) % 4]
        elif tile == 24:
            k = rng.choice((0.7, 1.0, 1.0, 2.2))
        elif 25 <= tile < 41 or tile >= 58:
            k = rng.uniform(0.95, 1.05) * (0.9 if (x + y) % 4 == 0 else 1)
        elif tile == 55:
            k *= 0.8 if y in (3, 12) else 1.08 if y < 3 else 1
        elif tile == 56:
            shade, gap = stones(x, y)
            k *= shade
            if gap:
                color, k = (230, 110, 25), rng.uniform(0.85, 1.15)
        elif tile == 57:
            if y % 8 == 7 or x == (y // 8 * 8 + 7) % 16:
                k *= 0.65
            elif y % 8 == 0:
                k *= 1.12
        elif tile == 41:
            k = rng.choice((0.4, 0.75, 1.0, 1.15, 1.35))
        elif tile == 42:
            k = 1 + 0.16 * math.sin(
                (y + 2 * math.sin(x * math.pi / 4)) * math.pi / 4)
        elif tile == 43:
            k = 1 + 0.3 * math.sin(x * math.pi / 8 + 2 * math.sin(
                y * math.pi / 8)) + rng.uniform(-0.06, 0.06)
        elif tile == 44:
            if rim or x + y in (6, 7, 22):
                k = 1.1
        return color, k

    return [[texel(x, y) for x in range(16)] for y in range(16)]


CCTEX = {
    1: (1, 1, 1), 2: (0, 3, 2), 3: (2, 2, 2), 4: (16, 16, 16),
    5: (4, 4, 4), 6: (15, 15, 15), 7: (17, 17, 17), 9: (14, 14, 14),
    11: (30, 30, 30), 12: (18, 18, 18), 13: (19, 19, 19), 14: (32, 32, 32),
    15: (33, 33, 33), 16: (34, 34, 34), 17: (21, 20, 21), 18: (22, 22, 22),
    19: (48, 48, 48), 20: (49, 49, 49), 21: (64, 64, 64), 22: (65, 65, 65),
    23: (66, 66, 66), 24: (67, 67, 67), 25: (68, 68, 68), 26: (69, 69, 69),
    27: (70, 70, 70), 28: (71, 71, 71), 29: (72, 72, 72), 30: (73, 73, 73),
    31: (74, 74, 74), 32: (75, 75, 75), 33: (76, 76, 76), 34: (77, 77, 77),
    35: (78, 78, 78), 36: (79, 79, 79), 37: (13, 13, 13), 38: (12, 12, 12),
    39: (29, 29, 29), 40: (28, 28, 28), 41: (24, 40, 56), 42: (23, 39, 55),
    43: (6, 5, 6), 44: (6, 5, 6), 45: (7, 7, 7), 46: (9, 8, 10),
    47: (4, 35, 4), 48: (36, 36, 36), 49: (37, 37, 37), 52: (25, 41, 57),
    55: (80, 80, 80), 56: (81, 81, 81), 57: (82, 82, 82), 58: (83, 83, 83),
    59: (84, 84, 84), 62: (86, 86, 86), 65: (52, 52, 52),
    50: (16, 16, 16), 51: (11, 11, 11), 53: (50, 50, 50), 54: (38, 38, 38),
    60: (51, 51, 51), 61: (54, 54, 54), 63: (26, 42, 58), 64: (53, 53, 53),
}
PACK = {}


def read_png(data):
    at, idat, palette, clear = 8, b'', b'', b''
    while at < len(data):
        size = struct.unpack_from('>I', data, at)[0]
        kind, body = data[at + 4:at + 8], data[at + 8:at + 8 + size]
        at += size + 12
        if kind == b'IHDR':
            wide, high, depth, color, _, _, lace = struct.unpack('>IIBBBBB', body)
        elif kind == b'PLTE':
            palette = body
        elif kind == b'tRNS':
            clear = body
        elif kind == b'IDAT':
            idat += body
    if lace or depth > 8:
        raise ValueError('unsupported png')
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color]
    stride, step = (wide * channels * depth + 7) // 8, max(1, channels * depth // 8)
    raw, last, out, at = zlib.decompress(idat), bytearray(stride), [], 0
    for _ in range(high):
        mode, line = raw[at], bytearray(raw[at + 1:at + 1 + stride])
        at += stride + 1
        for i in range(stride):
            a = line[i - step] if i >= step else 0
            b, c = last[i], last[i - step] if i >= step else 0
            if mode == 1:
                add = a
            elif mode == 2:
                add = b
            elif mode == 3:
                add = (a + b) // 2
            elif mode == 4:
                p = a + b - c
                add = min((a, b, c), key=lambda v: abs(p - v))
            else:
                break
            line[i] = (line[i] + add) & 255
        last = line
        values = line
        if depth < 8:
            values = [line[i * depth // 8] >> (8 - depth - i * depth % 8)
                      & ((1 << depth) - 1) for i in range(wide * channels)]
        row = []
        for x in range(wide):
            v = values[x * channels:(x + 1) * channels]
            if color == 3:
                k = v[0]
                row.append((*palette[k * 3:k * 3 + 3],
                            clear[k] if k < len(clear) else 255))
            elif color in (0, 4):
                g = v[0] * 255 // ((1 << depth) - 1)
                row.append((g, g, g, v[1] if color == 4 else 255))
            else:
                row.append((*v[:3], v[3] if color == 6 else 255))
        out.append(row)
    return out


def pack_folder():
    path = asset_path('kbc_texpacks')
    os.makedirs(path, exist_ok=True)
    return path


def find_pack(member='terrain.png'):
    chosen = babase.app.config.get('kaboomcube', {}).get('texpack', '')
    if chosen == '-':
        return None
    paths = [asset_path('kbc_texpack.zip'), asset_path('kbc_terrain.png')]
    if chosen:
        paths.insert(0, os.path.join(pack_folder(), chosen))
    for path in paths:
        try:
            if path.lower().endswith('.zip'):
                with zipfile.ZipFile(path) as z:
                    return z.read(member)
            if member != 'terrain.png':
                continue
            with open(path, 'rb') as f:
                return f.read()
        except (FileNotFoundError, KeyError):
            pass
        except Exception:
            logging.exception('kaboomcube: could not open %s', path)
    return None


def pack_tiles(data):
    px = read_png(data)
    size = len(px[0]) // 16
    if not size:
        raise ValueError('terrain.png too small')
    tiles = {}
    for block, sources in CCTEX.items():
        targets = BLOCKS[block][1:]
        if block in CROSS:
            targets = (CROSS[block],) * 3
        for tile, cc in zip(targets, sources):
            if tile not in tiles:
                top, left = cc // 16 * size, cc % 16 * size
                tiles[tile] = [[px[top + y * size // 16][left + x * size // 16]
                                for x in range(16)] for y in range(16)]
    return tiles


def alpha_at(tile, x, y):
    if tile in PACK:
        return PACK[tile][y][x][3]
    if tile == 42:
        return 165
    if tile == 41:
        return 0 if y * 16 + x in HOLES else 255
    if tile == 44:
        edge = x in (0, 15) or y in (0, 15) or x + y in (6, 7, 22)
        return 255 if edge else 0
    if tile == 67:
        return 170
    if tile in SPRITE_TILES:
        rows = SPRITES[SPRITE_TILES.index(tile)]
        return 0 if rows[y // 2][x // 2] == '.' else 255
    return 255


def sprite_art(rows):
    main = INKS[next(c for row in rows for c in row if c != '.')]
    return [[(INKS.get(rows[y // 2][x // 2], main), 1.0)
             for x in range(16)] for y in range(16)]


def paint_tile(px, tile, art, roll=0):
    sun = tint('suncol', (255, 255, 255))
    for shade, light in enumerate((0.5, 0.6, 0.8, 1.0)):
        r, col = divmod(tile * 4 + shade, 16)
        for y in range(16):
            for x in range(16):
                color, k = art[(y + roll) % 16][x]
                px[r * 16 + y][col * 16 + x] = (*(
                    min(255, int(v * k * light * s / 255))
                    for v, s in zip(color, sun)),
                    alpha_at(tile, x, (y + roll) % 16))


def new_art(tile, rng):
    def texel(x, y):
        k = rng.uniform(0.92, 1.06)
        if tile == 66:
            return (238, 244, 250), k
        if tile == 67:
            return (150, 190, 240), 1.15 if (x + y) % 11 == 0 else k
        if tile == 68:
            seam = x % 8 == 0 or y % 8 == 0
            return (200, 195, 185), 0.65 if seam else k
        if tile == 69:
            return (222, 218, 205), (0.75, 1.0, 1.08, 0.9)[x % 4] * k
        if tile == 70:
            ring = max(abs(x - 7.5), abs(y - 7.5))
            return (222, 218, 205), 0.75 if int(ring) in (3, 7) else k
        frame = x < 2 or x > 13 or y < 2 or y > 13
        brace = abs(x - y) < 2
        return (170, 125, 70), 0.6 if frame else 1.15 if brace else k

    return [[texel(x, y) for x in range(16)] for y in range(16)]


def build_atlas():
    global ATLAS, ICON, CUBE, PACK
    data = find_pack()
    tag = hashlib.sha256(data).hexdigest()[:6] if data else ''
    sun = env('suncol', None)
    tag += f'_{sun}' if sun else ''
    ATLAS, ICON = f'kbc_atlas6{tag}', f'kbc_icon1{tag}'
    CUBE, PACK = f'kbc_cube2{tag}', {}
    names = [f'{ATLAS}_{i}' for i in range(4)]
    tiles = sorted({info[2] for info in BLOCKS.values()})
    icons = [f'{ICON}_{tile}' for tile in tiles]
    if all(os.path.exists(asset_path(f'textures/{n}.{kind}'))
           for n in names + icons + [f'{CUBE}_{b}' for b in BLOCKS]
           for kind in ('ktx', 'dds')):
        return
    rng = random.Random(1)
    px = [[(0, 0, 0, 255)] * 256 for _ in range(512)]
    colors = COLORS + tuple(c for _, c in WOOL) + EXTRA
    arts = {tile: tile_art(tile, base, rng)
            for tile, base in enumerate(colors)}
    for i, rows in enumerate(SPRITES):
        arts[SPRITE_TILES[i]] = sprite_art(rows)
    for tile in range(66, 72):
        arts[tile] = new_art(tile, rng)
    for i, color in enumerate(NEWER):
        arts[55 + i] = tile_art(55 + i, color, rng)
    if data:
        try:
            PACK = pack_tiles(data)
        except Exception:
            logging.exception('kaboomcube: bad texture pack')
            bui.screenmessage('Texture pack not supported', color=(1, 0, 0))
        for tile, rows in PACK.items():
            arts[tile] = [[(p[:3], 1.0) for p in row] for row in rows]
    for tile, art in arts.items():
        paint_tile(px, tile, art)
    for i, name in enumerate(names):
        for liquid in (42, 43):
            paint_tile(px, liquid, arts[liquid], i * 4)
        write_file(f'textures/{name}.ktx', ktx_alpha(px))
        write_file(f'textures/{name}.dds', dds_alpha(px))
    for tile, name in zip(tiles, icons):
        icon = [[tuple(min(255, int(v * k)) for v in color)
                 for color, k in row] for row in arts[tile]]
        write_file(f'textures/{name}.ktx', ktx(icon))
        write_file(f'textures/{name}.dds', dds(icon))
    for block, info in BLOCKS.items():
        if block in CROSS:
            tile = CROSS[block]
            cube = [[(*arts[tile][y // 2][x // 2][0],
                      alpha_at(tile, x // 2, y // 2))
                     for x in range(32)] for y in range(32)]
        else:
            cube = cube_icon(block, arts[info[1]], arts[info[2]])
        write_file(f'textures/{CUBE}_{block}.ktx', ktx_alpha(cube))
        write_file(f'textures/{CUBE}_{block}.dds', dds_alpha(cube))


def sheet(cells, y, tile, down=False):
    cell = tile * 4 + 3
    u, v = cell % 16, cell // 16
    uvs = tuple(((u + a) / 16, (v + b) / 32)
                for a, b in ((0.02, 0.98), (0.98, 0.98),
                             (0.98, 0.02), (0.02, 0.02)))
    quads = []
    for x, z, size in cells:
        far, wide = z + size, x + size
        quads.append(((0, 1, 0), ((x, y, far), (wide, y, far),
                                  (wide, y, z), (x, y, z)), uvs))
        if down:
            quads.append(((0, -1, 0), ((x, y, z), (wide, y, z),
                                       (wide, y, far), (x, y, far)), uvs))
    return bob(quads)


def ocean_mesh():
    cells = [(x, z, 8) for x in range(-128, WIDTH + 128, 8)
             for z in range(-128, LENGTH + 128, 8)
             if not (0 <= x < WIDTH and 0 <= z < LENGTH)]
    block = env('edgeblock', WATER)
    return sheet(cells, edge_level() - 0.02, BLOCKS[block][1])


def edge_mesh():
    rim = max(0, min(HEIGHT, edge_level() + env('sidesoffset', -2)))
    cell = BLOCKS[env('sidesblock', 7)][2] * 4
    quads = []

    def quad(shade, normal, corners):
        at = cell + shade
        uvs = tuple(((at % 16 + a) / 16, (at // 16 + b) / 32)
                    for a, b in ((0.02, 0.98), (0.98, 0.98),
                                 (0.98, 0.02), (0.02, 0.02)))
        quads.append((normal, corners, uvs))

    for x in range(-128, WIDTH + 128, 8):
        for z in range(-128, LENGTH + 128, 8):
            if 0 <= x < WIDTH and 0 <= z < LENGTH:
                continue
            quad(3, (0, 1, 0), ((x, rim, z + 8), (x + 8, rim, z + 8),
                                (x + 8, rim, z), (x, rim, z)))
    for y in range(0, rim, 2):
        top = min(y + 2, rim)
        for a in range(0, LENGTH, 2):
            b = a + 2
            quad(1, (-1, 0, 0), ((0, y, a), (0, y, b),
                                 (0, top, b), (0, top, a)))
            quad(1, (1, 0, 0), ((WIDTH, y, b), (WIDTH, y, a),
                                (WIDTH, top, a), (WIDTH, top, b)))
        for a in range(0, WIDTH, 2):
            b = a + 2
            quad(2, (0, 0, 1), ((a, y, LENGTH), (b, y, LENGTH),
                                (b, top, LENGTH), (a, top, LENGTH)))
            quad(2, (0, 0, -1), ((b, y, 0), (a, y, 0),
                                 (a, top, 0), (b, top, 0)))
    return bob(quads)


def sky_mesh():
    lo, x1, z1, bottom, top = -160, WIDTH + 160, LENGTH + 160, -32, HEIGHT + 120
    uvs = ((0.4, 0.6), (0.6, 0.6), (0.6, 0.4), (0.4, 0.4))
    return bob([(normal, corners, uvs) for normal, corners in (
        ((0, -1, 0), ((lo, top, lo), (x1, top, lo), (x1, top, z1), (lo, top, z1))),
        ((1, 0, 0), ((lo, bottom, z1), (lo, bottom, lo), (lo, top, lo), (lo, top, z1))),
        ((-1, 0, 0), ((x1, bottom, lo), (x1, bottom, z1), (x1, top, z1), (x1, top, lo))),
        ((0, 0, 1), ((lo, bottom, lo), (x1, bottom, lo), (x1, top, lo), (lo, top, lo))),
        ((0, 0, -1), ((x1, bottom, z1), (lo, bottom, z1), (lo, top, z1), (x1, top, z1))))])


def color_texture(name, color):
    px = [[color] * 16 for _ in range(16)]
    write_file(f'textures/{name}.ktx', ktx(px))
    write_file(f'textures/{name}.dds', dds(px))
    return bs.gettexture(name)


def sky_texture():
    color = sky_colors()[0]
    return color_texture(f'kbc_sky3_{bytes(color).hex()}', color)


def rain_textures(kind):
    rng = random.Random(3)
    drops = set()
    if kind == 'Rainy':
        color = (90, 120, 230, 190)
        for _ in range(16):
            x, y = rng.randrange(32), rng.randrange(32)
            drops.update((x, (y + i) % 32) for i in range(5))
    else:
        color = (245, 248, 255, 235)
        for _ in range(20):
            x, y = rng.randrange(31), rng.randrange(32)
            drops.update((x + i, (y + j) % 32) for i in (0, 1) for j in (0, 1))
    textures = []
    for frame in range(4):
        px = [[color if (x, (y - frame * 8) % 32) in drops
               else (*color[:3], 0) for x in range(32)] for y in range(32)]
        name = f'kbc_{kind.lower()}1_{frame}'
        write_file(f'textures/{name}.ktx', ktx_alpha(px))
        write_file(f'textures/{name}.dds', dds_alpha(px))
        textures.append(bs.gettexture(name))
    return textures


def rain_mesh(world, px, py, pz):
    layer = WIDTH * LENGTH
    uvs = ((0.0, 1.0), (1.0, 1.0), (1.0, 0.0), (0.0, 0.0))
    quads = []
    for dx in range(-6, 7):
        for dz in range(-6, 7):
            if (dx + dz) % 2 == 0 or dx * dx + dz * dz > 40:
                continue
            x, z = px + dx, pz + dz
            low = 0
            if 0 <= x < WIDTH and 0 <= z < LENGTH:
                low = next((y + 1 for y in range(HEIGHT - 1, -1, -1)
                            if world[y * layer + z * WIDTH + x]), 0)
            else:
                low = edge_level()
            size = math.hypot(dx, dz)
            tx, tz = -dz / size * 0.5, dx / size * 0.5
            cx, cz = x + 0.5, z + 0.5
            normal = (-dx / size, 0, -dz / size)
            for y in range(max(low, py - 6), py + 12, 3):
                quads.append((normal, (
                    (cx - tx, y, cz - tz), (cx + tx, y, cz + tz),
                    (cx + tx, y + 3, cz + tz), (cx - tx, y + 3, cz - tz)), uvs))
    return bob(quads) if quads else None


def sky_node():
    return bs.newnode('terrain', attrs={
        'mesh': bs.getmesh(mesh_file('kbc_rs', sky_mesh())), 'lighting': False,
        'color_texture': sky_texture()})


def cloud_mesh():
    rng = random.Random(7)
    filled = set()
    for _ in range(90):
        cx, cz = rng.randrange(-20, 30), rng.randrange(-20, 30)
        for _ in range(rng.randrange(4, 14)):
            filled.add((cx, cz))
            cx += rng.randrange(-1, 2)
            cz += rng.randrange(-1, 2)
    return sheet([(x * 6, z * 6, 6) for x, z in sorted(filled)],
                 env('cloudheight', HEIGHT + 2), 40, True)


def load_native():
    try:
        import ctypes as c
        import tempfile

        with open(asset_path(LIBNAME), 'rb') as f:
            data = f.read()
        path = os.path.join(
            tempfile.gettempdir(),
            f'libkbc_{hashlib.sha256(data).hexdigest()[:12]}.so')
        with open(path, 'wb') as f:
            f.write(data)
        lib = c.CDLL(path)
        if lib.kbc_shapes() != 41:
            return None
        lib.kbc_chunk.argtypes = (
            [c.c_void_p] + [c.c_int] * 7
            + [c.c_char_p, c.c_void_p, c.c_int, c.c_int, c.c_int])
        lib.kbc_chunk.restype = c.c_int
        table = bytearray(256 * 3)
        for block, info in BLOCKS.items():
            table[block * 3:block * 3 + 3] = bytes(info[1:])
        table = bytes(table)
        lib.kbc_generate.argtypes = [c.c_void_p] + [c.c_int] * 4
        lib.kbc_generate.restype = c.c_int
        cap = 16 + 16383 * 108
        out = (c.c_uint8 * cap)()

        def mesh(world, x, y, z, layer, order):
            src = (c.c_uint8 * len(world)).from_buffer(world)
            size = lib.kbc_chunk(src, WIDTH, HEIGHT, LENGTH, x, y, z, CHUNK,
                                 table, out, cap, layer, order)
            if size < 0:
                raise ValueError('chunk too big')
            return c.string_at(out, size) if size else None

        def generate(seed):
            world = bytearray(WIDTH * HEIGHT * LENGTH)
            dst = (c.c_uint8 * len(world)).from_buffer(world)
            if not lib.kbc_generate(dst, WIDTH, HEIGHT, LENGTH, seed):
                raise MemoryError('could not generate level')
            del dst
            return world

        mesh.generate = generate
        lib.kbc_fancy.argtypes = [c.c_int]
        mesh.fancy = lib.kbc_fancy
        return mesh
    except FileNotFoundError:
        return None
    except Exception:
        logging.exception('kaboomcube: could not load %s', LIBNAME)
        return None


def set_size(side, height=32, length=None):
    global WIDTH, HEIGHT, LENGTH
    WIDTH, LENGTH = side, length or side
    HEIGHT = height


def flat_world():
    layer, ground = WIDTH * LENGTH, HEIGHT // 2
    world = bytearray(layer * HEIGHT)
    world[:layer * (ground - 1)] = bytes([3]) * (layer * (ground - 1))
    world[layer * (ground - 1):layer * ground] = bytes([2]) * layer
    return world


def seed_number(text):
    if not text:
        return random.randrange(-2 ** 31, 2 ** 31)
    try:
        value = int(text)
    except ValueError:
        value = 0
        for char in text:
            value = value * 31 + ord(char)
    return (value + 2 ** 31) % 2 ** 32 - 2 ** 31


def find_spawn(world):
    layer = WIDTH * LENGTH
    columns = sorted(
        ((x, z) for z in range(2, LENGTH - 2) for x in range(2, WIDTH - 2)),
        key=lambda p: abs(p[0] - WIDTH // 2) + abs(p[1] - LENGTH // 2))
    for x, z in columns:
        y = HEIGHT - 1
        while y > 0 and world[y * layer + z * WIDTH + x] in SOFT:
            if world[y * layer + z * WIDTH + x] in DELAY:
                break
            y -= 1
        if world[y * layer + z * WIDTH + x] in (2, 12):
            return x + 0.5, float(y + 1), z + 0.5
    return WIDTH / 2 + 0.5, float(HEIGHT - 1), LENGTH / 2 + 0.5


class GameViewer(bui.Viewer):
    def __init__(self, mesher):
        build_atlas()
        build_sounds()
        build_ui()
        self.walked = self.walked_from = 0.0
        self.sway = self.sway_from = 0.0
        self.stepped, self.stepped_at = 0.0, 0.0
        self.hand_shown = None
        self.marks, self.repeat, self.filling = None, False, None
        self.swap = None
        self.chat, self.jumped_at, self.on_fly = [], 0.0, None
        self.typed = []
        self.leaves = None
        self.was_wet, self.splashed_at = True, 0.0
        self.tune_at = time.perf_counter() + 5.0
        self.cubes, self.on_icons = cfg('cubes'), None
        folder = asset_path('meshes')
        if os.path.isdir(folder):
            for name in os.listdir(folder):
                if name.startswith('kbc_r'):
                    os.remove(os.path.join(folder, name))
        self.mesher = mesher
        self.size = bui.get_virtual_screen_size()
        self.slot = cfg('slot')
        self.world = flat_world()
        self.vel = [0.0, 0.0, 0.0]
        self.grounded, self.fly = True, False
        self.noclip = False
        self.half, self.tall, self.sight = body_size()
        self.load()
        self.frames, self.counted = 0, time.perf_counter()
        self.dirty, self.saved_at = False, time.perf_counter()
        self.ring = self.fill = self.on_pick = self.tint = None
        self.on_slot = self.label = None
        self.under = 0
        self.stale, self.pending = set(), set()
        self.flows = {kind: collections.deque() for kind in DELAY}
        self.ticks = 0
        self.next_mesh = 0.0
        self.sponges = set()
        self._find_sponges()
        self.cross_parts = []
        self.third, self.hidden = 0, False
        self.body, self.posed = None, None
        self.shade = None
        self.noclip = self.speed = self.zoom = False
        self.up = self.down = self.tapped = self.auto = False
        self.pressed = self.spare = False
        self.move = [0.0, 0.0]
        self.touch = None
        self.block, self.picking = 1, False
        self.nodes = {}
        self.cuts, self.orders = {}, {}
        self.spot, self.resort, self.full = None, False, False
        self.liquid = set()
        self.ocean = self.clouds = None
        self.rain = self.rain_at = None
        self.rain_kind, self.rain_frames = None, []
        self.edge = None
        self.view, self.column = cfg('view'), None
        self.done, self.stream = set(), []
        self.step = 0
        self.root, self.bits = None, []
        self.outline = self.aim = None
        self.hand, self.hand_at = None, (0.0, 0.0)
        self.shown, self.swung = None, 0.0
        self.queue = self._chunks()
        self.label = self.thumb = None
        self.acc, self.last = 0.0, time.perf_counter()
        self.sv = bs.SceneViewer(256, 256)
        with self.sv.context:
            bs.newnode('globals')
            self.sky = sky_node()
            self.ocean = self._scenery('kbc_re', ocean_mesh())
            self.ocean.opacity = CLEAR
            self.edge = self._scenery('kbc_rb', edge_mesh())
        self.built = WIDTH, HEIGHT, LENGTH
        self.apply()
        self._camera()
        self.timer = babase.DisplayTimer(
            0.0001, bui.WeakCallStrict(self._frame), repeat=True)

    @property
    def source(self):
        return self.sv.source

    def wants_presses(self):
        return True

    def shutdown(self):
        self.timer = None
        self.save()
        self.sv.shutdown()

    def _chunks(self):
        keys = [(x, y, z) for x in range(WIDTH // CHUNK)
                for y in range(HEIGHT // CHUNK)
                for z in range(LENGTH // CHUNK)]
        keys.sort(reverse=True, key=lambda k: math.dist(
            [(v + 0.5) * CHUNK for v in k], self.pos))
        return [k for k in keys if self._near(k)]

    def _near(self, key, extra=0):
        return not self.view or math.hypot(
            (key[0] + 0.5) * CHUNK - self.pos[0],
            (key[2] + 0.5) * CHUNK - self.pos[2]) <= self.view + extra

    def _drop(self, key):
        self.done.discard(key)
        self.liquid.discard(key)
        node = self.nodes.pop(key, None)
        if node is not None:
            node.delete()
        self._drop_cut(key)

    def _drop_cut(self, key):
        self.orders.pop(key, None)
        cut = self.cuts.pop(key, None)
        if cut is not None:
            cut[0].delete()

    def _order(self, key):
        eye = self._eye()
        return sum(1 << i for i in range(3)
                   if eye[i] < (key[i] + 0.5) * CHUNK)

    def _cut_node(self, mesh):
        return bs.newnode('terrain', attrs={
            'mesh': mesh, 'lighting': False, 'opacity': CLEAR,
            'color_texture': self._texture()})

    def _distance(self, key):
        return math.dist([(v + 0.5) * CHUNK for v in key], self._eye())

    def _sort(self):
        spot = tuple(math.floor(v / CHUNK) for v in self._eye())
        if spot != self.spot:
            self.full = self.full or self.spot is None
            self.spot, self.resort = spot, True
            for key, order in self.orders.items():
                if (self._distance(key) <= SORT_RANGE
                        and self._order(key) != order):
                    self.stale.add(key)
        if not self.resort or self.stream:
            return
        self.resort = False
        reach = math.inf if self.full else SORT_RANGE
        self.full = False
        near = [k for k in self.cuts if self._distance(k) <= reach]
        near.sort(key=self._distance, reverse=True)
        with self.sv.context:
            for key in near:
                node, mesh = self.cuts[key]
                node.delete()
                self.cuts[key] = self._cut_node(mesh), mesh

    def _follow(self, now):
        column = (math.floor(self.pos[0] / CHUNK),
                  math.floor(self.pos[2] / CHUNK))
        if column != self.column:
            self.column = column
            with self.sv.context:
                for key in [k for k in self.done
                            if not self._near(k, CHUNK)]:
                    self._drop(key)
            self.stream = [k for k in self._chunks() if k not in self.done]
        until = now + 0.004
        while self.stream:
            key = self.stream.pop()
            if key not in self.done:
                self._mesh(key)
            if time.perf_counter() >= until:
                break

    def load(self):
        set_size(SIZES['Normal'])
        self.yaw, self.pitch = 0.0, -0.3
        self.goal = None
        saved = load_world(self.slot)
        self.spawn = (WIDTH / 2 + 0.5, float(HEIGHT // 2), LENGTH / 2 + 0.5)
        if saved:
            self.world[:], self.spawn, self.yaw = saved
        else:
            self.world[:] = flat_world()
        self.spawn_yaw = self.yaw
        self.pos, self.prev = list(self.spawn), list(self.spawn)
        self.hotbar = list(HOTBAR)
        self.bars, self.bar = [list(HOTBAR) for _ in range(9)], 0
        self.fly = False
        data = babase.app.config.get('kaboomcube', {})
        try:
            player = data.get(f'player{self.slot}')
            if player:
                pos = [float(v) for v in player['pos']]
                if not self._tops(pos):
                    self.pos, self.prev = pos, list(pos)
                self.yaw, self.pitch = player['yaw'], player['pitch']
                self.fly = player['fly']
                self.hotbar = [b if b in BLOCKS else 1
                               for b in player['hotbar']][:9]
                if 'bars' in player:
                    self.bars = [[b if b in BLOCKS else 1 for b in bar][:9]
                                 for bar in player['bars']][:9]
                    self.bar = player['bar'] % len(self.bars)
        except Exception:
            logging.exception('kaboomcube: could not restore player')

    def remember(self):
        data = dict(babase.app.config.get('kaboomcube', {}))
        self.bars[self.bar] = list(self.hotbar)
        data[f'player{self.slot}'] = {
            'bars': [list(bar) for bar in self.bars], 'bar': self.bar,
            'pos': list(self.pos), 'yaw': self.yaw, 'pitch': self.pitch,
            'fly': self.fly, 'hotbar': list(self.hotbar)}
        babase.app.config['kaboomcube'] = data
        babase.app.config.commit()

    def _resize(self):
        if self.built == (WIDTH, HEIGHT, LENGTH):
            return
        self.built = WIDTH, HEIGHT, LENGTH
        with self.sv.context:
            for node in (*self.nodes.values(),
                         *(cut[0] for cut in self.cuts.values()),
                         self.outline, self.ocean, self.edge, self.sky,
                         self.rain):
                if node is not None:
                    node.delete()
            self.rain = self.rain_at = None
            self.sky = sky_node()
            self.ocean = self._scenery('kbc_re', ocean_mesh())
            self.ocean.opacity = CLEAR
            self.edge = self._scenery('kbc_rb', edge_mesh())
            if self.clouds is not None:
                self.clouds.delete()
                self.clouds = self._clouds()
        self.nodes.clear()
        self.cuts.clear()
        self.orders.clear()
        self.spot = None
        self.liquid.clear()
        self.outline = self.aim = None

    def _reset(self):
        self._resize()
        self.pending.clear()
        self.stale.clear()
        self._find_sponges()
        for queue in self.flows.values():
            queue.clear()
        with self.sv.context:
            for key in [k for k in {*self.nodes, *self.cuts}
                        if not self._near(k)]:
                self._drop(key)
        self.marks = None
        self.done.clear()
        self.stream, self.column = [], None
        self.queue = self._chunks()
        self.vel = [0.0, 0.0, 0.0]
        self.last = time.perf_counter()

    def save(self):
        self.saved_at = time.perf_counter()
        self.remember()
        if not self.dirty:
            return
        try:
            save_world(self.world, self.spawn, self.spawn_yaw, self.slot)
            self.dirty = False
        except Exception:
            logging.exception('kaboomcube: could not save world')

    def set_spawn(self):
        self.spawn, self.spawn_yaw = tuple(self.pos), self.yaw
        self.dirty = True
        self.save()

    def new_world(self, generated, size='Normal', seed='', height=32):
        set_size(SIZES[size], height)
        if generated:
            self.world[:] = self.mesher.generate(seed_number(seed))
            self.spawn = find_spawn(self.world)
        else:
            self.world[:] = flat_world()
            self.spawn = (WIDTH / 2 + 0.5, float(HEIGHT // 2),
                          LENGTH / 2 + 0.5)
        self.respawn()
        self._reset()
        self.dirty = True
        self.save()

    def apply(self):
        self._size()
        load_skin()
        self.cross, self.fov = cfg('crosshair'), cfg('fov')
        self.sens, self.autojump = cfg('look'), cfg('autojump')
        self.sounds, self.show_fps = cfg('sounds'), cfg('fps')
        self.bob = cfg('bob')
        self.physics, self.invert = cfg('physics'), cfg('invert')
        self.fov = 25.0 if self.zoom else self.fov
        self.reach, self.boost = cfg('reach'), cfg('boost')
        self.leap, self.double = LEAPS[cfg('jump')], cfg('double')
        self.step_up = 1.0 if cfg('climb') else 0.5
        self.liquids = cfg('liquids')
        self.pushback, self.slide = cfg('pushback'), cfg('slide')
        self.smooth = cfg('smooth')
        self.tap_does, self.hold_does = cfg('tap'), cfg('hold')
        if not self.smooth:
            self.goal = None
        if cfg('cubes') != self.cubes:
            self.cubes, self.shown = cfg('cubes'), None
            if self.on_icons is not None:
                self.on_icons()
        if cfg('slot') != self.slot:
            self.save()
            self.slot = cfg('slot')
            self.load()
            self.dirty = False
            self._reset()
            if self.on_slot is not None:
                self.on_slot()
        self.anim = cfg('anim')
        if cfg('leaves') != self.leaves:
            changed, self.leaves = self.leaves is not None, cfg('leaves')
            self.mesher.fancy(self.leaves)
            if changed:
                self._reset()
        if cfg('view') != self.view:
            self.view, self.column = cfg('view'), None
        with self.sv.context:
            self.sky.color_texture = sky_texture()
            if self.clouds is not None:
                self.clouds.color_texture = cloud_texture()
            if cfg('clouds') and self.clouds is None:
                self.clouds = self._clouds()
            elif not cfg('clouds') and self.clouds is not None:
                self.clouds.delete()
                self.clouds = None
        if (not self.show_fps and self.label is not None
                and self.label.exists() and not self.queue):
            bui.textwidget(edit=self.label, text='')
        self.overlay()

    def overlay(self):
        if self.hand is not None and self.hand.exists():
            seen = cfg('hand') and not self.hidden and not self.third
            bui.imagewidget(edit=self.hand, opacity=1.0 if seen else 0.0)
        shown = self.cross and not self.hidden and self.third != 2
        for part in self.cross_parts:
            if part.exists():
                bui.imagewidget(edit=part, opacity=0.8 if shown else 0.0)


    def set_pack(self, name):
        data = dict(babase.app.config.get('kaboomcube', {}))
        data['texpack'] = name
        babase.app.config['kaboomcube'] = data
        babase.app.config.commit()
        self.retexture()

    def retexture(self):
        build_atlas()
        with self.sv.context:
            load_skin()
            texture = self._texture()
            for node in (*self.nodes.values(),
                         *(cut[0] for cut in self.cuts.values()),
                         self.outline, self.ocean, self.edge):
                if node is not None:
                    node.color_texture = texture
        self.shown = None
        if self.on_icons is not None:
            self.on_icons()

    def _surroundings(self):
        with self.sv.context:
            self.ocean.delete()
            self.edge.delete()
            self.ocean = self._scenery('kbc_re', ocean_mesh())
            self.ocean.opacity = CLEAR
            self.edge = self._scenery('kbc_rb', edge_mesh())
            if self.clouds is not None:
                self.clouds.delete()
                self.clouds = self._clouds()
        self.rain_at = None
        self.spot = None

    def _environment(self, args):
        words = [a.lower() for a in args]
        usage = ('/env day|sunset|night|overcast|reset',
                 '/env cloudheight|edgelevel number',
                 '/env edgeblock|sidesblock block',
                 '/env skycol|cloudcol|suncol hex|default',
                 '/env sidesoffset n, weatherspeed percent')
        key = words[0] if words else ''
        keys = ('cloudheight', 'edgelevel', 'edgeblock', 'sidesblock',
                'skycol', 'cloudcol', 'suncol', 'sidesoffset',
                'weatherspeed')
        value = None
        if key.title() in OPTIONS['sky'][1]:
            put_cfg('sky', key.title())
            put_cfg('env_skycol', None)
            put_cfg('env_cloudcol', None)
            self.apply()
            self.say(f'Sky set to {key}')
            return
        if key in keys[:2] and len(words) == 2 and words[1].isdecimal():
            low, high = (0, HEIGHT + 100) if key == keys[0] else (2, HEIGHT)
            value = max(low, min(high, int(words[1])))
        elif (key in keys[7:] and len(words) == 2
                and words[1].removeprefix('-').isdecimal()):
            low, high = (-HEIGHT, HEIGHT) if key == keys[7] else (10, 500)
            value = max(low, min(high, int(words[1])))
        elif key in keys[4:7] and len(words) == 2:
            code = words[1].lstrip('#')
            if code == 'default':
                value = code
            elif len(code) == 6 and all(c in '0123456789abcdef' for c in code):
                value = code
        elif key in keys[2:4]:
            block = self._named(words[1:])
            if block in BLOCKS and block not in CROSS and block not in TALL:
                value = block
        if value is None and key != 'reset':
            for line in usage:
                self.say(line)
            return
        data = dict(babase.app.config.get('kaboomcube', {}))
        sun = data.get('env_suncol')
        if key == 'reset':
            for name in keys:
                data.pop(f'env_{name}', None)
        elif value == 'default':
            data.pop(f'env_{key}', None)
        else:
            data[f'env_{key}'] = value
        babase.app.config['kaboomcube'] = data
        babase.app.config.commit()
        if data.get('env_suncol') != sun:
            self.retexture()
        self._surroundings()
        with self.sv.context:
            self.sky.color_texture = sky_texture()
        self.say('Environment reset' if key == 'reset' else f'{key} changed')

    def get(self, x, y, z):
        if y >= HEIGHT:
            return 0
        if not (0 <= x < WIDTH and y >= 0 and 0 <= z < LENGTH):
            return 1
        return self.world[(y * LENGTH + z) * WIDTH + x]

    def _texture(self):
        return bs.gettexture(f'{ATLAS}_{self.step}')

    def _scenery(self, prefix, data):
        return bs.newnode('terrain', attrs={
            'mesh': bs.getmesh(mesh_file(prefix, data)), 'lighting': False,
            'color_texture': self._texture()})

    def _clouds(self):
        node = self._scenery('kbc_rc', cloud_mesh())
        node.color_texture = cloud_texture()
        return node

    def _weather(self, now):
        kind = cfg('weather')
        if kind != self.rain_kind:
            self.rain_kind, self.rain_at = kind, None
            with self.sv.context:
                if self.rain is not None:
                    self.rain.delete()
                    self.rain = None
                self.rain_frames = (
                    [] if kind == 'Sunny' else rain_textures(kind))
        if kind == 'Sunny':
            return
        at = tuple(math.floor(v) for v in self.pos)
        frame = int(now * (12 if kind == 'Rainy' else 4)
                    * env('weatherspeed', 100) / 100) % 4
        with self.sv.context:
            if at != self.rain_at:
                self.rain_at = at
                if self.rain is not None:
                    self.rain.delete()
                    self.rain = None
                data = rain_mesh(self.world, *at)
                if data is not None:
                    self.rain = bs.newnode('terrain', attrs={
                        'mesh': bs.getmesh(mesh_file('kbc_rw', data)),
                        'lighting': False, 'opacity': CLEAR,
                        'color_texture': self.rain_frames[frame]})
            if self.rain is not None:
                self.rain.color_texture = self.rain_frames[frame]

    def _animate(self, step):
        self.step = step
        with self.sv.context:
            texture = self._texture()
            self.ocean.color_texture = texture
            for key in self.liquid:
                if key in self.nodes:
                    self.nodes[key].color_texture = texture
                if key in self.cuts:
                    self.cuts[key][0].color_texture = texture

    def _wet(self, key):
        x0, y0, z0 = (k * CHUNK for k in key)
        for y in range(y0, min(y0 + CHUNK, HEIGHT)):
            for z in range(z0, min(z0 + CHUNK, LENGTH)):
                start = (y * LENGTH + z) * WIDTH + x0
                row = self.world[start:start + CHUNK]
                if WATER in row or LAVA in row:
                    return True
        return False

    def _mesh(self, key):
        if not self._near(key, CHUNK):
            with self.sv.context:
                self._drop(key)
            return
        self.done.add(key)
        if self._wet(key):
            self.liquid.add(key)
        else:
            self.liquid.discard(key)
        at = [k * CHUNK for k in key]
        data = self.mesher(self.world, *at, 0, 0)
        order = self._order(key)
        clear = self.mesher(self.world, *at, 1, order)
        node = self.nodes.get(key)
        with self.sv.context:
            if data is None:
                if node is not None:
                    node.delete()
                    del self.nodes[key]
            else:
                mesh = bs.getmesh(mesh_file('kbc_r', data))
                if node is None:
                    self.nodes[key] = bs.newnode('terrain', attrs={
                        'mesh': mesh, 'lighting': False,
                        'color_texture': self._texture()})
                else:
                    node.mesh = mesh
            if clear is None:
                self._drop_cut(key)
                return
            mesh = bs.getmesh(mesh_file('kbc_r', clear))
            self.orders[key] = order
            if key in self.cuts:
                self.cuts[key][0].mesh = mesh
                self.cuts[key] = self.cuts[key][0], mesh
            else:
                self.cuts[key] = self._cut_node(mesh), mesh
                self.resort = True

    def _find_sponges(self):
        self.sponges.clear()
        at = self.world.find(19)
        while at >= 0:
            y, rest = divmod(at, WIDTH * LENGTH)
            z, x = divmod(rest, WIDTH)
            self.sponges.add((x, y, z))
            at = self.world.find(19, at + 1)

    def set_block(self, cell, block):
        waiting, self.stale = self.stale, set()
        old = self.get(*cell)
        self._put(cell, block)
        self.rain_at = None
        if self.sounds:
            if block or old:
                play(block or old, 0.6)
        if block == 46 and self.physics:
            self._explode(cell)
        elif block == 19 and self.physics:
            for near in self._around(cell, 2):
                if self.get(*near) == WATER:
                    self._put(near, 0)
        elif block == WATER and self.physics and self._sponged(cell):
            self._put(cell, 0)
        if old == 19:
            for near in self._around(cell, 3):
                self._wake(near)
        self._spread(cell)
        mine, self.stale = self.stale, waiting
        if len(mine) <= 8:
            self.stale -= mine
            for key in mine:
                self._mesh(key)
        else:
            self.stale |= mine

    def _put(self, cell, block):
        x, y, z = cell
        self.world[(y * LENGTH + z) * WIDTH + x] = block
        self.dirty = True
        if block == 19:
            self.sponges.add(cell)
        else:
            self.sponges.discard(cell)
        self.stale.add(tuple(v // CHUNK for v in cell))
        for axis, size in enumerate((WIDTH, HEIGHT, LENGTH)):
            for step in (-1, 1):
                near = list(cell)
                near[axis] += step
                if 0 <= near[axis] < size:
                    self.stale.add(tuple(v // CHUNK for v in near))

    def _around(self, cell, r):
        x, y, z = cell
        for a in range(x - r, x + r + 1):
            for b in range(y - r, y + r + 1):
                for c in range(z - r, z + r + 1):
                    if self._inside((a, b, c)):
                        yield a, b, c

    def _spread(self, cell):
        x, y, z = cell
        for near in (cell, (x + 1, y, z), (x - 1, y, z), (x, y + 1, z),
                     (x, y - 1, z), (x, y, z + 1), (x, y, z - 1)):
            self._wake(near)

    def _wake(self, cell):
        if not self.physics or not self._inside(cell):
            return
        block = self.get(*cell)
        if block in THIN:
            if self.get(cell[0], cell[1] - 1, cell[2]) in SOFT:
                self._put(cell, 0)
        elif block in DELAY:
            if cell not in self.pending:
                self.pending.add(cell)
                self.flows[block].append((self.ticks + DELAY[block], cell))
        elif block in (12, 13):
            x, y, z = cell
            low = y
            while low > 0 and self.get(x, low - 1, z) in PASS:
                low -= 1
            if low != y:
                self._put(cell, 0)
                self._put((x, low, z), block)
                self._spread(cell)

    def _sponged(self, cell):
        return any(max(abs(a - b) for a, b in zip(cell, sponge)) <= 2
                   for sponge in self.sponges)

    def _explode(self, cell):
        self._put(cell, 0)
        for near in self._around(cell, 4):
            if (math.dist(near, cell) <= 4
                    and self.get(*near) not in (0, *BLASTPROOF)):
                self._put(near, 0)
        for near in self._around(cell, 5):
            self._wake(near)
        if self.sounds:
            bui.getsound('explosion01').play(volume=cfg('volume') / 100)

    def _settled(self, start, kind):
        seen, todo = {start}, [start]
        while todo:
            x, y, z = todo.pop()
            for near in ((x + 1, y, z), (x - 1, y, z),
                         (x, y, z + 1), (x, y, z - 1)):
                if near in seen or not self._inside(near):
                    continue
                block = self.get(*near)
                if not block or len(seen) > 200:
                    return False
                if block == kind:
                    seen.add(near)
                    todo.append(near)
        return True

    def _physics(self):
        if not self.physics:
            return
        self.ticks += 1
        for kind, queue in self.flows.items():
            for _ in range(min(120, len(queue))):
                if queue[0][0] > self.ticks:
                    break
                cell = queue.popleft()[1]
                self.pending.discard(cell)
                if self.get(*cell) != kind:
                    continue
                x, y, z = cell
                sides = ((x + 1, y, z), (x - 1, y, z),
                         (x, y, z + 1), (x, y, z - 1))
                below = self.get(x, y - 1, z)
                level = below not in SOFT and below != kind
                if below == kind:
                    level = self._settled((x, y - 1, z), kind)
                    if not level and not all(self.get(*n) for n in sides):
                        self.pending.add(cell)
                        queue.append((self.ticks + DELAY[kind], cell))
                for near in (*sides, (x, y - 1, z)):
                    if not self._inside(near):
                        continue
                    there = self.get(*near)
                    if there in DELAY and there != kind:
                        self._put(near, 1)
                    elif (not there and (near[1] < y or level)
                          and not (kind == WATER and self._sponged(near))):
                        self._put(near, kind)
                        self._spread(near)
        for _ in range(min(400, WIDTH * HEIGHT * LENGTH * 3 // 4096)):
            x, y, z = (random.randrange(n) for n in (WIDTH, HEIGHT, LENGTH))
            block = self.get(x, y, z)
            if block in (2, 3):
                lit = self._lit(x, y, z)
                if lit != (block == 2):
                    self._put((x, y, z), 2 if lit else 3)
            elif block in THIN:
                soil = self.get(x, y - 1, z)
                if block >= 39:
                    if self._lit(x, y, z) or soil not in (1, 4):
                        self._put((x, y, z), 0)
                elif not self._lit(x, y, z) or soil not in (2, 3):
                    self._put((x, y, z), 0)
                elif block == 6:
                    self._grow(x, y, z)

    def _lit(self, x, y, z):
        return all(self.get(x, a, z) in (0, GLASS, ROPE, 54, *THIN)
                   for a in range(y + 1, HEIGHT))

    def _grow(self, x, y, z):
        tall = random.randrange(5, 8)
        space = [(x + a, y + b, z + c) for b in range(1, tall + 1)
                 for a in range(-2, 3) for c in range(-2, 3)
                 if b >= tall - 3 or a == c == 0]
        if y + tall >= HEIGHT or not all(
                self._inside(n) and not self.get(*n) for n in space):
            return
        for level in range(tall - 3, tall + 1):
            r = 2 if level < tall - 1 else 1
            for a in range(-r, r + 1):
                for c in range(-r, r + 1):
                    corner = abs(a) == r and abs(c) == r
                    if corner and (level == tall or random.random() < 0.5):
                        continue
                    self._put((x + a, y + level, z + c), 18)
        for b in range(tall):
            self._put((x, y + b, z), 17)
        self._put((x, y - 1, z), 3)

    def _lift(self):
        if self.noclip or not self._tops(self.pos):
            return
        pos = list(self.pos)
        while self._tops(pos) and pos[1] < HEIGHT + 8:
            pos[1] = math.floor(pos[1]) + 1.0001
        self.pos, self.prev = pos, list(pos)

    def _size(self):
        size = body_size()
        if size != (self.half, self.tall, self.sight):
            self.half, self.tall, self.sight = size
            self._lift()

    def _overlaps(self, p):
        for x in range(math.floor(p[0] - self.half),
                       math.floor(p[0] + self.half) + 1):
            for y in range(math.floor(p[1]), math.floor(p[1] + self.tall) + 1):
                for z in range(math.floor(p[2] - self.half),
                               math.floor(p[2] + self.half) + 1):
                    yield x, y, z

    def _tops(self, p):
        tops = []
        for cell in self._overlaps(p):
            block = self.get(*cell)
            if block in SOFT:
                continue
            top = cell[1] + TALL.get(block, 1.0)
            if p[1] < top:
                tops.append(top)
        return tops

    def _slide(self, axis, amount):
        if not amount:
            return False
        p = list(self.pos)
        p[axis] += amount
        tops = self._tops(p)
        if not tops:
            self.pos = p
            return False
        if axis != 1 and self.grounded and max(tops) - p[1] <= self.step_up:
            p[1] = max(tops) + 0.0001
            if not self._tops(p):
                self.pos = p
                return False
        if axis == 1 and amount < 0:
            self.pos[1] = max(tops) + 0.0001
        elif amount > 0:
            high = self.tall if axis == 1 else self.half
            self.pos[axis] = math.floor(p[axis] + high) - high - 0.0001
        else:
            self.pos[axis] = math.floor(p[axis] - self.half) + 1.0001 + self.half
        return True

    def respawn(self):
        self.pos, self.prev = list(self.spawn), list(self.spawn)
        self.vel = [0.0, 0.0, 0.0]
        self._lift()

    def _tick(self):
        self.prev = list(self.pos)
        vel = self.vel
        side, ahead = self.move[0] * 0.98, self.move[1] * 0.98
        floating = self.fly or self.noclip
        boost = 1 + self.boost * self.speed
        hor = (1.6 if floating else 1.0) * boost
        ver = max(1.0, (8 if floating else 1) * boost / 5)
        rise = self.up - self.down
        jump = self.up or self.tapped or self.auto
        leaping, self.pressed = self.pressed, False
        self.tapped = self.auto = False
        self.spare = self.spare or self.grounded
        wet = not floating and self.get(
            math.floor(self.pos[0]), math.floor(self.pos[1] + 0.4),
            math.floor(self.pos[2])) in DELAY
        rope = not floating and any(
            self.get(*cell) == ROPE for cell in self._overlaps(self.pos))
        icy = not floating and self.grounded and self.get(
            math.floor(self.pos[0]), math.floor(self.pos[1] - 0.05),
            math.floor(self.pos[2])) == ICE
        now = time.perf_counter()
        moving = math.hypot(vel[0], vel[2]) > 0.03 or jump
        if (self.sounds and wet and now - self.splashed_at > 0.3
                and (not self.was_wet
                     or moving and now - self.splashed_at > 0.8)):
            play_named(f'kbc_s_splash{random.randrange(2)}',
                       0.2 if self.was_wet else 0.6)
            self.splashed_at = now
        self.was_wet = wet
        if wet:
            if jump:
                vel[1] += 0.04
        elif rope:
            if jump:
                vel[1] += 0.06
        elif floating:
            vel[1] = 0.12 * rise * (1 + self.speed)
        elif jump and self.grounded:
            vel[1] = self.leap
        elif leaping and self.double and self.spare:
            vel[1], self.spare = self.leap, False
        length = math.hypot(side, ahead)
        if self.noclip and not self.slide and length <= 0.00001:
            vel[0] = vel[2] = 0.0
        if length > 0.00001:
            push = (0.02 if wet or icy else 0.1 if floating or self.grounded
                    else 0.02) * hor
            push /= max(1.0, length)
            sin, cos = math.sin(self.yaw), math.cos(self.yaw)
            vel[0] += (sin * ahead - cos * side) * push
            vel[2] += (cos * ahead + sin * side) * push
            flat = math.hypot(vel[0], vel[2])
            if floating and flat > 0.001:
                vel[1], ver = flat * rise, 1.0

        moves = (vel[0], vel[1] * ver, vel[2])
        fell, stood = vel[1], self.grounded
        hit = [False, False, False]
        if self.noclip:
            self.pos = [p + m for p, m in zip(self.pos, moves)]
        else:
            steps = int(max(map(abs, moves)) / 0.45) + 1
            for _ in range(steps):
                for axis in (1, 0, 2):
                    if not hit[axis]:
                        hit[axis] = self._slide(axis, moves[axis] / steps)
        self.grounded = hit[1] and moves[1] < 0
        self._walk(stood, fell)
        for axis in range(3):
            if hit[axis]:
                vel[axis] = 0.0
        vel[0] *= 0.91
        vel[1] = vel[1] * 0.98 - 0.08
        vel[2] *= 0.91
        if wet:
            vel[0] *= 0.88
            vel[1] = (vel[1] + 0.08) * 0.82 - 0.02
            vel[2] *= 0.88
            if (hit[0] or hit[2]) and (jump or self.autojump):
                vel[1] = 0.3
        elif rope:
            vel[0] *= 0.6
            vel[1] = (vel[1] + 0.08) * 0.85 - 0.034
            vel[2] *= 0.6
        elif self.grounded and not icy or self.fly:
            vel[0] *= 0.6
            vel[2] *= 0.6
        if (self.autojump and (hit[0] or hit[2]) and self.grounded
                and not floating):
            self.auto = True

    def _walk(self, stood, fell):
        moved = math.hypot(self.pos[0] - self.prev[0],
                           self.pos[2] - self.prev[2])
        walking = (self.grounded and not self.fly and not self.noclip
                   and moved > 0.02)
        self.walked_from, self.sway_from = self.walked, self.sway
        self.sway += ((1.0 if walking else 0.0) - self.sway) * 0.3
        if walking:
            self.walked += min(moved, 0.4)
        landed = self.grounded and not stood and fell < -0.3
        now = time.perf_counter()
        if (self.sounds and not self.noclip and now - self.stepped_at > 0.2
                and (landed or walking
                     and self.walked - self.stepped >= STRIDE)):
            x, y, z = self.pos
            under = self.get(math.floor(x), math.floor(y - 0.05),
                             math.floor(z))
            if under not in PASS:
                play(under, 0.35 if landed else 0.2)
                self.stepped, self.stepped_at = self.walked, now

    def _bob(self):
        if not self.bob:
            return 0.0, 0.0
        a = min(1.0, self.acc / TICK)
        walked = self.walked_from + (self.walked - self.walked_from) * a
        sway = self.sway_from + (self.sway - self.sway_from) * a
        phase = walked * math.pi / STRIDE
        return math.sin(phase) * sway, abs(math.cos(phase)) * sway

    def _eye(self):
        a = min(1.0, self.acc / TICK)
        x, y, z = (o + (n - o) * a for o, n in zip(self.prev, self.pos))
        return x, y + self.sight + self._bob()[1] * 0.08, z

    def _boom(self, eye, look):
        sign = -1 if self.third == 1 else 1
        far = 0.0
        clip = cfg('clip')
        for i in range(1, cfg('distance') * 10 + 1):
            point = [e + sign * i * 0.1 * v for e, v in zip(eye, look)]
            cells = (tuple(math.floor(p + o) for p, o in zip(point, off))
                     for off in ((0, 0, 0), (0.15, 0.15, 0.15),
                                 (-0.15, -0.15, -0.15)))
            if clip and any(self._inside(c) and self.get(*c) not in PASS
                            for c in cells):
                break
            far = i * 0.1
        return far, tuple(e + sign * far * v for e, v in zip(eye, look))

    def _model(self, eye):
        if not self.third or not cfg('model'):
            if self.body is not None:
                self.body.delete()
                self.body, self.posed = None, None
            return
        feet = (eye[0], eye[1] - self.sight - self._bob()[1] * 0.08, eye[2])
        step = math.tau / 32
        pose = (round(self.yaw / step) % 32,
                round(self._bob()[0] * 3) if self.bob else 0,
                max(-3, min(3, round(self.pitch / 0.3))), cfg('shape'),
                model_block(), model_scale(), ATLAS, SKINNED)
        with self.sv.context:
            if pose != self.posed:
                block = pose[4]
                if block is None:
                    data = player_mesh(pose[3], pose[0] * step,
                                       pose[1] * 0.25, pose[2] * -0.3, SKINNED)
                    if SKINNED and pose[3] in (
                            'humanoid', 'chibi', 'giant', 'sitting', 'head'):
                        texture = bs.gettexture(SKINNED[0])
                    else:
                        texture = player_texture()
                else:
                    data = block_mesh(block, pose[0] * step, pose[5])
                    texture = bs.gettexture(f'{ATLAS}_0')
                mesh = bs.getmesh(mesh_file('kbc_rm', data))
                if self.body is None:
                    self.body = bs.newnode('prop', attrs={
                        'mesh': mesh, 'body': 'sphere', 'body_scale': 0.1,
                        'mesh_scale': 1.0, 'shadow_size': 0.0,
                        'gravity_scale': 0.0, 'reflection_scale': (0, 0, 0),
                        'is_area_of_interest': False,
                        'color_texture': texture,
                        'position': feet})
                else:
                    self.body.mesh = mesh
                    self.body.color_texture = texture
                self.posed = pose
            self.body.position = feet
            self.body.velocity = (0.0, 0.0, 0.0)

    def _shadow(self, eye):
        spot = None
        if cfg('shadow'):
            x, z = math.floor(eye[0]), math.floor(eye[2])
            feet = eye[1] - self.sight - self._bob()[1] * 0.08
            if 0 <= x < WIDTH and 0 <= z < LENGTH:
                for y in range(min(HEIGHT - 1, math.floor(feet + 0.01)),
                               -1, -1):
                    block = self.get(x, y, z)
                    top = y + TALL.get(block, 1.0)
                    if (block not in SOFT or block == 53) and top <= feet + 0.1:
                        spot = (eye[0], top + 0.02, eye[2])
                        break
        if spot is None:
            if self.shade is not None:
                self.shade.delete()
                self.shade = None
            return
        size = [self.half * 2.9]
        if self.shade is None:
            with self.sv.context:
                self.shade = bs.newnode('locator', attrs={
                    'shape': 'circle', 'position': spot, 'size': size,
                    'color': (0, 0, 0), 'opacity': 0.4,
                    'draw_beauty': True, 'additive': False})
        else:
            self.shade.position = spot
            self.shade.size = size

    def _camera(self):
        eye, cp = self._eye(), math.cos(self.pitch)
        look = (math.sin(self.yaw) * cp, math.sin(self.pitch),
                math.cos(self.yaw) * cp)
        spot, target = eye, tuple(e + v for e, v in zip(eye, look))
        if self.third:
            far, spot = self._boom(eye, look)
            if self.third == 2:
                target = eye if far > 0.05 else tuple(
                    e - v for e, v in zip(eye, look))
        self._model(eye)
        self._shadow(eye)
        self.sv.set_camera(
            position=spot,
            target=target,
            field_of_view=self.fov, near_clip=0.1, far_clip=700.0,
            min_horizontal_field_of_view=20.0)

    def _frame(self):
        try:
            now = time.perf_counter()
            self.acc += min(0.25, now - self.last)
            if self.goal is not None:
                k = 1 - math.exp(-18 * min(0.25, now - self.last))
                self.yaw += (self.goal[0] - self.yaw) * k
                self.pitch += (self.goal[1] - self.pitch) * k
                if (abs(self.goal[0] - self.yaw) < 0.0005
                        and abs(self.goal[1] - self.pitch) < 0.0005):
                    (self.yaw, self.pitch), self.goal = self.goal, None
            self.last = now
            if self.queue:
                until = now + 0.01
                while self.queue:
                    self._mesh(self.queue.pop())
                    if time.perf_counter() >= until:
                        break
                self.acc = 0.0
                text = f'Building world, {len(self.queue)} left'
                if not self.queue:
                    text = ''
                if self.label is not None and self.label.exists():
                    bui.textwidget(edit=self.label, text=text)
                return
            ticked = self.acc >= TICK
            while self.acc >= TICK:
                self.acc -= TICK
                self._tick()
            if ticked:
                self._physics()
                self._aim()
            if self.stale and now >= self.next_mesh:
                self.next_mesh = now + 0.03
                key = min(self.stale, key=lambda k: math.dist(
                    [(v + 0.5) * CHUNK for v in k], self.pos))
                self.stale.remove(key)
                self._mesh(key)
            self._follow(now)
            self._sort()
            self._weather(now)
            self._camera()
            under = self.get(*(math.floor(v) for v in self._eye()))
            under = under if under in DELAY else 0
            if under != self.under and self.tint is not None:
                self.under = under
                bui.imagewidget(
                    edit=self.tint,
                    color=(0.9, 0.35, 0.05) if under == LAVA
                    else (0.1, 0.25, 0.8),
                    opacity={WATER: 0.45, LAVA: 0.85}.get(under, 0.0))
            self._mine(now)
            step = int(now * 4) % 4 if self.anim else 0
            if step != self.step:
                self._animate(step)
            self._fall(now)
            self._hold(now)
            if cfg('music') and now >= self.tune_at:
                self.tune_at = now + 180.0
                play_named('kbc_s_music', 0.35)
            self.frames += 1
            if now - self.counted >= 0.5:
                if (self.show_fps and self.label is not None
                        and self.label.exists()):
                    x, y, z = (math.floor(v) for v in self.pos)
                    fps = round(self.frames / (now - self.counted))
                    bui.textwidget(edit=self.label,
                                   text=f'{fps} fps   {x} {y} {z}')
                self.frames, self.counted = 0, now
            if now - self.saved_at > 10:
                self.save()
        except Exception:
            self.timer = None
            logging.exception('kaboomcube: game failed')


    def _steer(self, x, y):
        px, py, r = PAD
        dx, dy = (x * self.size[0] - px) / r, (y * self.size[1] - py) / r
        length = max(1.0, math.hypot(dx, dy))
        self.move = [dx / length, dy / length]
        if self.thumb is not None and self.thumb.exists():
            bui.imagewidget(edit=self.thumb, position=(
                px + self.move[0] * r - 30, py + self.move[1] * r - 30))

    def hold_rects(self):
        sw, sh = self.size
        return {'up': (sw - 150, sh * 0.36, 120, 100),
                'down': (sw - 290, sh * 0.36, 120, 100)}

    def handle_press(self, x, y):
        px, py, r = PAD
        for name, (bx, by, w, h) in self.hold_rects().items():
            if (bx <= x * self.size[0] <= bx + w
                    and by <= y * self.size[1] <= by + h):
                self.touch = {'hold': True, 'pad': False}
                setattr(self, name, True)
                self.tapped = self.pressed = name == 'up'
                if name == 'up' and not self.double:
                    now = time.perf_counter()
                    if now - self.jumped_at < 0.3:
                        self.fly, self.jumped_at = not self.fly, 0.0
                        self.vel[1] = 0.0
                        if self.on_fly is not None:
                            self.on_fly()
                    else:
                        self.jumped_at = now
                return
        if math.hypot(x * self.size[0] - px, y * self.size[1] - py) < r * 1.3:
            self.touch = {'pad': True}
            self._steer(x, y)
        else:
            self.touch = {'pad': False, 'from': (x, y), 'at': (x, y),
                          'look': False, 'mining': False, 'cell': None,
                          'yaw': (self.goal or (self.yaw,))[0],
                          'pitch': self.goal[1] if self.goal else self.pitch,
                          'start': time.perf_counter()}
            self._ring((1, 1, 1), (x, y))
            if not self.queue:
                self._aim()

    def handle_drag(self, x, y):
        t = self.touch
        if t is None or t.get('hold'):
            return
        if t['pad']:
            self._steer(x, y)
            return
        t['at'] = x, y
        self._ring((1, 1, 1), (x, y))
        dx, dy = x - t['from'][0], y - t['from'][1]
        if not t['look']:
            if math.hypot(dx * self.size[0], dy * self.size[1]) < 15:
                return
            t['look'] = True
        vf = math.radians(self.fov)
        hf = 2 * math.atan(math.tan(vf / 2) * self.size[0] / self.size[1])
        turn = (t['yaw'] - dx * hf * self.sens,
                max(-1.5, min(1.5, t['pitch'] + dy * vf * self.sens
                              * (-1 if self.invert else 1))))
        if self.smooth:
            self.goal = turn
        else:
            self.yaw, self.pitch = turn

    def handle_release(self):
        t, self.touch = self.touch, None
        self._ring()
        if t is None:
            return
        if t.get('hold'):
            self.up = self.down = False
        elif t['pad']:
            self._steer(PAD[0] / self.size[0], PAD[1] / self.size[1])
        elif (not t['look'] and not t['mining'] and not self.queue
              and time.perf_counter() - t['start'] < HOLD):
            kind = 'Pick' if self.picking else self.tap_does
            if kind != 'None':
                self._act(*((0.5, 0.5) if self.cross else t['from']), kind)

    def _ring(self, color=None, at=None):
        if self.ring is None or not self.ring.exists():
            return
        if color is None:
            bui.imagewidget(edit=self.ring, opacity=0.0)
            self._fill(0.0)
            return
        bui.imagewidget(edit=self.ring, color=color, opacity=0.9)
        if at is not None:
            bui.imagewidget(edit=self.ring, position=(
                at[0] * self.size[0] - 65, at[1] * self.size[1] - 65))

    def _fill(self, done, at=(0.0, 0.0)):
        if self.fill is None or not self.fill.exists():
            return
        side = 120 * min(1.0, done)
        bui.imagewidget(
            edit=self.fill, opacity=0.45 if done else 0.0, size=(side, side),
            position=(at[0] * self.size[0] - side / 2,
                      at[1] * self.size[1] - side / 2))

    def _mine(self, now):
        t = self.touch
        if (not t or 'from' not in t or self.queue or self.picking
                or self.hold_does == 'None'):
            return
        if not t['mining']:
            if t['look'] or now - t['start'] < HOLD:
                return
            t['mining'] = True
        point = self._point()
        if self.hold_does == 'Place':
            if now - t.get('placed', 0.0) >= 0.25:
                t['placed'] = now
                self._act(*point, 'Place')
            return
        hit = self._pick(*point)
        cell = hit[0] if hit else None
        if cell != t['cell']:
            t['cell'], t['since'] = cell, now
        done = 0.0 if cell is None else (now - t['since']) / MINE
        self._fill(done, t['at'])
        if done >= 1.0:
            self._act(*point, 'Break')
            t['cell'] = None

    def _point(self):
        t = self.touch
        live = t and 'from' in t and (t['mining'] or not t['look'])
        if self.cross:
            return 0.5, 0.5
        return t['at'] if live else None

    def _burst(self, block, x, y):
        if self.root is None or block not in BLOCKS:
            return
        texture = bui.gettexture(f'{ICON}_{BLOCKS[block][2]}')
        now = time.perf_counter()
        for _ in range(8):
            light = random.uniform(0.6, 1.0)
            size = random.uniform(10, 18)
            widget = bui.imagewidget(
                parent=self.root, texture=texture,
                color=(light, light, light),
                position=(x * self.size[0], y * self.size[1]),
                size=(size, size))
            self.bits.append((
                widget, x * self.size[0] + random.uniform(-30, 30),
                y * self.size[1] + random.uniform(-30, 30),
                random.uniform(-160, 160), random.uniform(40, 260), now))

    def _fall(self, now):
        alive = []
        for bit in self.bits:
            widget, x, y, vx, vy, born = bit
            age = now - born
            if not widget.exists():
                continue
            if age > 0.4:
                widget.delete()
                continue
            bui.imagewidget(edit=widget, position=(
                x + vx * age, y + vy * age - 500 * age * age))
            alive.append(bit)
        self.bits = alive

    def _hold(self, now):
        if self.hand is None or not self.hand.exists():
            return
        if self.block != self.shown and now - self.swung >= SWING:
            self.swung = now
        age = (now - self.swung) / SWING if self.swung else 1.0
        if (self.swung and self.block != self.shown
                and (age >= 0.5 or self.shown is None)):
            self.shown = self.block
            bui.imagewidget(edit=self.hand,
                            texture=bui.gettexture(icon_name(self.block)))
        dip = math.sin(math.pi * min(1.0, age))
        side, rise = self._bob()
        x, y = self.hand_at
        unit = self.size[1] * 0.42 / 110
        at = (round(x - (45 * dip - 12 * side) * unit),
              round(y - (55 * dip - 10 * rise) * unit))
        if at != self.hand_shown:
            self.hand_shown = at
            bui.imagewidget(edit=self.hand, position=at)
        if age >= 1.0:
            self.swung = 0.0

    def _pick(self, x, y):
        tan = math.tan(math.radians(self.fov) / 2)
        sx = (x * 2 - 1) * tan * self.size[0] / self.size[1]
        sy = (y * 2 - 1) * tan
        sa, ca = math.sin(self.yaw), math.cos(self.yaw)
        sp, cp = math.sin(self.pitch), math.cos(self.pitch)
        ray = (sa * cp - ca * sx - sp * sa * sy, sp + cp * sy,
               ca * cp + sa * sx - sp * ca * sy)
        length = math.sqrt(sum(v * v for v in ray))
        ray = [v / length for v in ray]
        if self.third == 2:
            return None
        eye, reach = self._eye(), self.reach
        if self.third:
            cp2 = math.cos(self.pitch)
            far_back, eye = self._boom(
                eye, (sa * cp2, sp, ca * cp2))
            reach += far_back
        cell = [math.floor(e) for e in eye]
        step = [1 if v > 0 else -1 for v in ray]
        delta = [abs(1 / v) if v else math.inf for v in ray]
        edge = [(c + (v > 0) - e) / v if v else math.inf
                for c, e, v in zip(cell, eye, ray)]
        last, far = None, 0.0
        solid = PASS
        if self.liquids and self.get(*cell) not in DELAY:
            solid = (0,)
        while far <= reach:
            if self._inside(cell) and self.get(*cell) not in solid:
                if self.get(*cell) not in TALL:
                    return tuple(cell), last
                half = cell[1] + TALL[self.get(*cell)]
                entry = eye[1] + ray[1] * far
                if min(entry, eye[1] + ray[1] * min(edge)) < half:
                    if entry >= half:
                        last = (cell[0], cell[1] + 1, cell[2])
                    return tuple(cell), last
            last = tuple(cell)
            axis = edge.index(min(edge))
            far = edge[axis]
            edge[axis] += delta[axis]
            cell[axis] += step[axis]
        return None

    def _inside(self, cell):
        return all(0 <= v < s for v, s in zip(cell, (WIDTH, HEIGHT, LENGTH)))

    def _aim(self):
        point = self._point()
        hit = self._pick(*point) if point else None
        cell = hit[0] if hit else None
        if cell == self.aim:
            return
        self.aim = cell
        with self.sv.context:
            if cell is None:
                self.outline.delete()
                self.outline = None
                return
            mesh = bs.getmesh(mesh_file('kbc_ro', outline_mesh(cell)))
            if self.outline is None:
                self.outline = bs.newnode('terrain', attrs={
                    'mesh': mesh, 'lighting': False,
                    'color_texture': self._texture()})
            else:
                self.outline.mesh = mesh

    def say(self, text):
        self.chat = (self.chat + [text])[-7:]
        bui.screenmessage(text)

    def command(self, text):
        words = text.split()
        if words[:1] == ['/client']:
            words = ['/' + words[1].lstrip('/'), *words[2:]] if words[1:] else [
                '/help']
        if not words:
            return
        name, args = words[0].lower(), words[1:]
        if not name.startswith('/'):
            self.say(f'<Player> {text.strip()}')
        elif name == '/help':
            self.say('/tp x y z (~ = from here), /respawn, /setspawn')
            self.say('/cuboid [block] [persist], /cuboid off')
            self.say('/replace old [new] [persist]')
            self.say('/place block [x y z], /holdthis block')
            self.say('/model name|block [scale] (/model lists them)')
            self.say('/skin name (/skin lists them)')
            self.say('/weather sunny|rainy|snowy')
            self.say('/env for sky, colours and map edge')
            self.say('/clear - empty the chat log')
        elif name == '/model':
            words = ' '.join(args).replace('|', ' ').split()
            scale = 1.0
            if len(words) > 1:
                try:
                    scale = float(words[-1])
                    words = words[:-1]
                except ValueError:
                    pass
            wanted = ''.join(words).lower()
            block = None if wanted in MODELS else self._named(words)
            if wanted not in MODELS and not block:
                self.say('Models: ' + ', '.join(MODELS[:6]))
                self.say(', '.join(MODELS[6:]) + ', or a block name')
                return
            if block in CROSS or block == GLASS:
                self.say('Only solid blocks work as models')
                return
            if not 0.25 <= scale <= 2.0:
                self.say('Scale must be 0.25 to 2')
                return
            if block is None:
                put_cfg('shape', wanted)
            put_cfg('mblock', block)
            put_cfg('mscale', scale)
            self._size()
            label = BLOCKS[block][0] if block else wanted
            self.say(f'Model set to {label} x{scale:g} (Camera shows it)')
        elif name == '/skin':
            found = sorted(n for n in os.listdir(skin_folder())
                           if n.lower().endswith('.png'))
            wanted = ' '.join(args).lower()
            if wanted in ('off', 'default'):
                chosen = '-' if wanted == 'off' else ''
            else:
                chosen = next((n for n in found if wanted in (
                    n.lower(), n.lower()[:-4])), None)
            if chosen is None:
                self.say('Skins: ' + (', '.join(n[:-4] for n in found)
                                      or 'put .png files in mods/kbc_skins'))
                self.say('/skin name|off|default')
                return
            data = dict(babase.app.config.get('kaboomcube', {}))
            data['skin'] = chosen
            babase.app.config['kaboomcube'] = data
            babase.app.config.commit()
            with self.sv.context:
                load_skin()
            self.say(f'Skin set to {wanted} (Camera shows it)')
        elif name == '/clear':
            self.chat = []
        elif name == '/place':
            split = len(args) - 3 if len(args) > 3 else len(args)
            block = self._named(args[:split])
            try:
                cell = tuple(math.floor(v) for v in
                             self._spot(args[split:]))
            except (ValueError, OverflowError):
                cell = None
            if block is None or cell is None or not self._inside(cell):
                self.say('Use /place block [x y z] inside the level')
                return
            self.set_block(cell, block)
            self.say(f'Placed at {cell[0]} {cell[1]} {cell[2]}')
        elif name == '/env':
            self._environment(args)
        elif name == '/weather':
            key = 'weather'
            choices = OPTIONS[key][1]
            wanted = args[0].title() if args else None
            if wanted not in choices:
                self.say(f'Use {name} {"|".join(choices).lower()}')
                return
            put_cfg(key, wanted)
            self.apply()
            self.say(f'{OPTIONS[key][0]} set to {wanted.lower()}')
        elif name == '/respawn':
            self.respawn()
            self.say('Respawned')
        elif name == '/setspawn':
            self.set_spawn()
            self.say('Spawn point set')
        elif name == '/holdthis':
            block = self._named(args)
            if block is None:
                self.say('Use /holdthis block, like /holdthis stone brick')
            elif self.on_pick is not None:
                self.on_pick(block)
                self.say(f'Holding {BLOCKS[block][0]}')
        elif name in ('/tp', '/teleport'):
            try:
                x, y, z = self._spot(args)
                if not (0 <= x < WIDTH and 0 <= y <= HEIGHT + 32
                        and 0 <= z < LENGTH):
                    raise ValueError('outside the level')
            except ValueError:
                self.say(f'Use /tp x y z inside {WIDTH} x {LENGTH}')
                return
            self.pos, self.prev = [x, y, z], [x, y, z]
            self.vel = [0.0, 0.0, 0.0]
            self.say(f'Teleported to {x:g} {y:g} {z:g}')
        elif name == '/replace':
            rest = [a.lower() for a in args if a.lower() != 'persist']
            found = [self._named([a]) for a in rest]
            if len(found) not in (1, 2) or None in found:
                self.say('Use /replace old new, like /replace dirt stone-brick')
                return
            self.marks, self.swap = [], found[0]
            self.filling = found[1] if found[1:] else None
            self.repeat = len(rest) < len(args)
            self.say('Replace: tap or hold on the first corner')
        elif name in ('/cuboid', '/z'):
            args = [a.lower() for a in args]
            if 'off' in args:
                self.marks = None
                self.say('Cuboid stopped')
                return
            rest = [a for a in args if a != 'persist']
            chosen = 0 if rest == ['air'] else self._named(rest)
            if rest and chosen is None:
                self.say(f'Unknown block {" ".join(rest)}')
                return
            self.marks, self.swap = [], None
            self.repeat, self.filling = 'persist' in args, chosen
            self.say('Cuboid: tap or hold on the first corner')
        else:
            self.say(f'Unknown command {name}. Try /help')

    def _spot(self, words):
        return [here + float(word[1:] or 0) if word.startswith('~')
                else float(word)
                for word, here in zip(words, self.pos)
                ] if len(words) == 3 else list(() if words else self.pos)

    def _named(self, words):
        wanted = ''.join(words).lower().replace('-', '').replace('_', '')
        if wanted == 'air':
            return 0
        for block, info in BLOCKS.items():
            if wanted in (str(block), info[0].lower().replace(' ', '')):
                return block
        return None

    def _mark(self, cell):
        if cell is None or not self._inside(cell):
            return
        self.marks.append(cell)
        if len(self.marks) < 2:
            self.say('First corner set. Now the second')
            return
        low = [min(v) for v in zip(*self.marks)]
        high = [max(v) for v in zip(*self.marks)]
        self.marks = [] if self.repeat else None
        volume = math.prod(b - a + 1 for a, b in zip(low, high))
        if volume > 32768:
            self.say(f'Too big: {volume} blocks (limit 32768)')
            return
        block = self.block if self.filling is None else self.filling
        xs, ys, zs = (range(a, b + 1) for a, b in zip(low, high))
        changed = 0
        for y in ys:
            for z in zs:
                for x in xs:
                    if self.swap is not None and self.get(x, y, z) != self.swap:
                        continue
                    if block == WATER and self._sponged((x, y, z)):
                        continue
                    self._put((x, y, z), block)
                    changed += 1
        for y in range(low[1] - 1, high[1] + 2):
            for z in range(low[2] - 1, high[2] + 2):
                for x in range(low[0] - 1, high[0] + 2):
                    self._wake((x, y, z))
        if self.sounds:
            play(block or 1, 0.8)
        self.say(f'Changed {changed} blocks')

    def _push(self, cell, last, block):
        pos = list(self.pos)
        for axis in range(3):
            face = last[axis] - cell[axis]
            if face > 0:
                pos[axis] = last[axis] + (
                    TALL.get(block, 1.0) + 0.001 if axis == 1
                    else 1.001 + self.half)
            elif face < 0:
                pos[axis] = last[axis] - 0.001 - (
                    self.tall if axis == 1 else self.half)
        if pos == self.pos or not self.noclip and self._tops(pos):
            return False
        self.pos, self.prev = pos, list(pos)
        self.vel = [0.0, 0.0, 0.0]
        return True

    def _act(self, x, y, kind):
        hit = self._pick(x, y)
        if hit is None:
            return
        cell, last = hit
        if self.marks is not None and kind != 'Pick':
            self._mark(cell if kind == 'Break' else last)
            return
        if kind == 'Pick':
            if self.on_pick is not None and self.get(*cell) in BLOCKS:
                self.on_pick(self.get(*cell))
        elif kind == 'Break':
            self._burst(self.get(*cell), x, y)
            self.set_block(cell, 0)
            self.swung = time.perf_counter()
        elif (last is not None and self._inside(last)
              and self.get(*last) in PASS):
            x, y, z = last
            block, under = self.block, self.get(x, y - 1, z)
            if block in DOUBLE and under == block:
                last, block = (x, y - 1, z), DOUBLE[block]
            elif block in THIN and under in (*SOFT, *TALL, GLASS):
                return
            free = block in SOFT or last not in set(self._overlaps(self.pos))
            if not free and self.pushback:
                free = self._push(cell, last, block)
            if free:
                self.set_block(last, block)
                self.swung = time.perf_counter()


_hooked = None


def hook():
    global _hooked
    ui = bui.app.ui_v1
    tid = DepictionTypeID.CHARACTER_VIEWER.value
    cur = ui.live_depictions.get(tid)
    if cur is not None and cur is _hooked:
        return

    def maker(key, js):
        try:
            d = dataclass_from_json(Depiction, js)
            if isinstance(d, CharacterViewerDepiction) and d.spaz == MARK:
                return ui.viewers.get(key, GameViewer)
        except Exception:
            logging.exception('kaboomcube: depiction maker failed')
        return cur(key, js) if cur is not None else None

    _hooked = maker
    ui.live_depictions[tid] = maker


def open_game():
    try:
        mesher = load_native()
        if mesher is None:
            bui.screenmessage('Build libkbc.so from kbc_mesher_v41.c',
                              color=(1, 0.3, 0.3))
            return
        hook()
        sw, sh = bui.get_virtual_screen_size()
        root = bui.containerwidget(
            parent=bui.get_special_widget('overlay_stack'),
            size=(sw, sh), background=False)
        white = bui.gettexture('white')
        bui.imagewidget(
            parent=root, texture=white, color=(0.6, 0.8, 1.0),
            position=(-sw / 4, -sh / 4), size=(sw * 1.5, sh * 1.5))
        vid = f'{KEY}|{DepictionTypeID.CHARACTER_VIEWER.value}'
        viewer = GameViewer(mesher)
        bui.app.ui_v1.viewers.add(vid, viewer)
        bui.imagewidget(
            parent=root, position=(0, 0), size=(sw, sh), depiction_key=KEY,
            depiction_take_input=True, depiction_overlay=True,
            depiction_small_placeholder=True,
            depiction_backing_color=(0.6, 0.8, 1.0, 1.0),
            depiction=dataclass_to_json(CharacterViewerDepiction(spaz=MARK)))
        viewer.tint = bui.imagewidget(
            parent=root, texture=white, color=(0.1, 0.25, 0.8), opacity=0.0,
            position=(-sw / 4, -sh / 4), size=(sw * 1.5, sh * 1.5))
        big = sh * 0.42
        viewer.hand_at = (sw - big * 0.85, -big * 0.2)
        viewer.hand = bui.imagewidget(
            parent=root, texture=white, position=viewer.hand_at,
            size=(big, big))
        px, py, r = PAD
        disc = bui.gettexture('circle')
        bui.imagewidget(parent=root, texture=disc, color=(0, 0, 0),
                        opacity=0.3, position=(px - r, py - r),
                        size=(r * 2, r * 2))
        viewer.thumb = bui.imagewidget(
            parent=root, texture=disc, opacity=0.7,
            position=(px - 30, py - 30), size=(60, 60))
        viewer.label = bui.textwidget(
            parent=root, position=(sw / 2, sh - 70), size=(0, 0),
            h_align='center', v_align='center', text='Building world')

        hud = [(bui.textwidget, viewer.label, (sw / 2, sh - 70))]

        def keep(edit, widget, x, y):
            hud.append((edit, widget, (x, y)))
            return widget

        def button(x, y, w, h, label, call):
            return keep(bui.buttonwidget,
                        game_button(root, x, y, w, h, label, call), x, y)

        def tuck(hide):
            viewer.hidden = hide
            for edit, widget, (x, y) in hud:
                edit(edit=widget, position=(x + sw * 4 if hide else x, y))
            viewer.overlay()

        def hide_gui():
            close_picker()
            tuck(True)
            shower = []

            def restore():
                shower[0].delete()
                tuck(False)
                select(state['slot'])

            shower.append(game_button(
                root, sw - 230, sh - 80, 130, 56, 'Show', restore))

        def turn_camera():
            viewer.third = (viewer.third + 1) % 3
            viewer.overlay()

        def arm(on):
            viewer.picking = on
            bui.buttonwidget(edit=picker, texture=skin(
                120, 70, 'on' if on else 'up'))

        def toggle():
            arm(not viewer.picking)

        def paint(block):
            return {'label': '', 'color': (1, 1, 1),
                    'texture': bui.gettexture(icon_name(block))}

        def select(slot):
            state['slot'] = slot
            viewer.block = hotbar[slot]
            bui.imagewidget(edit=marker,
                            position=(slot_x(slot) - 4, 6))
            bui.textwidget(edit=title, text=BLOCKS[hotbar[slot]][0])

        def close_picker():
            panel, state['panel'] = state['panel'], None
            if panel is not None:
                panel.delete()

        def choose(block):
            slot = state['slot']
            hotbar[slot] = block
            bui.buttonwidget(edit=slots[slot], **paint(block))
            select(slot)
            close_picker()

        def next_bar():
            viewer.bars[viewer.bar] = list(hotbar)
            viewer.bar = (viewer.bar + 1) % len(viewer.bars)
            hotbar[:] = viewer.bars[viewer.bar]
            repaint()
            select(state['slot'])
            close_picker()
            open_picker()

        def open_picker():
            if state['panel'] is not None:
                close_picker()
                return
            panel = state['panel'] = bui.containerwidget(
                parent=root, size=(sw, sh), background=False)
            bui.buttonwidget(
                parent=panel, position=(0, 0), size=(sw, sh), label='',
                texture=bui.gettexture('empty'), enable_sound=False,
                on_activate_call=close_picker)
            cw = ch = min(80.0, (sw - 40) / 10, (sh - 150) / 7)
            x0, y0 = (sw - cw * 10) / 2, (sh - ch * 7) / 2
            bui.imagewidget(
                parent=panel, texture=white, color=(0, 0, 0), opacity=0.7,
                position=(x0 - 10, y0 - 10), size=(cw * 10 + 14, ch * 7 + 54))
            bui.textwidget(
                parent=panel, position=(sw / 2, y0 + ch * 7 + 18),
                size=(0, 0), h_align='center', v_align='center',
                text='Select block')
            game_button(panel, x0 + cw * 10 - 170, y0 + ch * 7 + 1, 164, 40,
                        f'Hotbar {viewer.bar + 1}/{len(viewer.bars)}',
                        next_bar)
            for i, block in enumerate(BLOCKS):
                row, col = divmod(i, 10)
                bui.buttonwidget(
                    parent=panel, position=(x0 + col * cw,
                                            y0 + (6 - row) * ch),
                    size=(cw - 6, ch - 6), enable_sound=False,
                    on_activate_call=functools.partial(choose, block),
                    **paint(block))

        def show(heading, entries):
            close_picker()
            panel = state['panel'] = bui.containerwidget(
                parent=root, size=(sw, sh), background=False)
            bui.imagewidget(
                parent=panel, texture=white, color=(0.04, 0.04, 0.04),
                opacity=0.75, position=(-sw / 4, -sh / 4),
                size=(sw * 1.5, sh * 1.5))
            bui.buttonwidget(
                parent=panel, position=(0, 0), size=(sw, sh), label='',
                texture=bui.gettexture('empty'), enable_sound=False,
                on_activate_call=close_picker)
            step = min(64.0, (sh - 40) / (len(entries) + 1))
            top = sh / 2 + step * (len(entries) + 1) / 2
            bui.textwidget(
                parent=panel, position=(sw / 2, top - step / 2), size=(0, 0),
                h_align='center', v_align='center', text=heading)
            for i, (label, call) in enumerate(entries, 1):
                game_button(panel, sw / 2 - 180, top - step * (i + 1) + 4,
                            360, step - 8, label, call)

        def open_chat():
            if state['panel'] is not None:
                close_picker()
                return
            panel = state['panel'] = bui.containerwidget(
                parent=root, size=(sw, sh), background=False)
            bui.buttonwidget(
                parent=panel, position=(0, 0), size=(sw, sh), label='',
                texture=bui.gettexture('empty'), enable_sound=False,
                on_activate_call=close_picker)
            bui.imagewidget(
                parent=panel, texture=white, color=(0, 0, 0), opacity=0.7,
                position=(sw / 2 - 310, sh - 340), size=(620, 320))
            for i, line in enumerate(viewer.chat):
                bui.textwidget(
                    parent=panel, position=(sw / 2 - 295, sh - 45 - i * 27),
                    size=(0, 0), h_align='left', v_align='center',
                    scale=0.8, maxwidth=590, text=line)
            field = bui.textwidget(
                parent=panel, position=(sw / 2 - 295, sh - 285),
                size=(590, 46), editable=True, max_chars=64,
                v_align='center', text='', description='Chat')

            def send():
                text = bui.textwidget(query=field).strip()
                close_picker()
                if text:
                    viewer.typed = (viewer.typed + [text])[-20:]
                viewer.command(text)

            back_by = [0]

            def recall():
                if viewer.typed:
                    back_by[0] = back_by[0] % len(viewer.typed) + 1
                    bui.textwidget(edit=field,
                                   text=viewer.typed[-back_by[0]])

            for dx, label, call in (
                    (-295, 'Send', send),
                    (-145, 'Previous', recall),
                    (5, '/help', functools.partial(run, '/help')),
                    (155, '/cuboid', functools.partial(run, '/cuboid'))):
                game_button(panel, sw / 2 + dx, sh - 336, 140, 44,
                            label, call)

        def run(text):
            close_picker()
            viewer.command(text)

        def open_menu():
            if state['panel'] is not None:
                close_picker()
                return
            pause_menu()

        def pause_menu():
            show('Game menu', (
                ('Options...', settings),
                ('Generate new level...', generate_menu),
                ('Load level...', functools.partial(level_menu, False)),
                ('Save level...', functools.partial(level_menu, True)),
                ('Name this level...', rename),
                ('Set spawn here', spawn),
                ('Environment...', env_menu),
                ('Texture pack...', pack_menu),
                ('Hide GUI', hide_gui),
                ('Back to game', close_picker),
                ('Quit game', quit_game)))

        def env_menu():
            def turn(key, values, now):
                i = values.index(now) if now in values else -1
                viewer._environment(
                    [key, str(values[(i + 1) % len(values)])])
                env_menu()

            blocks = [WATER, LAVA, 7, 1, 2, 12, 60]
            rows = (
                ('Cloud height', 'cloudheight', HEIGHT + 2,
                 [HEIGHT + 2, HEIGHT + 16, HEIGHT + 40, HEIGHT - 8]),
                ('Water level', 'edgelevel', HEIGHT // 2,
                 [HEIGHT // 2, HEIGHT // 2 + 4, HEIGHT // 2 - 8, 2]),
                ('Edge block', 'edgeblock', WATER, blocks),
                ('Sides block', 'sidesblock', 7, blocks),
                ('Sides offset', 'sidesoffset', -2, [-2, 0, 4, -8]),
                ('Weather speed %', 'weatherspeed', 100,
                 [100, 200, 400, 50]))
            rows += tuple(
                (label, key, 'default', [
                    'default', 'ff9966', 'ffd37f', '99ccff', 'b080ff',
                    '66cc88', '404870', '808080'])
                for label, key in (('Sky colour', 'skycol'),
                                   ('Cloud colour', 'cloudcol'),
                                   ('Sun colour', 'suncol')))
            entries = []
            for label, key, default, values in rows:
                now = env(key, default)
                shown = BLOCKS[now][0] if 'block' in key else now
                entries.append((f'{label}: {shown}', functools.partial(
                    turn, key, values, now)))

            def reset():
                viewer._environment(['reset'])
                env_menu()

            show('Environment', entries + [
                ('Reset', reset), ('Back', pause_menu)])

        def pack_menu(page=0):
            names = sorted(n for n in os.listdir(pack_folder())
                           if n.lower().endswith(('.zip', '.png')))

            def take(name):
                close_picker()
                viewer.set_pack(name)

            pages = max(1, (len(names) + 4) // 5)
            page %= pages
            entries = [('Built-in textures', functools.partial(take, '-'))]
            entries += [(name[:28], functools.partial(take, name))
                        for name in names[page * 5:page * 5 + 5]]
            if pages > 1:
                entries.append(('More...', functools.partial(
                    pack_menu, page + 1)))
            show('Texture pack' if names else 'Put packs in mods/kbc_texpacks',
                 entries + [('Back', pause_menu)])

        def settings():
            close_picker()

            def done():
                pause_menu()

            state['panel'] = options_panel(root, (sw, sh), viewer.apply, done)

        def spawn():
            viewer.set_spawn()
            close_picker()

        def quit_game():
            close_picker()
            back()
            open_window()

        def generate_menu():
            close_picker()
            panel = state['panel'] = bui.containerwidget(
                parent=root, size=(sw, sh), background=False)
            bui.imagewidget(
                parent=panel, texture=white, color=(0.04, 0.04, 0.04),
                opacity=0.85, position=(-sw / 4, -sh / 4),
                size=(sw * 1.5, sh * 1.5))
            step = min(64.0, (sh - 40) / 8)
            top = sh / 2 + step * 4
            names = list(SIZES)
            chosen = {'size': 'Normal', 'height': 32, 'armed': None}

            def row(i):
                return top - step * (i + 1) + 4

            def text(y, value):
                bui.textwidget(
                    parent=panel, position=(sw / 2, y), size=(0, 0),
                    h_align='center', v_align='center', text=value)

            def label():
                side = SIZES[chosen['size']]
                return f'Size: {chosen["size"]} ({side} x {side})'

            def resize():
                chosen['size'] = names[
                    (names.index(chosen['size']) + 1) % len(names)]
                bui.buttonwidget(edit=size_button, label=label())

            def tall():
                chosen['height'] = HEIGHTS[
                    (HEIGHTS.index(chosen['height']) + 1) % len(HEIGHTS)]
                bui.buttonwidget(edit=tall_button,
                                 label=f'Height: {chosen["height"]}')

            def make(generated):
                if chosen['armed'] != generated:
                    chosen['armed'] = generated
                    bui.screenmessage('Tap again to erase this level')
                    return
                seed = bui.textwidget(query=field).strip()
                size, height = chosen['size'], chosen['height']
                close_picker()
                bui.screenmessage('Generating...')

                def build():
                    if root.exists():
                        viewer.new_world(generated, size, seed, height)

                babase.apptimer(0.2, build)

            text(row(0) + step / 2 - 4, 'Generate new level')
            size_button = game_button(
                panel, sw / 2 - 180, row(1), 360, step - 8, label(), resize)
            tall_button = game_button(
                panel, sw / 2 - 180, row(2), 360, step - 8, 'Height: 32', tall)
            text(row(3) + step / 2 - 4, 'Seed (blank for random)')
            field = bui.textwidget(
                parent=panel, position=(sw / 2 - 180, row(4)),
                size=(360, step - 8), editable=True, max_chars=24,
                v_align='center', text='')
            for i, (name, call) in enumerate((
                    ('Normal', functools.partial(make, True)),
                    ('Flat', functools.partial(make, False)),
                    ('Cancel', pause_menu)), 5):
                game_button(panel, sw / 2 - 180, row(i), 360, step - 8,
                            name, call)

        def level_menu(saving):
            armed = []

            def export():
                close_picker()
                viewer.dirty = True
                viewer.save()
                try:
                    name = export_world(viewer.slot)
                except OSError:
                    logging.exception('kaboomcube: export failed')
                    bui.screenmessage('Export failed')
                    return
                bui.screenmessage(f'Saved mods/kbc_maps/{name}')

            def label(n):
                text = f'{n}. {world_name(n) or "Level"}'
                if n == viewer.slot:
                    return f'{text} (current)'
                if not os.path.exists(world_path(n)):
                    return f'{text} (empty)'
                return text

            def pick(n):
                if n == viewer.slot:
                    if saving:
                        viewer.dirty = True
                        viewer.save()
                        bui.screenmessage('Level saved')
                    close_picker()
                    return
                if not saving:
                    close_picker()
                    put_cfg('slot', n)
                    viewer.apply()
                    return
                if os.path.exists(world_path(n)) and armed != [n]:
                    armed[:] = [n]
                    bui.screenmessage('Tap again to overwrite this level')
                    return
                close_picker()
                name = world_name(viewer.slot)
                viewer.save()
                put_cfg(f'name{n}', name)
                put_cfg('slot', n)
                viewer.slot, viewer.dirty = n, True
                viewer.save()
                bui.screenmessage('Level saved')

            entries = [(label(n), functools.partial(pick, n))
                       for n in OPTIONS['slot'][1]]
            if not saving:
                entries.append(('Import map...', import_menu))
                entries.append(('Delete a level...', delete_menu))
            else:
                entries.append(('Export .cw file', export))
            show('Save level as' if saving else 'Load level',
                 entries + [('Cancel', pause_menu)])

        def import_menu(page=0):
            folder = map_folder()
            names = sorted(n for n in os.listdir(folder)
                           if n.lower().endswith(('.cw', '.lvl', '.fcm', '.dat', '.mine',
                                          '.mclevel')))

            def take(name):
                free = [n for n in OPTIONS['slot'][1]
                        if n != viewer.slot
                        and not os.path.exists(world_path(n))]
                if not free:
                    bui.screenmessage('No empty slot. Delete a level first')
                    return
                slot = free[0]
                try:
                    import_world(os.path.join(folder, name), slot)
                except ValueError as exc:
                    bui.screenmessage(f'Cannot import: {exc}')
                    return
                except Exception:
                    logging.exception('kaboomcube: import failed')
                    bui.screenmessage('Cannot import that file')
                    return
                data = dict(babase.app.config.get('kaboomcube', {}))
                data[f'name{slot}'] = os.path.splitext(name)[0][:20]
                data.pop(f'player{slot}', None)
                babase.app.config['kaboomcube'] = data
                babase.app.config.commit()
                close_picker()
                put_cfg('slot', slot)
                viewer.apply()

            pages = max(1, (len(names) + 5) // 6)
            page %= pages
            entries = [(name[:28], functools.partial(take, name))
                       for name in names[page * 6:page * 6 + 6]]
            if pages > 1:
                entries.append(('More...', functools.partial(
                    import_menu, page + 1)))
            show('Import map' if names else 'Put map files in mods/kbc_maps',
                 entries + [('Cancel', pause_menu)])

        def delete_menu():
            armed = []

            def erase(n):
                if armed != [n]:
                    armed[:] = [n]
                    bui.screenmessage('Tap again to delete this level')
                    return
                os.remove(world_path(n))
                data = dict(babase.app.config.get('kaboomcube', {}))
                data.pop(f'name{n}', None)
                data.pop(f'player{n}', None)
                babase.app.config['kaboomcube'] = data
                babase.app.config.commit()
                delete_menu()

            entries = [
                (f'{n}. {world_name(n) or "Level"}',
                 functools.partial(erase, n))
                for n in OPTIONS['slot'][1]
                if n != viewer.slot and os.path.exists(world_path(n))]
            show('Delete a level' if entries else 'No other saved levels',
                 entries + [('Cancel', pause_menu)])

        def rename():
            close_picker()
            panel = state['panel'] = bui.containerwidget(
                parent=root, size=(sw, sh), background=False)
            bui.imagewidget(
                parent=panel, texture=white, color=(0.04, 0.04, 0.04),
                opacity=0.92, position=(sw / 2 - 210, sh - 250),
                size=(420, 180))
            bui.textwidget(
                parent=panel, position=(sw / 2, sh - 100), size=(0, 0),
                h_align='center', v_align='center',
                text=f'Name of level {viewer.slot}')
            field = bui.textwidget(
                parent=panel, position=(sw / 2 - 180, sh - 175),
                size=(360, 50), editable=True, max_chars=20,
                v_align='center', text=world_name(viewer.slot))

            def keep():
                data = dict(babase.app.config.get('kaboomcube', {}))
                data[f'name{viewer.slot}'] = bui.textwidget(
                    query=field).strip()
                babase.app.config['kaboomcube'] = data
                babase.app.config.commit()
                close_picker()

            for x, label, call in ((sw / 2 - 180, 'Cancel', close_picker),
                                   (sw / 2 + 20, 'Save', keep)):
                game_button(panel, x, sh - 240, 160, 50, label, call)

        def back():
            if state['panel'] is not None:
                close_picker()
                return
            viewer.save()
            bui.app.ui_v1.viewers.remove(vid)
            root.delete()

        for name, (bx, by, w, h) in viewer.hold_rects().items():
            bui.imagewidget(parent=root, texture=skin(w, h), opacity=0.8,
                            position=(bx, by), size=(w, h))
            bui.textwidget(
                parent=root, position=(bx + w / 2, by + h / 2), size=(0, 0),
                h_align='center', v_align='center',
                text='Jump' if name == 'up' else 'Down')

        def hack(name):
            if name == 'speed':
                viewer.speed = {0: 1, 1: 0.5, 0.5: 0}[viewer.speed]
            else:
                setattr(viewer, name, not getattr(viewer, name))
            light(name)

        def light(name):
            bui.buttonwidget(edit=hacks[name], texture=skin(
                130, 56, 'on' if getattr(viewer, name) else 'up'),
                label='Half speed' if getattr(viewer, name) == 0.5
                and name == 'speed' else name.title())

        hacks = {}
        for i, name in enumerate(('fly', 'noclip', 'speed')):
            hacks[name] = button(
                20, sh - 80 - i * 64, 130, 56, name.title(),
                functools.partial(hack, name))
        button(20, sh - 80 - 3 * 64, 130, 56, 'Respawn', viewer.respawn)
        def zoom():
            viewer.zoom = not viewer.zoom
            viewer.fov = 25.0 if viewer.zoom else cfg('fov')
            bui.buttonwidget(edit=zoomer, texture=skin(
                120, 60, 'on' if viewer.zoom else 'up'))

        zoomer = button(sw - 150, sh * 0.36 + 190, 120, 60, 'Zoom', zoom)
        picker = button(sw - 150, sh * 0.36 + 112, 120, 70, 'Pick', toggle)
        hotbar = viewer.hotbar
        state = {'slot': 0, 'panel': None}
        width = min(80.0, (sw - 20) / 10)
        left = (sw - width * 10) / 2
        side = min(width - 6, 64.0)

        def slot_x(i):
            return left + i * width + (width - 6 - side) / 2

        keep(bui.imagewidget, bui.imagewidget(
            parent=root, texture=white, color=(0.55, 0.55, 0.55),
            opacity=0.55, position=(left - 6, 4),
            size=(width * 10 + 6, side + 12)), left - 6, 4)
        marker = bui.imagewidget(
            parent=root, texture=white, position=(slot_x(0) - 4, 6),
            size=(side + 8, side + 8))
        keep(bui.imagewidget, marker, slot_x(0) - 4, 6)
        title = bui.textwidget(
            parent=root, position=(sw / 2, side + 34), size=(0, 0),
            h_align='center', v_align='center', scale=0.8, text='')
        keep(bui.textwidget, title, sw / 2, side + 34)
        for i in range(len(hotbar)):
            keep(bui.imagewidget, bui.imagewidget(
                parent=root, texture=white, color=(0.12, 0.12, 0.12),
                opacity=0.85,
                position=(slot_x(i), 10), size=(side, side)), slot_x(i), 10)
        slots = [
            bui.buttonwidget(
                parent=root, position=(slot_x(i), 10),
                size=(side, side), enable_sound=False,
                on_activate_call=functools.partial(select, i), **paint(block))
            for i, block in enumerate(hotbar)]
        for i, slot_widget in enumerate(slots):
            keep(bui.buttonwidget, slot_widget, slot_x(i), 10)
        button(slot_x(9), 10, side, side, '...', open_picker)
        button(sw - 510, sh - 80, 130, 56, 'Camera', turn_camera)
        button(sw - 230, sh - 80, 130, 56, 'Menu', open_menu)
        button(sw - 370, sh - 80, 130, 56, 'Chat', open_chat)
        viewer.on_fly = functools.partial(light, 'fly')
        def picked(found):
            if found in hotbar:
                select(hotbar.index(found))
            else:
                choose(found)
            arm(False)

        viewer.on_pick = picked
        viewer.root = root

        def reslot():
            hotbar[:] = viewer.hotbar
            viewer.hotbar = hotbar
            for i, block in enumerate(hotbar):
                bui.buttonwidget(edit=slots[i], **paint(block))
            for name in hacks:
                light(name)
            select(0)

        viewer.on_slot = reslot

        def repaint():
            for i, block in enumerate(hotbar):
                bui.buttonwidget(edit=slots[i], **paint(block))

        viewer.on_icons = repaint
        viewer.fill = bui.imagewidget(
            parent=root, texture=disc, position=(0, 0), size=(1, 1),
            opacity=0.0)
        viewer.ring = bui.imagewidget(
            parent=root, texture=bui.gettexture('circleOutline'),
            position=(0, 0), size=(130, 130), opacity=0.0)
        for w, h in ((18, 2), (2, 18)):
            viewer.cross_parts.append(bui.imagewidget(parent=root, texture=white, opacity=0.8,
                            position=(sw / 2 - w / 2, sh / 2 - h / 2),
                            size=(w, h)))
        viewer.apply()
        for name in hacks:
            light(name)
        select(0)
        close = button(sw - 80, sh - 80, 56, 56,
                       bui.SpecialChar.CLOSE.value, back)
        bui.containerwidget(edit=root, cancel_button=close)
    except Exception:
        logging.exception('kaboomcube: could not start game')
        bui.screenmessage('Singleplayer failed (see log)', color=(1, 0.3, 0.3))



def open_window(*_):
    try:
        cur = MainMenu.cur
        if cur is not None and cur.root.exists() and cur.timer is not None:
            return
        MainMenu()
    except Exception:
        logging.exception('kaboomcube: could not open menu')
        bui.screenmessage('KaboomCube failed (see log)', color=(1, 0.3, 0.3))


def patch():
    try:
        from bauiv1lib.ingamemenu import InGameMenuWindow
    except Exception:
        return
    cls = InGameMenuWindow
    orig = cls._get_custom_menu_entries
    if getattr(orig, 'kbmc', False):
        return

    def entries(self):
        r = list(orig(self))
        r.append({'label': 'KaboomCube', 'call': open_window})
        return r

    entries.kbmc = True
    cls._get_custom_menu_entries = entries


# ba_meta export babase.Plugin
class KaboomCube(babase.Plugin):
    def has_settings_ui(self):
        return True

    def show_settings_ui(self, source_widget):
        open_window()

    def on_app_running(self):
        patch()
        babase.apptimer(2.0, open_window)
